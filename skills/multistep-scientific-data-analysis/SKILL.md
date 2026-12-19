---
name: multistep-scientific-data-analysis
description: >-
  Reproducible 5-stage scientific data analysis orchestrator for CSV/TSV/JSON
  and read-only SQLite inputs. Chains immutable ingestion & SQLite parity check,
  step-level cleaning/exclusion/join ledgers with deterministic replay, dual-track
  statistics with Holm correction & IQR sensitivity, publication SVG/PNG/PDF
  charts, order-independent {{metric_key}} report backfill, and contract QA.
license: MIT
metadata:
  version: "6.0.0"
  compatibility: "Python 3.9+ standard library with sqlite3; optional SciPy, NumPy and Matplotlib"
---

# 多步骤科研数据分析 5 阶段编排引擎（v6.0.0）

先读 `case.json`、数据字典与交付契约，明确主表粒度、联接键、独立子表与只读 SQL 口径。按 **导入对账 → 非静默清洗与联表 → 双轨统计 → 出版出图 → 单源回填与终验** 五阶段执行，确保报告中全部数字源于 `metrics-registry.json` 与 `metric-provenance.json`，杜绝手抄漂移。

## 一、标准 3 步闭环（`init` → 填写规格与模板 → `run` → `verify`）

保持 `/input` 与技能目录只读，独立设置工作目录与输出目录（预算 64 req / 900s）：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
INPUT="${INPUT:-/input}"
CASE="${CASE:-$INPUT/case.json}"
WORK="${WORK:-/app/work}"
OUT="${OUT:-/app/output}"
ENGINE="$SKILL_DIR/scripts/pipeline_engine.py"
SPEC="$WORK/pipeline-spec.json"
TPL="$WORK/report-template.md"

# 1) 只读快照全列画像、CSV-vs-SQLite 对账，生成 starter 规格与早期检查点
python3 -B "$ENGINE" init --case "$CASE" --input "$INPUT" --work "$WORK" --output "$OUT"
cp "$WORK/pipeline-spec.starter.json" "$SPEC"
cp "$WORK/report-template.starter.md" "$TPL"

# 2) 运行 5 阶段流水线、生成图表、单源回填报告并产出复现脚本
python3 -B "$ENGINE" run --case "$CASE" --input "$INPUT" --work "$WORK" --output "$OUT" \
  --spec "$SPEC" --report-template "$TPL"

# 3) 独立核验输入不可变性、产出完整性与交付哈希
python3 -B "$OUT/verify_delivery.py" --input-dir "$INPUT" --report "$WORK/delivery-review.json"
```

执行 `init` 后，核对 `$CASE`（`case_id`、`output_contract`、`status` 枚举）、`$WORK/case-brief.md` 与 `$WORK/data-inventory.json`，再精修 `$SPEC` 与 `$TPL`（**不要盲用 starter**）。

## 二、5 阶段编排核心规则（`$SPEC`）

1. **阶段 1（导入与只读 SQL 对账）**：`primary_source` 写相对文件名（SQLite 补 `table_name` 或只读 `SELECT`/`WITH`）。`sql_queries[]` 支持行级 `compare_rows` 与单行指标 `compare_metrics`。
2. **阶段 2（非静默清洗、剔除账本与联表）**：`cleaning_steps[]` 按序执行 `mark_missing`、`rename_columns`、`drop_exact_duplicates`/`drop_key_duplicates`（冲突键须明示 `keep`）、`left_join`（显式 `on`/`columns`/`validate`，需滤除未匹配行时配 `"drop_unmatched": true`）、`derive_column`（AST 安全算式）与 `flag_outliers_iqr`（优先标列，不武断删行）。自动输出 `cleaning-ledger.csv`、`exclusion-ledger.csv`（首次触发与全触发步）、`stage-attrition.csv` 与 `row-lineage.csv`，并执行确定性重放检验。
3. **阶段 3（双轨统计、多维分组与校正）**：`analyses[]` 支持 `describe`（支持 `group_by` 分组摘要）、`group_compare`（支持单列 `group_col` 或多列 `group_cols` 复合分组，自动歧义消解；2 组 Welch $t$ + 精确 DP Mann-Whitney $U$；$\ge 3$ 组 Welch/One-way ANOVA + Kruskal-Wallis + Holm 事后）、`correlation`/`spearman`/`corr_matrix`、`ols_regression`（SE/CI/VIF/5 折 CV）与 `chi_square`（2×2 自动 Fisher）。同族设 `family_id` 自动 Holm 校正；独立辅助表写 `source_file`。
4. **阶段 4（出版级矢量与 300-DPI 成图）**：输出可编辑 SVG + 300-DPI PNG/PDF 及拼版概览图，含分组标签去重与非零值防四舍五入归零保护。
5. **阶段 5（单源回填与契约适配）**：`$TPL` 用 `{{D.y.mean:.2f}}` 或顺序无关分组键 `{{D[group=A].y.mean:.2f}}`（或声明式 `report_bindings`）绑定指标，输出 `report-bindings.csv` 与字符级 `claim-provenance.csv`（0 未解析键）。

详细字段模板与口径参考 [assets/pipeline-template.json](assets/pipeline-template.json)、[references/stats-and-cleaning-rules.md](references/stats-and-cleaning-rules.md) 与 [references/domain-rules.md](references/domain-rules.md)。

## 三、`output_contract` 合规与交付核对

- **零缝隙契约适配**：`result.json` 自动锁定 `case_id`、`status` 枚举与常见别名；自定义 `required_fields` 写入 `contract_fields`（或 `result_extra`）；自定义 `required_files` 自动适配规范别名（如 `cleaned_table.csv`/`report.md`/`statistical-results.csv`）并支持 `file_map` 任意定向映射。
- **软告警与硬故障分离**：次要常量列/样本不足、相似列名或多余单位提示留存 `warnings[]`，不误降级为 `partial`；仅空表、清洗出错、重放不一致、零成功分析、未解析占位符或缺失必交件才标记 `partial`。
- **交付抽检**：核对 `validation.json`（`passed=true` 且 `valid=true`）、`stage-checkpoints.json`、`exclusion-ledger.csv`、`claim-provenance.csv`、`metrics-registry.json` 与 `analysis-report.md`。
