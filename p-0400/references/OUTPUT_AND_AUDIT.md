# G04 output and audit reference

## 1. Authoritative outputs

The actual `/input/case.json`, `/input/task.md`, and `output_contract` win
over every path in this document. Typical required artifacts are:

| Artifact | Default location | Meaning |
|---|---|---|
| Updated figure(s) | contract-specified names under `/app/output` | Actual final raster/vector images for the requested language version(s) only |
| `label_checks.json` | `/app/output/label_checks.json` (or contract path) | Per-output, per-label exact text verification |
| `result.json` | `/app/output/result.json` | case_id, required contract fields, real outputs/status/limitations |
| Working evidence | `/app/work/*` | case brief, label plan, render reports, tool ledger, audit report, optional clean bases |

Do not put unrequested language versions in `/app/output` as deliverables.
Working drafts stay in `/app/work`.

## 2. `label_plan.json`

The full schema is documented in `SKILL.md` §2.1. Key invariants:

- `schema_version: "g04-label-plan/v1"`;
- `case_id` matches input;
- `outputs` non-empty; each has unique `output_id`, source image, final
  `out_file`, and real `language` (not a placeholder);
- every region has unique id within the output, exact `expected`, and for
  bilingual both `expected_zh` and `expected_en`;
- if `lines` exists, joining line texts with newlines must preserve
  `expected` after only line-wrap whitespace normalisation;
- `bbox` is present for every deterministic-render region and corresponds
  to original source pixels;
- protected list describes graphics/content that must not be altered.

`lines` entries may be strings or objects:

```json
{"text":"主行", "scale":1.0, "font_path":"auto", "bold":false}
```

For bilingual, `expected = zh + "\n" + en` in plan **and** checks (if the
contract's display order puts English first, put English first consistently
in `expected`, `lines`, and `actual`; still retain named `expected_zh` and
`expected_en` fields). The audit's semantic equality ignores only a newline
that replaces an existing space or a zero-width CJK line join.

## 3. `label_checks.json`

Top-level object:

```json
{
  "case_id": "actual-case-id",
  "checks": [
    {
      "id": "corrected_en:L1",
      "output_id": "corrected_en",
      "expected": "Exact supplied text",
      "actual": "Text observed in final output",
      "status": "verified",
      "evidence": "final PNG inspected at 200%; render_corrected_en.json",
      "notes": ""
    }
  ]
}
```

Rules enforced by `g04.py audit`:

- top-level JSON object or list accepted by the checker, but object with
  `case_id` + `checks` is the recommended portable form;
- each row has non-empty `id`, `expected`, `actual`;
- status `verified` (aliases accepted by checker: pass/passed/ok, but use
  `verified` in authored files) requires `actual == expected` under the
  whitespace/newline reflow rule;
- every planned `output_id:region_id` appears exactly once; no extras or
  missing ids;
- `uncertain`/`failed` are honest statuses but make `all_verified` fail;
  they must be disclosed in result/limitations and resolved if possible.

`actual` must reflect the final image, not be copied blindly from the plan.
For deterministic `g04.py render`, the rendered lines are known exactly and
the score/character checks can be programmatic; still visually confirm there
are no tofu/missing glyphs, clipping/overlap and that glyphs display as
intended. For generative edit output, read each target from the final pixels
and compare manually/with trusted tool; do not mark verified from prompt text.

## 4. `result.json`

Mandatory universally: `case_id`. Also include every field listed in
`output_contract.result_json.required` or equivalent contract schema. Do not
rename required fields to match this template.

Recommended superset when the contract is permissive:

```json
{
  "case_id": "actual-case-id",
  "status": "success",
  "target_language": "en | zh | bilingual | ...",
  "outputs": [
    {
      "output_id": "corrected_en",
      "path": "figures/figure_en.png",
      "language": "en",
      "format": "png",
      "width": 1500,
      "height": 1000,
      "source_image": "source.png",
      "sha256": "actual file SHA-256",
      "edit_route": "hybrid erase-only model + deterministic text overlay"
    }
  ],
  "label_checks": "label_checks.json",
  "label_check_file": "label_checks.json",
  "verification": {
    "visual_inspection": true,
    "label_plan": "work/label_plan.json",
    "audit_report": "work/audit_report.json"
  },
  "tools_used": [
    {"tool": "deterministic-pillow", "outputs": ["corrected_en"]}
  ],
  "summary": "Facts only.",
  "limitations": []
}
```

`status`: `success` only if all required outputs and all target labels are
verified; `partial`/`failed` must name missing/uncertain items. Never cite
official benchmark scores not received; local self-test counts are okay only
when explicitly labelled self-authored/local.

