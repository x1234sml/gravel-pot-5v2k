#!/usr/bin/env python3
"""G04 practical toolkit: case brief, label wrapping, exact text overlay, audit.

Typical invocation inside the Harbor runtime:

    python3 -B "$SKILL_DIR/scripts/g04.py" brief --input /input --work /app/work
    python3 -B "$SKILL_DIR/scripts/g04.py" wrap --text "..." --max-units 24
    python3 -B "$SKILL_DIR/scripts/g04.py" grid --image /input/figure.png \\
        --out /app/work/figure_grid.png
    python3 -B "$SKILL_DIR/scripts/g04.py" render --plan /app/work/label_plan.json \\
        --output-id corrected_en --base /app/work/clean_base.png --out /app/output/figure.png
    python3 -B "$SKILL_DIR/scripts/g04.py" audit --input /input --output /app/output \\
        --work /app/work --report /app/work/audit_report.json

The raster commands use Pillow when available. The brief, wrapping, and
contract-only part of the audit use the standard library only.
"""

from __future__ import annotations
import sys as _sys; _sys.dont_write_bytecode = True

import argparse
import json
import math
import os
import re
import shutil
import statistics
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterable, Sequence
from xml.etree import ElementTree as ET
from functools import lru_cache

try:
    from g04_common import (
        DOCUMENT_SUFFIXES,
        IMAGE_SUFFIXES,
        SCHEMA_AUDIT,
        SCHEMA_PLAN,
        SCHEMA_RENDER,
        VECTOR_SUFFIXES,
        compact_preview,
        detect_language_hint,
        display_width,
        extract_case_id,
        extract_required_outputs,
        extract_result_field_spec,
        find_first,
        flatten_strings,
        json_path,
        normalize_newlines,
        read_json,
        safe_relative,
        semantic_equal,
        semantic_plain,
        sha256_file,
        strip_rich_markup,
        walk_json,
        wrap_text,
        write_json,
    )
except ImportError:  # pragma: no cover - when imported as a package
    from .g04_common import (  # type: ignore
        DOCUMENT_SUFFIXES,
        IMAGE_SUFFIXES,
        SCHEMA_AUDIT,
        SCHEMA_PLAN,
        SCHEMA_RENDER,
        VECTOR_SUFFIXES,
        compact_preview,
        detect_language_hint,
        display_width,
        extract_case_id,
        extract_required_outputs,
        extract_result_field_spec,
        find_first,
        flatten_strings,
        json_path,
        normalize_newlines,
        read_json,
        safe_relative,
        semantic_equal,
        semantic_plain,
        sha256_file,
        strip_rich_markup,
        walk_json,
        wrap_text,
        write_json,
    )


def pil_modules():
    try:
        from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFont
    except Exception as exc:  # pragma: no cover - environment-dependent
        raise RuntimeError(
            "Pillow is required for raster rendering/auditing. Install with "
            "`python3 -m pip install Pillow`, or use SVG/vector editing and "
            "contract-only checks if the runtime has no Pillow."
        ) from exc
    return Image, ImageChops, ImageColor, ImageDraw, ImageFont


def _version_note() -> str:
    try:
        import PIL

        return f"Pillow {PIL.__version__}"
    except Exception:
        return "Pillow unavailable"


# ---------------------------------------------------------------------------
# Image inventory / grid
# ---------------------------------------------------------------------------


def image_metadata(path: Path) -> dict[str, Any]:
    suffix = path.suffix.lower()
    base: dict[str, Any] = {
        "bytes": path.stat().st_size,
        "sha256": sha256_file(path),
        "suffix": suffix,
    }
    if suffix in IMAGE_SUFFIXES:
        try:
            Image, _, _, _, _ = pil_modules()
            with Image.open(path) as im:
                base.update(
                    {
                        "kind": "raster",
                        "format": im.format,
                        "width": im.width,
                        "height": im.height,
                        "mode": im.mode,
                        "frames": getattr(im, "n_frames", 1),
                    }
                )
        except Exception as exc:
            base.update({"kind": "raster", "error": f"{type(exc).__name__}: {exc}"})
    elif suffix in VECTOR_SUFFIXES:
        try:
            root = ET.parse(path).getroot()
            base.update(
                {
                    "kind": "vector",
                    "root_tag": root.tag,
                    "width": root.get("width"),
                    "height": root.get("height"),
                    "viewBox": root.get("viewBox"),
                }
            )
        except Exception as exc:
            base.update({"kind": "vector", "error": f"{type(exc).__name__}: {exc}"})
    elif suffix == ".pdf":
        header = path.read_bytes()[:8]
        base.update({"kind": "pdf", "header": header.decode("latin-1", "replace")})
    return base


def iter_files(root: Path) -> list[Path]:
    return sorted(
        p
        for p in root.rglob("*")
        if p.is_file() and not any(part.startswith(".") for part in p.relative_to(root).parts)
    )


