# 契约适配、路径解析与状态规范（v7.3）

供第 2 步规划与第 4 步审计按需查阅。

## 1. 异构 `output_contract` 适配
以 `/app/work/inspect_report.json` 中的 `output_contract` 为唯一准绳：
1. **自动识别 4 类契约**：
   - `json_schema`：支持顶层、单键包装嵌套、`$defs`/`definitions` `$ref` 与 `allOf` 展开；有 `required` 时严格按其必填，若含 `status.enum`（如 `["completed", "partial"]` 或 `["success", "partial", "needs_review"]`）必须输出枚举内合法值。
   - `kv_dict`：兼容 `{"figure": {"type": "path", "required": true, "value": "figure.png"}}` 与 `required_fields`/`required_files` 声明。
   - `field_list` / `fallback_default`：无显式契约时默认必填 `case_id`、`status`、`output_image`、`label_checks`。
2. **零 Schema 污染**：严禁将 `$schema`、`properties`、`required`、`type`、`additionalProperties`、`items` 等元关键字写入 `result.json` 顶层。
3. **标量零值不判空**：仅 `None`、`""`、`[]`、`{}` 视为缺失；合法标量 `0` 与 `False` 绝不判空。

## 2. 路径解析与 `label_checks` 字段兼容
- 输出图片路径探测顺序：`out_dir / p` → `out_dir.parent / p` → `work_dir / p` → `CWD / p`。
- `label_checks`（兼容独立文件 `labels_check.json` 及内嵌 `label_verification` / `label_audit_table` / `checks` / `labels`）：当 `output_contract` 声明 `"labels_check": {"type": "path", "value": "labels_check.json"}` 时，必须同时在磁盘写出 `/app/output/labels_check.json`（含 `labels` 数组，每条含 `label_id`、`source_text`、`expected_text`、`actual_text`、`language`、`panel`、`status`、`notes`）并在 `result.json` 中写 `"labels_check": "labels_check.json"`。

## 3. `status` 与磁盘产物零清空铁律
| 状态 | 触发条件 | 磁盘图片字段 | `uncertainty` / `limitations` |
| :--- | :--- | :--- | :--- |
| `"completed"` / `"success"` | `audit` 退出码 `0`、必填字段与文件齐全、存在有效目标语种图稿、全部标签 `passed`（优先遵循 `status_enum`） | 填真实磁盘相对路径 | 可选 |
| `"partial"` | 磁盘已有合法图稿，但使用 `pillow_fallback`、缺 SVG 栅格引擎暂留 `.svg`、缺中文字体或 2 轮后仍余次要受限 | **严禁清空为 `null`/`[]`**，必须保留真实路径 | **必填**，客观说明受限点 |
| `"needs_review"` | 无任何可用图形工具链、原图损坏、对照表严重冲突或 2 轮后仍存硬错误 | 无图可置 `null`/`[]`；若已有合法图则保留路径 | **必填**，写明阻断原因与人工核验建议 |

## 4. 交付前 AI 科学语义自核（写出 `result.json` 前执行）
1. **语种锁核验**：`en` 案例未因中文提示词混入汉字；`zh` 案例未漏译普通词；`/app/output/` 无多余语种图片副本。
2. **科学保真核验**：对照组（`Control` vs `Treated`）、轴物理量、数值精度、单位大小写（`mW`≠`MW`）、`p < 0.05`、`n = 6` 与括号实验条件 0% 删减、未错配子图 `panel`。
3. **非目标区保真**：非目标曲线、柱状、图例、色标与未要求修改的标签保持原样，未虚构纯文本容器不可执行的“肉眼目视看图”结论。
