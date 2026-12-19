---
name: figure-text-bilingual-fixer
description: Correct scientific figure labels, scientific symbols/units, and English/Chinese/bilingual typography under strict non-target preservation (G04). Uses a lightweight single-script 4-channel pipeline (inspect -> G controlled single-batch image edit / V lossless SVG / P Pillow fallback / D honest degradation -> equivalence-folded audit) with quantitative visual-width pre-budgeting, atomic non-splitting wrap, LaTeX-to-Unicode normalization, multi-panel disambiguation, and exact output_contract (figure.png + labels_check.json + result.json) verification.
license: MIT
metadata:
  version: "7.3.0"
  compatibility: "Python 3.9+ stdlib (optional Pillow / rsvg-convert / resvg / cairosvg)"
---

# 科研绘图｜G04 文字修正与中英双语排版（v7.3）

## 三条硬红线

1. **契约与单一目标语种硬对齐**：严格按 `/input/case.json` 的 `output_contract` 在 `/app/output/` 交付全部必选文件（如 `figure.png` 与 `labels_check.json`）及 `/app/output/result.json`（标量 `0`/`False` 不判空，严禁泄漏 Schema 元关键字，绝不输出未请求的额外语种副本）。
2. **科学保真与事实零越界**：
   - 仅按给定任务/词表修正文字与符号，**严禁因中文提示词把要求 `en` 的图稿译为中文，严禁脱离对照表自造译名**；
   - **0% 删减科学限定语**（`p < 0.05`、`n = 6`、`R²`、温度/浓度/对照条件）及单位大小写（`mW`≠`MW`、`µM`≠`mM`）；
   - 除目标标签外，保持原有曲线、箭头、坐标轴、图例与配色 100% 不变；**绝不把磁盘已有合法图片路径清空为 `null`/`[]`**。
3. **零假视觉操作与预算上限**：**严禁在纯文本容器内编造“已肉眼查看 PNG 检查重叠/效果”等假视觉检查**；`audit` 返回 `1` 时仅定向修复 `[ERROR]`（上限 **2 轮**），全流程严控 **≤ 32 请求 / ≤ 630 秒**。

---

## 四步执行流水线

### 第 1 步：前置探底、排版预预算与通道路由（`inspect`）
```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
python3 -B "$SKILL_DIR/scripts/label_fix_guard.py" inspect \
  --input /input --work /app/work --output /app/output
```
阅读 `/app/work/inspect_report.json`（及 `/input/task.md`、`/input/capability_scope.json`、`/input/font_rules.json`，若有 `/input/terms.json` 一并核对），锁定 `case_id`、`target_language`、`output_contract`（含 `required_files`、`required_path_fields` 与 `result_json_template`）、`layout_budget` 与 `recommended_channel`。
- **合并运行时挂载工具**：若 `agent_tool_override_hint=true` 且上下文挂载了生图/修图 MCP 或内置 Tool，**无条件升级为通道 `G`**！

### 第 2 步：加载排版与契约参考
按需阅读 [references/contract-schema.md](references/contract-schema.md) 与 [references/typography-layout-guide.md](references/typography-layout-guide.md)。依据 `layout_budget` 锁定每条标签的 `atomic_wrapped_text`（防劈裂 `数值+单位`/`p<0.05`/化学式）、`latex_to_unicode_hints` 与 `layout_tier`（`normal` / `wrap` / `callout_bilingual`；单语 `zh`/`en` 绝不附加未要求的双语外移引导线）。

### 第 3 步：四通道单批执行与契约产物落盘
| 通道 | 触发条件 | 核心执行方式与出口 |
| :--- | :--- | :--- |
| **G（受控单批生图/修图，位图默认主通道）** | 位图输入或题面强制生图，且存在生图/修图工具（`environment/resources.yaml` 或运行时挂载 Tool） | 直接传入 `/input/original.png`（原分辨率与宽高比），在单批结构化 Prompt 中逐条列出**原文本 → 精确目标文本**（含删除项无缝去字补底）、`target_language`、`font_rules.json` 字体/对比度、`atomic_wrapped_text` 与 `layout_directive`（双语长标签用主行 100%+副行 80%+空白区细引导线；单语密集流程图保持原框整洁换字不改拓扑）及非目标图形/配色/箭头 100% 锁定，将成图直接存至契约路径（如 `/app/output/figure.png`）。失败重试 ≤ 1 次，否则转 `P`/`D`。 |
| **V（可编辑 SVG 无损编辑）** | `.svg` 含匹配 `<text>` 且未强制位图生图 | 用 `label_fix_guard.py patch-svg --input-svg ... --output-svg ... --edits ...` 完成 `panel`/`occurrence_index` 消歧与原子断行，按探测引擎导出目标图；无引擎则保留 `.svg` 标 `partial`。 |
| **P（局部回退）** | 位图输入且完全无生图工具，但有 `PIL` 与匹配字体 | 局部采样底色重绘并注明 `renderer: "pillow_fallback"`；缺字体转 `D`。 |
| **D（诚实降级）** | 无可用工具链、原图损坏或对照表冲突 | 严禁伪造空图；落盘完整核对表、`status: "needs_review"` 与具体 `uncertainty`。 |

完成图稿后，按 `output_contract` 写出全部必选产物：若 `required_path_fields` 要求独立 `labels_check.json`，先写出含逐条 `label_id / source_text / expected_text / actual_text / language / status` 的 `/app/output/labels_check.json`，再按 `result_json_template` 写出 `/app/output/result.json`（含 `case_id`、`status`、`figure`、`labels_check` 等全部必填字段）。

### 第 4 步：确定性等价折叠审计（`audit`）
```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
python3 -B "$SKILL_DIR/scripts/label_fix_guard.py" audit \
  --input /input --output /app/output --work /app/work
```
- 退出码 `0`：通过（`[WARN]` 为软提醒，无需返修），直接交付。
- 退出码 `1`：仅针对 `[ERROR]` 定向修复（上限 **2 轮**）；2 轮后仍受限则保留磁盘合法图片路径并诚实标 `partial` / `needs_review` 结束。
