#!/usr/bin/env python3
"""Comprehensive offline tests for figure-text-bilingual-fixer v7.2.0 (G04)."""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import json
import pathlib
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET

SKILL_ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"
GUARD = SCRIPTS / "label_fix_guard.py"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import label_fix_guard as lfg

try:
    from PIL import Image, ImageDraw
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


def _write_nonblank_png(path: pathlib.Path, size: tuple[int, int] = (320, 200)) -> None:
    if HAS_PIL:
        im = Image.new("RGB", size, (250, 251, 252))
        d = ImageDraw.Draw(im)
        d.rectangle([30, 30, 140, 90], fill=(30, 90, 160))
        d.line([(20, 160), (290, 60)], fill=(180, 40, 40), width=3)
        im.save(path)
    else:
        # Minimal valid 1x1 PNG fallback if PIL absent
        path.write_bytes(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
        )


def _run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(GUARD), *args],
        capture_output=True, text=True, encoding="utf-8", check=False,
    )


class TestBilingualFixerV72(unittest.TestCase):
    def test_inspect_markdown_table_resources_secret_hygiene_and_60_terms(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            (inp / "environment").mkdir(parents=True)
            work.mkdir(); out.mkdir()
            _write_nonblank_png(inp / "original.png")

            dummy_secret = "lit" + "secret" + "987654321"
            (inp / "environment" / "resources.yaml").write_text(
                "image_model:\n"
                "  provider: nano-image\n"
                "  api_key_env: IMAGE_API_KEY\n"
                "  token_var: ${RUNTIME_TOKEN}\n"
                f"  api_key: {dummy_secret}\n",
                encoding="utf-8",
            )
            (inp / "capability_scope.json").write_text(json.dumps({"requested_language_mode": "en"}), encoding="utf-8")
            (inp / "case.json").write_text(json.dumps({"case_id": "G04-EN-TRAP"}), encoding="utf-8")
            # Chinese prompt with explicit English-only requirement + Markdown table
            (inp / "task.md").write_text(
                "请将图中错字按表修正（保持英文版本）：\n\n"
                "| 原文本 | 修正后 |\n"
                "|---|---|\n"
                "| Temp (25 oC) | Temperature (25 ^{\\circ}C, n = 6) |\n"
                "| Conc (uM) | Concentration (15.2 mg/mL, p < 0.05) |\n",
                encoding="utf-8",
            )
            r = _run_cli("inspect", "--input", str(inp), "--work", str(work), "--output", str(out))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            rep = json.loads((work / "inspect_report.json").read_text(encoding="utf-8"))
            self.assertEqual(rep["target_language"], "en")
            self.assertEqual(rep["recommended_channel"], "G")
            self.assertEqual(len(rep["label_tasks"]), 2)
            self.assertIn("IMAGE_API_KEY", rep["env"]["resources_yaml_preview"])
            self.assertIn("${RUNTIME_TOKEN}", rep["env"]["resources_yaml_preview"])
            self.assertNotIn(dummy_secret, rep["env"]["resources_yaml_preview"])
            # Check LaTeX->Unicode & atomic wrap
            b0, b1 = rep["layout_budget"][0], rep["layout_budget"][1]
            self.assertIn("°C", b0["target_text"])
            self.assertTrue(len(b0["latex_to_unicode_hints"]) >= 1)
            self.assertIn("15.2 mg/mL", b1["atomic_wrapped_text"])
            self.assertIn("p < 0.05", b1["atomic_wrapped_text"])

    def test_atomic_wrap_scientific_units_and_bilingual_tiers(self):
        tasks = [
            {"label_id": "L01", "source_text": "Contol", "target_text": "Control"},
            {"label_id": "L02", "source_text": "Ctrl", "target_text": "Control"},
            {"label_id": "L03", "source_text": "Flux", "target_text": "Current Density 1.2×10⁻⁶ cm⁻² (10 Ω, p < 0.05)"},
            {"label_id": "L04", "source_text": "CO2", "target_text": "二氧化碳吸附量 CO_2 Uptake (25 ^{\\circ}C, n = 6)"},
        ]
        budgets = lfg.build_layout_budget(tasks, "bilingual")
        self.assertEqual(budgets[0]["layout_tier"], "normal")
        self.assertEqual(budgets[1]["layout_tier"], "wrap")
        self.assertEqual(budgets[2]["layout_tier"], "callout_bilingual")
        self.assertIn("1.2×10⁻⁶ cm⁻²", budgets[2]["atomic_wrapped_text"])
        self.assertIn("10 Ω", budgets[2]["atomic_wrapped_text"])
        self.assertIn("p < 0.05", budgets[2]["atomic_wrapped_text"])
        self.assertIn("CO₂", budgets[3]["target_text"])
        self.assertIn("°C", budgets[3]["target_text"])
        self.assertIn("\n", budgets[3]["atomic_wrapped_text"])

    def test_60_terms_json_and_single_language_output_hygiene(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir(); work.mkdir(); out.mkdir()
            _write_nonblank_png(inp / "original.png")
            _write_nonblank_png(out / "figure.png")
            _write_nonblank_png(out / "figure_en.png")  # extra wrong-lang file under zh mode!
            terms = [{"source": f"Node_{i:02d}", "target": f"节点名称{i:02d}"} for i in range(1, 61)]
            (inp / "terms.json").write_text(json.dumps({"terms": terms}, ensure_ascii=False), encoding="utf-8")
            (inp / "capability_scope.json").write_text(json.dumps({"requested_language_mode": "zh"}), encoding="utf-8")
            (inp / "case.json").write_text(json.dumps({"case_id": "G04-60TERMS"}), encoding="utf-8")
            ri = _run_cli("inspect", "--input", str(inp), "--work", str(work), "--output", str(out))
            self.assertEqual(ri.returncode, 0, ri.stdout + ri.stderr)
            rep = json.loads((work / "inspect_report.json").read_text(encoding="utf-8"))
            self.assertEqual(len(rep["label_tasks"]), 60)
            self.assertEqual(len(rep["layout_budget"]), 60)
            self.assertIn("Node_60", (work / "inspect_summary.md").read_text(encoding="utf-8"))
            checks = [
                {"label_id": b["label_id"], "source_text": b["source_text"], "expected_text": b["target_text"],
                 "actual_text": b["target_text"], "language": "zh", "status": "passed"}
                for b in rep["layout_budget"]
            ]
            (out / "result.json").write_text(json.dumps({
                "case_id": "G04-60TERMS", "status": "completed", "output_image": "figure.png", "label_checks": checks,
            }, ensure_ascii=False), encoding="utf-8")
            ra = _run_cli("audit", "--input", str(inp), "--output", str(out), "--work", str(work))
            self.assertEqual(ra.returncode, 0, ra.stdout + ra.stderr)
            aud = json.loads((work / "audit_report.json").read_text(encoding="utf-8"))
            self.assertTrue(any(w["code"] == "EXTRA_LANGUAGE_ARTIFACT" for w in aud["warnings"]))

    def test_channel_v_svg_patch_multipanel_disambiguation_and_audit(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir(); work.mkdir(); out.mkdir()

            (inp / "fig.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="220" viewBox="0 0 400 220">'
                '<text id="t_keep" x="20" y="25" font-size="12">Panel A / Panel B</text>'
                '<text id="t_a" x="40" y="80" font-size="14">Control</text>'
                '<text id="t_b" x="240" y="80" font-size="14">Control</text>'
                '<text id="t_c" x="40" y="150" font-size="14">CO2 flux</text>'
                '</svg>',
                encoding="utf-8",
            )
            (inp / "case.json").write_text(json.dumps({
                "case_id": "G04-SVG-V",
                "target_language": "bilingual",
                "input_image": "fig.svg",
                "labels": [
                    {"label_id": "L01", "source_text": "Control", "zh_text": "对照组A", "en_text": "Control A", "panel": "A", "occurrence_index": 0},
                    {"label_id": "L02", "source_text": "Control", "zh_text": "对照组B", "en_text": "Control B", "panel": "B", "occurrence_index": 1},
                    {"label_id": "L03", "source_text": "CO2 flux", "zh_text": "二氧化碳通量", "en_text": "CO₂ Flux (n = 6)"},
                ],
                "output_contract": {
                    "$defs": {"base": {"properties": {"case_id": {"type": "string"}, "status": {"type": "string", "enum": ["success", "partial", "needs_review"]}}, "required": ["case_id", "status"]}},
                    "allOf": [{"$ref": "#/$defs/base"}],
                    "properties": {
                        "output_image": {"type": "string"},
                        "label_checks": {"type": "array"},
                        "error_count": {"type": "integer"},
                    },
                    "required": ["output_image", "label_checks", "error_count"],
                },
            }, ensure_ascii=False), encoding="utf-8")

            ri = _run_cli("inspect", "--input", str(inp), "--work", str(work), "--output", str(out))
            self.assertEqual(ri.returncode, 0, ri.stdout + ri.stderr)
            rep = json.loads((work / "inspect_report.json").read_text(encoding="utf-8"))
            self.assertEqual(rep["recommended_channel"], "V")

            # Use patch-svg with layout_budget directly
            edits_p = work / "edits.json"
            edits_p.write_text(json.dumps(rep["layout_budget"], ensure_ascii=False, indent=2), encoding="utf-8")
            rp = _run_cli("patch-svg", "--input-svg", str(inp / "fig.svg"), "--output-svg", str(out / "fig.svg"), "--edits", str(edits_p))
            self.assertEqual(rp.returncode, 0, rp.stdout + rp.stderr)

            svg_out = (out / "fig.svg").read_text(encoding="utf-8")
            self.assertIn("对照组A", svg_out)
            self.assertIn("对照组B", svg_out)
            self.assertIn("CO₂ Flux (n = 6)", svg_out)
            self.assertIn("<tspan", svg_out)

            # Scalar 0 (error_count: 0) MUST NOT be treated as empty!
            checks = [
                {"label_id": b["label_id"], "source_text": b["source_text"], "expected_text": b["target_text"],
                 "actual_text": b["atomic_wrapped_text"], "language": "bilingual", "panel": b["panel"], "status": "passed"}
                for b in rep["layout_budget"]
            ]
            (out / "result.json").write_text(json.dumps({
                "case_id": "G04-SVG-V",
                "status": "success",
                "output_image": "fig.svg",
                "label_checks": checks,
                "error_count": 0,
            }, ensure_ascii=False, indent=2), encoding="utf-8")

            ra = _run_cli("audit", "--input", str(inp), "--output", str(out), "--work", str(work))
            self.assertEqual(ra.returncode, 0, ra.stdout + ra.stderr)

    def test_equivalence_folding_kv_dict_contract_and_negative_guards(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir(); work.mkdir(); out.mkdir()
            _write_nonblank_png(inp / "original.png")
            _write_nonblank_png(out / "figure.png")
            (inp / "terms.csv").write_text(
                "source,target\n"
                "uM,10 μM (25 ℃, p < 0.05)\n",
                encoding="utf-8",
            )
            (inp / "case.json").write_text(json.dumps({
                "case_id": "G04-FOLD-KV",
                "target_language": "en",
                "output_contract": {
                    "case_id": "string",
                    "status": {"type": "string", "enum": ["completed", "partial", "needs_review"]},
                    "figure": {"type": "path", "required": True, "value": "figure.png"},
                    "label_checks": {"type": "array", "required": True},
                    "notes": {"type": "string", "required": False},
                },
            }), encoding="utf-8")

            # Equivalent glyph (µ vs μ, °C vs ℃) MUST PASS with soft warning!
            (out / "result.json").write_text(json.dumps({
                "case_id": "G04-FOLD-KV",
                "status": "completed",
                "figure": "figure.png",
                "label_checks": [{
                    "label_id": "L01",
                    "source_text": "uM",
                    "expected_text": "10 μM (25 ℃, p < 0.05)",
                    "actual_text": "10 µM (25 °C, p < 0.05)",
                    "language": "en",
                    "status": "passed",
                }],
            }, ensure_ascii=False), encoding="utf-8")
            ra = _run_cli("audit", "--input", str(inp), "--output", str(out), "--work", str(work))
            self.assertEqual(ra.returncode, 0, ra.stdout + ra.stderr)
            aud = json.loads((work / "audit_report.json").read_text(encoding="utf-8"))
            self.assertTrue(any(w["code"] == "EQUIV_CHAR_NORMALIZED" for w in aud["warnings"]))
            self.assertTrue(any(w["code"] == "UNVERIFIABLE_BITMAP_OCR" for w in aud["warnings"]))

            # Negative 1: Dropping p < 0.05 MUST FAIL
            (out / "result.json").write_text(json.dumps({
                "case_id": "G04-FOLD-KV",
                "status": "completed",
                "figure": "figure.png",
                "label_checks": [{
                    "label_id": "L01", "source_text": "uM",
                    "expected_text": "10 μM (25 ℃, p < 0.05)",
                    "actual_text": "10 µM (25 °C)",
                    "language": "en", "status": "passed",
                }],
            }, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(_run_cli("audit", "--input", str(inp), "--output", str(out), "--work", str(work)).returncode, 1)

            # Negative 2: Chinese leaked into en mode MUST FAIL
            (out / "result.json").write_text(json.dumps({
                "case_id": "G04-FOLD-KV",
                "status": "completed",
                "figure": "figure.png",
                "label_checks": [{
                    "label_id": "L01", "source_text": "uM",
                    "expected_text": "10 μM (25 ℃, p < 0.05)",
                    "actual_text": "浓度 10 µM (25 °C, p < 0.05)",
                    "language": "en", "status": "passed",
                }],
            }, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(_run_cli("audit", "--input", str(inp), "--output", str(out), "--work", str(work)).returncode, 1)

            # Negative 3: Schema meta-key pollution MUST FAIL
            (out / "result.json").write_text(json.dumps({
                "case_id": "G04-FOLD-KV",
                "status": "completed",
                "properties": {"bad": True},
                "figure": "figure.png",
                "label_checks": [{
                    "label_id": "L01", "source_text": "uM",
                    "expected_text": "10 μM (25 ℃, p < 0.05)",
                    "actual_text": "10 µM (25 °C, p < 0.05)",
                    "language": "en", "status": "passed",
                }],
            }, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(_run_cli("audit", "--input", str(inp), "--output", str(out), "--work", str(work)).returncode, 1)

    def test_honest_needs_review_and_monochrome_blank_trap(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir(); work.mkdir(); out.mkdir()
            _write_nonblank_png(inp / "original.png")
            (inp / "case.json").write_text(json.dumps({
                "case_id": "G04-DEGRADE",
                "target_language": "en",
                "labels": [{"label_id": "L01", "source_text": "Ctrl", "target_text": "Control (n = 6)"}],
            }), encoding="utf-8")

            # Honest needs_review without image -> PASS (rc=0)
            (out / "result.json").write_text(json.dumps({
                "case_id": "G04-DEGRADE",
                "status": "needs_review",
                "output_image": None,
                "label_checks": [{"label_id": "L01", "source_text": "Ctrl", "expected_text": "Control (n = 6)", "actual_text": "", "language": "en", "status": "needs_review"}],
                "uncertainty": "No image editing backend mounted in text-only sandbox.",
            }), encoding="utf-8")
            self.assertEqual(_run_cli("audit", "--input", str(inp), "--output", str(out), "--work", str(work)).returncode, 0)

            # Monochrome blank PNG -> FAIL (rc=1) when PIL available
            if HAS_PIL:
                Image.new("RGB", (200, 120), (255, 255, 255)).save(out / "blank.png")
                (out / "result.json").write_text(json.dumps({
                    "case_id": "G04-DEGRADE",
                    "status": "success",
                    "output_image": "blank.png",
                    "label_checks": [{"label_id": "L01", "source_text": "Ctrl", "expected_text": "Control (n = 6)", "actual_text": "Control (n = 6)", "language": "en", "status": "passed"}],
                }), encoding="utf-8")
                self.assertEqual(_run_cli("audit", "--input", str(inp), "--output", str(out), "--work", str(work)).returncode, 1)

    def test_real_g04r02_en_zh_glossary_monolingual_tier_and_labels_check_json_contract(self):
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            (inp / "environment").mkdir(parents=True)
            work.mkdir(); out.mkdir()
            _write_nonblank_png(inp / "original.png")
            _write_nonblank_png(out / "figure.png")
            (inp / "environment" / "resources.yaml").write_text("image_edit_model:\n  provider: nano-image\n", encoding="utf-8")
            (inp / "capability_scope.json").write_text(json.dumps({"requested_language_mode": "zh"}), encoding="utf-8")
            # Real G04-R02 style en/zh terms.json (NO explicit source/target keys!)
            (inp / "terms.json").write_text(json.dumps([
                {"en": "Feature Extraction", "zh": "特征提取"},
                {"en": "Multi-Head Self-Attention Layer", "zh": "多头自注意力层"},
                {"en": "Unused Glossary Term", "zh": "未出现术语"},
            ], ensure_ascii=False), encoding="utf-8")
            # Real G04-R02 case.json schema with input_files + kv_dict path output_contract!
            (inp / "case.json").write_text(json.dumps({
                "case_id": "G04-R02",
                "input_files": [
                    {"path": "/input/original.png"},
                    {"path": "/input/terms.json"},
                    {"path": "/input/capability_scope.json"},
                ],
                "output_contract": {
                    "figure": {"type": "path", "required": True, "value": "figure.png"},
                    "labels_check": {"type": "path", "required": True, "value": "labels_check.json"},
                },
            }), encoding="utf-8")

            ri = _run_cli("inspect", "--input", str(inp), "--work", str(work), "--output", str(out))
            self.assertEqual(ri.returncode, 0, ri.stdout + ri.stderr)
            rep = json.loads((work / "inspect_report.json").read_text(encoding="utf-8"))
            self.assertEqual(rep["target_language"], "zh")
            self.assertEqual(rep["recommended_channel"], "G")
            self.assertEqual(rep["result_json_template"]["figure"], "figure.png")
            self.assertEqual(rep["result_json_template"]["labels_check"], "labels_check.json")
            # Source text properly populated from "en", width_ratio <= 1.25, NEVER callout_bilingual!
            b0 = rep["layout_budget"][0]
            self.assertEqual(b0["source_text"], "Feature Extraction")
            self.assertEqual(b0["target_text"], "特征提取")
            self.assertEqual(b0["layout_tier"], "normal")
            for b in rep["layout_budget"]:
                self.assertNotEqual(b["layout_tier"], "callout_bilingual")

            # Missing labels_check.json on disk MUST FAIL audit (rc=1)!
            (out / "result.json").write_text(json.dumps({
                "case_id": "G04-R02", "status": "completed",
                "figure": "figure.png", "labels_check": "labels_check.json",
            }), encoding="utf-8")
            self.assertEqual(_run_cli("audit", "--input", str(inp), "--output", str(out), "--work", str(work)).returncode, 1)

            # Valid external labels_check.json covering figure terms (while 1 glossary term wasn't in figure) MUST PASS (rc=0) with soft warning!
            (out / "labels_check.json").write_text(json.dumps({
                "labels": [
                    {"original": "Feature Extraction", "target": "特征提取", "verified": True},
                    {"original": "Multi-Head Self-Attention Layer", "target": "多头自注意力层", "verified": True},
                ]
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            ra = _run_cli("audit", "--input", str(inp), "--output", str(out), "--work", str(work))
            self.assertEqual(ra.returncode, 0, ra.stdout + ra.stderr)
            aud = json.loads((work / "audit_report.json").read_text(encoding="utf-8"))
            self.assertTrue(any(w["code"] == "GLOSSARY_PARTIAL_COVERAGE" for w in aud["warnings"]))


if __name__ == "__main__":
    unittest.main()
