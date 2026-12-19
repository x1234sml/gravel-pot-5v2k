# G04 typography and scientific-text rules

This reference expands the hard rules in `SKILL.md`. It never overrides the
exact strings supplied by a case.

## 1. Truth hierarchy for characters

| Priority | Source | Action |
|---:|---|---|
| 1 | `case.json` exact replacement / bilingual table / `output_contract` | Copy character-for-character. |
| 2 | `task.md` correction specified for the case | Use only the text assigned to that target label. |
| 3 | General notation convention | Use only to decide rendering (e.g. actual superscript) or flag ambiguity; never silently alter supplied content. |

Do not apply spell-check to the supplied replacement itself. Do not normalise
case, hyphenation, Greek letters, percent signs, units or punctuation unless
the case explicitly asks for that normalisation. When two supplied fields
conflict, keep both verbatim in the plan, mark `uncertain`, and request a
single minimal clarification if the runtime permits.

## 2. Scientific notation checklist

Inspect these classes even if the observable error is only a typo:

- **Chemical formulas / ions:** `H₂O`, `CO₂`, `O₂`, `N₂`, `Ca²⁺`, `Mg²⁺`,
  `Fe²⁺`, `Zn²⁺`, `NH₄⁺`, `SO₄²⁻`, `HCO₃⁻`. Subscripts are formula
  stoichiometry; superscripts are charge. Keep the sign and magnitude.
- **Units with negative powers:** `m⁻²`, `cm⁻²`, `s⁻¹`, `min⁻¹`, `mol⁻¹`,
  `L mol⁻¹ s⁻¹`, `µmol m⁻² s⁻¹`, `W m⁻²`, `kJ mol⁻¹`, `J K⁻¹ mol⁻¹`.
  A superscript minus `⁻` is not a hyphen `-` or en dash `–`.
- **Compound units:** `°C`, `mg/L`, `µg mL⁻¹`, `mol mol⁻¹`, `rpm`, `a.u.`,
  `%`, `‰`. Keep spaces and solidus as supplied. Do not turn `mg/L` into
  `mg L⁻¹` unless the supplied string does.
- **Micro sign:** `µ` U+00B5 MICRO SIGN and `μ` U+03BC GREEK SMALL LETTER MU
  may render similarly. They are different code points; use whichever the
  supplied text uses. Visually confirm the glyph exists.
- **Mathematics:** `ΔG‡`, `ΔG°`, `ΔH`, `ΔS`, `ΔΨm` / `ΔΨₘ`, `pH`, `pKa`,
  `R²`, `r = 0.98`, `n = 12`, `p < 0.05`, `×`, `·`, `±`, `≤`, `≥`, `≈`,
  `−` (minus), arrows `→`, `←`, `↑`, `↓`. Preserve italic/bold intent when
  the source or contract states it; do not invent an italic rule from a
  different style guide.
- **Stoichiometry / ratios:** `1:2`, `w/w`, `v/v`, `mol%`, `atom%`; do not
  replace colon with slash.
- **Statistical / qualitative qualifiers:** `mean ± SD`, `SEM`, `95% CI`,
  `normalized`, `relative`, `apparent`, `fold change`, `vs.`, `n.s.`.
  They are part of the scientific content.

### 2.1 Literal markup vs displayed glyphs

Some inputs encode notation as `CO_{2}`, `m^{-2}`, `R^{2}`, or LaTeX-like
`$...$`. The characters needed on the figure are real subscripts/superscripts,
not the markup source. In `g04.py render`, the optional lightweight markup
`_{...}` and `^{...}` draws a smaller lowered/raised run **without adding
Markdown/LaTeX syntax to the pixels**. `expected` retains the semantic
characters (e.g. `CO₂`, `m⁻²`) or the supplied markup consistently; the
renderer report includes both `raw` and `plain`.

If the case explicitly requires verbatim markup as visible text, treat it as
literal and do not interpret it. The case text wins.

## 3. Display-width model and line breaks

`g04.py wrap` uses a deterministic approximation: East-Asian wide/fullwidth
characters count 2, combining marks 0, other characters 1. This is a relative
layout unit, not a pixel promise. The renderer measures the actual selected
fonts before fitting.

### 3.1 Preferred break points

1. Between phrases or after punctuation.
2. Between a value-and-unit group and the following preposition/descriptor.
3. In bilingual labels, between languages first; inside a language only if
   that language cannot fit on one or two lines.

Never break:

- between a number and its unit or exponent (`488 nm`, `25 °C`, `10⁻⁶ M`);
- inside a chemical formula/ion/charge (`Ca²⁺`, `HCO₃⁻`, `ΔG‡`, `ΔΨm`);
- between a variable and its subscript (`ΔG_f`, `T_c`, `IC₅₀`);
- immediately before closing punctuation or after opening punctuation;
- so that a line consists of a lone article/preposition or one isolated CJK
  character when a balanced alternative exists.

