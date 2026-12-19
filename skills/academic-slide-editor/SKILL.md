---
name: academic-slide-editor
description: Targeted in-place academic PPTX editor with rich-text run & dynamic-field preservation, paragraph condensation/expansion, native table-cell & embedded chart-workbook synchronization, aspect-fit image/SVG replacement, untouched-slide XML hash guard, backup & rollback preservation, before/after visual diff, PDF font-substitution & PyMuPDF geometry audit, slide-by-slide evidence map, plus clean from_template slide creation/appending.
license: MIT
metadata:
  version: "7.1.0"
  compatibility: "Python 3.9+ with python-pptx, Pillow (optional PyMuPDF / LibreOffice)"
---

# 学术演示稿精准修订引擎（Academic Slide Editor v7.1.0）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。采用 **原稿盘点 (`init`) → 定位对象编写局部补丁 (`deck-spec.json`) → 原位构建、回读验真与渲染几何审计 (`build`)** 三步闭环；完整字段与进阶规则见 [references/domain-rules.md](./references/domain-rules.md)。

## 核心原则
1. **原位精准修订 + 未改页零漂移**：优先在原对象上用 `patches[]` 做定点更新（保留原有字体、加粗、上下标、超链接、动态页码域与手动换行）；未列入 `slides[]` 的页面保持 XML/图片/图表 SHA-256 与原始讲稿 100% 不变，并在输出目录自动保存 `starting_deck_backup.pptx`（一键可回退）。
2. **绝不因弱锚点丢弃用户修订**：引擎忠实执行全部合法结构化修订，将未逐字核验的 `source_anchors` 记为 `warnings[]` 与 `claim-source-map.json["anchor_status"] = "unverified_warning"`（绝不悄悄跳过或回退页面）。
3. **保存后二次打开回读验真 + 全页证据映射**：构建后重开 `.pptx` 校验未改页 XML 哈希、全部已改对象的 `reopened_match` 与原生图表内嵌工作簿 `workbook_verified`，同时输出人类可读的 `evidence-map.md` / `evidence-map.csv` 与 `slide-diff-report.md`。
4. **双模式全覆盖**：既支持精准修改与末尾补页（`mode: "edit_existing"` + `action: "append"`），也支持按论文材料与模板直接新建整册（`mode: "from_template"`，配受众/时长/页级讲稿/证据锚点）。

## 第 1 步：盘点原稿、对象编号与修订意见（`init`）

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 -B "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/deck-spec.starter.json /app/work/deck-spec.json
```

阅读 `/app/work/corpus-digest.md`（已置顶 `case.json`、`task.md` 与工单）及 `/app/work/pptx-inventory.json`。逐页核对：
- `objects[].id` 对应补丁中的整数 `shape_id`；
- 表格对象给出 `cells` 二维数组（行列均从 0 起算，合并格取左上角坐标）；
- 原生图表给出 `labels` 与 `series`；
- 交叉排查同一更新数值是否同时出现在标题、正文、表格、图表或讲稿中，避免局部更新后前后矛盾。

## 第 2 步：编写 `deck-spec.json`

### 模式 A：精准修改已有原稿（`mode: "edit_existing"`）

`starting_deck_rel` 填原稿相对 `/input/` 的路径；`slides[]` 仅列出需要修改或追加的页（页码从 1 起），`slide_count_target` 为成稿总页数。完整可运行样例见 [assets/deck-spec-template.json](./assets/deck-spec-template.json)。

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
      "source_anchors": [
        {"source_rel": "source.md", "locator": "Update", "quote": "Recovery 93.6% at baseline."}
      ]
    },
    {
      "slide_number": 2,
      "edit_reason": "同步更新第 2 页表格与柱状图产率数据",
      "patches": [
        {"shape_id": 4, "operation": "replace_cell", "cell": [2, 1], "old": "83%", "new": "85%"}
      ],
      "chart": {
        "shape_id": 6,
        "expected_labels": ["A", "B"],
        "source_rel": "chart.csv",
        "category": "Method",
        "series": ["Rate"]
      }
    }
  ],
  "contract_fields": {}
}
```

### 局部修订操作速查表

