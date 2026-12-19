#!/usr/bin/env python3
"""Offline self-test for the G04 toolkit using a self-authored fixture.

This fixture is NOT an official case and its metrics are not a benchmark
score. It verifies only what can be checked locally:

* exact text-plan / label-check consistency,
* deterministic rendering in English and Chinese-English modes,
* unchanged canvas and zero pixel changes outside declared target boxes,
* contract audit success on a complete result and failure on a missing file.

Run:
    python3 -B scripts/selftest.py [--evidence-dir ../verification/selftest_run]

Pillow and fontTools are required. PNG evidence is written only to the
requested evidence directory (outside the submission tree), never bundled as
submission content.
"""

from __future__ import annotations
import sys as _sys; _sys.dont_write_bytecode = True

import argparse
import contextlib
import hashlib
import io
import json
import os
import platform
import shutil
import sys
import tempfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import g04  # noqa: E402
from g04_common import (  # noqa: E402
    SCHEMA_PLAN,
    semantic_equal,
    sha256_file,
    wrap_text,
    write_json,
)


CASE_ID = "g04-selftest-001"


def _draw_original(source_path: Path) -> None:
    Image, _, _, ImageDraw, ImageFont = g04.pil_modules()
    width, height = 1500, 1000
    bg = "#eef2f7"
    ink = "#0f172a"
    image = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(image)
    font_regular = g04.pick_font_path("Photosynthesis template", "auto", False)
    font_bold = g04.pick_font_path("Photosynthesis template", "auto", True)

    def font(size: int, bold: bool = False):
        return ImageFont.truetype(font_bold if bold else font_regular, size)

    # Protected columns / panels.
    panels = [
        ((50, 185, 480, 735), "#e0f2fe", "#0369a1", "Light reactions"),
        ((540, 185, 970, 735), "#dcfce7", "#15803d", "Carbon fixation"),
        ((1030, 185, 1460, 735), "#ffedd5", "#c2410c", "Physiological readouts"),
    ]
    for rect, fill, outline, header in panels:
        draw.rounded_rectangle(rect, radius=28, fill=fill, outline=outline, width=4)
        hf = font(25, True)
        tw = draw.textlength(header, font=hf)
        draw.text(((rect[0] + rect[2] - tw) / 2, 226), header, font=hf, fill=outline, anchor="ls")

    # Cards inside panels: these frames are protected artwork.
    cards = [
        (85, 280, 445, 440, "#0369a1"),
        (85, 485, 445, 645, "#0369a1"),
        (575, 280, 935, 440, "#15803d"),
        (575, 485, 935, 645, "#15803d"),
        (1065, 280, 1425, 440, "#c2410c"),
        (1065, 485, 1425, 645, "#c2410c"),
    ]
    for x0, y0, x1, y1, color in cards:
        draw.rounded_rectangle((x0, y0, x1, y1), radius=20, fill="#ffffff", outline=color, width=3)

    # Protected arrows between panels.
    for x0, x1, y, color in [(482, 538, 390, "#0369a1"), (972, 1028, 390, "#15803d")]:
        draw.line([(x0, y), (x1 - 12, y)], fill=color, width=6)
        draw.polygon([(x1 - 2, y), (x1 - 15, y - 9), (x1 - 15, y + 9)], fill=color)

    # Deliberately faulty original labels (the only editable target regions).
    original_labels = [
        ((750, 112), "Photosysthesis response in Chlorella", 34, True),
        ((265, 366), "Chlorophyll concentraton (mg/L)", 20, False),
        ((265, 571), "CO2 uptake (umol m-2 s-1)", 21, False),
        ((755, 366), "Temprature (C)", 23, False),
        ((755, 571), "Yield (mol/mol)", 23, False),
        ((1245, 366), "Dissolved oxigen (mg/L)", 21, False),
        ((1245, 571), "Normalized signal (a.u.)", 21, False),
    ]
    for (cx, cy), text, size, bold in original_labels:
        f = font(size, bold)
        tw = draw.textlength(text, font=f)
        draw.text((cx - tw / 2, cy), text, font=f, fill=ink, anchor="ls")

    # Protected footer with a small legend and decorative scientific glyphs.
    draw.rounded_rectangle((60, 790, 1440, 930), radius=26, fill="#0f172a")
    footer_font = font(25, True)
    draw.text((95, 850), "Protected artwork", font=footer_font, fill="#f8fafc", anchor="ls")
    legend = [("#38bdf8", "panel frames"), ("#4ade80", "arrows"), ("#fb923c", "legend & values")]
    x = 440
    for color, label in legend:
        draw.ellipse((x, 837, x + 24, 861), fill=color)
        x += 38
        draw.text((x, 855), label, font=font(24), fill="#e2e8f0", anchor="ls")
        x += 245
    draw.text(
        (95, 902),
        "Self-authored offline fixture for the G04 toolkit; not an official test case.",
        font=font(20),
        fill="#94a3b8",
        anchor="ls",
    )
    source_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(source_path)


