# Figure Text & Bilingual Layout Fixer (`figure-text-bilingual-fixer` v7.3.0)

面向 **G04 科研绘图·文字修正与中英双语排版** 的极轻量化、零幻觉纯标准库单脚本引擎（`scripts/label_fix_guard.py`）。

## 核心架构
- **`inspect` 前置探底与定量排版预算**：统一解析 `terms.json`（含 `en`/`zh` 双列词表方向自动判定）、`terms.csv`/`.tsv`/`case.json` 内嵌表/`task.md` Markdown 表格、`capability_scope.json`、`font_rules.json` 与 `environment/resources.yaml`（保留 `api_key_env`/`${VAR}` 并隐去硬编码密钥）；输出每条标签的等效宽度比 `width_ratio`、语种安全的 `layout_tier`（单语 `zh`/`en` 绝不误发双语引导线）、原子防劈裂 `atomic_wrapped_text`、`LaTeX→Unicode`、`result_json_template` 与四通道路由（`G` / `V` / `P` / `D` + `agent_tool_override_hint`）。
- **`patch-svg` 可编辑 SVG 无损编辑通道（Channel V）**：支持按 `occurrence_index` / `panel` 消歧替换 `<text>`/`<tspan>`，自动按 `atomic_wrapped_text` 与 `layout_tier` 断行并分级缩字号，可选经 `rsvg-convert`/`resvg`/`cairosvg` 栅格化。
- **`audit` 等价折叠确定性审计**：自动核验全部契约必选文件（含 `figure.png` 与独立 `labels_check.json`）及异构 `output_contract`（`json_schema`/`$defs`/`allOf`/`status.enum`/`kv_dict`/`field_list`），严禁元关键字泄漏且不把 `0`/`False` 判空；折叠 `μ≡µ`、`℃≡°C`、`−≡-≡–` 校验数字+单位+核心科学符号+`p<0.05`/`n=6`/括号限定语，核验磁盘图片魔数/单色空白图与单一目标语种目录洁净，绝不清空已落盘有效图片路径。

## 离线验证
```bash
python3 -B -m unittest discover -s tests -v
python3 -B benchmarks/run_ablation.py
```
