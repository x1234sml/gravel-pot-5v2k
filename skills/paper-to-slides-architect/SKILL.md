---
name: paper-to-slides-architect
description: Non-blocking evidence-grounded academic slide deck engine from research papers (PDF/MD/DOCX/CSV) with page-specific anchors, executive KPI metric strips, left/right 2-column layouts, signed-bar-safe native editable CSV charts and proportional tables, rotation-aware same-column PDF crops, structured speaker notes, usable-seconds pacing, CI/notes consistency audit, PyMuPDF PDF geometry audit, auto-reverting fixfit, and verified PPTX/PDF/contact-sheet delivery.
license: MIT
metadata:
  version: "6.1.0"
  compatibility: "Python 3.9+ with python-pptx, Pillow (optional PyMuPDF / LibreOffice)"
---

# 论文转学术 PPT 引擎（Paper-to-Slides Architect v6.1.0）

> 预算护栏：**64 请求 / 900 秒 / 16,384 tokens**。三步闭环：**全量盘点 (`init`) → 循证编排讲稿与图文 (`deck-spec.json`) → 非阻断构建、几何审计与视觉验收 (`build`)**；完整字段字典见 [references/domain-rules.md](./references/domain-rules.md)。

## 核心原则
1. **单页一主张 + 高信噪比排版**：每页 1 句 Action Title，正文 `<= 6` 条要点（`<= 140` 英文词 / `<= 280` 汉字），善用顶部 `kpi_cards` 摘要条与 `"关键词: 结论"` 自动加粗引导词，严禁整段粘贴文字墙。
2. **逐字证据锚定 + 数值/单位/区间零篡改**：每页附 `source_anchors[]` 指向真实物理页/节/行原文；数值、正负号、复合单位（`mW` ≠ `MW`、`88.4 ± 0.8%`）、比较方向（`<`/`>`/`≤`/`≥`）与置信区间（`95% CI [1.5, 2.7]`）须忠于原引，严禁捏造数据或占位图。
3. **精准控时、非复读讲稿与边界**：3 分钟以上按 `usable_seconds = duration * 60 - 60` 分配 `seconds`；讲稿重口头衔接、读图指引与局限（勿照念要点），并记 `omitted_items` 与 `>= 2` 条 `backup_qa`（混杂因素 + 外推边界）。
4. **母版隔离与非阻断落盘**：逐页异常相互隔离绝不清空母版；CI/讲稿、密度、PDF 几何告警仅入 `warnings[]` 提示自纠，有效成稿保持 `status == "completed"`。

