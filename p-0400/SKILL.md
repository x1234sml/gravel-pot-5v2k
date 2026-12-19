---
name: figure-text-bilingual-fixer
description: "科研图片文字修正与中英双语排版（G04）。当 /input/case.json 与 task.md 给出原图、目标标签及位置、准确替换文本或中英对照表、字体/输出语言要求，要求实际产出修正后的图稿、标签核对结果和 result.json 时使用。以不可变的精确文本真值表、受保护图形清单、局部擦除/排字/回退方案和像素守恒审计，保证文字准确、语言合规、清楚易读且不误改非目标内容。"
---

# G04｜科研图片文字修正与中英双语排版

## 0. 最高优先级与完成定义

**真实输入 > 本说明 > 模板/默认值。** 先读 `/input/case.json`、`/input/task.md`、真实 `output_contract` 和运行时 `environment/resources.yaml`。不同隐藏案例的字段名、文件名、图幅、语言版本、字体和必交字段可以不同；不要因为本说明出现某个默认名就覆盖真实合同。

**完成不是“给了提示词”或“写了修改建议”**，而是同时做到：

1. `/app/output` 中存在实际更新后的最终图稿，内容与目标语言版本严格符合合同；
2. 精确文字来自输入给定的正确文本/中英对照表，没有擅译、漏限定语或自行“修正”给定拼写；
3. 目标标签完整、清晰、无重叠/截断/遮挡，非目标图形、数据、颜色、结构、箭头和关系保持；
4. 有覆盖每个目标标签的 `label_checks.json`，`result.json` 含真实 `case_id` 和合同要求的全部字段；
5. 如实记录实际调用的工具、检查结果、限制和任何尚未解决的标签；不伪造生图调用、OCR、验证通过或分数。

运行约定：输入 `/input`；工作 `/app/work`；输出 `/app/output`；Skill 位于 `/skills/weekly-skill`（本地兼容回退见下）。先定位：

```bash
export SKILL_DIR=/skills/weekly-skill
[ -f "$SKILL_DIR/scripts/g04.py" ] || export SKILL_DIR=/app/submission
mkdir -p /app/work /app/output
export PYTHONDONTWRITEBYTECODE=1
python3 -B "$SKILL_DIR/scripts/g04.py" brief --input /input --work /app/work
```

打开并**完整阅读** `/app/work/case_brief.md` 与原始 `/input/case.json`。`brief` 只建立索引；自动探测的输出清单不是合同本身。

---

## 1. 五条硬规则（先于排版审美）

1. **文字只能用给定真值。** 正确替换文本、中英术语、大小写、数字、单位、电荷、上下标、空格、连字符、括号和标点以输入为准。可以换行，不得改词、改数、换同义词、删“显著/归一化/相对/约”等限定语或补造缺失翻译。输入未给译文时标为 `needs_author_input`，不要自行翻译。
2. **语言严格按合同。** 全英文图就交英文，全中文图交中文；只有合同明确要求双语时才同时保留中英文。中文提问不意味着图稿要中文化；双语要求也不能退化成只留一种语言。不要额外生成未要求语言的最终图（工作草稿可以，但不得作为交付物混淆）。
3. **保护非目标内容。** 不重画整张图、不换风格、不移动面板/坐标轴/数据点/箭头、不重采样或裁剪画布，除非合同允许且已记录。优先编辑最小文字区域。改变字号/换行可以扩展目标标签的安全留白，但不能侵入邻近图形。
4. **先给出可核对的文字方案，再动图。** 每个目标标签有稳定 `region.id`、旧文字、准确期望文字、位置/所属对象、最大行数/字号/对齐、核对状态。`output_id:region_id` 是检查主键。
5. **生图模型是工具，不是文字真值来源。** 生图/改图结果必须回读核对；模型只擅长擦除/修复背景时就用它做“去字底图”，最终字形由确定性排字保证。工具不可用时走允许的确定性回退并如实记录，不能声称调用过不存在的模型。

---

## 2. 60 秒认路：先确认八个事实

读完 `/app/work/case_brief.md` 后，在 `/app/work/label_plan.json` 写清：

