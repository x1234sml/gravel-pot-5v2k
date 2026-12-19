# 科研绘图·文字修正与中英双语排版（v7.3.0）

## 好任务

科研插图在投稿与双语展示中频繁面临错字、科学符号/上下标退化（`µM` 变 `uM`、`CO₂` 变 `CO2`、`cm⁻²` 变 `cm2`）、中文提示词导致英文图被误译、长双语标签拥挤遮挡曲线，以及纯文本评测沙盒编造“目视看图”或清空磁盘合法产物等痛点。本 Skill 通过极简四步闭环解决全链路稳定性与科学保真问题。

## 好作品

以精炼 [SKILL.md](SKILL.md) 为入口，纯标准库单脚本 `scripts/label_fix_guard.py` 驱动：
1. **前置探底与语种安全排版预算（`inspect`）**：全格式解析对照表（含 `en`/`zh` 双列 `terms.json` 自动判向、`terms.csv`/`.tsv`/`case.json` 内嵌表/`task.md` Markdown 表格），计算等效视觉宽度比 `width_ratio`、`LaTeX→Unicode` 转写、原子防劈裂 `atomic_wrapped_text` 与语种安全 `layout_tier`（单语 `zh`/`en` 绝不误发双语外移引导线），生成 `result_json_template` 与四通道路由（`G` 受控单批生图 / `V` 可编辑 SVG 无损编辑 / `P` 局部回退 / `D` 诚实降级）及 `agent_tool_override_hint`。
2. **零仪式摩擦执行与纯文本防幻觉**：严禁在纯文本容器编造假目视看图；彻底去除会分散模型注意力的冗余脚本，聚焦单批结构化生图 Prompt 与精确 `figure.png` + `labels_check.json` + `result.json` 契约落盘。
3. **等价折叠硬审计（`audit`）**：完整核验 `output_contract` 全部必选文件（含独立 `labels_check.json`）与异构 Schema（`json_schema`/`$defs`/`allOf`/`status.enum`/`kv_dict`/`field_list`），折叠 `μ≡µ`、`℃≡°C`、`−≡-≡–` 严守数字/单位/科学符号/`p<0.05`/`n=6`/括号限定语与语种锁，不清空已落盘合法图片路径，位图无 OCR 仅作软告警防止死循环。

## 好效果

全部验证基于本地离线合成夹具（覆盖 4 通道 `G/V/P/D`、异构契约、SVG `<text>`/`<tspan>` 多子图消歧、原子防劈裂与 `LaTeX→Unicode`、中英文语种陷阱、等价折叠、诚实降级、可选 Pillow 回退/合成与 10 项对抗消融探针），0 失败、0 跳过、0 字节码残留。
- 边界声明：在无视觉能力的纯文本容器中，位图文字最终像素呈现依赖所调用的外部生图/修图模型能力，脚本已显式输出 `UNVERIFIABLE_BITMAP_OCR` 软告警而不虚构视觉检查结论。
