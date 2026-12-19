# 本地修订说明

## 6.0.0

- 融合 `v4.1.3` 软告警分离、`spearman` 别名与双模式契约回填，吸收 `v5.0.0` 核心稳健性升级：
  - **阶段 2 剔除账本与确定性重放**：逐行记录 `first_exclusion_step`、`all_triggered_exclusion_steps` 与各阶段留存（`exclusion-ledger.csv`、`stage-attrition.csv`），并在 `left_join` 中安全支持 `drop_unmatched: true` 与清洗步骤确定性重放验证（`deterministic_replay_match`）。
  - **分组与回填保真**：新增 `describe.group_by`、`group_compare.group_cols` 复合分组、同名分组标签歧义消解、非零小数防四舍五入归零保护（`<0.005` / 科学计数法回退），以及顺序无关 `{{AID[k=v].col.metric:.2f}}` / 声明式 `report_bindings` 回填与字符偏移追踪（`metric-provenance.json`、`claim-provenance.csv`）。
  - **初始化与契约兜底**：`init` 自动识别低基数整数分组码（如 `class`/`cultivar`），避免在无数值列时生成空 `flag_outliers_iqr` 导致 `clean_warns` 误判 `partial`；`validation.json` 同时输出 `passed` 与 `valid` 布尔键。
- 精简 `SKILL.md` 至 ~63 行，降低高负荷多表任务上下文开销。

## 4.1.0

- 解耦软性提示与硬性流水线故障：当主表清洗、主要分析、图表与报告均成功且无缺失必交件/未解析占位符时，次要常量列/样本不足、相似度列名解析、额外未用单位条目或可选 SQL 提醒仅留存 `warnings[]`，不再误将完整交付降级为 `partial` 或阻断 `verify_delivery.py`。
- 新增 `contract_fields` / `result_extra` 顶层字段映射、`file_map` 定向文件映射及常见规范交付文件名安全别名，并在 `core_guardrails` 中增强 JSON Schema `properties` 与扁平 `required_fields` 双模式自动回填。
- 升级 `SKILL.md` 明确 5 阶段编排顺序、最小工作规格与 `output_contract` 验收清单，并补充软告警与自定义契约单测。

## 独立数据与核对

在 sql_queries 中用 compare_metrics 将单行查询的列名映射到指标键，例如 {"n":"n_rows_raw","avg_y":"D.y.mean"}。查 metric-reconciliation.json 逐项核实，分组查询只展示。独立分析可用 source_file 或 independent_file，按 analysis-inputs.json 复核各自样本量和哈希。主表联接失败时，依赖该表的分析挂起。敏感性表区分完整观测与去除标记后的样本量。

## 3.4.0

在 `compare_metrics` 逐列对应单行 SQL 结果和指标键。空值或多行保留待核状态。联表遇到重复键时，仍可从独立来源执行不依赖主表的统计。

## 3.4.1

明细查询声明 compare_rows 后，即使行数和均值一致，也能在完整结果中定位错配。核对 metric-reconciliation.json 的差异条数及主表记录序号。
