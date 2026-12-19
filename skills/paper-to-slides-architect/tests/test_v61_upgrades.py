#!/usr/bin/env python3
"""v6.1.0 surgical upgrade tests for paper-to-slides-architect:
1. Rotation-aware PDF figure discovery & clip_pdf (both visual and raw coords) + same-column caption matching.
2. Signed bar/column charts set <c:invertIfNegative val="0"/> and <c:crosses val="autoZero"/>.
3. Byte-for-byte snapshot auto-revert around fixfit on non-improvement or trial render error.
4. Every subprocess.run call across scripts/*.py passes stdin=subprocess.DEVNULL.
"""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import contextlib
import hashlib
import io
import json
import pathlib
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch

SKILL_DIR = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import native_deck as nd
import ppt_engine as pe

try:
    from PIL import Image
    from pptx import Presentation
    from pptx.util import Inches
    HAS_PPTX = True
except ImportError:
    HAS_PPTX = False

try:
    with contextlib.redirect_stdout(sys.stderr):
        import pymupdf as fitz  # type: ignore
    HAS_FITZ = True
except ImportError:
    try:
        with contextlib.redirect_stdout(sys.stderr):
            import fitz  # type: ignore
        HAS_FITZ = True
    except ImportError:
        fitz = None
        HAS_FITZ = False


def _bicolor_png() -> bytes:
    im = Image.new("RGB", (160, 100), (200, 40, 40))
    for x in range(80):
        for y in range(100):
            im.putpixel((x, y), (30, 70, 200))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


