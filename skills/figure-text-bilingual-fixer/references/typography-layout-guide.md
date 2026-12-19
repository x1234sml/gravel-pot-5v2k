# 科学符号规范、双语层级与防拥挤排版参考（v7.2）

## 1. LaTeX → Unicode 规范转写铁律
生图模型与 SVG 渲染引擎不解析原始 LaTeX，写入 Prompt 或 SVG `<text>` 前必须先转写为标准 Unicode（`inspect_report.json` 的 `layout_budget[*].latex_to_unicode_hints` 已自动计算）：

| 原始/LaTeX 写法 | 规范 Unicode | 防错红线 |
| :--- | :--- | :--- |
| `\Delta`, `\alpha`, `\beta`, `\gamma`, `\lambda` | `Δ`, `α`, `β`, `γ`, `λ` | 区分大小写，严禁退化为普通字母 |
| `\mu`, `\um`, `\uM`, `ug/mL` | `µ`, `µm`, `µM`, `µg/mL` | 微号用 `µ`/`μ`，严禁丢成 `uM`/`ug` |
| `^{\circ}C`, `^\circ C` | `°C` 或 `℃` | 严禁写成 `0C` 或纯字母 `C` |
| `CO_2`, `H_2O`, `Fe_2O_3`, `TiO_2` | `CO₂`, `H₂O`, `Fe₂O₃`, `TiO₂` | 使用标准下标字符或 SVG `<tspan>` 下标 |
| `cm^{-2}`, `L^{-1}`, `m^2`, `s^{-1}` | `cm⁻²`, `L⁻¹`, `m²`, `s⁻¹` | 保留负上标，严禁坍塌成 `cm2`/`L-1` |
| `\pm`, `\times`, `\leq`, `\geq`, `\Omega` | `±`, `×`, `≤`, `≥`, `Ω` | 严禁退化为 `+/-` 或 `x` |

- **科学限定语 0% 删减**：`p < 0.05`、`n = 6`、`R² = 0.99`、`(25 °C, 24 h)`、`vs. Control`、`wt%` 必须逐字保留。

## 2. 等效宽度比 `width_ratio` 与原子词元防劈裂
- 字符视觉权重：CJK/全角 `1.0`；ASCII 大写与宽科学符号 `0.72`；ASCII 小写/数字/半角标点 `0.55`；空格 `0.30`。
- `width_ratio = equiv_width_target / max(equiv_width_source, 1.0)`。
- **原子词元锁（换行严禁切断）**：
  - 数值 + 单位：`15.2 mg/mL`、`1.2×10⁻⁶ cm⁻²`、`25 °C`、`85%`、`100 µM`、`10 Ω`
  - 统计与样本：`p < 0.05`、`n = 6`、`R² = 0.99`
  - 化学式与连字符词：`α-Fe₂O₃`、`CO₂`、`UV-Vis`

## 3. 三阶布局阶梯与多子图消歧
| `layout_tier` | 触发条件 | 生图 Prompt / SVG 排版策略 |
| :--- | :--- | :--- |
| **`normal`** | `width_ratio ≤ 1.2` 且非双语长文 | 原位等宽替换，保持原锚点、对齐与字号，零偏移。 |
| **`wrap`** | `1.2 < width_ratio ≤ 2.2` 或紧凑双语 | 严格按 `atomic_wrapped_text` 在安全边界断行，字号微缩至 **85%–90%**，避免侵占曲线或坐标轴。 |
| **`callout_bilingual`** | `width_ratio > 2.2` 或长双语标签 | **主副双行层级**：主语言置第一行（100% 字号），副语言置第二行（约 **80% 字号**）；原位拥挤时外移至邻近空白区并加细引导线指向原锚点。 |

- **多子图消歧**：同一图含多处相同源文本（如 Panel A/B 均有 `"Control"`）时，在 Prompt 或 `patch-svg` 编辑表中显式携带 `panel`、`location_hint` 与 `occurrence_index`。

## 4. 跨平台安全字体栈
- **中文/双语**：`Noto Sans CJK SC, WenQuanYi Micro Hei, Source Han Sans SC, Microsoft YaHei, SimHei, DejaVu Sans, sans-serif`
- **英文/数学符号**：`DejaVu Sans, Liberation Sans, Arial, Helvetica, STIXGeneral, sans-serif`
- 若 `inspect_report.json` 中 `env.cjk_fonts` 为空，优先走通道 `G`；不得在缺失中文字体时用本地回退输出豆腐块并谎报成功。