## 5. `g04.py render` region fields

| Field | Meaning |
|---|---|
| `id` | Stable region id, e.g. `L1`. |
| `bbox` / `box_xyxy` | Pixel `[x0,y0,x1,y1]` in source/base image. |
| `text` or `lines` | Exact visible line text; optional line objects with `scale`, `bold`, `font_path`, `color`. `_{}`/`^{}` draw true lowered/raised runs. |
| `expected` | Used if `lines`/`text` absent; normally same semantic string. |
| `font_size` | Requested base px size; may be `"auto"` or omitted (conservative estimate). |
| `min_scale` | Minimum allowed fit factor, default 0.55; below it renderer errors. |
| `font_path` / `font` | `"auto"` or an actual font file path. |
| `background` | `"sample"` (median ring colour), `"transparent"`, or hex `#rrggbb`. |
| `erase` | `true` fills bbox with background; `false` overlays only on an already clean base. |
| `padding` | Inner safe px margin, default 4–5. |
| `align` | `center` (default), `left`, `right`. |
| `line_spacing` | Line slot multiplier, default 1.16–1.18. |
| `color` | Text hex, default `#111827`; can override per line. |
| `bold` | Default weight flag for font selection (prefer explicit bold font file if exact weight matters). |

Render output report records actual chosen primary font, full fallback chain,
per-line actual font size, x/baseline extents, fit factor, sampled background
RGB and warnings. A fit warning means visual attention is mandatory.

## 6. `g04.py audit` report

Report fields:

- `ok`: true only if all hard checks pass;
- `detected_contract`: auto-detected required output paths, result required
  fields/properties (reading aid, not raw contract);
- `files`: each required path, existence, readable format/dimensions;
- `visual_outputs`: actual image/SVG/PDF files found in output dir;
- `plan`: plan presence, case_id, output ids, per-region line equality,
  bilingual pair presence, unique namespaced ids;
- `label_checks`: presence, schema, row well-formedness, all verified,
  coverage vs plan;
- `preservation_diagnostics`: for each plan output that maps to existing
  raster source/output with equal canvas:
  - `overall.changed_pixels/fraction/mean_abs_diff/max_abs_diff`;
  - `outside_target_boxes.*` over pixels outside union of declared bboxes;
  - threshold and `outside_within_threshold`;
  - different canvas → sizes recorded and warning.
- `warnings`: e.g. collateral changes beyond threshold, canvas difference,
  audit unavailable, undetected contract fields;
- `checks`: `[id, passed, detail]`; printed PASS/FAIL lines;
- `limits`: explicitly no OCR/visual semantic review.

### Interpreting pixel diagnostics

- `outside_target_boxes.changed_pixels == 0` on a deterministic overlay means
  every pixel outside the declared boxes is bit-identical in RGB. Excellent
  preservation, but does **not** prove text is right/readable; visual check
  remains mandatory.
- Small non-zero differences outside boxes after a model edit may be
  anti-aliasing/compression. Check magnitude and location; if they hit data
  marks/arrows you intended to preserve, revert to original base or narrower
  mask. Do not simply expand boxes to hide true collateral damage.
- If canvas differs, the metric cannot align pixels; treat as a warning and
  visually compare unless the contract explicitly requires a different size.
- A passing audit with `label_checks.status=verified` can only be honest if
  actual pixel text was inspected. The audit validates declared consistency,
  not truthfulness by itself.

## 7. Final acceptance checklist

### Contract/files
- [ ] `case_id` exact in plan/checks/result.
- [ ] Every required file exists at exact relative path, non-empty, readable,
      correct format and actual canvas.
- [ ] No unrequested language version staged as deliverable.
- [ ] `result.json` contains every required field and references checks.

### Text/language
- [ ] Every target label exists and exact characters match supplied truth.
- [ ] Only requested language(s); bilingual contains both complete languages.
- [ ] Scientific units/signs/sub/superscripts/qualifiers verified at zoom.
- [ ] No tofu, garbled CJK, old typo residue, duplicated text, missing glyph.

### Layout/preservation
- [ ] No clipping, overlap, crowding, background patch halo, border collision.
- [ ] Hierarchy/legibility sensible; no microscopic shrink to avoid wrapping.
- [ ] Non-target text/graphics/colors/data/arrows/axes/frames unchanged.
- [ ] Canvas identical unless contract allows otherwise.

### Honest evidence
- [ ] `label_checks.json` reflects actual output and covers every region.
- [ ] `audit_report.json.ok` true; warnings reviewed/resolved.
- [ ] `tool_ledger.json`/`tools_used` records only actual calls or
      deterministic fallback; limitations disclose unresolved issues.
