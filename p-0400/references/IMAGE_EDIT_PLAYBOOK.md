# G04 image-edit playbook

This playbook is model/tool agnostic. Use the actual image-editing capability
listed by the current runtime; never invent a tool name or call.

## 1. Why hybrid “erase → exact typeset” is the default

Scientific labels contain exact characters and relationships that generative
editors frequently drift: `µ` vs `μ`, `m⁻² s⁻¹`, `CO₂`, `ΔG‡`, narrow spaces,
Chinese glyphs, or one omitted qualifier. A generation model is useful for
reconstructing background under removed text, while deterministic typesetting
is stronger for exact glyph sequence, size fitting and zero collateral change.

Use a direct full-label generative edit when it is the only available route
or the background/artwork needs joint repair that deterministic overlay
cannot do. In either case, inspect the actual result.

## 2. Build the plan and mask first

1. Read image dimensions/mode (brief inventory).
2. For each target label, record a pixel `bbox` around old text inside a safe
   region; keep a few px margin but never include card borders/arrows/data
   marks.
3. If only object descriptions exist, run `g04.py grid` and inspect the
   diagnostic copy to estimate boxes.
4. For model erase route, describe each box by label id and object/anchor and
   optionally generate a binary mask. If the image tool takes a mask, use the
   target boxes dilated by 2–4 px only.
5. Save original input hash and never overwrite `/input`.

Example labels in a plan:

```json
{"id":"L2","object_or_anchor":"top card, left blue panel","bbox":[100,292,438,432],
 "source_text":"Chlorophyll concentraton (mg/L)",
 "expected":"Chlorophyll concentration (mg/L)",
 "lines":[{"text":"Chlorophyll"},{"text":"concentration (mg/L)"}],
 "font_size":30,"erase":true,"background":"#ffffff","padding":5}
```

If target language is bilingual, `expected` is `zh + "\n" + en` and `lines`
holds each intended display line. Example:

```json
{"id":"L3","language":"bilingual",
 "expected_zh":"CO₂吸收速率 (µmol m⁻² s⁻¹)",
 "expected_en":"CO₂ uptake rate (µmol m⁻² s⁻¹)",
 "expected":"CO₂吸收速率 (µmol m⁻² s⁻¹)\nCO₂ uptake rate (µmol m⁻² s⁻¹)",
 "lines":[{"text":"CO₂吸收速率","scale":1.0},
          {"text":"(µmol m⁻² s⁻¹)","scale":1.0},
          {"text":"CO₂ uptake rate (µmol m⁻² s⁻¹)","scale":0.80}]}
```

The English string is reconstructed by joining its display lines with a
space; the audit accepts this reflow without accepting any character change.

## 3. Route B prompt — erase only, no new text

Copy this and replace angle-bracket material; omit unrelated lines.

```text
You are editing an existing scientific figure for local text removal only.
Use the original image as the strict structural reference.
Remove ONLY the visible old text in these regions:
  - Region L1 (<object/position>, box x0,y0,x1,y1): old text "<old text>".
  - Region L2 (...): old text "<old text>".
For each region, rebuild the covered local background so the card/axis/paper
looks natural and continuous with pixels just outside the box.
DO NOT add any letters, digits, symbols, labels, captions, legends, watermarks,
or new graphic elements. Do not translate or rephrase anything.
Do not alter canvas size, crop, aspect ratio, layout, panel frames, borders,
colors, axes, ticks, data points, curves, arrows, arrowheads, inhibition bars,
or any pixel outside the listed text regions.
Preserve all non-text artwork exactly. Return a clean base image with the old
text removed and nothing written in its place.
```

Bilingual or English-only output makes no difference to this erase step:
do not ask it to generate either language's final text.

After receiving the clean base:

1. Verify dimensions equal source and no new glyphs exist.
2. Inspect each box at zoom for halo/ghosting; retry only that box with a
   narrower request if needed.
3. Save model output to `/app/work/clean_base_<output_id>.png`.
4. Set plan regions `erase:false` if clean base is already text-free and
   textured; or keep `erase:true` with a verified solid `background` only if
   the box interior is truly flat. When erasing on clean base with a flat
   fill, the fill must match the base exactly.
5. Render exact text lines with `g04.py render`.

## 4. Route C prompt — direct local label replacement

Use only when the editing tool reliably produces exact glyphs, or when there
is no way to run deterministic overlay. Keep the request local and explicit.