1. `case_id` 与标题；
2. **每个要求的输出**：`output_id`、源图、最终相对路径/文件名、目标 `language`（`zh`/`en`/`bilingual` 或合同值）、画布尺寸/格式；
3. `output_contract.required_outputs` 的每个文件，以及 `result_json.required` 的每个字段；
4. 全部目标标签：`id / source_text / expected / expected_zh / expected_en / object_or_anchor / bbox / max_lines / font_size / status`；
5. 准确字体要求：字体族、粗体/斜体、颜色、主次层级、最小字号；
6. 保护清单：标题是否可改、非目标文字、图例、数据标记、颜色、箭头/抑制/激活方向、面板边界、标尺；
7. 运行时实际可用的图像生成/编辑工具及其准确名字、模型、输入图片约束；可用字体；
8. 哪些信息缺失、冲突或不确定。

可用脚手架（只创建空模板，所有占位符必须替换）：

```bash
python3 -B "$SKILL_DIR/scripts/g04.py" init-plan --input /input --work /app/work
```

**若实际 schema 与模板不同，以真实字段为准，并把等价事实写到 `label_plan.json`。** 不要把自测样例的 `g04_demo_*` 文件名、文字或画布套到真实案例。

### 2.1 推荐的 `label_plan.json` 结构

```json
{
  "schema_version": "g04-label-plan/v1",
  "case_id": "<真实 case_id>",
  "target_language": "<合同要求的实际模式>",
  "outputs": [{
    "output_id": "corrected_en",
    "source_image": "/input/<真实源图>.png",
    "out_file": "/app/output/<合同文件名>.png",
    "language": "en",
    "regions": [{
      "id": "L1",
      "source_text": "<原图中的旧串>",
      "expected": "<精确替换串；双语为 zh+换行+en>",
      "expected_zh": "<仅双语：精确中文>",
      "expected_en": "<仅双语：精确英文>",
      "bbox": [x0, y0, x1, y1],
      "lines": [{"text": "<第1行>", "scale": 1.0}, {"text": "<第2行>", "scale": 0.82}],
      "font_size": 28,
      "max_lines": 2,
      "status": "pending"
    }]
  }],
  "protected": [{"id": "P1", "description": "..."}],
  "assumptions": [],
  "limitations": []
}
```

- `bbox` 是**源图原像素坐标** `[left, top, right, bottom]`；若合同用归一化坐标或位置描述，先换算并保留原始描述在 `object_or_anchor`/notes。
- `lines` 是拟排字的换行方案，`expected` 是唯一真值。`g04.py audit` 会把 `lines` 拼回并与 `expected` 做精确字符比对（只容忍换行处对应空格或零宽连接）。
- 双语：`expected = expected_zh + "\n" + expected_en`（顺序按合同；合同要求英文在上就按合同调整 `lines` 并让 `expected` 与最终顺序一致）。不要把 `expected_zh`/`expected_en` 填成机器自行翻译。

---

## 3. 文字核对：把错字、符号、单位当数据

对每个标签逐字符核对：

- **拼写/大小写**：`concentraton→concentration` 等由输入指定；区分 `mm` 与 `mM`、`µg` 与 `mg`、`pH`、基因/蛋白大小写规则；不得“顺手”改科学上不同但输入明确要求的写法。
- **上下标**：化学式/离子如 `CO₂`、`H₂O`、`Ca²⁺`；单位负指数 `m⁻²`、`s⁻¹`、`mol⁻¹`；统计量 `R²`；电荷/自由基/过渡态 `ΔG‡`。若输入给 `CO_{2}`/`m^{-2}` 等标记，渲染时转成真正上下标，不要把反斜杠/花括号当正文；若输入直接给 Unicode，保留该 Unicode。
- **单位**：`°C` 的度号、`µ`(U+00B5) 与 `μ`(U+03BC) 以输入为准，`×`、`−`、`·`、`~`、`±`、`≤` 不擅换；保留数值、有效数字和范围。不得因为字体缺字形就静默删符号（见 §4 字体回退）。
- **限定语完整**：`normalized / relative / apparent / rate / specific / steady-state / 归一化 / 相对 / 表观 / 速率 / 稳定态` 等只要给定就必须保留。
- **双语术语锁定**：每个中文词只对应表内英文，全图一致；不在不同标签间另造缩写。输入有两套同义写法时按 case 指定，不自行择优。

