---
name: figure-text-bilingual-fixer
description: Correct scientific labels, numbers, symbols, formulas, and Chinese/English/bilingual typography on raster figures (G04). Combines locked precision prompt compilation, platform image-model editing with zero-drift feathered back-compositing, Pass-2 isolated node-locking for full flowcharts, deterministic Pillow typesetting fallback, quantitative structural/color fidelity checks, zoomed audit sheets, and contract-safe delivery.
license: MIT
metadata:
  version: "7.6.0"
  compatibility: "Python 3.9+ with Pillow (optional fontTools / tesseract)"
---

# 科研绘图｜G04 文字修正与中英双语排版（v7.6）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。按 **盘点与锁控提示词 (`init`) → 双轨改图与零漂移保护 (`composite` / `typeset`) → 逐标签复核与洁净交付 (`mark-verified` + `build` + `verify`)** 三步闭环执行；详细字段与提示词规则见 [references/domain-rules.md](./references/domain-rules.md)。

## 4 条硬红线
1. **逐字逐符号零差错**：严格按 `/input/task.md`、`capability_scope.json`、`terms.json` 与 `font_rules.json` 执行；原样保留大小写（`mW`≠`MW`、`mg`≠`Mg`）、正负号、上下标（`CO₂`、`R²`、`10⁻³`、`L⁻¹`）、希腊字母（`α, β, μ, Δ`）、不等号（`≤, ≥, ±`）与科学限定语；长标题优先均衡两行换行，绝不删词或擅译未授权术语。
2. **语言版本硬锁定**：`requested_language_mode` 仅取 `zh` / `en` / `bilingual`；绝不因中文提问擅改要求保持英文的图稿，也不在 `/app/output/` 遗留草稿图或错误语言副本。
3. **非目标图形零破坏**：除授权文字区外，原有曲线、数据点、图标、箭头、坐标、配色与拓扑关系原样保留；最终文件名与字段以 `/input/case.json` 的 `output_contract` 为准。
4. **真实工具、绝不造假**：按 `environment/resources.yaml` 实际声明的生图/编辑模型对**干净原图 `/input/original.png`** 改图（**严禁将 `grid_overlay.png` 传给生图模型**）；无生图模型时走确定性 `typeset.py` 兜底并如实记录。

---

## 第 1 步：盘点输入、自动锁语与生成锁控提示词（`init`）

```bash
S=/skills/weekly-skill/scripts
python3 -B "$S/label_fix_guard.py" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/labels-spec.starter.json /app/work/labels-spec.json
```

仅首次复制 `starter.json`（已自动推断 `requested_language_mode` 与 `edit_mode`）。阅读 `/app/work/corpus-digest.md`（完整保留 `resources.yaml` 环境变量名、可用字体、词表、OCR 框与 `task.md`）以及预生成的 `/app/work/edit_prompt.txt`。

---

## 第 2 步：双轨改图与零漂移保护（按规模选轨）

### 轨道 A（优先：平台生图/编辑模型 + 零漂移回贴）
1. **局部定点修正（1–6 处：错字、公式、长标题换行、删除冗余阈值）**：
   - 将**干净原图 `/input/original.png`** 与逐条核实后的 `/app/work/edit_prompt.txt` 传入平台生图模型，结果存至 `/app/work/model_edited.png`。
   - 运行自动配准 + **框内羽化零漂移回贴**（自动捕获浅灰阈值删除与扩展长标题，数学保证框外 `outside_changed_pixels == 0` 并输出结构相关 `grid_corr`、`color_hist_cosine` 与放大对比板 `/app/work/audit_sheet.png`）：
```bash
python3 -B "$S/label_fix_guard.py" composite \
  --source /input/original.png --edited /app/work/model_edited.png \
  --spec /app/work/labels-spec.json --output /app/output/figure.png \
  --work /app/work --auto-boxes --feather 3 --tone-match
```
   - `build` 会自动发现匹配的 `composite-report.json`。若长标题引起整条横幅重排且模型全图洁净无漂移，可直存终图至 `/app/output/figure.png` 并设 `"edit_mode": "model_full_canvas"`。
2. **整图流程图按 `terms.json` 全量转译（≥ 8 词条）**：
   - **Pass 1**：将干净 `/input/original.png` 与完整编号的 `/app/work/edit_prompt.txt` 传入生图模型，存至 `/app/work/pass1.png` 并复制到 `/app/output/figure.png`（设 `"edit_mode": "model_full_canvas"`）。
   - **Pass 2 精准锁框修补（仅当 1–3 个节点有漏译/错字/截断）**：**切忌重跑整图覆盖已正确的 25+ 个节点！** 让生图模型基于 `/app/work/pass1.png` 仅修这 1–3 处得到 `/app/work/pass2.png`，再执行 `composite --source /app/work/pass1.png --edited /app/work/pass2.png --output /app/output/figure.png --work /app/work --auto-boxes --feather 3 --tone-match` 锁死 Pass 1 全部好框，仅换入修好节点。

### 轨道 B（确定性精排：纯色/已去字底图、或无生图模型兜底）
将去字底图存至 `/app/work/clean.png`（纯色底可逐项写 `background`），设 `"edit_mode": "typeset"` 与 `"typeset_report": "layout.json"`：
```bash
python3 -B "$S/typeset.py" /input/original.png /app/work/labels-spec.json /app/output/figure.png /app/work/layout.json \
  --rules /input/font_rules.json --clean /app/work/clean.png
```

---

## 第 3 步：逐标签复核、批量回写与洁净交付（`mark-verified` + `build` + `verify`）

借助 `/app/work/audit_sheet.png`、VLM/OCR 工具（若 `resources.yaml` 声明）或逐项原图检查，核对全部修改项（拼写、大小写、正负号、上下标、单位、语言锁、删除无残影、非目标图形无漂移；原图未出现的词表条目列入 `not_in_figure_terms`）。若发现缺陷，针对性返修最多 2 轮；全部确认无误后执行一键回写与交付终检：

```bash
python3 -B "$S/label_fix_guard.py" mark-verified --spec /app/work/labels-spec.json --all --preserve-graphics --font-ok
python3 -B "$S/label_fix_guard.py" build --spec /app/work/labels-spec.json --case /input/case.json --input /input --work /app/work --output /app/output
python3 -B /app/output/verify_labels_fix.py /app/output
```

确认 `/app/output/` 仅含目标成图（默认 `figure.png`）、`labels_check.json`、`result.json`（`status == "completed"`）且 `verify_labels_fix.py` 返回 `VERIFY PASS`。