def cmd_brief(args: argparse.Namespace) -> int:
    input_dir = Path(args.input).resolve()
    work_dir = Path(args.work).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    files = iter_files(input_dir)
    inventory: list[dict[str, Any]] = []
    for path in files:
        rel = path.relative_to(input_dir).as_posix()
        item: dict[str, Any] = {
            "path": rel,
            "name": path.name,
            "suffix": path.suffix.lower(),
            "bytes": path.stat().st_size,
        }
        if path.suffix.lower() in DOCUMENT_SUFFIXES:
            try:
                item.update(image_metadata(path))
            except Exception as exc:
                item["metadata_error"] = str(exc)
        if path.stat().st_size <= 2_000_000 and path.suffix.lower() not in IMAGE_SUFFIXES:
            try:
                item["sha256"] = sha256_file(path)
            except Exception:
                pass
        inventory.append(item)

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case: Any = None
    task_text = ""
    warnings: list[str] = []
    if case_path.exists():
        try:
            case = read_json(case_path)
        except Exception as exc:
            warnings.append(f"Could not parse case.json: {exc}")
    else:
        warnings.append("case.json is absent from the input directory.")
    if task_path.exists():
        task_text = task_path.read_text(encoding="utf-8-sig", errors="replace")
    else:
        warnings.append("task.md is absent from the input directory.")

    case_id = extract_case_id(case, input_dir.name)
    required_outputs = extract_required_outputs(case) if case is not None else []
    result_spec = extract_result_field_spec(case) if case is not None else {"required": [], "properties": {}}
    language_hint = detect_language_hint(case, task_text)

    # Collect short textual leaves for a compact, complete-as-possible brief.
    notable: list[tuple[str, str]] = []
    if case is not None:
        for path_parts, value in walk_json(case):
            if not isinstance(value, str) or not path_parts:
                continue
            if len(value) > 600:
                continue
            lowered = json_path(path_parts).lower()
            if any(
                token in lowered
                for token in (
                    "label",
                    "text",
                    "string",
                    "typo",
                    "correct",
                    "replace",
                    "translation",
                    "bilingual",
                    "language",
                    "font",
                    "unit",
                    "symbol",
                    "case_id",
                    "caption",
                    "title",
                    "annotation",
                )
            ):
                notable.append((json_path(path_parts), value))

    brief = {
        "schema_version": "g04-case-brief/v1",
        "input_dir": str(input_dir),
        "files": inventory,
        "task_present": bool(task_text),
        "task_excerpt": compact_preview(task_text, 1200),
        "case_id": case_id,
        "top_level_case_keys": list(case.keys()) if isinstance(case, dict) else [],
        "detected_required_outputs": required_outputs,
        "detected_result_fields": result_spec,
        "language_hint": language_hint,
        "notable_text_fields": [{"path": p, "value": v} for p, v in notable[:160]],
        "warnings": warnings,
        "authority_note": (
            "Detection above is a reading aid. The raw /input/case.json, task.md, "
            "and runtime resources.yaml are authoritative; read them directly."
        ),
    }
    write_json(work_dir / "input_inventory.json", brief)

    lines: list[str] = [
        "# G04 case brief",
        "",
        "> Reading aid generated from the actual input files. The raw files are authoritative.",
        "",
        f"- **case_id (detected):** `{case_id or 'NOT FOUND — inspect manually'}`",
        f"- **Input directory:** `{input_dir}`",
        f"- **Detected target language hint:** `{compact_preview(language_hint.get('declared_in_case'), 240)}`",
        "- **Language authority:** raw task.md + output_contract; never infer from the language of the user prompt.",
        "",
        "## Input files",
        "",
        "| Relative path | Bytes | Kind / dimensions |",
        "|---|---:|---|",
    ]
    for item in inventory:
        desc = item.get("kind") or item.get("suffix") or "file"
        if item.get("width") is not None:
            desc += f" · {item.get('width')}×{item.get('height')}"
            if item.get("format"):
                desc += f" · {item['format']}"
            if item.get("mode"):
                desc += f" · {item['mode']}"
        if item.get("error"):
            desc += f" · ERROR {item['error']}"
        lines.append(f"| `{item['path']}` | {item['bytes']} | {desc} |")
    lines += [
        "",
        "## Detected output contract (verify against raw JSON/task.md)",
        "",
        "**Required output paths:**",
    ]
    lines += [f"- `{p}`" for p in required_outputs] or ["- Not detected — read raw output_contract/task.md."]
    lines += ["", "**result.json required top-level fields:**"]
    lines += [f"- `{p}`" for p in result_spec.get("required", [])] or ["- Not detected beyond mandatory `case_id`; read raw contract."]
    if result_spec.get("properties"):
        lines += ["", "**result.json property hints:** `" + "`, `".join(result_spec["properties"].keys()) + "`"]
    lines += ["", "## Notable textual fields found in case.json", ""]
    if notable:
        lines += ["| JSON path | Value (exact characters preserved in inventory JSON) |", "|---|---|"]
        for path, value in notable[:120]:
            escaped = value.replace("|", "\\|").replace("\n", "\\n")
            lines.append(f"| `{path}` | {escaped[:220]} |")
    else:
        lines.append("No short text-like fields matched the reading heuristics; inspect `case.json` manually.")
    if warnings:
        lines += ["", "## Warnings", ""] + [f"- {w}" for w in warnings]
    lines += [
        "",
        "## Full task.md",
        "",
        "```markdown",
        task_text.strip(),
        "```",
        "",
        "## Next actions",
        "",
        "1. Read the original `case.json` and task.md completely.",
        "2. Initialize `label_plan.json` with `init-plan`, then fill it from exact supplied texts.",
        "3. Inventory available image-generation/editing tools and fonts before choosing a route.",
        "",
    ]
    (work_dir / "case_brief.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {work_dir / 'case_brief.md'}")
    print(f"Wrote {work_dir / 'input_inventory.json'}")
    print(f"case_id={case_id!r} files={len(inventory)} required_outputs={len(required_outputs)}")
    return 0


def cmd_init_plan(args: argparse.Namespace) -> int:
    input_dir = Path(args.input).resolve()
    work_dir = Path(args.work).resolve()
    target = work_dir / "label_plan.json"
    if target.exists() and not args.force:
        print(f"Kept existing {target} (use --force to replace).")
        return 0
    case = read_json(input_dir / "case.json") if (input_dir / "case.json").exists() else {}
    case_id = args.case_id or extract_case_id(case, input_dir.name)
    template = {
        "schema_version": SCHEMA_PLAN,
        "case_id": case_id,
        "target_language": "READ_FROM_RAW_CONTRACT",
        "authority": "Edit from actual case.json/task.md; this is an empty scaffold.",
        "outputs": [
            {
                "output_id": "OUTPUT_ID",
                "source_image": "/input/SOURCE.png",
                "out_file": "/app/output/OUTPUT.png",
                "language": "en|zh|bilingual",
                "canvas": "same as source unless contract says otherwise",
                "edit_route": "inpaint-clean-then-render | direct model edit | vector edit | Pillow overlay",
                "regions": [
                    {
                        "id": "L1",
                        "source_text": "EXACT OLD TEXT AS IT APPEARS",
                        "expected": "EXACT SUPPLIED CORRECTION",
                        "expected_zh": "ONLY FOR BILINGUAL: EXACT SUPPLIED CHINESE",
                        "expected_en": "ONLY FOR BILINGUAL: EXACT SUPPLIED ENGLISH",
                        "object_or_anchor": "what the label names / where it sits",
                        "bbox": [0, 0, 0, 0],
                        "max_lines": 2,
                        "font_size": 24,
                        "lines": [],
                        "status": "pending",
                    }
                ],
            }
        ],
        "protected": [
            {"id": "P1", "description": "ALL non-target shapes, data marks, colors, arrows, axes, legends"}
        ],
        "assumptions": [],
        "limitations": [],
    }
    write_json(target, template)
    print(f"Wrote scaffold {target}; replace every placeholder after reading raw inputs.")
    return 0


def cmd_grid(args: argparse.Namespace) -> int:
    Image, _, ImageColor, ImageDraw, ImageFont = pil_modules()
    src = Path(args.image)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    step = max(10, int(args.step))
    with Image.open(src) as source:
        base = source.convert("RGBA")
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    width, height = base.size
    for x in range(0, width + 1, step):
        strong = x % (step * 5) == 0
        color = (220, 38, 38, 135 if strong else 70)
        draw.line([(x, 0), (x, height)], fill=color, width=1)
        draw.rectangle([(x + 1, 2), (x + 1 + 7 * len(str(x)), 15)], fill=(255, 255, 255, 190))
        draw.text((x + 2, 2), str(x), fill=(150, 0, 0, 255))
        draw.text((x + 1, height - 15), str(x), fill=(150, 0, 0, 255))
    for y in range(0, height + 1, step):
        strong = y % (step * 5) == 0
        color = (37, 99, 235, 135 if strong else 70)
        draw.line([(0, y), (width, y)], fill=color, width=1)
        draw.rectangle([(2, y + 1), (2 + 7 * len(str(y)), y + 14)], fill=(255, 255, 255, 190))
        draw.text((3, y + 1), str(y), fill=(0, 45, 160, 255))
        draw.text((width - 32, y + 1), str(y), fill=(0, 45, 160, 255))
    result = Image.alpha_composite(base, overlay)
    if out.suffix.lower() in {".jpg", ".jpeg"}:
        result.convert("RGB").save(out, quality=95)
    else:
        result.save(out)
    print(f"Wrote coordinate grid ({width}x{height}, step={step}) to {out}")
    print("Grid and tick labels are diagnostic only; never submit this diagnostic copy.")
    return 0