### 3.1 换行与字号规则

顺序：**先保真 → 再留白 → 再换行 → 最后才在允许范围内缩字**。

1. **能单行且清楚**：保持原位置/对齐/相近字号，仅替换错误文字；若变长仍不碰图形，优先同字号或至多 ±10%。
2. **需要两行/三行**：用 `g04.py wrap --text "<准确串>" --max-units N --max-lines M` 得到建议宽度；在短语边界换行：
   - 不拆数字与单位（`488 nm`、`25 °C`、`10 mg/L`、`12.5 kJ mol⁻¹`）；
   - 不拆化学式、离子电荷、变量上下标、`ΔG‡`、`R²`；
   - 中文可在术语/语义单元后换行，行首不放 `，。、；：？！）】》` 等闭合标点；行尾不放 `（【《`；
   - 不在单行留下一个孤立冠词/介词或单个汉字（避免孤字）；均衡各行视觉长度。
3. **长标签扩张区域**：在原锚点附近优先向空白侧扩展（标题通常可扩宽居中；卡片标签可扩高/加宽但留在卡片内；坐标轴标签可沿轴方向延伸；图例条目可增高行距）。不得占用数据点、曲线、箭头、相邻标签或面板边界。
4. **双语层级**：若合同指定上下/左右/字号，完全服从。未指定时默认中文主行 + 英文副行（或按原图主语言第一行），副语言约主行的 `0.80–0.88×`，组内行距约 `1.15–1.22×`；保持两种语言为同一标签组、靠近原锚点。中文与英文各自完整，不交叉断行造成误读。
5. **字号下限**：目标正文建议不小于原标签字号的 `~0.75×` 且尽量 ≥18–20 px（依据画布/观看尺寸调整）。若拟合需缩到 `<0.55×` 或低于约12–14 px 仍无法容纳，停止硬缩：扩大安全区域、重新设计行宽/行数、减少装饰性间距；**不得删词**。把无法解决的区域记入限制。
6. **颜色/字体**：沿用原标签颜色/字重/相对大小；中文用含 CJK 字形字体，拉丁/希腊/上下标可用同一字体或逐字形回退。若合同提供字体文件，优先使用它。

排版规则细节见 [`references/TYPOGRAPHY_RULES.md`](references/TYPOGRAPHY_RULES.md)。

---

## 4. 实际编辑：按可用工具选路线

### 4.0 先盘点，后调用

读取运行时 `environment/resources.yaml` 并查看实际工具目录。记录真实可用能力：

- 是否有可编辑源（SVG/PPTX/TeX/数据）？
- 是否有图像生成/编辑模型工具？准确工具名、是否支持 image-to-image/inpaint/mask、能否只改局部？
- 是否有 Pillow/字号/字体？`g04.py` 的标准库部分始终可用；Pillow 路径需要 Pillow，`fontTools` 可选用于精确字形覆盖。

不要把本机或示例中的模型名当成隐藏运行时必然存在的工具。

### 4.1 路线优先级

**A. 可编辑源（SVG/矢量/代码）**：直接改对应 `<text>`/文本对象并保留其他节点/属性/顺序/画布；导出合同要求格式后回读。文本节点增长时用 `tspan` 换行或安全扩框，不改图形节点。若只能得到栅格，转 B–D。

**B. 推荐混合路线（光栅原图 + 有图像编辑模型）——模型擦字，确定性排字**
最适合科学符号/长双语：生图模型容易把 `⁻¹`、`₂`、`µ` 改错，因此让它只处理**背景**，不负责最终字形。

1. 由 `bbox` 向外取 2–4 px 安全边距构造目标文字掩膜（多个标签可合并）；其余像素锁为参考。
2. 调用真实可用的 image edit/inpaint 工具，输入原图，要求：**只移除指定标签文字，重建被文字遮住的背景/线条；不要添加、改写或翻译任何文字；不要改变画布、颜色、布局、符号、数据、边框、箭头**。
3. 检查输出是否仍保持原图尺寸/构图、是否残留旧字或模型幻觉；必要时最多 1–2 次局部重试，或缩小掩膜。将模型输出保存在 `/app/work/clean_base_<output_id>.png`，**不要直接当最终图**。
4. 在 `label_plan.json` 填好 `bbox`/`lines`/`font_size`/颜色/背景。若底图仍有纹理/渐变，设置 `"erase": false`（仅叠加）；若干净底图纯色，`"background": "#rrggbb"` 或 `"sample"` 仅在确认填色不会破坏线条/渐变时使用。
5. 运行确定性排字：

