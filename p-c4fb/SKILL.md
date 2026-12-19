---
name: academic-slide-editor
description: Targeted in-place academic PPTX editor with rich-text run & dynamic-field preservation, paragraph condensation/expansion, native table-cell & embedded chart-workbook sync, aspect-fit image/SVG replacement, slide delete & reorder, untouched-slide XML hash guard, automatic PDF figure cropping (figure_id), numeric provenance map (content_map.json), versioned rollback chain (versions/ + change_log.md + reproduce.sh), OOXML integrity audit, and from_template deck building.
license: MIT
metadata:
  version: "8.0.0"
  compatibility: "Python 3.9+ with python-pptx, Pillow (optional PyMuPDF / LibreOffice)"
---

# 学术演示稿精准修订引擎（Academic Slide Editor v8.0.0）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。确定性三步闭环：**原稿盘点与自动切图 (`init`) → 定位对象编写补丁 (`deck-spec.json`) → 原位构建、回读验真与版本落盘 (`build`)**；进阶字段见 [references/domain-rules.md](./references/domain-rules.md)，样例见 [assets/deck-spec-template.json](./assets/deck-spec-template.json)。

## 核心原则
1. **原位精准修订 + 未改页零漂移**：优先在原对象用 `patches[]` 定点修改（保留字体、粗体、上下标、超链接、动态页码域与手动换行）；未列入 `slides[]` 的页（含删除/重排后移位的保留页）均强制校验原页 XML SHA-256 100% 不变。
2. **版本链可回退 + 一键复现**：自动落盘 `starting_deck_backup.pptx`、`versions/v0_start.pptx..vK.pptx`、`change_log.md` 与 `reproduce.sh`；严禁因弱锚点悄悄跳过合法修订（弱锚点仅记软告警）。
3. **科学数值溯源 + 反重复护栏**：构建后自动产出 `content_map.json`（逐页核对正文/表格/讲稿中的科学数值是否来自输入材料）与 `template_integrity.json`；**封面禁止出现内部 `case_id` 或 `/input/` 路径**，标题/要点/讲稿避免三处原句照抄，保持数字、单位与结论跨页一致。
4. **双模式全覆盖**：支持已有原稿局部修订、增删与重排（`mode: "edit_existing"`），也支持套模板从论文新建整册（`mode: "from_template"`，直接引用 `init` 自动裁剪的 `"figure_id": "fig_01"`）。