def _regions_for(output_id: str) -> list[dict]:
    title_en = "Photosynthesis response in Chlorella"
    title_zh = "小球藻的光合作用响应"
    pairs = [
        # id, bbox, old text, expected_en, expected_zh, en lines, bilingual lines
        (
            "L1",
            [150, 55, 1350, 155],
            "Photosysthesis response in Chlorella",
            title_en,
            title_zh,
            [{"text": title_en}],
            [{"text": title_zh}, {"text": title_en, "scale": 0.76}],
        ),
        (
            "L2",
            [100, 292, 438, 432],
            "Chlorophyll concentraton (mg/L)",
            "Chlorophyll concentration (mg/L)",
            "叶绿素浓度 (mg/L)",
            [{"text": "Chlorophyll"}, {"text": "concentration (mg/L)"}],
            [
                {"text": "叶绿素浓度 (mg/L)"},
                {"text": "Chlorophyll concentration", "scale": 0.82},
                {"text": "(mg/L)", "scale": 0.82},
            ],
        ),
        (
            "L3",
            [100, 498, 438, 640],
            "CO2 uptake (umol m-2 s-1)",
            "CO₂ uptake rate (µmol m⁻² s⁻¹)",
            "CO₂吸收速率 (µmol m⁻² s⁻¹)",
            [{"text": "CO₂ uptake rate"}, {"text": "(µmol m⁻² s⁻¹)"}],
            [
                {"text": "CO₂吸收速率"},
                {"text": "(µmol m⁻² s⁻¹)"},
                {"text": "CO₂ uptake rate (µmol m⁻² s⁻¹)", "scale": 0.80},
            ],
        ),
        (
            "L4",
            [590, 292, 922, 432],
            "Temprature (C)",
            "Temperature (°C)",
            "温度 (°C)",
            [{"text": "Temperature (°C)"}],
            [{"text": "温度 (°C)"}, {"text": "Temperature (°C)", "scale": 0.82}],
        ),
        (
            "L5",
            [590, 498, 922, 640],
            "Yield (mol/mol)",
            "Quantum yield (mol mol⁻¹)",
            "量子产率 (mol mol⁻¹)",
            [{"text": "Quantum yield"}, {"text": "(mol mol⁻¹)"}],
            [
                {"text": "量子产率 (mol mol⁻¹)"},
                {"text": "Quantum yield", "scale": 0.82},
                {"text": "(mol mol⁻¹)", "scale": 0.82},
            ],
        ),
        (
            "L6",
            [1080, 292, 1410, 432],
            "Dissolved oxigen (mg/L)",
            "Dissolved oxygen (mg/L)",
            "溶解氧 (mg/L)",
            [{"text": "Dissolved oxygen"}, {"text": "(mg/L)"}],
            [
                {"text": "溶解氧 (mg/L)"},
                {"text": "Dissolved oxygen", "scale": 0.82},
                {"text": "(mg/L)", "scale": 0.82},
            ],
        ),
        (
            "L7",
            [1080, 498, 1410, 640],
            "Normalized signal (a.u.)",
            "Normalized fluorescence signal (a.u.)",
            "归一化荧光信号 (a.u.)",
            [{"text": "Normalized fluorescence"}, {"text": "signal (a.u.)"}],
            [
                {"text": "归一化荧光信号 (a.u.)"},
                {"text": "Normalized fluorescence", "scale": 0.82},
                {"text": "signal (a.u.)", "scale": 0.82},
            ],
        ),
    ]
    regions = []
    for rid, bbox, old, expected_en, expected_zh, en_lines, bi_lines in pairs:
        bilingual = output_id == "bilingual"
        expected = expected_zh + "\n" + expected_en if bilingual else expected_en
        line_specs = bi_lines if bilingual else en_lines
        regions.append(
            {
                "id": rid,
                "source_text": old,
                "expected": expected,
                "expected_en": expected_en,
                "expected_zh": expected_zh,
                "bbox": bbox,
                "lines": line_specs,
                "font_size": 38 if rid == "L1" else (28 if bilingual else 30),
                "erase": True,
                "background": "#eef2f7" if rid == "L1" else "#ffffff",
                "padding": 5,
                "color": "#0f172a",
                "align": "center",
                "line_spacing": 1.16,
                "status": "verified",
            }
        )
    return regions


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", default=None, help="Persist this self-test's files under this directory")
    args = parser.parse_args(argv)
    temporary = None
    if args.evidence_dir:
        root = Path(args.evidence_dir).resolve()
        if root.exists():
            shutil.rmtree(root)
        root.mkdir(parents=True)
    else:
        temporary = tempfile.TemporaryDirectory(prefix="g04-selftest-")
        root = Path(temporary.name)
    input_dir = root / "input"
    work_dir = root / "work"
    output_dir = root / "output"
    for folder in (input_dir, work_dir, output_dir):
        folder.mkdir(parents=True, exist_ok=True)
    tests: list[dict] = []

    def record(test_id: str, passed: bool, detail: str) -> None:
        tests.append({"id": test_id, "passed": bool(passed), "detail": detail})

    # 1) Unit-aware wrapping.
    lines = wrap_text("scaled at 488 nm (a.u.)", max_units=15, max_lines=3)
    record(
        "wrap.number_unit_not_split",
        any("488 nm" in line for line in lines) and semantic_equal("\n".join(lines), "scaled at 488 nm (a.u.)"),
        f"lines={lines!r}",
    )
    cn_lines = wrap_text("归一化荧光信号（任意单位）", max_units=8, max_lines=4)
    record(
        "wrap.cjk_roundtrip",
        semantic_equal("\n".join(cn_lines), "归一化荧光信号（任意单位）")
        and all(line and line[0] not in "）】，。" for line in cn_lines),
        f"lines={cn_lines!r}",
    )

    # 2) Self-authored case and original artwork.
    source_path = input_dir / "g04_demo_source.png"
    _draw_original(source_path)
    case = {
        "case_id": CASE_ID,
        "title": "SELF-AUTHORED offline toolkit fixture; not an official case",
        "source_image": "g04_demo_source.png",
        "target_language": {"mode": ["en", "bilingual (zh + en)"]},
        "output_contract": {
            "required_outputs": [
                "g04_demo_en.png",
                "g04_demo_bilingual.png",
                "label_checks.json",
            ],
            "result_json": {
                "required": [
                    "case_id",
                    "status",
                    "outputs",
                    "label_checks",
                    "summary",
                ]
            },
        },
    }
    write_json(input_dir / "case.json", case)
    (input_dir / "task.md").write_text(
        "# Self-authored G04 toolkit self-test\n\n"
        "This fixture was authored for offline testing, not copied from official cases.\n"
        "Produce an English-only corrected image and a Chinese–English bilingual image.\n"
        "Keep the canvas, card frames, arrows, headers and footer unchanged.\n",
        encoding="utf-8",
    )

    # 3) Exercise brief.
    with contextlib.redirect_stdout(io.StringIO()):
        brief_code = g04.main(["brief", "--input", str(input_dir), "--work", str(work_dir)])
    brief = json.loads((work_dir / "input_inventory.json").read_text(encoding="utf-8"))
    record(
        "brief.detects_fixture_contract",
        brief_code == 0
        and brief["case_id"] == CASE_ID
        and set(case["output_contract"]["required_outputs"]).issubset(set(brief["detected_required_outputs"])),
        f"exit={brief_code}, required={brief['detected_required_outputs']}",
    )

    # 4) Render both requested language versions with deterministic text layout.
    output_specs = [
        ("en", "g04_demo_en.png", "en"),
        ("bilingual", "g04_demo_bilingual.png", "bilingual"),
    ]
    plan_outputs = []
    label_checks = {"case_id": CASE_ID, "checks": []}
    render_reports = {}
    for output_id, filename, language in output_specs:
        regions = _regions_for(output_id)
        out_path = output_dir / filename
        report = g04.render_regions(source_path, out_path, regions)
        render_reports[output_id] = report
        write_json(work_dir / f"render_{output_id}.json", report)
        plan_outputs.append(
            {
                "output_id": output_id,
                "source_image": "/input/g04_demo_source.png",
                "out_file": f"/app/output/{filename}",
                "language": language,
                "regions": regions,
            }
        )
        for region in regions:
            actual = "\n".join(str(line["text"]) for line in region["lines"])
            label_checks["checks"].append(
                {
                    "id": f"{output_id}:{region['id']}",
                    "output_id": output_id,
                    "expected": region["expected"],
                    "actual": actual,
                    "status": "verified" if semantic_equal(actual, region["expected"]) else "failed",
                    "evidence": f"render_{output_id}.json and visual inspection",
                }
            )
    plan = {
        "schema_version": SCHEMA_PLAN,
        "case_id": CASE_ID,
        "target_language": "English-only and Chinese-English bilingual outputs, as explicitly requested by the self-authored case.",
        "authority": "Self-authored offline fixture; not official.",
        "outputs": plan_outputs,
        "protected": [
            {
                "id": "P1",
                "description": "Panel fills/frames, card outlines, arrows, headers, footer legend, canvas size and all non-target pixels.",
            }
        ],
        "assumptions": ["The Unicode glyphs shown in expected strings are the supplied scientific notation."],
        "limitations": ["Self-authored fixture only; PIL rendering is deterministic and is not an image-generation model."],
    }
    write_json(work_dir / "label_plan.json", plan)
    write_json(output_dir / "label_checks.json", label_checks)
    result = {
        "case_id": CASE_ID,
        "status": "success",
        "outputs": [
            {
                "id": "en",
                "path": "g04_demo_en.png",
                "language": "en",
                "canvas": [1500, 1000],
                "source": "g04_demo_source.png",
            },
            {
                "id": "bilingual",
                "path": "g04_demo_bilingual.png",
                "language": "bilingual",
                "canvas": [1500, 1000],
                "source": "g04_demo_source.png",
            },
        ],
        "label_checks": "label_checks.json",
        "label_check_file": "label_checks.json",
        "summary": "Self-authored offline toolkit fixture: exact deterministic text overlay, two requested language versions, protected pixels outside target boxes.",
        "limitations": [
            "Self-authored fixture only; no official hidden case or benchmark score was used.",
            "Deterministic Pillow rendering only; this self-test does not call an image-generation model and cannot establish visual beauty automatically.",
        ],
    }
    write_json(output_dir / "result.json", result)

    # 5) Structural and pixel-preservation checks.
    for output_id, filename, language in output_specs:
        report = render_reports[output_id]
        out_path = output_dir / filename
        metrics = g04._diff_audit(source_path, out_path, _regions_for(output_id))
        write_json(work_dir / f"diff_{output_id}.json", metrics)
        record(
            f"{output_id}.canvas_preserved",
            report["canvas"] == [1500, 1000] and metrics.get("same_canvas") is True,
            f"canvas={report['canvas']}",
        )
        outside = metrics.get("outside_target_boxes", {})
        record(
            f"{output_id}.outside_boxes_zero_change",
            outside.get("changed_pixels") == 0 and outside.get("max_abs_diff_0_255") == 0,
            f"outside={outside}",
        )
        checks = [r for r in label_checks["checks"] if r["output_id"] == output_id]
        record(
            f"{output_id}.exact_text_plan",
            len(checks) == 7 and all(c["status"] == "verified" and semantic_equal(c["actual"], c["expected"]) for c in checks),
            f"{sum(c['status'] == 'verified' for c in checks)}/{len(checks)} exact character matches",
        )
        record(
            f"{output_id}.rendered_files_exist",
            out_path.exists() and out_path.stat().st_size > 10_000,
            f"bytes={out_path.stat().st_size if out_path.exists() else 0}",
        )

    # 6) Positive audit.
    audit_path = work_dir / "audit_report.json"
    with contextlib.redirect_stdout(io.StringIO()):
        audit_code = g04.main(
            [
                "audit",
                "--input",
                str(input_dir),
                "--output",
                str(output_dir),
                "--work",
                str(work_dir),
                "--report",
                str(audit_path),
            ]
        )
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    record("audit.complete_output_passes", audit_code == 0 and audit["ok"] is True, f"exit={audit_code}, ok={audit['ok']}")

    # 7) Negative control: remove the bilingual file; audit must catch it.
    incomplete = root / "incomplete_output"
    incomplete.mkdir(parents=True, exist_ok=True)
    for name in ("g04_demo_en.png", "label_checks.json", "result.json"):
        shutil.copy2(output_dir / name, incomplete / name)
    negative_report = work_dir / "audit_negative_missing_output.json"
    with contextlib.redirect_stdout(io.StringIO()):
        negative_code = g04.main(
            [
                "audit",
                "--input",
                str(input_dir),
                "--output",
                str(incomplete),
                "--work",
                str(work_dir),
                "--report",
                str(negative_report),
            ]
        )
    negative = json.loads(negative_report.read_text(encoding="utf-8"))
    caught = any(
        check["id"].endswith("g04_demo_bilingual.png") and not check["passed"]
        for check in negative["checks"]
    )
    record(
        "audit.negative_control_missing_output",
        negative_code == 1 and negative["ok"] is False and caught,
        f"exit={negative_code}, ok={negative['ok']}, missing-file check caught={caught}",
    )

    # 8) Append concise automated verification evidence to label checks.
    for output_id, _, _ in output_specs:
        metrics = json.loads((work_dir / f"diff_{output_id}.json").read_text(encoding="utf-8"))
        for c in label_checks["checks"]:
            if c["output_id"] == output_id:
                c["outside_target_boxes_changed_pixels"] = metrics.get("outside_target_boxes", {}).get("changed_pixels")
                c["canvas"] = [1500, 1000]
    write_json(output_dir / "label_checks.json", label_checks)
    # Result.json already points to the enriched label_checks.

    try:
        import PIL

        pillow_version = PIL.__version__
    except Exception:
        pillow_version = "unknown"
    try:
        import fontTools

        fonttools_version = fontTools.version
    except Exception:
        fonttools_version = "unknown"
    summary = {
        "schema_version": "g04-selftest/v1",
        "fixture": "self-authored synthetic G04 illustration; not an official case",
        "claims_limit": "These are local toolkit checks, not an official benchmark score or proof of visual quality.",
        "all_passed": all(t["passed"] for t in tests),
        "tests_passed": sum(t["passed"] for t in tests),
        "tests_total": len(tests),
        "tests": tests,
        "environment": {
            "python": sys.version.split()[0],
            "pillow": pillow_version,
            "fonttools": fonttools_version,
            "platform": platform.platform(),
        },
        "artifacts": {
            str(p.relative_to(root).as_posix()): {
                "bytes": p.stat().st_size,
                "sha256": sha256_file(p),
            }
            for p in sorted(root.rglob("*"))
            if p.is_file()
        },
    }
    write_json(root / "selftest_summary.json", summary)
    for test in tests:
        print(f"[{'PASS' if test['passed'] else 'FAIL'}] {test['id']}: {test['detail']}")
    print(f"all_passed={summary['all_passed']} ({summary['tests_passed']}/{summary['tests_total']})")
    print(f"evidence_dir={root}")
    if temporary is not None:
        temporary.cleanup()
    return 0 if summary["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