```bash
python3 -B "$SKILL_DIR/scripts/g04.py" render \
  --plan /app/work/label_plan.json --output-id corrected_en \
  --base /app/work/clean_base_corrected_en.png \
  --out /app/output/figure_en.png --report /app/work/render_corrected_en.json
```

6. 打开最终图逐标签放大检查；若文字碰线/背景不净，改 `bbox`/`lines`/字体/颜色后重渲，不要用整图重生成掩盖问题。

**C. 直接模型编辑（模型文字能力强，或无法做确定性叠字）**

- 先做最小局部请求：给原图、目标旧串→准确新串、目标位置/对象、语言模式、字号/换行、最大行数；“仅改这些标签，其他像素/形状/颜色/箭头/数据保持”。
- 变长/双语需先按 §3.1 规划安全区域，再在提示中明确写出**逐行准确文字**并说明可扩大的空白方向，不要只说“把标签改长一点/翻译一下”。
- 每次实际调用记录 `{output_id, tool, model, prompt, input_paths, output_path, attempt, notes}` 到 `/app/work/tool_ledger.json`；只记真实发生的。
- 模型输出若拼错/漏字/漏语言/遮挡，先局部再试 1–2 次；仍不稳定则改用 B 的确定性叠字或 D。不要把错误图当成功。

**D. 无生图模型或模型不可用时的确定性回退**

- 背景为纯色/均匀卡片且已有可靠 `bbox`：直接 `render`（`erase:true` + 精确 `background`/`sample`）。
- 背景有纹理/渐变：仅可做小范围颜色匹配/补洞的可信确定性处理时使用；否则不能保证无痕，应如实报告工具限制并用 `erase:false` 在干净区域叠字。不得声称做了未做的 inpainting。

### 4.2 直接改图提示词骨架（按实际工具语法改写）

```text
ROLE: scientific figure text-editing operator.
INPUT: the original figure. EDIT SCOPE: only the listed label regions; treat everything else as locked pixels.
LANGUAGE MODE: <en only / zh only / bilingual>.
LABEL 1 — anchor "<所属对象/位置>":
  replace "<旧文字>" with EXACTLY these lines:
    line 1: <逐行原文>
    line 2: <逐行原文>
  typography: same family/color as original; main approx <N>px, secondary <M>px; centered at original anchor; use free whitespace <方向>; never reduce below <min>px.
LABEL 2 — ...
HARD PRESERVATION: no changes to canvas size, crop, axes, ticks, data marks, curves, arrows, arrowheads, inhibition bars, panel frames, colors, other labels, legend geometry, or scientific relationships. Do not add any text not listed. Do not translate an English-only panel. Do not alter numbers, units, charge, superscript/subscript, or punctuation. Keep expanded labels inside their own <card/panel/margin> and clear of neighboring graphics.
```

若是 B 路线“擦字”请求，把任务改为 `REMOVE ONLY the visible old text inside the listed boxes; reconstruct the local background; ADD NO TEXT; keep all other pixels/content unchanged.` 仅输入该局部擦除请求，不把最终文字交给模型。

更多提示、掩膜与失败排查见 [`references/IMAGE_EDIT_PLAYBOOK.md`](references/IMAGE_EDIT_PLAYBOOK.md)。

### 4.3 定位 `bbox`（输入只给对象说明时）

1. 读取原图宽高（`input_inventory.json` 已列出）。
2. 生成带坐标网格的诊断副本并查看：

```bash
python3 -B "$SKILL_DIR/scripts/g04.py" grid --image /input/<source>.png \
  --out /app/work/<name>_grid.png --step 100
```

3. 找到属于该对象的标签，取其**紧包围盒 + 2–4 px**，确认框不吞掉边线/数据/相邻标签。把网格副本只作诊断，不提交为结果。
4. 用 `render` 输出后放大逐区检查。需要保留透明/渐变背景时，底图先用模型擦字，再 `erase:false`。