## 第 1 步：全量盘点论文、数据表、原图与模板（`init`）

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 -B "$S" init --case /input/case.json --input /input --work /app/work --output /app/output
cp /app/work/deck-spec.starter.json /app/work/deck-spec.json
```

仅首次复制草稿。阅读 `/app/work/corpus-digest.md`、`/app/work/pptx-inventory.json`（含旋转页兼容与同栏图注匹配的 `pdf_figure_candidates`）与 `case.json` 的 `output_contract`，确认听众、时长、页数、模板路径及输出文件名。

## 第 2 步：编排 `deck-spec.json`

叙事骨架：**标题与核心结论 → 研究痛点与缺口 → 实验/方法设计 → 核心定量证据（原生图/表/原图）→ 消融或机理洞察 → 局限边界与展望**；有模板时设 `mode: "from_template"` + `template_rel`（完整示例见 [assets/deck-spec-template.json](./assets/deck-spec-template.json)）：

```json
{
  "case_id": "CASE_01", "mode": "from_template", "template_rel": "conference_template.pptx",
  "output_pptx_name": "presentation.pptx", "deck_title": "Selective Cu-Ag Tandem Electroreduction",
  "audience": "Catalysis symposium (10 min)", "time_budget_minutes": 10, "slide_count_target": 8,
  "slides": [
    {
      "slide_number": 4, "layout_index": 1, "narrative_role": "core_quantitative_evidence",
      "title": "Tandem Cu-Ag doubles C2+ Faradaic efficiency to 88.4 ± 0.8%",
      "kpi_cards": [{"label": "C2+ FE", "value": "88.4 ± 0.8%", "delta": "+40.2 pp vs Bare Cu"}],
      "media_side": "right", "seconds": 75,
      "bullets": [
        "**Selectivity gain**: C2+ FE reaches 88.4 ± 0.8% (95% CI [87.6, 89.2]) at -0.85 V vs RHE.",
        "**Stability boundary**: 50 h continuous test performed only in 1 M KOH flow cell."
      ],
      "chart": {
        "source_rel": "metrics.csv", "category": "Catalyst", "series": ["C2_FE_pct"],
        "kind": "column", "axis_title": "C2+ FE (%)",
        "evidence": [{"label": "Cu-Ag", "series": "C2_FE_pct", "unit": "%", "anchor": 1}]
      },
      "speaker_notes": {"transition": "Next we examine C2+ selectivity.", "emphasis": "Highlight Cu-Ag 88.4% vs bare Cu 48.2%.", "backup": "Neutral-pH and >50 h tests remain future work."},
      "source_anchors": [{"source_rel": "paper.pdf", "page": 4, "locator": "p. 4", "quote": "Cu-Ag achieved 88.4 ± 0.8% C2+ FE (95% CI [87.6, 89.2]) versus 48.2% on bare Cu over 50 h in 1 M KOH."}],
      "uncertainty_note": "Tested at laboratory flow-cell scale (5 cm2) in alkaline electrolyte only."
    }
  ],
  "omitted_items": ["Extended XPS tables deferred to backup due to 10-min limit."],
  "backup_qa": [{"question": "Does Ag leaching degrade performance past 50 h?", "answer": "ICP-MS post-50 h showed <1.2% Ag loss; 500 h tests remain future work."}],
  "contract_fields": {}
}
```

### 每页媒体组件四选一（至多一种）
- **`chart`**：绑定 CSV/TSV 生成原生可编辑图表与内嵌工作簿（柱/条形图自动写 `invertIfNegative=0` 与 `autoZero` 防负值翻转，`chart.evidence` 防串数）。
- **`table`**：`{"headers": [...], "rows": [...]}` 或 `{"source_rel": "results.csv", "columns": [...], "max_rows": 8}`，比例归一化列宽与主题斑马纹。
- **`image_rel` / `pdf_crop`**：绑定 `/input/` 真图或 `init` 发现的 PDF 裁片（支持旋转页，配 `caption` 与同页锚点，等比不拉伸）；或纯逻辑页（要点 + `kpi_cards`）。

## 第 3 步：非阻断构建、安全 `fixfit` 与验收（`build`）

```bash
S=/skills/weekly-skill/scripts/ppt_engine.py
python3 -B "$S" build --spec /app/work/deck-spec.json --index /app/work/material-index.json \
  --case /input/case.json --input /input --work /app/work --output /app/output
python3 -B /app/output/verify_pptx_deck.py /app/output /input
```

1. **非阻断落盘与自纠**：默认模式产出 `.pptx`、真 PDF、逐页 PNG、`deck_contact_sheet.png`、`page-audit.json`、`evidence-map.md/.csv`、`claim-source-map.json`（含 `ci_notes_warnings`）、`speaker-notes.md` 与 `result.json`（健康稿 `status == "completed"`）；若有 `[FIX]` 清单按需修订重跑（最多 2 轮）。
2. **PyMuPDF 几何审计与自回退 `fixfit`**：若真 PDF 检出正文出界，最多 2 轮微调正文（保护 `idx == 0` 标题、页脚与母版字号，正文保底 `>= 13 pt`）；若溢出未严格下降或渲染异常，按字节快照自动回退初稿。
3. **契约核对**：目检 `/app/output/deck_contact_sheet.png`，确认输出 `.pptx`/`.pdf` 命名与 `output_contract` / `task.md` 一致、`result.json["status"] == "completed"` 与 `VERIFY PASS`。