For a very long unbroken token (URL, DOI, accession number, gene sequence),
break only where the case allows; otherwise widen/reduce cautiously rather
than corrupting the identifier.

### 3.2 Balanced multi-line labels

Two lines should look deliberate rather than like one overfull line plus a
tiny orphan. Example:

```text
Bad:   Normalized fluorescence signal (a.u.)
       ↑ one line almost touching the card edge

Good:  Normalized fluorescence
              signal (a.u.)
```

For bilingual cards where the English translation is longer than Chinese,
either give English more line width or wrap it into two secondary lines:

```text
叶绿素浓度 (mg/L)             ← primary, 1.00×
Chlorophyll concentration    ← secondary, ~0.82×
(mg/L)                       ← secondary, ~0.82×
```

The semantic English string remains `Chlorophyll concentration (mg/L)`; line
breaks are layout, not altered wording.

## 4. Size hierarchy and fitting

Start from the original target label's apparent size, weight, color and
alignment.

| Element | Default relation | Notes |
|---|---|---|
| Same-length correction, same language | 1.00× original | Keep position and weight unless unreadable. |
| Longer single-language label | 1.00× first; accept ≥0.86× | Prefer 2 balanced lines over shrinking to <0.75×. |
| Bilingual primary language | 0.95–1.05× original region heading | Contract may require both languages equal; follow it. |
| Bilingual secondary language | 0.80–0.88× primary | Do not go below ~0.72× primary just to stay on one line; wrap instead. |
| Line spacing within a script | 1.10–1.20× font size | Renderer reserves `1.16×` per slot by default. |
| Gap between script groups | 1.22–1.35× primary | Slight extra separation helps distinguish languages. |

`g04.py render` computes one common fit factor from the widest line and total
height. It refuses a region below `min_scale` (default 0.55) rather than
silently producing microscopic text. A fit warning below 0.72× requested is
a signal to rethink the layout.

Color: inherit exact hex/role from the original label or contract. Do not
introduce a new palette to “modernise” the figure. Contrast on a light card
should normally stay at the original dark text colour.

## 5. Safe-region geometry

- `bbox` covers all old pixels you will erase and all new pixels you may
  draw, plus padding. A tight text box can be expanded vertically for an
  extra bilingual line, or sideways into confirmed empty space.
- Keep at least 6–10 px (more on large canvases) between new glyph extents
  and card borders, axes, data marks or adjacent text.
- A title may expand equally left/right if the surrounding band is empty.
- A card label stays inside the card's inner padding; do not fill over its
  rounded border.
- An axis label may use the outer margin and rotate only if the original was
  rotated or the contract allows it. Do not rotate a horizontal label merely
  to cram it in.
- If the background under the old/new text is a gradient, data curve, image
  texture, or crossing leader line, do not paint a flat rectangle over it.
  Use an image model to remove the old glyphs and reconstruct the background,
  then overlay only in the verified clean area (`erase:false`).

## 6. Font coverage and fallback

A font can exist yet lack required glyphs. Common CJK fonts (Microsoft YaHei,
Noto Sans SC, DengXian) may lack Unicode subscript digits `₂₃` and superscript
minus `⁻`, while DejaVu Sans covers these but lacks CJK. The toolkit therefore
selects:

- CJK-containing text → first available CJK face (`G04_FONT_CJK`, msyh,
  NotoSansCJK, DengXian, SimHei, WQY, PingFang);
- Latin/Greek/scientific-only text → first available DejaVu Sans (bundled
  with Matplotlib or system), then Latin fallbacks;
- per-glyph fallback across the chain using `fontTools` cmap when installed.

Set `G04_FONT_CJK`, `G04_FONT_REGULAR`, `G04_FONT_BOLD` or a region's
`font_path` when the runtime provides a contract font. After rendering, open
the PNG and look for tofu boxes (□), missing `⁻/₂`, clipped diacritics and
wrong bold weight. If a glyph is missing from every available face, report it
and use a vector/editable route or another installed font; never delete or
replace the symbol silently.

## 7. Language-version checklist

| Contract mode | Required visual result | Forbidden |
|---|---|---|
| `en` / English only | Correct English text only | Adding Chinese because the request was in Chinese |
| `zh` / Chinese only | Supplied Chinese text only | Leaving English fallback labels |
| `bilingual` | Both supplied languages, complete and paired | Only one language, mixed partial labels, machine-invented translation |
| per-output different modes | Exactly each output's requested mode | Copying the same language onto every output |

The spoken/typed language of the user prompt is irrelevant to this table.
Only the task/case contract determines output language.