---

## 5. 回读、核对、修正

### 5.1 必做视觉检查

对每个最终输出逐张打开（不要只看生成日志）：

- [ ] 所有计划中的标签都出现在正确对象/位置；语言版本正确；未出现未要求的额外版本；
- [ ] 逐字符核对拼写、大小写、数字、单位、`° µ μ Δ Ψ ‡ − ⁻ ₂ ²`、上下标、括号、限定语；
- [ ] 双语：中文和英文都完整、同组对应、顺序/层级符合合同；既无中文乱码/方框，也无英文被截断；
- [ ] 每行不越界、不被卡片/图框裁剪；无文字重叠、遮挡数据/箭头/图例、挤压或字号失衡；
- [ ] 非目标图形、颜色、面板、边框、箭头、数据点、坐标、图例等保持原样；
- [ ] 画布尺寸/格式/文件名正确（除非合同允许，不缩放/裁剪）。

若环境提供可靠 OCR/目标检测可作辅助，但 OCR 不是事实来源；读不准的科学符号必须人工看像素或比对底层精确文字，不能把 OCR 误读当原文。

### 5.2 写 `label_checks.json`

始终在 `/app/output/label_checks.json` 写实际核对记录（若合同指定别的路径/文件名，写在那里并在 result 中引用；仍建议同时保留此名）。结构：

```json
{
  "case_id": "<真实 case_id>",
  "checks": [{
    "id": "<output_id>:<region_id>",
    "output_id": "corrected_en",
    "expected": "<精确期望串，可含换行>",
    "actual": "<最终实际呈现的逐行文本>",
    "status": "verified",
    "evidence": "<哪些像素区域/检查方式；实际工具记录路径>",
    "notes": ""
  }]
}
```

- 每个 `output_id:region_id` 恰好一条；`status ∈ verified | uncertain | failed`。只有逐字与视觉均确认才写 `verified`。
- `actual` 是你确认的最终图稿文本（逐行用 `\n`），不是“我打算写什么”。若模型拼错、漏字、出现额外标签，如实写 `failed/uncertain` 并先修图；不要把计划值复制进 `actual` 冒充模型输出。
- 双语拆分的 `expected_zh`/`expected_en` 保存在计划；`expected` 与 `actual` 的换行规范化规则只忽略换行处对应的空格/零宽连接，不容忍拼写或标点差异。

### 5.3 写 `result.json`

至少包含 `case_id` + 真实 `output_contract.result_json.required` 的每个字段（保留其真实字段名/类型；若合同规定数组/对象形状就服从）。若合同只给宽泛要求，用以下超集：

```json
{
  "case_id": "<真实 case_id>",
  "status": "success",
  "target_language": "<实际输出语言/模式>",
  "outputs": [{
    "output_id": "corrected_en",
    "path": "<相对 /app/output 的最终文件名>",
    "language": "en",
    "format": "png",
    "width": 0,
    "height": 0,
    "source_image": "<源图>",
    "sha256": "<实际文件哈希>"
  }],
  "label_checks": "label_checks.json",
  "label_check_file": "label_checks.json",
  "verification": {"visual_inspection": true, "audit_report": "/app/work/audit_report.json"},
  "tools_used": [{"tool": "<实际工具名或 deterministic-pillow>", "outputs": ["..."]}],
  "summary": "只写已发生事实。",
  "limitations": []
}
```

- `status` 用 `success` 仅在全部要求完成并核对；部分完成诚实写 `partial`；不能完成写 `failed` 并说明。
- 不写不存在的输出/工具/分数；不写账号、密码、token、API key。
- 不要把自测样例结果或外部论文数字冒充当前案例结果。

---

## 6. 自动审计与实际看图（修到 PASS 再结束）

```bash
python3 -B "$SKILL_DIR/scripts/g04.py" audit \
  --input /input --output /app/output --work /app/work \
  --report /app/work/audit_report.json
```

审计实际检查：