```text
Task: local scientific-label correction on the supplied figure. Keep every
pixel outside the target label areas as close as possible to the original.

Output language: <English only / Chinese only / Chinese-English bilingual>.
Do not output any other language version. The language of this prompt does
not change the requested figure language.

TARGET LABELS
1. Anchor: <unique object, panel, card, axis, position>.
   Old visible text: "<old>"
   Replace with EXACTLY, line by line:
     <line 1 exact Unicode>
     <line 2 exact Unicode>
   Style: retain original font family/colour/alignment. Main ~<size> px;
   secondary ~<size> px. Expand only into <safe whitespace direction>;
   keep inside <card/panel/margin> with clear padding. Never shrink below
   <minimum> px; wrap rather than delete characters.
2. ...

LOCKED CONTENT
- Canvas <W×H>, margins, crop, all panel/card frames, fills, headings not in
  the target list, legends, scales and all text not listed above.
- Every axis, tick, data point, curve, bar, marker, arrow and inhibition bar;
  preserve direction, topology, counts, colours and spatial relations.
- No new objects, decorative elements, shadows, gradients, watermarks or
  captions. Do not regenerate the whole figure.

CHARACTER INTEGRITY
- Copy target strings exactly: numbers, capitals, Greek letters, µ/μ, degree
  signs, minus signs, subscripts, superscripts, charges, units and qualifiers.
- Do not translate, simplify, abbreviate or paraphrase. If a target is
  bilingual, both supplied languages must appear together in every target.
- If a glyph cannot be drawn, keep the background and leave a clean area for
  deterministic typesetting; do not replace it with an approximation.
```

Tool-specific reminder: if the available tool has separate `prompt` and
`image` fields, pass the original image explicitly. If it supports
`mask`/`strength`, restrict edits to the target area and keep strength local;
these details are capability-dependent, not assumptions.

## 5. Route A — editable vector/SVG source

When input is SVG or another editable source, change only the text objects
belonging to target labels. Keep node ids/classes/styles and all non-text
nodes. For a longer label:

- expand the text object's safe box or wrap into `<tspan>` lines;
- keep `text-anchor`, fill, font-family, font-weight, font-size hierarchy;
- ensure superscript/subscript uses proper baseline/size metadata rather than
  literal markup;
- render/export to the contract format (PNG preview etc.) and visually check.

Do not rasterise the whole figure through a generative model if an editable
source can be corrected exactly.

## 6. Route D — deterministic-only fallback

If no image model/tool is available or it fails:

1. If source background inside target boxes is uniform and you can erase
   without touching artwork, use `g04.py render` with `erase:true`,
   `background` set to the exact sampled hex or `"sample"`.
2. If background is non-uniform but old text pixels are physically inside a
   box with no crossing artwork, you may try a conservative local background
   estimate only if you can verify it; otherwise use `erase:false` and place
   new text over a clean safe area.
3. Never claim inpainting/model editing occurred. Record
   `tools_used: [{"tool":"deterministic-pillow", ...}]` and put
   “no image-generation tool available; used deterministic local overlay” in
   limitations.

## 7. Tool ledger (write only actual events)

`/app/work/tool_ledger.json`:

```json
{
  "entries": [
    {
      "output_id": "corrected_bilingual",
      "stage": "erase_old_text",
      "tool": "<actual tool name>",
      "model": "<actual reported model or null>",
      "input_paths": ["/input/source.png"],
      "output_path": "/app/work/clean_base_bilingual.png",
      "prompt": "<actual prompt sent>",
      "attempt": 1,
      "observed": "clean base inspected; no new text; canvas unchanged",
      "sha256": "<output hash if available>"
    }
  ]
}
```

Later add a second entry for deterministic typesetting if desired, or list it
in `result.json.tools_used`. Do not invent model names, seeds, costs or calls.

## 8. Troubleshooting matrix

| Symptom | Likely cause | Action |
|---|---|---|
| Old text ghost remains | Mask too tight / model preserved glyph edges | Expand 2–3 px, request background repair only, retry one region |
| Model writes garbled superscript | Generative glyph weakness | Do not ship; use erase-only + exact overlay |
| New Chinese tofu/odd strokes | Font lacks CJK or model poor at script | Prefer CJK font in deterministic overlay; inspect glyphs at zoom |
| English-only request produces bilingual | Model conflated prompt language with output | Explicitly state target language; remove extra Chinese; verify result |
| Whole figure slightly shifted/resampled | Full-image regeneration changed geometry | Reject; use original as base and local mask, or deterministic overlay |
| Arrowhead/axis changed | Edit mask/request too broad | Restore from original outside text boxes; narrow scope; compare difference map |
| Label overlaps border/curve | Box too small or text too large/long | Widen into safe whitespace, add balanced line breaks, adjust hierarchy; never silently shrink below legibility |
| Same name rendered differently in two labels | Per-label font/color drift | Use one font chain/color/scale system in plan; re-render all affected labels |
| Audit says outside-box changes > threshold | Model edited beyond boxes, resized canvas, or boxes omit legitimate wiped area | Inspect difference; if edits only inside expanded true target boxes, update plan boxes honestly with rationale; if collateral changes, redo |
| Audit passes but text unreadable | Audit cannot see pixels | Do required visual zoom review; fix layout and re-render. Never equate ok=true with visual quality. |

## 9. Model-output acceptance gate

Accept a generative intermediate only if all hold:

1. it is the actual response of an available tool on the correct input/output
   id (recorded in ledger);
2. required language(s) and every target label match exact truth table after
   reading the output pixels;
3. no extra/missing labels, no truncated glyphs, no overlap/occlusion;
4. non-target shapes/relations/colors/data are preserved, canvas unchanged;
5. output is in the contract path/format and non-empty.

If any fails, it is a draft, not a deliverable. Keep working through the
hybrid/deterministic route within budget; if truly blocked, deliver honest
partial results with precise limitations.