def cmd_wrap(args: argparse.Namespace) -> int:
    text = args.text if args.text is not None else sys.stdin.read()
    try:
        lines = wrap_text(text, max_units=args.max_units, max_lines=args.max_lines)
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    result = {
        "ok": True,
        "text": text,
        "lines": lines,
        "line_count": len(lines),
        "display_widths": [display_width(line) for line in lines],
        "max_units": args.max_units,
        "semantic_roundtrip": semantic_equal("\n".join(lines), text),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["semantic_roundtrip"] else 1


# ---------------------------------------------------------------------------
# Deterministic text rendering
# ---------------------------------------------------------------------------


def _candidate_font_paths(bold: bool, needs_cjk: bool) -> list[str]:
    env_names = []
    if needs_cjk:
        env_names += ["G04_FONT_CJK", "G04_FONT_BOLD" if bold else "G04_FONT_REGULAR"]
    else:
        env_names += ["G04_FONT_BOLD" if bold else "G04_FONT_REGULAR", "G04_FONT_CJK"]
    candidates: list[str] = []
    for name in env_names:
        if os.environ.get(name):
            candidates.append(os.environ[name])
    bundled_regular: list[str] = []
    bundled_bold: list[str] = []
    try:
        import matplotlib

        bundled = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
        bundled_regular = [str(bundled / "DejaVuSans.ttf")]
        bundled_bold = [str(bundled / "DejaVuSans-Bold.ttf"), str(bundled / "DejaVuSans.ttf")]
    except Exception:
        pass
    # DejaVu has broad coverage of Greek letters, sub/superscript digits and
    # scientific symbols but no CJK. Prefer it for pure Latin/Greek lines;
    # prefer a CJK face only when CJK glyphs are actually present.
    if not needs_cjk:
        candidates += bundled_bold if bold else bundled_regular
    if os.name == "nt":
        windir = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        if needs_cjk and bold:
            candidates += [
                str(windir / "msyhbd.ttc"),
                str(windir / "Dengb.ttf"),
                str(windir / "simhei.ttf"),
                str(windir / "NotoSansSC-VF.ttf"),
            ]
        elif needs_cjk:
            candidates += [
                str(windir / "msyh.ttc"),
                str(windir / "Deng.ttf"),
                str(windir / "simhei.ttf"),
                str(windir / "NotoSansSC-VF.ttf"),
            ]
        elif bold:
            candidates += [
                str(windir / "arialbd.ttf"),
                str(windir / "segoeuib.ttf"),
            ]
        else:
            candidates += [
                str(windir / "arial.ttf"),
                str(windir / "segoeui.ttf"),
            ]
    candidates += [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
    ]
    if bold:
        candidates += [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
    else:
        candidates += [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    if not needs_cjk:
        # Bundled fonts were already tried first; keep them as fallback too.
        candidates += bundled_bold if bold else bundled_regular
    else:
        candidates += bundled_bold if bold else bundled_regular
    return candidates


def pick_font_path(text: str, requested: str | None, bold: bool = False) -> str:
    if requested and str(requested).lower() not in {"auto", "default"}:
        path = Path(requested)
        if not path.exists():
            raise FileNotFoundError(f"Requested font does not exist: {requested}")
        return str(path)
    needs_cjk = bool(re.search(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]", text))
    for candidate in _candidate_font_paths(bold, needs_cjk):
        if candidate and Path(candidate).exists():
            return candidate
    raise FileNotFoundError(
        "No usable TrueType/OpenType font found. Supply region.font_path or set "
        "G04_FONT_REGULAR / G04_FONT_CJK to a font available in this runtime."
    )


@lru_cache(maxsize=64)
def _font_cmap(path: str) -> frozenset[int] | None:
    """Return a font's Unicode cmap when fontTools is available, else None."""
    try:
        from fontTools.ttLib import TTFont

        font = TTFont(path, fontNumber=0, lazy=True)
        try:
            cmap = font.getBestCmap() or {}
            return frozenset(int(k) for k in cmap.keys())
        finally:
            font.close()
    except Exception:
        return None


@lru_cache(maxsize=64)
def _dejavu_paths(bold: bool = False) -> tuple[str, ...]:
    result: list[str] = []
    try:
        import matplotlib

        bundled = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
        names = ["DejaVuSans-Bold.ttf", "DejaVuSans.ttf"] if bold else ["DejaVuSans.ttf"]
        result += [str(bundled / name) for name in names if (bundled / name).exists()]
    except Exception:
        pass
    result += [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]
    if os.name == "nt":
        windir = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        result += [str(windir / "seguisym.ttf"), str(windir / "segoeui.ttf"), str(windir / "arial.ttf")]
    seen: set[str] = set()
    unique: list[str] = []
    for path in result:
        if path not in seen and Path(path).exists():
            seen.add(path)
            unique.append(path)
    return tuple(unique)


def _font_chain(text: str, primary: str, bold: bool) -> list[str]:
    chain = [primary]
    for candidate in _dejavu_paths(bold):
        if candidate not in chain:
            chain.append(candidate)
    return chain


def _split_font_runs(text: str, chain: Sequence[str]) -> list[tuple[str, str]]:
    """Split text into runs covered by the first available font in a chain."""
    if not text:
        return []
    cmaps = [_font_cmap(path) for path in chain]
    # Heuristic when fontTools is unavailable: these glyphs are commonly
    # absent from CJK-only faces and are present in DejaVu Sans.
    cjk_missing = set("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿₐₑₒₓₔₕₖₗₘₙₚₛₜ")
    runs: list[tuple[str, str]] = []
    buffer = ""
    current_idx = -1
    for char in text:
        chosen = 0
        cp = ord(char)
        if cmaps[0] is not None:
            if cp not in cmaps[0]:
                chosen = next((i for i in range(1, len(chain)) if cmaps[i] is None or cp in cmaps[i]), 0)
        else:
            if char in cjk_missing and len(chain) > 1:
                chosen = 1
        if chosen != current_idx and buffer:
            runs.append((buffer, chain[current_idx]))
            buffer = ""
        current_idx = chosen
        buffer += char
    if buffer:
        runs.append((buffer, chain[current_idx]))
    return runs


def parse_hex_color(value: Any) -> tuple[int, int, int]:
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        return tuple(int(x) for x in value[:3])  # type: ignore
    _, _, ImageColor, _, _ = pil_modules()
    return tuple(ImageColor.getrgb(str(value or "#111827"))[:3])  # type: ignore


def _sample_ring_color(image, bbox: Sequence[int]) -> tuple[int, int, int]:
    width, height = image.size
    x0, y0, x1, y1 = [int(v) for v in bbox]
    pixels: list[tuple[int, int, int]] = []
    for gap in (1, 2, 3):
        xs = list(range(max(0, x0 - gap), min(width, x1 + gap + 1)))
        ys = list(range(max(0, y0 - gap), min(height, y1 + gap + 1)))
        for x in xs:
            for y in (y0 - gap, y1 + gap):
                if 0 <= y < height:
                    pixels.append(image.getpixel((x, y))[:3])
        for y in ys:
            for x in (x0 - gap, x1 + gap):
                if 0 <= x < width:
                    pixels.append(image.getpixel((x, y))[:3])
    if not pixels:
        return (255, 255, 255)
    return tuple(int(round(statistics.median(p[c] for p in pixels))) for c in range(3))  # type: ignore


def _rich_segments(text: str) -> list[tuple[str, int]]:
    """Split optional ``_{...}``/``^{...}`` markup into script runs."""
    segments: list[tuple[str, int]] = []
    cursor = 0
    for match in re.finditer(r"([_^])\{([^{}]*)\}", text):
        if match.start() > cursor:
            segments.append((text[cursor : match.start()], 0))
        segments.append((match.group(2), 1 if match.group(1) == "^" else -1))
        cursor = match.end()
    if cursor < len(text):
        segments.append((text[cursor:], 0))
    return [(t, s) for t, s in segments if t]


def _draw_formatted_line(
    draw,
    text: str,
    x_left: float,
    baseline_y: float,
    size: int,
    font_path: str | Sequence[str],
    fill: tuple[int, ...],
    *,
    weight: str,
    font_cache: dict[tuple[str, int], Any],
    ImageFont,
) -> float:
    chain = [font_path] if isinstance(font_path, str) else list(font_path)

    def get_font(path: str, sz: int):
        key = (path, max(1, int(sz)))
        if key not in font_cache:
            font_cache[key] = ImageFont.truetype(path, key[1])
        return font_cache[key]

    x = x_left
    for segment, script in _rich_segments(text):
        if script == 0:
            segment_size = size
            y = baseline_y
        else:
            segment_size = max(1, int(round(size * 0.64)))
            y = baseline_y - (0.36 * size if script > 0 else -0.15 * size)
        for run_text, run_font in _split_font_runs(segment, chain):
            font = get_font(run_font, segment_size)
            draw.text((x, y), run_text, font=font, fill=fill, anchor="ls")
            x += float(draw.textlength(run_text, font=font))
    return x - x_left


def _measure_formatted_line(text: str, size: int, font_path: str | Sequence[str], font_cache, ImageFont) -> float:
    width = 0.0
    chain = [font_path] if isinstance(font_path, str) else list(font_path)
    for segment, script in _rich_segments(text):
        segment_size = size if script == 0 else max(1, int(round(size * 0.64)))
        for run_text, run_font in _split_font_runs(segment, chain):
            key = (run_font, segment_size)
            if key not in font_cache:
                font_cache[key] = ImageFont.truetype(run_font, segment_size)
            font = font_cache[key]
            width += float(font.getlength(run_text))
    return width


def _region_lines(region: dict[str, Any]) -> list[dict[str, Any]]:
    if region.get("lines") is not None:
        raw_lines = region["lines"]
        if isinstance(raw_lines, str):
            raw_lines = raw_lines.split("\n")
        result = []
        for item in raw_lines:
            if isinstance(item, str):
                result.append({"text": item})
            elif isinstance(item, dict):
                result.append(dict(item))
            else:
                raise ValueError(f"Unsupported line entry in region {region.get('id')}: {item!r}")
        return result
    text = region.get("text")
    if text is None:
        text = region.get("expected", "")
    if not isinstance(text, str):
        raise ValueError(f"region.text must be a string in {region.get('id')}")
    return [{"text": line} for line in normalize_newlines(text).split("\n")]


def render_regions(
    base_path: str | Path,
    out_path: str | Path,
    regions: Sequence[dict[str, Any]],
    *,
    default_font_size: int | None = None,
) -> dict[str, Any]:
    Image, _, ImageColor, ImageDraw, ImageFont = pil_modules()
    base_path = Path(base_path)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(base_path) as source:
        has_alpha = "A" in source.getbands() or source.mode in {"P", "LA", "PA"}
        image = source.convert("RGBA" if has_alpha else "RGB")
    original_size = image.size
    width, height = image.size
    draw = ImageDraw.Draw(image)
    font_cache: dict[tuple[str, int], Any] = {}
    reports: list[dict[str, Any]] = []
    warnings: list[str] = []

    for idx, region in enumerate(regions):
        rid = str(region.get("id", f"region_{idx + 1}"))
        bbox_raw = region.get("bbox", region.get("box_xyxy"))
        if not isinstance(bbox_raw, (list, tuple)) or len(bbox_raw) != 4:
            raise ValueError(f"Region {rid} needs bbox=[x0,y0,x1,y1] in pixels.")
        x0, y0, x1, y1 = [int(round(float(v))) for v in bbox_raw]
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(width, x1), min(height, y1)
        if x1 <= x0 or y1 <= y0:
            raise ValueError(f"Region {rid} has an empty/out-of-canvas bbox: {bbox_raw!r}")
        padding = max(0, int(region.get("padding", 4)))
        lines = _region_lines(region)
        if not lines:
            raise ValueError(f"Region {rid} has no text lines.")
        text_all = "\n".join(str(line["text"]) for line in lines)

        erase = bool(region.get("erase", True))
        bg_setting = region.get("background", "sample")
        bg_rgb = None
        if erase:
            if bg_setting in (None, "sample", "auto"):
                bg_rgb = _sample_ring_color(image, (x0, y0, x1, y1))
            elif bg_setting == "transparent":
                bg_rgb = None
            else:
                bg_rgb = parse_hex_color(bg_setting)
            if bg_rgb is not None:
                fill_bg = bg_rgb + ((255,) if image.mode == "RGBA" else ())
                draw.rectangle([(x0, y0), (x1 - 1, y1 - 1)], fill=fill_bg)

        avail_w = max(1, x1 - x0 - 2 * padding)
        avail_h = max(1, y1 - y0 - 2 * padding)
        requested_size = region.get("font_size", default_font_size)
        if requested_size is None or str(requested_size).lower() == "auto":
            requested_size = max(
                8,
                int(round(avail_h / max(1, len(lines)) * 0.68)),
            )
        requested_size = max(4, int(requested_size))
        line_spacing = float(region.get("line_spacing", 1.18))
        line_spacing = min(2.0, max(1.0, line_spacing))
        min_scale = float(region.get("min_scale", 0.55))
        align = str(region.get("align", "center")).lower()
        if align not in {"left", "center", "right"}:
            align = "center"
        base_color = parse_hex_color(region.get("color", "#111827"))
        fill_color = base_color + ((int(region.get("text_alpha", 255)),) if image.mode == "RGBA" else ())
        default_bold = bool(region.get("bold", False))

        line_specs: list[dict[str, Any]] = []
        for line in lines:
            line_text = str(line.get("text", ""))
            line_scale = float(line.get("scale", 1.0))
            if line_scale <= 0:
                raise ValueError(f"Region {rid} line scale must be positive.")
            line_bold = bool(line.get("bold", default_bold))
            requested_font = line.get("font_path", region.get("font_path", region.get("font", "auto")))
            plain_text = strip_rich_markup(line_text)
            primary_font = pick_font_path(plain_text, requested_font, line_bold)
            font_chain = _font_chain(plain_text, primary_font, line_bold)
            plain_width = _measure_formatted_line(
                line_text, max(1, int(round(requested_size * line_scale))), font_chain, font_cache, ImageFont
            )
            line_specs.append(
                {
                    "raw": line_text,
                    "plain": plain_text,
                    "scale": line_scale,
                    "font_path": primary_font,
                    "font_chain": font_chain,
                    "bold": line_bold,
                    "base_width": plain_width,
                    "weight": str(line.get("color", region.get("color", "#111827"))),
                }
            )
        max_width = max(spec["base_width"] for spec in line_specs)
        # Slot height uses generous ascent/descent padding; 1.08 em per slot
        # plus caller line spacing.
        total_height = sum(requested_size * spec["scale"] * line_spacing for spec in line_specs)
        fit = min(1.0, avail_w / max(1.0, max_width), avail_h / max(1.0, total_height))
        if fit < min_scale:
            raise ValueError(
                f"Region {rid}: text does not fit at >= min_scale={min_scale:.2f}. "
                f"Requested size={requested_size}, fit={fit:.3f}, bbox={avail_w}x{avail_h}, "
                f"lines={len(line_specs)}. Widen/reposition the region, reduce wording only "
                "if the case author allows, or explicitly revise typography."
            )
        base_actual = max(4, int(math.floor(requested_size * fit)))
        actual_widths: list[float] = []
        slots: list[float] = []
        actual_sizes: list[int] = []
        for spec in line_specs:
            size = max(4, int(round(base_actual * spec["scale"])))
            actual_sizes.append(size)
            actual_widths.append(
                _measure_formatted_line(spec["raw"], size, spec["font_chain"], font_cache, ImageFont)
            )
            slots.append(size * line_spacing)
        total_actual_height = sum(slots)
        start_y = (y0 + y1 - total_actual_height) / 2.0
        y_cursor = start_y
        drawn_lines: list[dict[str, Any]] = []
        for spec, size, line_width, slot in zip(line_specs, actual_sizes, actual_widths, slots):
            if align == "left":
                x_left = x0 + padding
            elif align == "right":
                x_left = x1 - padding - line_width
            else:
                x_left = (x0 + x1 - line_width) / 2.0
            # Baseline inside the slot: keep descenders clear and vertically
            # centred around the visual glyph body.
            baseline = y_cursor + slot * 0.78
            color_value = spec["weight"]
            rgb = parse_hex_color(color_value)
            fill = rgb + ((int(region.get("text_alpha", 255)),) if image.mode == "RGBA" else ())
            _draw_formatted_line(
                draw,
                spec["raw"],
                x_left,
                baseline,
                size,
                spec["font_chain"],
                fill,
                weight="bold" if spec["bold"] else "regular",
                font_cache=font_cache,
                ImageFont=ImageFont,
            )
            drawn_lines.append(
                {
                    "raw": spec["raw"],
                    "plain": spec["plain"],
                    "font_path": spec["font_path"],
                    "font_chain": spec["font_chain"],
                    "font_size": size,
                    "x_left": round(x_left, 2),
                    "baseline_y": round(baseline, 2),
                    "width": round(line_width, 2),
                }
            )
            y_cursor += slot
        if base_actual < max(8, int(requested_size * 0.72)):
            warnings.append(
                f"{rid}: fitted font is {base_actual}px vs requested {requested_size}px ({fit:.2f}); confirm legibility visually."
            )
        reports.append(
            {
                "id": rid,
                "status": "rendered",
                "bbox": [x0, y0, x1, y1],
                "requested_font_size": requested_size,
                "actual_base_font_size": base_actual,
                "fit_scale": round(fit, 4),
                "background_rgb": bg_rgb,
                "erased": erase,
                "align": align,
                "lines": drawn_lines,
            }
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.suffix.lower() in {".jpg", ".jpeg"}:
        image.convert("RGB").save(out_path, quality=96, subsampling=0)
    elif out_path.suffix.lower() == ".webp":
        image.save(out_path, lossless=True, quality=100)
    else:
        image.save(out_path)
    return {
        "schema_version": SCHEMA_RENDER,
        "base_image": str(base_path),
        "base_sha256": sha256_file(base_path),
        "out_image": str(out_path),
        "out_sha256": sha256_file(out_path),
        "canvas": [original_size[0], original_size[1]],
        "mode": image.mode,
        "regions": reports,
        "warnings": warnings,
        "note": (
            "This deterministic overlay guarantees requested glyph sequence only when "
            "fonts cover every glyph. Open the output and inspect every region; Pillow "
            "does not perform OCR or scientific review."
        ),
    }


def _load_regions(args: argparse.Namespace) -> list[dict[str, Any]]:
    if args.plan:
        plan = read_json(args.plan)
        outputs = plan.get("outputs", [])
        selected = None
        for output in outputs:
            if str(output.get("output_id")) == str(args.output_id):
                selected = output
                break
        if selected is None:
            raise ValueError(
                f"output_id={args.output_id!r} not found in {args.plan}; available="
                f"{[o.get('output_id') for o in outputs]}"
            )
        return list(selected.get("regions", []))
    payload = read_json(args.regions)
    if isinstance(payload, dict) and "regions" in payload:
        return list(payload["regions"])
    if isinstance(payload, list):
        return payload
    raise ValueError("Regions file must be a JSON list or an object with a 'regions' list.")


def cmd_render(args: argparse.Namespace) -> int:
    regions = _load_regions(args)
    report = render_regions(
        args.base, args.out, regions, default_font_size=args.font_size
    )
    report["output_id"] = args.output_id
    if args.report:
        write_json(args.report, report)
    summary = {
        "ok": True,
        "base": str(Path(args.base).resolve()),
        "out": str(Path(args.out).resolve()),
        "canvas": report["canvas"],
        "regions_rendered": len(report["regions"]),
        "warnings": report["warnings"],
        "report": str(Path(args.report).resolve()) if args.report else None,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------


def _get_any_keys(obj: Any, names: Sequence[str]) -> Any:
    if not isinstance(obj, dict):
        return None
    normalized = {re.sub(r"[^a-z0-9]+", "", str(k).lower()): k for k in obj}
    for name in names:
        key = normalized.get(re.sub(r"[^a-z0-9]+", "", name.lower()))
        if key is not None and obj[key] not in (None, ""):
            return obj[key]
    return None


def _check_output_file(path: Path) -> tuple[bool, str]:
    if not path.exists() or not path.is_file():
        return False, "missing"
    if path.stat().st_size == 0:
        return False, "empty"
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        try:
            info = image_metadata(path)
            if info.get("error"):
                return False, info["error"]
            if info.get("width", 0) <= 0 or info.get("height", 0) <= 0:
                return False, "bad dimensions"
            return True, f"{info.get('format')} {info.get('width')}x{info.get('height')} {info.get('mode')}"
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"
    if suffix in VECTOR_SUFFIXES:
        try:
            info = image_metadata(path)
            if info.get("error"):
                return False, info["error"]
            return True, f"SVG width={info.get('width')} height={info.get('height')} viewBox={info.get('viewBox')}"
        except Exception as exc:
            return False, str(exc)
    if suffix == ".pdf":
        return (path.read_bytes()[:4] == b"%PDF"), "PDF header"
    if suffix == ".json":
        try:
            read_json(path)
            return True, "valid JSON"
        except Exception as exc:
            return False, f"invalid JSON: {exc}"
    try:
        path.read_text(encoding="utf-8")
        return True, "UTF-8 text"
    except Exception:
        return True, "binary/non-UTF-8 artifact present"


def _diff_audit(source: Path, output: Path, regions: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Measure changed pixels outside planned label boxes (raster only)."""
    try:
        Image, ImageChops, _, ImageDraw, _ = pil_modules()
        Image.__name__  # guard from accidental shadowing
    except Exception as exc:
        return {"available": False, "reason": str(exc)}
    if source.suffix.lower() not in IMAGE_SUFFIXES or output.suffix.lower() not in IMAGE_SUFFIXES:
        return {"available": False, "reason": "not both raster images"}
    try:
        with Image.open(source) as a_raw, Image.open(output) as b_raw:
            if a_raw.size != b_raw.size:
                return {
                    "available": True,
                    "same_canvas": False,
                    "source_size": list(a_raw.size),
                    "output_size": list(b_raw.size),
                }
            a = a_raw.convert("RGB")
            b = b_raw.convert("RGB")
        diff = ImageChops.difference(a, b)
        r, g, bl = diff.split()
        gray = ImageChops.lighter(ImageChops.lighter(r, g), bl)

        def stats(image) -> dict[str, Any]:
            hist = image.histogram()
            total = sum(hist)
            changed = sum(hist[1:])
            mean = sum(i * count for i, count in enumerate(hist)) / max(1, total)
            nonzero = [i for i, count in enumerate(hist) if count]
            return {
                "changed_pixels": changed,
                "changed_fraction": round(changed / max(1, total), 8),
                "mean_abs_diff_0_255": round(mean, 6),
                "max_abs_diff_0_255": max(nonzero) if nonzero else 0,
            }

        mask = Image.new("L", a.size, 255)
        mdraw = ImageDraw.Draw(mask)
        boxes = []
        for region in regions:
            bbox = region.get("bbox", region.get("box_xyxy"))
            if isinstance(bbox, (list, tuple)) and len(bbox) == 4:
                x0, y0, x1, y1 = sorted((int(bbox[0]), int(bbox[2])))[0], sorted((int(bbox[1]), int(bbox[3])))[0], sorted((int(bbox[0]), int(bbox[2])))[1], sorted((int(bbox[1]), int(bbox[3])))[1]
                boxes.append([x0, y0, x1, y1])
                mdraw.rectangle([(x0, y0), (x1 - 1, y1 - 1)], fill=0)
        diff_outside = ImageChops.multiply(gray, mask)
        return {
            "available": True,
            "same_canvas": True,
            "overall": stats(gray),
            "outside_target_boxes": stats(diff_outside),
            "target_boxes": boxes,
            "note": "Outside-box zero means every pixel outside the declared target boxes is unchanged; it does not prove the edited text is correct or readable.",
        }
    except Exception as exc:
        return {"available": False, "reason": f"{type(exc).__name__}: {exc}"}


def _check_label_plan(
    plan_path: Path, output_dir: Path, case_id: str
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    details: dict[str, Any] = {"plan_path": str(plan_path), "present": plan_path.exists()}
    if not plan_path.exists():
        details["error"] = "label_plan.json absent"
        return checks, details
    try:
        plan = read_json(plan_path)
    except Exception as exc:
        details["error"] = f"invalid plan JSON: {exc}"
        return checks, details
    plan_case = str(plan.get("case_id", ""))
    checks.append(
        {
            "id": "plan.case_id",
            "passed": bool(plan_case) and (not case_id or plan_case == case_id),
            "detail": f"plan={plan_case!r}, input={case_id!r}",
        }
    )
    outputs = plan.get("outputs")
    if not isinstance(outputs, list) or not outputs:
        checks.append({"id": "plan.outputs", "passed": False, "detail": "outputs must be a non-empty list"})
        return checks, details
    details["outputs"] = []
    all_regions: list[str] = []
    for out in outputs:
        oid = str(out.get("output_id", ""))
        out_file = str(out.get("out_file", ""))
        language = str(out.get("language", "")).lower()
        regions = out.get("regions", [])
        entry_details: dict[str, Any] = {"output_id": oid, "out_file": out_file, "language": language, "regions": []}
        checks.append(
            {
                "id": f"plan.{oid}.identity",
                "passed": bool(oid and out_file and language not in {"", "read_from_raw_contract", "en|zh|bilingual"}),
                "detail": f"output_id={oid!r}, out_file={out_file!r}, language={language!r}",
            }
        )
        # Check declared out_file when it lives under the result output tree.
        try:
            rel = safe_relative(out_file)
            # /app/output/x and /app/output/... normalize; /input or work paths are not result paths.
            if not re.match(r"(?i)^(?:/input|/app/work|work/|/skills/)", out_file):
                candidate = output_dir / rel
                if not candidate.exists():
                    # Common plan path /app/output/sub/name -> safe_relative already strips.
                    checks.append(
                        {
                            "id": f"plan.{oid}.declared_file_exists",
                            "passed": False,
                            "detail": f"Declared output missing: {candidate}",
                        }
                    )
                else:
                    checks.append(
                        {
                            "id": f"plan.{oid}.declared_file_exists",
                            "passed": True,
                            "detail": str(candidate),
                        }
                    )
        except ValueError as exc:
            checks.append({"id": f"plan.{oid}.out_file_path", "passed": False, "detail": str(exc)})
        if not isinstance(regions, list) or not regions:
            checks.append(
                {"id": f"plan.{oid}.regions", "passed": False, "detail": "No target regions recorded."}
            )
            continue
        for region in regions:
            rid = str(region.get("id", ""))
            check_id = f"{oid}:{rid}"
            all_regions.append(check_id)
            expected = region.get("expected", "")
            lines_present = "lines" in region and region.get("lines") not in (None, [], "")
            if not expected and not lines_present:
                checks.append(
                    {"id": f"plan.{check_id}.expected", "passed": False, "detail": "Missing exact expected text."}
                )
                continue
            if expected and lines_present:
                raw_lines = region["lines"]
                if isinstance(raw_lines, str):
                    raw_lines = raw_lines.split("\n")
                actual = "\n".join(
                    str(item.get("text", "")) if isinstance(item, dict) else str(item)
                    for item in raw_lines
                )
                ok = semantic_equal(actual, str(expected))
                checks.append(
                    {
                        "id": f"plan.{check_id}.line_text",
                        "passed": ok,
                        "detail": "Rendered line plan preserves exact semantic text."
                        if ok
                        else f"Lines {actual!r} do not equal expected {expected!r}.",
                    }
                )
            if language == "bilingual":
                zh = region.get("expected_zh", "")
                en = region.get("expected_en", "")
                checks.append(
                    {
                        "id": f"plan.{check_id}.bilingual_pair",
                        "passed": bool(str(zh).strip() and str(en).strip()),
                        "detail": f"zh={zh!r}, en={en!r}",
                    }
                )
            entry_details["regions"].append(
                {
                    "id": rid,
                    "check_id": check_id,
                    "expected": expected,
                    "status": region.get("status", "pending"),
                }
            )
        details["outputs"].append(entry_details)
    checks.append(
        {
            "id": "plan.region_ids_unique",
            "passed": len(all_regions) == len(set(all_regions)) and all(all_regions),
            "detail": f"namespaced region ids={all_regions}",
        }
    )
    return checks, details


def _check_label_checks(
    checks_path: Path, planned_ids: Sequence[str] | None, case_id: str
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    details: dict[str, Any] = {"path": str(checks_path), "present": checks_path.exists()}
    if not checks_path.exists():
        checks.append(
            {
                "id": "label_checks.present",
                "passed": False,
                "detail": "No label_checks.json found in output directory.",
            }
        )
        return checks, details
    try:
        data = read_json(checks_path)
    except Exception as exc:
        checks.append({"id": "label_checks.json", "passed": False, "detail": str(exc)})
        return checks, details
    checks.append({"id": "label_checks.json", "passed": True, "detail": "valid JSON"})
    if isinstance(data, list):
        rows = data
        top_case = ""
    elif isinstance(data, dict):
        rows = data.get("checks") or data.get("labels") or data.get("records") or data.get("items")
        top_case = str(data.get("case_id", ""))
    else:
        rows = None
        top_case = ""
    if not isinstance(rows, list):
        checks.append(
            {
                "id": "label_checks.schema",
                "passed": False,
                "detail": "Expected a JSON list or an object with checks/labels/records/items list.",
            }
        )
        return checks, details
    checks.append(
        {
            "id": "label_checks.case_id",
            "passed": (not top_case) or (not case_id) or top_case == case_id,
            "detail": f"checks.case_id={top_case!r}, input={case_id!r}",
        }
    )
    ids: list[str] = []
    bad: list[str] = []
    uncertain: list[str] = []
    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            bad.append(f"row {idx} not object")
            continue
        rid = str(row.get("id") or row.get("label_id") or row.get("region_id") or "")
        ids.append(rid)
        status = str(row.get("status", "")).lower()
        expected = str(row.get("expected", row.get("target_text", "")))
        actual = str(row.get("actual", row.get("observed", row.get("rendered_text", ""))))
        if not rid or not expected or not actual:
            bad.append(f"row {idx} missing id/expected/actual")
            continue
        if status not in {"verified", "pass", "passed", "ok"}:
            uncertain.append(f"{rid}:{status or 'no-status'}")
        elif not semantic_equal(actual, expected):
            bad.append(f"{rid}: actual {actual!r} != expected {expected!r}")
    checks.append(
        {
            "id": "label_checks.rows",
            "passed": not bad,
            "detail": "all rows well formed and every verified text is character-exact" if not bad else "; ".join(bad),
        }
    )
    checks.append(
        {
            "id": "label_checks.all_verified",
            "passed": not uncertain and bool(rows),
            "detail": "all labels verified" if not uncertain else "not verified: " + ", ".join(uncertain),
        }
    )
    if planned_ids is not None:
        missing = sorted(set(planned_ids) - set(ids))
        extra = sorted(set(ids) - set(planned_ids))
        dupes = len(ids) != len(set(ids))
        checks.append(
            {
                "id": "label_checks.coverage",
                "passed": not missing and not extra and not dupes,
                "detail": f"missing={missing}, extra={extra}, duplicate_ids={dupes}",
            }
        )
    details.update({"n_rows": len(rows), "ids": ids, "uncertain": uncertain, "errors": bad})
    return checks, details


def cmd_audit(args: argparse.Namespace) -> int:
    input_dir = Path(args.input).resolve()
    output_dir = Path(args.output).resolve()
    work_dir = Path(args.work).resolve()
    report_path = Path(args.report).resolve() if args.report else work_dir / "audit_report.json"
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    case_path = input_dir / "case.json"
    case: Any = {}
    warnings: list[str] = []
    if case_path.exists():
        try:
            case = read_json(case_path)
        except Exception as exc:
            warnings.append(f"case.json parse error: {exc}")
    else:
        warnings.append("case.json not found; case_id cannot be cross-checked.")
    case_id = extract_case_id(case, "")
    required_outputs = extract_required_outputs(case)
    result_spec = extract_result_field_spec(case)
    required_fields = list(result_spec.get("required", []))
    if "case_id" not in required_fields:
        required_fields = ["case_id"] + required_fields
    checks: list[dict[str, Any]] = []

    # 1) Required files exist and are readable artifacts.
    file_details: list[dict[str, Any]] = []
    for raw_path in required_outputs:
        try:
            rel = safe_relative(raw_path)
        except ValueError as exc:
            checks.append({"id": f"artifact.{raw_path}", "passed": False, "detail": str(exc)})
            continue
        full = output_dir / rel
        ok, detail = _check_output_file(full)
        checks.append(
            {
                "id": f"artifact.{rel.as_posix()}",
                "passed": ok,
                "detail": detail,
            }
        )
        file_details.append({"contract_path": raw_path, "relative": rel.as_posix(), "exists": full.exists(), "detail": detail})
    if not required_outputs:
        warnings.append(
            "No explicit file paths detected from case.json; inspect output_contract manually. "
            "Audit still checks result.json and label_checks.json."
        )

    # 2) result.json
    result_path = output_dir / "result.json"
    result_data: Any = None
    if result_path.exists():
        try:
            result_data = read_json(result_path)
            checks.append({"id": "result.json", "passed": isinstance(result_data, dict), "detail": "valid JSON object" if isinstance(result_data, dict) else "top level is not an object"})
        except Exception as exc:
            checks.append({"id": "result.json", "passed": False, "detail": f"invalid JSON: {exc}"})
    else:
        checks.append({"id": "result.json", "passed": False, "detail": "missing at output/result.json"})
    if isinstance(result_data, dict):
        missing_fields = [field for field in required_fields if field not in result_data]
        checks.append(
            {
                "id": "result.required_fields",
                "passed": not missing_fields,
                "detail": f"present={required_fields}" if not missing_fields else f"missing={missing_fields}; detected required={required_fields}",
            }
        )
        result_case = str(result_data.get("case_id", ""))
        checks.append(
            {
                "id": "result.case_id",
                "passed": bool(case_id) and result_case == case_id,
                "detail": f"result.case_id={result_case!r}, input={case_id!r}",
            }
        )
        checks.append(
            {
                "id": "result.label_check_reference",
                "passed": any(
                    k in result_data
                    for k in (
                        "label_checks",
                        "label_check",
                        "label_check_file",
                        "label_verification",
                        "label_checks_file",
                    )
                ),
                "detail": "label-check reference/field present"
                if any(k in result_data for k in ("label_checks", "label_check", "label_check_file", "label_verification", "label_checks_file"))
                else "No label-check reference in result.json (recommended field: label_check_file).",
            }
        )
    else:
        checks.append({"id": "result.required_fields", "passed": False, "detail": "result.json not an object"})
        checks.append({"id": "result.case_id", "passed": False, "detail": "result.json unavailable"})
        checks.append({"id": "result.label_check_reference", "passed": False, "detail": "result.json unavailable"})

    # 3) At least one real visual output.
    visual_files = [
        p
        for p in output_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in (IMAGE_SUFFIXES | VECTOR_SUFFIXES | {".pdf"})
    ]
    checks.append(
        {
            "id": "visual_outputs_present",
            "passed": bool(visual_files),
            "detail": ", ".join(p.relative_to(output_dir).as_posix() for p in visual_files[:20])
            if visual_files
            else "No image/SVG/PDF outputs found under output directory.",
        }
    )

    # 4) Plan completeness and label verification.
    plan_path = work_dir / "label_plan.json"
    plan_checks, plan_details = _check_label_plan(plan_path, output_dir, case_id)
    checks.extend(plan_checks)
    planned_ids: list[str] = []
    for out in plan_details.get("outputs", []) if isinstance(plan_details.get("outputs"), list) else []:
        planned_ids += [str(r.get("check_id") or f"{out.get('output_id')}:{r.get('id')}") for r in out.get("regions", [])]
    label_checks_path = output_dir / "label_checks.json"
    label_checks, label_details = _check_label_checks(
        label_checks_path, planned_ids if planned_ids else None, case_id
    )
    checks.extend(label_checks)

    # 5) Preservation diagnostics for each raster output declared in plan.
    preservation: list[dict[str, Any]] = []
    if plan_path.exists():
        try:
            plan = read_json(plan_path)
            for out in plan.get("outputs", []):
                oid = str(out.get("output_id", ""))
                source_raw = str(out.get("source_image", ""))
                out_raw = str(out.get("out_file", ""))
                # Resolve source relative to input dir; absolute /input maps there.
                src_candidates = [Path(source_raw)]
                if source_raw.startswith("/input/"):
                    src_candidates.append(input_dir / source_raw[len("/input/") :])
                elif source_raw and not Path(source_raw).is_absolute():
                    src_candidates += [input_dir / source_raw, input_dir / ".." / source_raw]
                src = next((p for p in src_candidates if p.exists()), None)
                out_candidates = [Path(out_raw)]
                if out_raw.startswith("/app/output/"):
                    out_candidates.append(output_dir / out_raw[len("/app/output/") :])
                elif out_raw and not Path(out_raw).is_absolute():
                    out_candidates += [output_dir / out_raw]
                out_file = next((p for p in out_candidates if p.exists()), None)
                if src is None or out_file is None:
                    preservation.append(
                        {"output_id": oid, "available": False, "reason": f"source or output not found: source={source_raw!r}, out={out_raw!r}"}
                    )
                    continue
                metrics = _diff_audit(src, out_file, out.get("regions", []))
                metrics.update({"output_id": oid, "source": str(src), "output": str(out_file)})
                if metrics.get("available") and metrics.get("same_canvas"):
                    outside = metrics["outside_target_boxes"]
                    threshold = float(out.get("max_outside_change_fraction", 0.02))
                    changed = outside["changed_fraction"] > threshold
                    if changed:
                        warnings.append(
                            f"{oid}: {outside['changed_fraction']:.4%} pixels changed outside declared target boxes (threshold {threshold:.2%}). Inspect for collateral edits."
                        )
                    metrics["outside_threshold"] = threshold
                    metrics["outside_within_threshold"] = not changed
                elif metrics.get("available") and not metrics.get("same_canvas"):
                    warnings.append(
                        f"{oid}: output canvas {metrics.get('output_size')} differs from source {metrics.get('source_size')}; inspect scaling/cropping for collateral changes."
                    )
                preservation.append(metrics)
        except Exception as exc:
            warnings.append(f"Preservation audit could not run: {type(exc).__name__}: {exc}")

    hard_checks = [
        c
        for c in checks
        if c["id"].startswith(
            (
                "artifact.",
                "result.",
                "visual_outputs_present",
                "plan.",
                "label_checks.",
            )
        )
    ]
    ok = all(bool(c["passed"]) for c in hard_checks)
    report = {
        "schema_version": SCHEMA_AUDIT,
        "ok": ok,
        "environment": {"python": sys.version.split()[0], "pillow": _version_note()},
        "input_dir": str(input_dir),
        "output_dir": str(output_dir),
        "work_dir": str(work_dir),
        "case_id": case_id,
        "detected_contract": {
            "required_outputs": required_outputs,
            "result_required_fields": required_fields,
            "result_properties": result_spec.get("properties", {}),
            "note": "Auto-detected reading aid; raw case.json/task.md remain authoritative.",
        },
        "files": file_details,
        "visual_outputs": [p.relative_to(output_dir).as_posix() for p in visual_files],
        "plan": plan_details,
        "label_checks": label_details,
        "preservation_diagnostics": preservation,
        "checks": checks,
        "warnings": warnings,
        "limits": [
            "This audit checks structure, declared text consistency, file readability, and raster difference outside declared boxes when Pillow is available.",
            "It does not OCR the final pixels and does not judge semantic adequacy, typography beauty, scientific truth, or whether the image tool was called. Perform the required visual inspection and record actual tool use.",
        ],
    }
    write_json(report_path, report)
    for check in checks:
        print(f"[{'PASS' if check['passed'] else 'FAIL'}] {check['id']}: {check['detail']}")
    for warning in warnings:
        print(f"[WARN] {warning}")
    print(f"ok={ok} report={report_path}")
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="G04 scientific figure text correction and bilingual typesetting toolkit"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("brief", help="Inventory /input and write case_brief.md + input_inventory.json")
    p.add_argument("--input", default="/input")
    p.add_argument("--work", default="/app/work")
    p.set_defaults(func=cmd_brief)

    p = sub.add_parser("init-plan", help="Create an empty label_plan.json scaffold")
    p.add_argument("--input", default="/input")
    p.add_argument("--work", default="/app/work")
    p.add_argument("--case-id", default=None)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init_plan)

    p = sub.add_parser("wrap", help="Suggest balanced, unit-safe line breaks")
    p.add_argument("--text", default=None, help="Text to wrap; reads stdin when omitted")
    p.add_argument("--max-units", type=int, default=28)
    p.add_argument("--max-lines", type=int, default=None)
    p.set_defaults(func=cmd_wrap)

    p = sub.add_parser("grid", help="Write a diagnostic coordinate-grid copy of a raster image")
    p.add_argument("--image", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--step", type=int, default=100)
    p.set_defaults(func=cmd_grid)

    p = sub.add_parser("render", help="Deterministically erase boxes and render exact label lines")
    p.add_argument("--plan", default=None, help="label_plan.json")
    p.add_argument("--output-id", default=None)
    p.add_argument("--regions", default=None, help="Standalone regions JSON when --plan is omitted")
    p.add_argument("--base", required=True, help="Source or model-inpainted raster with old text removed")
    p.add_argument("--out", required=True, help="Final raster path")
    p.add_argument("--report", default=None, help="Optional render report JSON path")
    p.add_argument("--font-size", type=int, default=None, help="Fallback requested font size")
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("audit", help="Audit output contract, label consistency, and raster preservation")
    p.add_argument("--input", default="/input")
    p.add_argument("--output", default="/app/output")
    p.add_argument("--work", default="/app/work")
    p.add_argument("--report", default=None)
    p.set_defaults(func=cmd_audit)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "render" and not args.plan and not args.regions:
        parser.error("render requires either --plan with --output-id or --regions")
    if args.command == "render" and args.plan and not args.output_id:
        parser.error("--plan requires --output-id")
    try:
        return int(args.func(args))
    except (ValueError, FileNotFoundError, RuntimeError, KeyError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