- 从真实 `output_contract` 读取的每个必交文件存在、非空、格式可读（PNG/JPG/WEBP/SVG/PDF/JSON）；
- `result.json` 可解析、含 `case_id` 与探测到的必填字段、引用 label checks；至少一张真实视觉输出；
- `label_plan.json` 中每个输出有 id/路径/语言，全部区域有精确 `expected`，双语有 `zh` 与 `en`，`lines` 拼接与 `expected` 语义一致；
- `label_checks.json` 覆盖所有计划区域、无重复/漏项，所有状态 `verified` 且 `actual` 与 `expected` 逐字符一致；
- 若有 Pillow 且为同画布栅格，比较源图与最终图：报告整体变化、**声明目标框之外的变更像素数/比例/最大差**；超过计划 `max_outside_change_fraction`（默认 0.02）会警告，需回看是否误改。

**审计的边界**：它不 OCR 像素，不判断翻译是否地道、字号是否美观、文字是否压线，也不能证明你实际调用过模型。`ok=true` 只是结构与声明一致；仍必须完成 §5.1 的真实看图。若审计 FAIL，修输出/计划/核对表后重跑。最终回复自己/用户时报告实际审计结果与任何警告。

自动探测字段可能受未知 schema 影响；读 `audit_report.json.detected_contract`。若漏检了合同文件，按原始 task.md/JSON 人工再核一遍并把补充检查写入限制/报告；不得因 `ok=true` 忽略明显合同缺项。

---

## 7. 异常处理速查

| 情况 | 处理 |
|---|---|
| 字体缺 `₂/⁻/Δ/‡/µ` 或中文显示方框 | 不要删符号。指定含该字形的 `font_path`；`g04.py` 会按 Unicode cmap 逐字形回退（DejaVu/Noto/微软雅黑等），并检查实际输出无 tofu。无合适字体则用 SVG/矢量或明确报告限制。 |
| 长标签缩到很小仍放不下 | 优先扩大空白安全区/改行数/调行距；不小于约0.75×原字号且≥可读阈值；绝不删限定语；仍不行则报告具体标签。 |
| 模型把科学符号改错/中文字乱码 | 判失败；改用 B 路线，让模型只擦背景，确定性排字。 |
| 模型重画整图/改变颜色/箭头/数据 | 弃用该结果；缩掩膜/换局部 inpaint/确定性叠字；记录真实重试与最终工具。 |
| 文字框压到边框/箭头/曲线 | 缩紧框/向空白侧移/改对齐/改换行；保持图形不动。 |
| 同一标签新旧长度差异导致遮挡 | 利用标题/卡片/图例内部的自由留白；只移动目标标签到同义锚点附近，不挪其他对象；必要时把双语拆成两行而非压扁。 |
| 输入只给对象说明没有像素框 | 用 `grid` + 实际看图估计安全框；记录 `object_or_anchor`；不要瞎猜到别的标签上。 |
| 输入译文缺失/两种给定写法冲突 | 不自行翻译/不静默选一个；标 `uncertain/needs_author_input`，若合同允许问一个最小澄清，否则如实部分完成。 |
| 工具拒绝/模型不可用/无网络 | 按 D 路线做能做的确定性部分；记录实际限制，不编造模型调用或成功。 |

---

## 8. 900 秒 / 64 请求预算内的节奏

1. **一次认路（~1–2 工具）**：`brief` + 读原始文件、查工具/字体。
2. **一张精确计划（~1 次写入）**：填 `label_plan.json`，不要反复生成整图。
3. **每个输出至多 2–3 次编辑尝试**：优先 B 路线；模型失败立即换确定性叠字；保留最佳真实结果。
4. **一次自动审计 + 逐图查看**：只针对失败区域修正后重跑。
5. **如实收尾**：写 `label_checks.json`、`result.json`、限制；不为“凑成功”伪造或覆盖原始输入。所有中间产物留 `/app/work`，最终合同产物在 `/app/output`。

参考文件：
- [`references/TYPOGRAPHY_RULES.md`](references/TYPOGRAPHY_RULES.md) — 科学符号、字体、换行、双语层级细则
- [`references/IMAGE_EDIT_PLAYBOOK.md`](references/IMAGE_EDIT_PLAYBOOK.md) — 模型调用、掩膜、提示词与故障恢复
- [`references/OUTPUT_AND_AUDIT.md`](references/OUTPUT_AND_AUDIT.md) — 文件 schema、审计字段与人工验收清单
- [`resources/typography_policy.json`](resources/typography_policy.json) — 机器可读默认策略
