# G04 — Scientific Figure Text Correction & Bilingual Typesetting Skill

[中文版 README](README.zh-CN.md) · [竞赛提交说明](SUBMISSION.md) · [Skill entry](SKILL.md)

`g04-figure-text-bilingual` is a reusable Agent Skill for **correcting exact text, numbers, units, and scientific symbols in scientific figures and producing the requested Chinese, English, or Chinese–English bilingual layouts — without silently altering the rest of the artwork**.

It was built for Agentic Science Playground challenge `challenge-f2630d48` («科研绘图·文字修正与中英双语排版»). The repository is the submission package itself: `SKILL.md` is the runtime entry point, `SUBMISSION.md` is the competition statement, and all other files are text resources only.

## Why this skill exists

Scientific labels are data, not decoration. A conventional image-generation prompt can easily turn `m⁻² s⁻¹` into `m-2 s-1`, drop “normalized,” translate an English-only figure because the request was written in Chinese, or regenerate the whole panel and move arrows and data marks. Longer replacements and bilingual labels also need planned line breaks, type hierarchy, and safe whitespace rather than blind font shrinking.

This skill makes those failure modes explicit and gives the runtime agent a compact, auditable workflow:

1. read the real contract and build an exact **text truth table** (`label_plan.json`);
2. protect every non-target graphic and choose the safest editing route;
3. if an image-editing model is available, prefer **erase-only local inpainting + deterministic exact typesetting**;
4. visually inspect every final image, write per-label **actual-vs-expected** checks, and assemble contract-compliant `result.json`;
5. run the structural + pixel-preservation audit and fix failures before finishing.

## Core capabilities

| Capability | What is provided | Evidence / boundary |
|---|---|---|
| Trigger and workflow | `SKILL.md` with Chinese priority rules, prompt skeletons, failure matrix, and 900 s / 64-request operating rhythm | Designed for the official DeepSeek Harness runtime contract in `task.md` |
| Case inspection | `scripts/g04.py brief`, `init-plan` | Reads actual `/input` files; contract detection is an aid, raw case files remain authoritative |
| Unit-safe wrapping | `scripts/g04.py wrap` | Keeps number–unit pairs together; CJK + Latin display-width model; round-trip checked |
| Exact raster typesetting | `scripts/g04.py render` | Erases declared boxes and draws exact lines/spans using Pillow; deterministic Python path; optional light `_{}`/`^{}` rich runs |
| Font handling | Automatic CJK/Latin chain + per-glyph Unicode cmap fallback | Handles CJK in YaHei/Noto plus `₂`, `⁻`, `Δ`, `‡`, `µ` in DejaVu when available; visual inspection still required |
| Prescribed output schemas | `label_plan.json`, `label_checks.json`, `result.json` | Exact `output_id:region_id` coverage; bilingual `expected_zh`/`expected_en`; honest `verified/uncertain/failed` statuses |
| Independent audit | `scripts/g04.py audit` | Checks required files, result fields, case_id, plan/check consistency, label coverage, actual readable image formats, and pixel differences outside target boxes when Pillow is available |
| Image-model playbook | `references/IMAGE_EDIT_PLAYBOOK.md` | Erase-only and direct-edit prompts, mask guidance, real tool ledger, acceptance gate/recovery matrix |
| Scientific typography reference | `references/TYPOGRAPHY_RULES.md`, `resources/typography_policy.json` | Symbol/unit/language rules, line-break protection, hierarchy defaults, safe-region and failure rules |
| Offline self-test | `scripts/selftest.py` | Self-authored synthetic fixture only; not an official hidden case or benchmark score |

## Installation / invocation

No package installation is needed for `brief`, `init-plan`, `wrap`, the standard-library part of `audit`, or reading the documentation. Runtime Python 3.10+ is suitable.

- **Pillow** is required for raster `grid` / `render` and raster diff diagnostics.
- **fontTools** is optional; when installed it enables exact per-glyph coverage fallback. Without it the renderer uses a conservative scientific-glyph heuristic.
- **Matplotlib** is optional; if present its bundled DejaVu Sans supplies reliable Greek/sub/superscript fallback even when system fonts are limited.

In the Harbor test runtime the Skill is mounted at `/skills/weekly-skill`, inputs are at `/input`, and outputs go to `/app/output`:

```bash
export SKILL_DIR=/skills/weekly-skill
export PYTHONDONTWRITEBYTECODE=1

python3 -B "$SKILL_DIR/scripts/g04.py" brief --input /input --work /app/work
# Read /app/work/case_brief.md and raw /input/case.json.
python3 -B "$SKILL_DIR/scripts/g04.py" init-plan --input /input --work /app/work

# After filling /app/work/label_plan.json from the supplied exact strings and
# preparing a clean base (or directly when boxes are flat and safe):
python3 -B "$SKILL_DIR/scripts/g04.py" render \
  --plan /app/work/label_plan.json --output-id <id> \
  --base /app/work/clean_base_<id>.png --out /app/output/<contract-file>.png \
  --report /app/work/render_<id>.json

# After visual checking and writing label_checks.json + result.json:
python3 -B "$SKILL_DIR/scripts/g04.py" audit \
  --input /input --output /app/output --work /app/work \
  --report /app/work/audit_report.json
```

For local inspection, the same commands work with `--input`, `--work`, and `--output` pointing to local directories. `g04.py --help` and each subcommand's `--help` list all options.

The agent should also read the tool catalog and `/input/task.md`; it must use only image-generation tools that actually exist in that runtime. When such a tool is available, the recommended path is: model removes old text only → agent checks the clean base → `g04.py render` writes the exact requested text.

## Repository layout

```text
.
├── SKILL.md                         # runtime entry (valid YAML frontmatter)
├── SUBMISSION.md                    # competition statement: 好任务 / 好作品 / 好效果
├── README.md                        # English overview (this file)
├── README.zh-CN.md                  # Chinese overview
├── LICENSE.txt                          # MIT
├── requirements-optional.txt
├── scripts/
│   ├── g04.py                       # brief, init-plan, wrap, grid, render, audit CLI
│   ├── g04_common.py                # dependency-light text/wrapping/contract helpers
│   └── selftest.py                  # reproducible offline fixture test
├── references/
│   ├── TYPOGRAPHY_RULES.md
│   ├── IMAGE_EDIT_PLAYBOOK.md
│   └── OUTPUT_AND_AUDIT.md
├── resources/
│   └── typography_policy.json       # machine-readable defaults (never overrides case)
└── examples/
    └── selftest_fixture/            # text-only inputs/plans/checks from the self-authored test
```

This repository intentionally contains **no PNG/JPEG/PDF/Office binaries**. The self-test writes raster evidence to a caller-chosen directory outside the submission tree and removes it automatically when run without `--evidence-dir`.

## Reproduce the offline self-test

```bash
python3 -B scripts/selftest.py --evidence-dir ../verification/selftest_run
```

The script draws a self-authored diagram containing deliberate misspellings and nonstandard scientific notation, writes an English-only and a Chinese–English bilingual version through the deterministic renderer, builds `label_plan.json` / `label_checks.json` / `result.json`, runs the positive and negative audits, and records exact pixel differences. The fixture is explicitly **not** an official case.

### Actual local validation observed

On Windows 11, Python 3.15.2, Pillow 13.0.0, fontTools 4.69.1:

- **13 / 13** self-test assertions passed.
- English output: **7 / 7** planned labels character-exact; canvas `1500×1000` preserved; pixels changed outside declared target boxes: **0**; max outside RGB difference: **0**.
- Bilingual output: **7 / 7** labels include the supplied Chinese and English text; canvas preserved; pixels changed outside target boxes: **0**; max outside RGB difference: **0**.
- Positive contract audit passed (`ok=true`); negative control with the bilingual output deliberately removed failed as expected.
- Both actual rendered PNGs were opened and visually inspected: corrected scientific symbols rendered (no tofu), bilingual CJK/Latin lines were readable, and frames/arrows/footer were unchanged.

These numbers describe only the self-authored local fixture; they are not official scores, hidden-case results, or proof of all fonts/artwork. The configured local ComfyUI image-edit provider was not reachable during this work (first workflow also lacked an `{{image}}` input; the image-input workflow then reported connection refused), so actual image-model generation was **not** empirically exercised here. The deterministic path was fully exercised; the model-assisted route is specified for runtimes where a real image-edit tool is available and must be logged/verified there.

## Design principles and compliance

- **Exact text first:** nothing in the scripts performs spell-checking, translation, or unit rewriting on supplied strings. The renderer draws the characters/line plan it is given.
- **Language follows contract:** English-only output stays English-only even when the request is in Chinese; bilingual output requires both supplied languages.
- **Minimal change:** the overlay changes only declared boxes; the audit reports collateral pixel changes outside them. It never claims a generative call occurred unless the ledger records one.
- **Real deliverables:** hidden runs must produce actual requested image files, checks, and `result.json`; this repository does not ship precomputed answers for hidden cases.
- **Text-only and credential-free:** only UTF-8 text files are packaged; no accounts, tokens, API keys, personal data, or local environment files are included.

See [LICENSE](LICENSE.txt) for reuse terms.
