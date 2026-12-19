# 学术演示稿精准修订引擎（`academic-slide-editor` v7.1.0）

## 好任务
科研人员在组会汇报、答辩与审稿返修前，高频面对“修改已有 PPTX 局部数字/结论/表格/实验图/原生图表”以及“基于固定模板与论文材料生成可追溯演示稿”两类任务。通用 Agent 或脚本往往直接整框覆写文字导致粗体/上下标/超链接与动态页码域丢失、修改表格或图表后未同步内嵌 Excel 工作簿、误改母版与未改页面、替换裁切图片或旋转 PDF 图表时崩溃、或在导出 PDF 后出现字体替换与文字溢出而无从核验与回退。本 Skill 面向“可编辑、可追溯、未改页零漂移、可一键回退”的科研演示稿精准修订与模板成稿场景，不负责文献综述撰写或底层绘图软件开发。

## 好作品
本 Skill 采用 `init → deck-spec.json → build + verify` 确定性三步闭环（入口 [SKILL.md](SKILL.md)，完整规则与字段字典见 [references/domain-rules.md](references/domain-rules.md)），由 `ppt_engine.py`、`editor.py`、`native_deck.py`、`evidence.py` 与 `core_guardrails.py` 协同分工：
1. **高保真原位编辑与二次回读验真**：优先在原对象上执行跨格式 run 文本替换（保护粗体/颜色/超链接/动态域/手动换行，兼容弯引号与 NBSP）、`replace_paragraphs`（支持保留 `<a:pPr>`/`<a:rPr>` 的原地删减与扩写）、`replace_cell`（含合并单元格保护）、`replace_image`（框内等比居中、自动重置旧裁切并支持 `.svg` 转换）、原生 `chart`（CSV 全量同步及 `update_chart_point` 单点微调，均自动防负值反色并双向核验内嵌 Excel 工作簿）；构建后二次打开 `.pptx` 校验未改页 XML SHA-256、`reopened_match` 与 `workbook_verified`，同时落盘 `starting_deck_backup.pptx` 与含一键回退命令的 `slide-diff-report.md`。
2. **全页证据映射与模板新建模式**：同步导出人类可读的 `evidence-map.md`、`evidence-map.csv` 与 `claim-source-map.json`（写入 `result.json["evidence_coverage"]`），弱锚点仅作软告警绝不静默丢弃用户合法修订；`from_template` 模式支持 `layout_index` / `layout_name` 选版、时长配速控制（`time_budget_minutes` + 60s 转场预留）、旋转页 PDF 裁图、原生表格/图表、省略项与 Q&A 备份记录。
3. **渲染后几何与字体替换双审计**：自动调用 LibreOffice + PyMuPDF 生成 `.pdf`、逐页 `.png`、`deck_contact_sheet.png` 与 `before_after_diff.png`，审计真实渲染 PDF 的文本/图片重叠、页边界裁切及活跃字体替换（`font_substitution_audit`），无渲染工具时优雅降级并如实记录。

### 与基础 Agent / 通用工具的能力对照
| 维度 | 基础 Agent / 裸 `python-pptx` | `academic-slide-editor` v7.1.0 |
|---|---|---|
| 原位文本/动态域保护 | 覆写 `shape.text` 丢失粗体、超链接与页码域 | 逐 run 差异替换，保护 `<a:fld>`/`<a:br>` 与混合格式 |
| 未改页零漂移与回退 | 易误触母版或无备份可对比 | 未改页 XML SHA-256 强制验真 + `starting_deck_backup.pptx` + `before_after_diff.png` |
| 原生图表同步 | 易只改缓存忘改 `.xlsx` 或 `%`/小数错位 | 同步 `<c:numCache>` 与内嵌工作簿并重开 `verify_workbook` |
| 导出渲染核验 | 无自动几何/字体检查 | 自动产出 PDF/PNG/联图、PyMuPDF 几何审计与活跃字体替换审计 |

## 好效果
- **本地离线单元与回归验证**：已在本目录执行 `python -B -m unittest discover -s tests -v`（覆盖原位 run/段落扩写、表格多轮链式回读、裁切图与 SVG 替换、CSV/单点图表工作簿双核验、旋转 PDF 裁图、负值柱状图 `invertIfNegative=0`、未改页 XML 零漂移、`evidence-map.md/.csv` 与 `font_substitution_audit`）以及 `benchmarks/run_ablation.py` 6 项确定性护栏消融探针，全部实测通过。
- **适用边界与已知限制**：仅修改简单单绘图区分类图表（组合图/散点图需人工审阅）；不修改带链接或旋转/遮罩图片的原位裁切几何；容器缺少 LibreOffice/PyMuPDF 时 PDF 渲染与几何审计自动降级并记录告警；本地测试仅验证工程逻辑，平台 3 个固定隐藏案例及白板对照由组织方独立评测。
