# G04｜科研图片文字修正与中英双语排版 Skill

[English README](README.md) · [竞赛提交说明](SUBMISSION.md) · [Skill 入口](SKILL.md)

`g04-figure-text-bilingual` 是面向科研图稿的可复用 Agent Skill：按输入给定的**精确文字、数字、单位和科学符号**修正标签，并严格按案例要求输出中文、英文或中英双语版本，同时保护非目标图形、数据与关系不被误改。

本仓库为 Agentic Science Playground 赛题 `challenge-f2630d48`「科研绘图·文字修正与中英双语排版」的提交包本身：`SKILL.md` 是运行入口，`SUBMISSION.md` 是参赛说明，其余全部为文本资源。

## 为什么做这个 Skill

科研图中的文字是数据的一部分。直接把整张图交给生图模型，常见问题是：`m⁻² s⁻¹` 被写成 `m-2 s-1`、漏掉 `normalized` 等限定语、因为提问是中文就把要求纯英文的图翻成中文，或者重画整幅图后移动了箭头、数据点和面板。长标签和中英双语还会带来断行、字号层级和安全留白问题。

本 Skill 把这些风险变成可执行、可核对的流程：

1. 读取真实 `case.json` / `task.md` / `output_contract`，建立**精确文本真值表** `label_plan.json`；
2. 列出非目标保护项，选择最安全的局部编辑路线；
3. 有可用图像编辑模型时，优先采用**模型只擦旧字并修复背景 → 确定性排字写入准确文本**的混合路线；
4. 逐张打开最终图核对，写实际呈现文本与期望文本的 `label_checks.json`，按合同生成 `result.json`；
5. 运行结构 + 目标框外像素守恒审计，修正到通过再结束。

## 核心能力

| 能力 | 提供内容 | 证据 / 边界 |
|---|---|---|
| 触发与标准流程 | `SKILL.md`：优先级硬规则、可直接改写的提示词骨架、异常矩阵、900 秒/64 请求预算节奏 | 面向题面规定的官方 DeepSeek Harness 运行约定 |
| 输入认路 | `scripts/g04.py brief`、`init-plan` | 读取真实 `/input`；自动探测仅作阅读辅助，原始 case 文件才是权威 |
| 单位安全换行 | `scripts/g04.py wrap` | 保护“数字+单位”不拆开，中英宽字符宽度估算，语义回环核对 |
| 精确栅格排字 | `scripts/g04.py render` | Pillow 在声明框内擦除并逐行精确绘制；支持可选轻量 `_{}`/`^{}` 上下标渲染 |
| 字体与字形 | 自动 CJK/拉丁字体链 + Unicode cmap 逐字形回退 | 在字体可用时兼顾中文与 `₂/⁻/Δ/‡/µ` 等科学字形；仍需实际看图确认无方框/缺字 |
| 结构化输出 | `label_plan.json`、`label_checks.json`、`result.json` | `output_id:region_id` 全覆盖、双语 `expected_zh`/`expected_en`、诚实状态 `verified/uncertain/failed` |
| 独立审计 | `scripts/g04.py audit` | 检查必交文件、result 字段、case_id、计划/核对一致性、标签覆盖、真实可读图像格式；有 Pillow 时统计目标框外变化像素 |
| 生图模型操作手册 | `references/IMAGE_EDIT_PLAYBOOK.md` | 擦字/直接编辑提示词、掩膜原则、真实调用台账、验收门槛、故障排查 |
| 科学排版参考 | `references/TYPOGRAPHY_RULES.md`、`resources/typography_policy.json` | 拼写/单位/上下标/语言规则、禁断行、字号层级、安全区域与限制 |
| 离线自测 | `scripts/selftest.py` | 仅自编合成夹具，不是官方隐藏案例，也不是官方基准分数 |

## 安装与调用

`brief`、`init-plan`、`wrap`、标准库部分审计和全部文档无需安装第三方包，Python 3.10+ 可用。

- **Pillow**：栅格 `grid` / `render` 与像素差异诊断必需。
- **fontTools**：可选；安装后可按字符 cmap 精确回退字形，未安装时使用保守的科学符号启发式。
- **Matplotlib**：可选；若存在，其内置 DejaVu Sans 可在系统字体较少时提供希腊字母与上下标回退。

隐藏测试时 Skill 挂载到 `/skills/weekly-skill`，输入在 `/input`，产物写到 `/app/output`：