@unittest.skipUnless(HAS_PPTX, "python-pptx/Pillow required")
class TestV61PaperToSlidesUpgrades(unittest.TestCase):
    @unittest.skipUnless(HAS_FITZ, "PyMuPDF required")
    def test_rotated_pdf_discovery_clip_and_same_column_caption(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            png_bytes = _bicolor_png()

            # 1) 90-degree rotated PDF figure discovery + clip_pdf
            rot_pdf = root / "rotated.pdf"
            with fitz.open() as doc:
                pg = doc.new_page(width=600, height=800)
                pg.insert_image(fitz.Rect(60, 110, 280, 260), stream=png_bytes)
                pg.insert_text((60, 280), "Figure 1. Rotated spectroscopy profile.")
                pg.set_rotation(90)
                doc.save(str(rot_pdf))

            figs = pe._discover_pdf_figures(rot_pdf, "rotated.pdf")
            self.assertEqual(len(figs), 1)
            self.assertEqual(figs[0].get("rotation"), 90)
            self.assertIn("Figure 1", figs[0]["nearby_caption"])

            # clip_pdf works directly with visual rect_pt from _discover_pdf_figures
            cropped_vis = nd.clip_pdf(root, {"source_rel": "rotated.pdf", "page": 1, "rect_pt": figs[0]["rect_pt"]})
            with Image.open(io.BytesIO(cropped_vis)) as im:
                self.assertGreater(im.width, 50)
                self.assertGreater(im.height, 50)

            # clip_pdf also recovers cleanly if unrotated cropbox coords are passed
            cropped_raw = nd.clip_pdf(root, {"source_rel": "rotated.pdf", "page": 1, "rect_pt": [60, 110, 280, 260]})
            self.assertGreater(len(cropped_raw), 200)

            # 2) Two-column PDF: left figure must NOT steal right-column caption!
            twocol_pdf = root / "twocol.pdf"
            with fitz.open() as doc:
                pg = doc.new_page(width=600, height=800)
                pg.insert_image(fitz.Rect(40, 100, 260, 260), stream=png_bytes)
                pg.insert_text((320, 270), "Figure 2. Right-column unrelated control.")
                pg.insert_text((40, 310), "Figure 1. Left-column target spectrum.")
                doc.save(str(twocol_pdf))

            figs2 = pe._discover_pdf_figures(twocol_pdf, "twocol.pdf")
            self.assertEqual(len(figs2), 1)
            self.assertIn("Figure 1", figs2[0]["nearby_caption"])
            self.assertNotIn("Figure 2", figs2[0]["nearby_caption"])

    def test_signed_bar_chart_invert_if_negative_false_and_autozero(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / "delta.csv").write_text("Group,Delta_mV\nCtrl,-14.2\nMod,22.8\n", encoding="utf-8")
            prs = Presentation()
            sl = prs.slides.add_slide(prs.slide_layouts[5])
            sh = nd.add_chart(
                sl,
                (Inches(1.0), Inches(1.5), Inches(6.0), Inches(4.0)),
                root,
                {"source_rel": "delta.csv", "category": "Group", "series": ["Delta_mV"], "kind": "column"},
            )
            c_ns = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
            c_root = ET.fromstring(sh.chart.part.blob)
            invs = c_root.findall(f".//{c_ns}ser/{c_ns}invertIfNegative")
            self.assertTrue(invs and all(el.get("val") in ("0", "false") for el in invs))
            crosses = [el.get("val") for el in c_root.findall(f".//{c_ns}valAx/{c_ns}crosses")]
            self.assertIn("autoZero", crosses)

    def test_fixfit_byte_snapshot_auto_reverts_when_no_improvement(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            inp, work, out = root / "in", root / "work", root / "out"
            inp.mkdir()
            (inp / "paper.md").write_text("# Results\nRecovery reached 91.4% across 6 replicates.\n", encoding="utf-8")
            (inp / "case.json").write_text(
                json.dumps({"case_id": "V61-FIXFIT", "output_contract": {"required_files": ["result.json"]}}),
                encoding="utf-8",
            )
            args = ["--case", str(inp / "case.json"), "--input", str(inp), "--work", str(work), "--output", str(out)]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(pe.main(["init", *args]), 0)

            spec = {
                "case_id": "V61-FIXFIT",
                "mode": "from_template",
                "slide_count_target": 1,
                "slides": [
                    {
                        "slide_number": 1,
                        "narrative_role": "findings",
                        "title": "Recovery reaches 91.4% across 6 replicates",
                        "bullets": ["Baseline recovery is 91.4% with low variance."],
                        "speaker_notes": "Explain the 6 replicate runs and boundary conditions.",
                        "source_anchors": [
                            {"source_rel": "paper.md", "locator": "Results", "quote": "Recovery reached 91.4% across 6 replicates."}
                        ],
                    }
                ],
            }
            sp = work / "deck-spec.json"
            sp.write_text(json.dumps(spec), encoding="utf-8")

            captured_hashes: list[str] = []

            def fake_render(pptx_p: pathlib.Path, out_d: pathlib.Path, skip: bool = False):
                captured_hashes.append(hashlib.sha256(pptx_p.read_bytes()).hexdigest())
                pdf_p = out_d / f"{pptx_p.stem}.pdf"
                pdf_p.write_bytes(b"%PDF-1.4\n%%EOF\n")
                return {"pdf_rendered": True, "pdf_file": pdf_p.name, "png_previews": [], "status": "pdf_rendered"}

            def fake_audit(pptx_p, sp_obj, inp_d, prev):
                # Persistent overflow issue -> fixfit does NOT reduce overflow -> MUST revert byte-for-byte!
                return {
                    "issues": ["p1: text extends beyond the PDF page"],
                    "pages": [{"page": 1, "pdf_geometry": {"available": True, "clipped_body_text_count": 2, "text_overlaps": [], "text_image_overlaps": []}}],
                }

            def fake_fixfit(pptx_p: pathlib.Path, bad_pages: list[int], pass_idx: int = 1):
                # Mutate PPTX bytes to prove snapshot rollback restores the exact initial bytes
                prs = Presentation(str(pptx_p))
                prs.core_properties.comments = f"mutated_pass_{pass_idx}"
                prs.save(str(pptx_p))
                return [{"slide": 1, "pass": pass_idx, "changed": 1}]

            with (
                patch.object(pe, "_try_render_previews", side_effect=fake_render),
                patch.object(pe, "audit_deck", side_effect=fake_audit),
                patch.object(nd, "fixfit_slides", side_effect=fake_fixfit),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                rc = pe.main(["build", *args, "--spec", str(sp), "--index", str(work / "material-index.json")])
            self.assertEqual(rc, 0)

            res = json.loads((out / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(res["status"], "completed")
            final_sha = hashlib.sha256((out / res["primary_pptx"]).read_bytes()).hexdigest()
            self.assertGreaterEqual(len(captured_hashes), 2)
            self.assertNotEqual(captured_hashes[0], captured_hashes[1], "Trial pass should have mutated PPTX before revert")
            self.assertEqual(final_sha, captured_hashes[0], "Reverted PPTX must match pre-fixfit snapshot byte-for-byte")
            pa = json.loads((out / "page-audit.json").read_text(encoding="utf-8"))
            self.assertTrue(any(r.get("reverted") for r in pa.get("fixfit_repairs", [])))

    def test_all_subprocess_calls_use_devnull(self) -> None:
        for pyf in sorted((SKILL_DIR / "scripts").glob("*.py")):
            txt = pyf.read_text(encoding="utf-8")
            for m in re.finditer(r"subprocess\.run\s*\(", txt):
                snippet = txt[m.start() : m.start() + 450]
                self.assertIn("stdin=subprocess.DEVNULL", snippet, f"Missing DEVNULL in {pyf.name}")


if __name__ == "__main__":
    unittest.main()