## 第 1 步：盘点原稿、对象编号与自动切图（`init`）

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 -B "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/deck-spec.starter.json /app/work/deck-spec.json
```

阅读 `/app/work/corpus-digest.md` 与 `/app/work/pptx-inventory.json`：核对 `objects[].id`（整数 `shape_id`）、表格 `cells`（0 起算，合并格取左上角）、图表 `labels`/`series` 及 `auto_figures`（220-DPI 自动去图注裁图预览在 `/app/work/auto_figures/fig_XX.png`）；交叉排查同一修订数值是否同步出现在标题、正文、表格、图表与讲稿。

## 第 2 步：编写 `deck-spec.json`

### 模式 A：精准修改已有原稿（`mode: "edit_existing"`）

`starting_deck_rel` 填相对 `/input/` 的路径；`slides[]` 仅列需修改/删除/追加的页（页码按原稿从 1 起），`slide_count_target` 为成稿总页数。可选顶层 `"slide_order": [1, 3, 2]` 按删增后顺序重排全册。

```json
{
  "case_id": "EDIT_01",
  "mode": "edit_existing",
  "starting_deck_rel": "starting.pptx",
  "output_pptx_name": "presentation.pptx",
  "slide_count_target": 3,
  "slides": [
    {
      "slide_number": 1,
      "edit_reason": "同步复核后的基线回收率并替换高清原图",
      "patches": [
        {"shape_id": 3, "old": "91.2%", "new": "93.6%"},
        {"shape_id": 5, "operation": "replace_image", "image_rel": "revision.png"}
      ],
      "source_anchors": [{"source_rel": "source.md", "locator": "Update", "quote": "Recovery 93.6% at baseline."}]
    },
    {
      "slide_number": 2,
      "edit_reason": "同步更新第 2 页表格与柱状图产率数据",
      "patches": [{"shape_id": 4, "operation": "replace_cell", "cell": [2, 1], "old": "83%", "new": "85%"}],
      "chart": {"shape_id": 6, "expected_labels": ["A", "B"], "source_rel": "chart.csv", "category": "Method", "series": ["Rate"]}
    }
  ],
  "contract_fields": {}
}
```

| 修订操作 | 字段速查 |
|---|---|
| **精准改字 (`replace_text`)** | `{"shape_id": 3, "old": "唯一完整短语", "new": "新值"}`；跨 run 保留粗体/颜色/超链接与动态域。 |
| **段落精简/扩写 (`replace_paragraphs`)** | `{"shape_id": 3, "operation": "replace_paragraphs", "new": "段1\n段2"}`；继承 `<a:pPr>`/`<a:rPr>`。 |
| **表格改格 (`replace_cell`)** | `{"shape_id": 4, "operation": "replace_cell", "cell": [2, 1], "old": "83%", "new": "85%"}`。 |
| **原位换图 (`replace_image`)** | `{"shape_id": 5, "operation": "replace_image", "image_rel": "fig2.png"}`；等比居中不拉伸，支持 `.svg`。 |
| **图表同步 (`chart` / `update_chart_point`)** | 有 CSV 用页级 `chart`；改单点用 `{"shape_id": 6, "operation": "update_chart_point", "category": "B", "series": "Rate", "old": "83%", "new": "85%"}`，双向核验 `.xlsx`。 |
| **增删重排与讲稿** | 省略 `speaker_notes` 默认保留原讲稿；删页填 `"action": "delete"`；末尾补页填 `"action": "append"`（连续编号）；重排填顶层 `"slide_order"`。 |

### 模式 B：基于论文与模板新建（`mode: "from_template"`）

设 `"mode": "from_template"`、`"template_rel"`、`"audience"`、`"time_budget_minutes"`（>=3 分钟预留 60s 转场），逐页填 `slide_number`、`layout_index`/`layout_name`、`narrative_role`、`title`、`bullets`、`speaker_notes`、`source_anchors[]` 及可选 `figure_id`（优先直接引用自动切图）/ `table` / `chart` / `image_rel` / `pdf_crop`，并按需提供 `omitted_items` 与 `backup_qa`（新建模式自动清理 `<a:normAutofit>`/`<a:spAutoFit>` 防止静默缩字）。

## 第 3 步：构建、回读验真与多维审计（`build`）

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 -B "$S" build --spec /app/work/deck-spec.json --index /app/work/material-index.json \
  --case /input/case.json --input /input --work /app/work --output /app/output
python3 -B /app/output/verify_pptx_deck.py /app/output /input
```

1. **回读与数值溯源**：核查 `slide-diff-ledger.json`（全部 `reopened_match: true`、`workbook_verified: true`）、`content_map.json`（排查 `unsupported_by_slide` 杜绝编造数字）、`template_integrity.json` 与 `evidence-map.md`。
2. **版本链与视觉对照**：确认 `versions/v*.pptx`、`change_log.md`、`reproduce.sh` 齐全，目检 `/app/work/before_after_diff.png`、`/app/output/deck_contact_sheet.png` 及 `page-audit.json`（PDF 几何与活跃字体替换审计）。

## `output_contract` 交付核对清单
- [ ] `/app/output/` 中 `.pptx`（默认 `presentation.pptx`）与 `.pdf` 严格匹配 `output_contract` / `task.md`，且封面无 `case_id`。
- [ ] `result.json["status"] == "completed"`，必填 `contract_fields` 与 `evidence_coverage` 齐全，`content_map.json` 无未支撑数字。
- [ ] `starting_deck_backup.pptx`、`versions/`、`change_log.md`、`reproduce.sh`、`slide-diff-report.md`、`evidence-map.md`、`validation.json` 齐全，且 `verify_pptx_deck.py` 返回 `VERIFY PASS`。