```bash
export SKILL_DIR=/skills/weekly-skill
export PYTHONDONTWRITEBYTECODE=1

python3 -B "$SKILL_DIR/scripts/g04.py" brief --input /input --work /app/work
# 阅读 /app/work/case_brief.md 与原始 /input/case.json
python3 -B "$SKILL_DIR/scripts/g04.py" init-plan --input /input --work /app/work

# 按输入精确文本填好 /app/work/label_plan.json，并准备干净底图/确认安全框后：
python3 -B "$SKILL_DIR/scripts/g04.py" render \
  --plan /app/work/label_plan.json --output-id <id> \
  --base /app/work/clean_base_<id>.png --out /app/output/<合同文件名>.png \
  --report /app/work/render_<id>.json

# 逐图实际查看，写 label_checks.json 与 result.json 后：
python3 -B "$SKILL_DIR/scripts/g04.py" audit \
  --input /input --output /app/output --work /app/work \
  --report /app/work/audit_report.json
```

本地试用时把 `--input`、`--work`、`--output` 换成本地目录即可。`g04.py --help` 与各子命令 `--help` 可查看全部选项。

运行时 Agent 还必须查看真实工具目录与 `/input/task.md`，只调用**当时实际存在**的图像生成/编辑工具。有模型可用时推荐：模型只去旧字并修复背景 → 检查干净底图 → `g04.py render` 排入准确文本。模型不可用时采用确定性回退并如实记录限制。

## 目录说明

```text
.
├── SKILL.md                         # 运行入口（有效 YAML frontmatter）
├── SUBMISSION.md                    # 竞赛说明：好任务 / 好作品 / 好效果
├── README.md                        # 英文主 README
├── README.zh-CN.md                  # 本中文说明
├── LICENSE.txt                          # MIT
├── requirements-optional.txt
├── scripts/
│   ├── g04.py                       # brief / init-plan / wrap / grid / render / audit
│   ├── g04_common.py                # 低依赖文本、换行、合同辅助函数
│   └── selftest.py                  # 可复跑自编夹具离线测试
├── references/
│   ├── TYPOGRAPHY_RULES.md
│   ├── IMAGE_EDIT_PLAYBOOK.md
│   └── OUTPUT_AND_AUDIT.md
├── resources/
│   └── typography_policy.json       # 机器可读默认策略，不覆盖真实案例
└── examples/
    └── selftest_fixture/            # 自测的纯文本输入/计划/核对/结果
```

本仓库**不包含任何 PNG/JPEG/PDF/Office 二进制文件**。自测把栅格证据写到调用者指定的提交目录之外；不带 `--evidence-dir` 时运行结束自动清理临时目录。

## 复跑离线自测

```bash
python3 -B scripts/selftest.py --evidence-dir ../verification/selftest_run
```

脚本自编一张示意图，故意包含拼写错误和不规范科学符号；通过确定性渲染器分别生成纯英文与中英双语两版，写出 `label_plan.json` / `label_checks.json` / `result.json`，运行正例与缺文件反例审计，并记录精确像素差异。夹具明确**不是官方测试案例**。

### 本机实际验证结果

环境：Windows 11、Python 3.15.2、Pillow 13.0.0、fontTools 4.69.1。

- 自测断言 **13 / 13 通过**；
- 英文输出 **7 / 7** 目标标签与计划逐字符一致；画布 `1500×1000` 保持；声明目标框外变化像素 **0**、最大 RGB 差 **0**；
- 双语输出 **7 / 7** 标签包含给定中英文；画布保持；目标框外变化像素 **0**、最大 RGB 差 **0**；
- 完整输出通过合同审计（`ok=true`）；故意移走双语输出的反例按预期失败；
- 已实际打开两张渲染 PNG 查看：科学符号无缺字方框，中英文可读，面板边框、箭头、页脚等未变。

以上只是自编本地夹具的结果，不是官方成绩、隐藏案例结果，也不保证所有字体/图稿。工作期间本地配置的 ComfyUI 图像编辑提供方不可达（默认工作流不含 `{{image}}` 输入；切换带图输入的可用工作流后报连接 `127.0.0.1:8188` 被拒绝），因此**未在本地实测真实生图模型调用**；确定性路径已完整实测，模型辅助路径在具备真实图像编辑工具的运行时按手册执行并记录验收。

## 竞赛亮点与合规要点

- **精准而非整图重绘**：文本真值表 + 局部擦除/精确排字；不因生图模型“看起来差不多”就接受单位或符号漂移。
- **语言严格受控**：英文单语图不因中文提问而加中文；双语必须包含给定两种语言，不自行翻译。
- **可量化验证**：`render` 记录实际字体链/字号/坐标；`audit` 核对结构与声明文本；像素审计能给出目标框外改动值。审计不冒充 OCR 或审美判断，人工看图仍是硬步骤。
- **可复用与可扩展**：输入 schema 变化由真实文件驱动；`label_plan.json` 为稳定中间接口；可复用到不同图幅、语言、长标签和科学域。
- **诚实与合规**：不伪造生图调用、模型名、OCR、基准分数；只提交 UTF-8 文本，无凭证/账号/本地隐私；不包含任何预制的隐藏案例答案。

许可证见 [LICENSE](LICENSE.txt)。
