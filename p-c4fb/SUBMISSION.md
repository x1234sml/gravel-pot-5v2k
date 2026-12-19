# 学术演示稿精准修订引擎（`academic-slide-editor` v8.0.0）

## 好任务
科研人员在组会汇报、答辩与审稿返修前，高频面对“修改已有 PPTX 局部数字/结论/表格/实验图/原生图表与增删重排页面”以及“基于固定模板与论文材料生成可追溯演示稿”两类任务。通用 Agent 或裸脚本往往整框覆写导致粗体/上下标/超链接与页码域丢失、图表未同步内嵌 Excel 工作簿、删页或重排后破坏未改页与回读校验、遗漏论文原图或编造未经核对的数字、且缺少可回退版本链与一键复现脚本。本 Skill 面向“可编辑、可追溯、未改页零漂移、可逐版回退与复现”的科研演示稿精准修订与模板成稿场景，不负责文献综述撰写或底层绘图软件开发。

## 好作品
本 Skill 采用 `init → deck-spec.json → build + verify` 确定性三步闭环（入口 [SKILL.md](SKILL.md)，完整规则与字段字典见 [references/domain-rules.md](references/domain-rules.md)），由 `ppt_engine.py`、`editor.py`、`v8_enhancements.py`、`native_deck.py`、`evidence.py` 与 `core_guardrails.py` 协同分工：
1. **高保真原位编辑、增删重排与二次回读验真**：优先在原对象执行跨格式 run 文本替换（保护粗体/颜色/超链接/动态域/手动换行）、`replace_paragraphs`（保留 `<a:pPr>`/`<a:rPr>` 原地扩缩段）、`replace_cell`（含合并单元格保护）、`replace_image`（框内等比居中、自动重置旧裁切并支持 `.svg`）、原生 `chart`（CSV 全量同步及 `update_chart_point` 单点微调，均双向核验内嵌 `.xlsx`）；新增 `action: "delete"` 安全删页与顶层 `slide_order` 任意重排，删排后仍按原页映射表精确校验每一未改页的 XML SHA-256 与修改页的 `reopened_match`。
2. **自动论文切图、科学数值溯源与 OOXML 独立审计**：`init` 自动以 220 DPI 检测并去图注裁剪输入 PDF 中的实验插图（`/app/work/auto_figures/fig_XX.png`，可直接用 `"figure_id": "fig_01"` 引用）；每次成功构建自动导出 `content_map.json`（逐页核验正文/表格/讲稿科学数值的源材料溯源率与未支撑项）、`template_integrity.json` 与 `independent_audit.json`（核验 `<a:normAutofit>`/`<a:spAutoFit>`、版式关系、页码域、图片纵横比畸变与母版字节零改写），`from_template` 模式自动剥离 autofit 防止静默缩字。
3. **版本链归档、一键复现与渲染几何双审计**：每次构建自动归档 `starting_deck_backup.pptx`、`versions/v0_start.pptx..vK.pptx`，追加含精确回退命令的 `change_log.md` 并生成 `reproduce.sh`；同步输出 `evidence-map.md/.csv`、`slide-diff-report.md`、`before_after_diff.png`、`deck_contact_sheet.png`、PyMuPDF 几何审计与活跃字体替换审计。

### 与基础 Agent / 通用工具的能力对照
| 维度 | 基础 Agent / 裸 `python-pptx` | `academic-slide-editor` v8.0.0 |
|---|---|---|
| 原位文本/增删重排保护 | 覆写 `shape.text` 丢格式，删排后无校验 | 逐 run 替换保域/换行 + 删页/重排映射表，未改页 XML SHA-256 仍 100% 验真 |
| 论文插图与数值防编造 | 手工估坐标截错图、无数字核对 | 220-DPI 自动切图 (`figure_id`) + `content_map.json` 逐页科学数值溯源 |
| 原生图表与 OOXML 完整 | 易漏改 `.xlsx` 或残留静默 autofit | 图表工作簿双向验真 + `template_integrity.json` 独立检查图片纵横比与母版 |
| 版本回退与复现 | 单文件覆盖，改坏无法回退 | `versions/v0..vK.pptx` + `change_log.md` + `reproduce.sh` + `before_after_diff.png` |

## 好效果
- **本地离线单元、回归与消融验证**：在本目录执行 `python -B -m unittest discover -s tests -v`（覆盖原位 run/段落扩写、删页与重排后未改页 XML 哈希及修改页 `reopened_match`、多版本递增归档 `v1/v2` 与 `change_log.md`/`reproduce.sh`、PyMuPDF 自动 PDF 切图与 `figure_id` 引用、`content_map.json` 数值溯源检出未支撑数字、表格/图表工作簿双核验、裁切图/SVG/旋转 PDF 与 `template_integrity.json`）以及 `benchmarks/run_ablation.py` 6 项确定性护栏消融探针，全部实测通过。
- **适用边界与已知限制**：仅修改简单单绘图区分类图表（组合图/散点图需人工审阅）；不修改带链接或旋转/遮罩图片的原位裁切几何；容器缺少 LibreOffice/PyMuPDF 时 PDF 渲染、自动切图与几何审计自动降级并记录告警；本地测试仅验证工程逻辑，平台固定隐藏案例与白板对照由组织方独立评测。