| 修订场景 | 在该页填写的字段与说明 |
|---|---|
| **精准改字 (`patches`)** | `{"shape_id": 3, "old": "唯一完整短语", "new": "新值"}`（默认 `replace_text`）；跨格式 run 自动保留粗体/颜色/超链接，保护动态域与手动换行，支持全角/弯引号与不换行空格容错匹配。 |
| **精简/扩写多段正文 (`replace_paragraphs`)** | `{"shape_id": 3, "operation": "replace_paragraphs", "old": "原文(可选)", "new": "段1\n段2"}`；支持原地删减或继承原 `<a:pPr>`/`<a:rPr>` 样式扩写段落。 |
| **更新表格单元格 (`replace_cell`)** | `{"shape_id": 4, "operation": "replace_cell", "cell": [2, 1], "old": "83%", "new": "85%"}`；行列从 0 起算，合并格选左上角。 |
| **原位换图 (`replace_image`)** | `{"shape_id": 5, "operation": "replace_image", "image_rel": "fig2.png"}`；原图框内等比居中不拉伸（自动重置旧裁切，支持 `.svg` 自动光栅化）。 |
| **同步原生图表 (`chart` / `update_chart_point`)** | 有 CSV 优先用页级 `chart`（填 `shape_id`、`expected_labels`、`source_rel`、`category`、`series`）；无 CSV 仅微调单点时可用补丁 `{"shape_id": 6, "operation": "update_chart_point", "category": "B", "series": "Rate", "old": "83%", "new": "85%"}`，均双向核验内嵌工作簿。 |
| **保留讲稿 / 末尾补页 (`action: "append"`)** | 省略 `speaker_notes` 默认原样保留该页讲稿；末尾新增页填 `"action": "append"` 并连续编号，配 `layout_index`（或 `layout_name`）、`title`、`bullets`、`speaker_notes`。 |

### 模式 B：基于材料与模板新建（`mode: "from_template"`）

若工单要求基于论文材料与模板生成整册，设 `"mode": "from_template"`、`"template_rel": "template.pptx"`、`"output_pptx_name": "presentation.pptx"`、`"audience"`、`"time_budget_minutes"`（>=3 分钟预留 60 秒转场，各页 `seconds` 之和贴合可用时长），逐页提供 `slide_number`、`layout_index`（或 `layout_name`）、`narrative_role`、`title`、`bullets`、`speaker_notes`、`source_anchors[]` 及可选 `table` / `chart` / `image_rel` / `pdf_crop`（支持旋转页 PDF 裁图与 `.svg`），并按需填写 `omitted_items` 与 `backup_qa`。

## 第 3 步：构建、视觉对照与渲染几何验收（`build`）

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 -B "$S" build --spec /app/work/deck-spec.json --index /app/work/material-index.json \
  --case /input/case.json --input /input --work /app/work --output /app/output
python3 -B /app/output/verify_pptx_deck.py /app/output /input
```

1. **审阅修订台账与证据映射**：检查 `slide-diff-report.md`（含一键回退指令）、`slide-diff-ledger.json`（确认全部 `reopened_match: true` 与 `workbook_verified: true`）、`evidence-map.md` 及 `starting_deck_backup.pptx`。
2. **前后视觉对照与整册联图**：查看 `/app/work/before_after_diff.png` 及 `/app/output/deck_contact_sheet.png`，核对字体、加粗、上下标、图例与未改页零偏移。
3. **PDF 几何与字体替换审计**：自动检查渲染 PDF 的重叠/裁切/拥挤（`page-audit.json["pdf_geometry_summary"]`）与活跃字体替换（`font_substitution_audit`），软提示不阻断健康交付。

## `output_contract` 交付核对清单
- [ ] **输出文件名**：`/app/output/` 中的修订 `.pptx`（默认 `presentation.pptx`）与 `.pdf` 严格匹配 `output_contract` / `task.md`。
- [ ] **契约状态与字段**：确认 `result.json` 含全部必需字段、`status == "completed"`、`evidence_coverage`、简洁客观的修订摘要及 `contract_fields`。
- [ ] **完整性验真**：确认 `starting_deck_backup.pptx`、`slide-diff-ledger.json`、`slide-diff-report.md`、`evidence-map.md`、`page-audit.json`、`validation.json` 齐全，且 `verify_pptx_deck.py` 返回 `VERIFY PASS`。
