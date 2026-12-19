# 科研绘图·文字修正与中英双语排版（v7.6）

## 好任务

科研插图在投稿与答辩返修中，高频遇到三类刚需：① 定点修正拼写错字、科学符号、上下标公式与量纲单位（如 `MAPs → MMPs`、`mW` vs `MW`）；② 依据课题组或期刊确认词表（`terms.json`）将流程图、机制图切换为中文、英文或中英双语排版；③ 清理多余阈值说明或重排长标题而不破坏原有曲线、箭头和配色。该任务的核心难点在于“文字严格保真 + 排版清晰不遮挡 + 非目标图形零漂移”，单纯靠生图模型全图重绘容易造成框外扩散漂移、分辨率偏移或错译限定语，而纯代码横排又难以处理复杂公式和纹理底图。本 Skill 明确限定在给定原图、权威词表、字体规则与指定语言版本范围内作业，不擅自创作科学内容，也不自行翻译未授权术语。

## 好作品

本 Skill 采用**语义驱动 + 双轨确定性护栏**的三步闭环架构（入口 [SKILL.md](SKILL.md)，详尽规则下沉至 [references/domain-rules.md](references/domain-rules.md)）：

1. **只读盘点与锁控提示词编译（`scripts/label_fix_guard.py init`）**：一次读取 `case.json`、`task.md`、`capability_scope.json`、`font_rules.json`、`terms.json` 及 `environment/resources.yaml`（保留 `*_env` 变量名同时脱敏真实凭据），自动推断锁定语言模式与推荐轨道，预编译可直接传入生图模型的锁控提示词 `/app/work/edit_prompt.txt`，生成标尺网格图 `grid_overlay.png` 与可选 OCR 候选框，并落盘早期 `partial` 检查点。
2. **双轨改图与零漂移保护**：
   - **轨道 A（生图模型 + `composite` 羽化回贴 / Pass-2 锁框）**：面向复杂科研图、公式、纹理底图与整图流程图，在调用平台生图模型获得编辑图后，经 `feather_composite` 自动将输出对齐至原图分辨率并仅在授权框内向内羽化回贴（默认 `diff_threshold=22` 兼顾浅灰删除与长标题扩展，数学保证 `outside_changed_pixels == 0`、`protected_mae == 0.0`），同时输出全局结构相关 `grid_corr`、色彩直方图余弦 `color_hist_cosine` 与局部放大审核板 `audit_sheet.png`；整图流程图支持 `model_full_canvas` 与 Pass-2 仅修缺陷节点锁框回贴。
   - **轨道 B（`scripts/typeset.py` 确定性精排）**：面向纯色或已去字底图及无生图模型环境，支持 `px/pt` 交集字号约束、数字与复合单位原子不断行、FontTools 字形 cmap 核查、双语两行与 `contrast_p10` 亮度对比度测量。
3. **批量核验回写与独立验真（`mark-verified` + `build` + `verify_labels_fix.py`）**：提供一键回写命令防多词条漏标，`build` 自动关联同哈希 `composite-report.json`、检查 `/app/output/` 洁净度并适配契约文件名与字段，输出 `figure.png`、`labels_check.json`、`validation.json`、`result.json` 与独立复核脚本。

## 好效果

全部验证均基于本机合成科研图与公开样例契约离线完成（不编造线上分数）：

- **单元测试**：通过 `tests/` 全部回归、双轨与完整性测试（含 `resources.yaml` 环境变量名保留与凭据脱敏、语言锁自动推断与锁控提示词生成、免手填 `composite_report` 自动关联、`grid_corr`/`color_hist_cosine` 保真度量、`mark-verified` 批量回写、`feather_composite` 零漂移回贴与 `verify_labels_fix.py` 闭环），0 失败、0 跳过。
- **消融对抗**：运行 `benchmarks/run_ablation.py`，全部对抗探针（漏双语第二行、词表篡改、缺成品图、非法语言模式、非目标图形篡改、未核验标签放行、空交付验真、生图全局扩散漂移消除与分辨率对齐、保护区重叠拦截）100% 通过。
- **已知边界与限制**：离线测试以合成图稿模拟模型漂移，未在离线环境调用真实在线生图模型；像素与直方图指标无法替代目视或 VLM/OCR 对科学词义、公式渲染与排版美观度的最终复核；运行需 Python 3.9+ 与 Pillow（可选 FontTools / Tesseract）。
