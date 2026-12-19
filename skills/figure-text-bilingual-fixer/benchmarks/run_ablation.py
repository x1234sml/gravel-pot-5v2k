#!/usr/bin/env python3
"""10-probe adversarial ablation suite for figure-text-bilingual-fixer v7.2.0 (G04)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile

SKILL_ROOT = pathlib.Path(__file__).resolve().parents[1]
GUARD = SKILL_ROOT / "scripts" / "label_fix_guard.py"

try:
    from PIL import Image, ImageDraw
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


def _make_png(path: pathlib.Path, blank: bool = False) -> None:
    if HAS_PIL:
        im = Image.new("RGB", (260, 160), (255, 255, 255))
        if not blank:
            d = ImageDraw.Draw(im)
            d.rectangle([20, 20, 100, 70], fill=(20, 80, 160))
            d.line([(20, 130), (240, 40)], fill=(190, 40, 40), width=3)
        im.save(path)
    else:
        path.write_bytes(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
        )


def _audit(inp: pathlib.Path, out: pathlib.Path, work: pathlib.Path) -> int:
    return subprocess.run(
        [sys.executable, "-B", str(GUARD), "audit", "--input", str(inp), "--output", str(out), "--work", str(work)],
        capture_output=True, text=True, check=False,
    ).returncode


def main() -> int:
    probes: list[tuple[str, bool]] = []
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        inp, work, out = root / "in", root / "work", root / "out"
        inp.mkdir(); work.mkdir(); out.mkdir()
        _make_png(inp / "original.png")
        _make_png(out / "figure.png")
        (inp / "case.json").write_text(json.dumps({
            "case_id": "G04-ABL",
            "target_language": "en",
            "labels": [{"label_id": "L01", "source_text": "Temp", "target_text": "Temperature (25 °C, p < 0.05, n = 6)"}],
            "output_contract": {
                "properties": {
                    "case_id": {"type": "string"},
                    "status": {"type": "string", "enum": ["completed", "partial", "needs_review"]},
                    "figure": {"type": "string"},
                    "label_checks": {"type": "array"},
                },
                "required": ["case_id", "status", "figure", "label_checks"],
            },
        }), encoding="utf-8")

        def _write_res(obj: dict) -> None:
            (out / "result.json").write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")

        good = {
            "case_id": "G04-ABL",
            "status": "completed",
            "figure": "figure.png",
            "label_checks": [{
                "label_id": "L01", "source_text": "Temp",
                "expected_text": "Temperature (25 °C, p < 0.05, n = 6)",
                "actual_text": "Temperature (25 °C, p < 0.05, n = 6)",
                "language": "en", "status": "passed",
            }],
        }
        _write_res(good)
        assert _audit(inp, out, work) == 0, "clean control failed"

        # P1: Missing image file blocked
        p1 = dict(good, figure="nonexistent.png")
        _write_res(p1)
        probes.append(("P1_missing_figure_blocked", _audit(inp, out, work) == 1))

        # P2: Chinese text leaked in en mode blocked
        p2 = json.loads(json.dumps(good))
        p2["label_checks"][0]["actual_text"] = "温度 (25 °C, p < 0.05, n = 6)"
        _write_res(p2)
        probes.append(("P2_wrong_language_blocked", _audit(inp, out, work) == 1))

        # P3: Dropped scientific qualifier (p < 0.05) blocked
        p3 = json.loads(json.dumps(good))
        p3["label_checks"][0]["actual_text"] = "Temperature (25 °C, n = 6)"
        _write_res(p3)
        probes.append(("P3_dropped_qualifier_blocked", _audit(inp, out, work) == 1))

        # P4: Unit corruption (°C dropped) blocked
        p4 = json.loads(json.dumps(good))
        p4["label_checks"][0]["actual_text"] = "Temperature (25 C, p < 0.05, n = 6)"
        _write_res(p4)
        probes.append(("P4_lost_unit_symbol_blocked", _audit(inp, out, work) == 1))

        # P5: Dishonest completed status with failed check blocked
        p5 = json.loads(json.dumps(good))
        p5["label_checks"][0]["status"] = "failed"
        _write_res(p5)
        probes.append(("P5_dishonest_completed_blocked", _audit(inp, out, work) == 1))

        # P6: Empty actual_text under passed blocked
        p6 = json.loads(json.dumps(good))
        p6["label_checks"][0]["actual_text"] = ""
        _write_res(p6)
        probes.append(("P6_empty_actual_text_blocked", _audit(inp, out, work) == 1))

        # P7: Schema meta-key pollution blocked
        p7 = dict(good, properties={"leak": 1})
        _write_res(p7)
        probes.append(("P7_schema_meta_leak_blocked", _audit(inp, out, work) == 1))

        # P8: Invalid status enum blocked
        p8 = dict(good, status="ok_done")
        _write_res(p8)
        probes.append(("P8_invalid_status_enum_blocked", _audit(inp, out, work) == 1))

        # P9: Omitted label task blocked
        p9 = dict(good, label_checks=[])
        _write_res(p9)
        probes.append(("P9_omitted_label_checks_blocked", _audit(inp, out, work) == 1))

        # P10: Honest needs_review with uncertainty passes cleanly without deadlock
        p10 = {
            "case_id": "G04-ABL",
            "status": "needs_review",
            "figure": None,
            "label_checks": [{
                "label_id": "L01", "source_text": "Temp",
                "expected_text": "Temperature (25 °C, p < 0.05, n = 6)",
                "actual_text": "", "language": "en", "status": "needs_review",
            }],
            "uncertainty": "No image edit tool mounted in sandbox.",
        }
        _write_res(p10)
        probes.append(("P10_honest_needs_review_passes", _audit(inp, out, work) == 0))

    passed = sum(1 for _, ok in probes if ok)
    for name, ok in probes:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    print(f"ABLATION SUMMARY: {passed}/{len(probes)}")
    return 0 if passed == len(probes) else 1


if __name__ == "__main__":
    sys.exit(main())
