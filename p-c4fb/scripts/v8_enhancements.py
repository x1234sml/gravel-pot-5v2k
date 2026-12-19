#!/usr/bin/env python3
"""v8.0.0 shared surgical enhancements for Academic Slide Editor (09) & Slide Template Adapter (10).

Capabilities (zero mandatory external deps; optional PyMuPDF/PIL/python-pptx guarded):
  1. auto_crop_pdf_figures: automatic 220-DPI caption-trimmed paper figure extraction at `init`
  2. audit_numeric_provenance: slide-by-slide scientific number grounding -> content_map.json
  3. audit_independent_integrity: OOXML autofit / layout-rel / slidenum / picture-AR / theme hash ->
     template_integrity.json & independent_audit.json
  4. record_version_and_reproduce: versions/v0_start.pptx..vK.pptx + change_log.md + reproduce.sh
  5. strip_autofit_on_prs: remove <a:normAutofit>/<a:spAutoFit> before save (no silent shrinking)
  6. delete_and_reorder_slides: clean OOXML slide deletion & arbitrary slide_order reordering
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import contextlib
from datetime import datetime, timezone
import hashlib
import io
import json
import pathlib
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import sha256_file, try_import_pymupdf, write_json_lf, write_text_lf

CAPTION_RE = re.compile(r"^\s*(?:Fig(?:ure|\.)?\s*\d+[A-Za-z]?|图\s*\d+[A-Za-z]?|Scheme\s*\d+|Chart\s*\d+)\s*[:.：—\- ]", re.I)
NUM_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])([+-]?\d+(?:,\d{3})*(?:\.\d+)?(?:[eE][+-]?\d+)?)(?:\s*(%|°C|K|nm|μm|um|mm|cm|mL|mg|kg|mol|mM|μM|eV|kJ|MPa|GPa|ms|Hz|kHz|MHz|min|h|s|px|dpi|pt))?")
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def auto_crop_pdf_figures(input_dir: pathlib.Path, work_dir: pathlib.Path, max_figs: int = 12, dpi: int = 220) -> list[dict[str, Any]]:
    """Auto-detect and crop paper figures from input PDFs into work_dir/auto_figures/fig_XX.png."""
    fitz = try_import_pymupdf()
    if fitz is None:
        return []
    out_dir = work_dir / "auto_figures"
    results: list[dict[str, Any]] = []
    fig_idx = 0

    for pdf_p in sorted(input_dir.rglob("*.pdf")):
        if not pdf_p.is_file():
            continue
        rel_pdf = pdf_p.relative_to(input_dir).as_posix()
        try:
            with contextlib.redirect_stdout(sys.stderr):
                doc = fitz.open(str(pdf_p))
        except Exception:
            continue
        try:
            for pno in range(len(doc)):
                if fig_idx >= max_figs:
                    break
                page = doc[pno]
                pr = page.rect
                if pr.width <= 10 or pr.height <= 10:
                    continue

                # Gather text blocks & image bboxes
                try:
                    blocks = page.get_text("blocks") or []
                except Exception:
                    blocks = []
                captions = []
                for b in blocks:
                    if len(b) >= 5 and isinstance(b[4], str):
                        txt = " ".join(b[4].split())
                        if CAPTION_RE.match(txt) and len(txt) >= 10:
                            captions.append((fitz.Rect(b[0], b[1], b[2], b[3]), txt))

                # Collect embedded image rects on this page
                img_rects = []
                try:
                    for info in page.get_image_info(xrefs=True) or []:
                        bb = info.get("bbox")
                        if bb and len(bb) == 4:
                            rc = fitz.Rect(bb)
                            if rc.width >= pr.width * 0.14 and rc.height >= pr.height * 0.08:
                                img_rects.append(rc)
                except Exception:
                    pass

                # Merge overlapping/nearby image rects into candidate figure boxes
                merged: list[Any] = []
                for rc in sorted(img_rects, key=lambda r: (r.y0, r.x0)):
                    placed = False
                    for i, cur in enumerate(merged):
                        expanded = fitz.Rect(cur.x0 - 16, cur.y0 - 16, cur.x1 + 16, cur.y1 + 16)
                        if expanded.intersects(rc):
                            merged[i] = cur | rc
                            placed = True
                            break
                    if not placed:
                        merged.append(rc)

                # If no embedded raster image but a Figure caption exists (pure vector figure), infer region above caption
                candidates: list[tuple[Any, str]] = []
                used_caps: set[int] = set()
                for rc in merged:
                    best_cap = ""
                    best_ci = -1
                    best_dist = 9999.0
                    for ci, (cr, ctxt) in enumerate(captions):
                        # Caption usually just below or just above figure
                        d_below = cr.y0 - rc.y1
                        d_above = rc.y0 - cr.y1
                        if -12 <= d_below <= 90 and abs(d_below) < best_dist:
                            best_dist = abs(d_below); best_cap = ctxt; best_ci = ci
                        elif -12 <= d_above <= 70 and abs(d_above) < best_dist:
                            best_dist = abs(d_above); best_cap = ctxt; best_ci = ci
                    if best_ci >= 0:
                        used_caps.add(best_ci)
                    candidates.append((rc, best_cap))

                # Fallback for vector-only figures with unmatched captions
                for ci, (cr, ctxt) in enumerate(captions):
                    if ci in used_caps or len(candidates) >= 3:
                        continue
                    top_y = max(pr.y0 + 24, cr.y0 - pr.height * 0.36)
                    if cr.y0 - top_y >= pr.height * 0.12:
                        vec_rc = fitz.Rect(max(pr.x0 + 18, cr.x0 - 10), top_y, min(pr.x1 - 18, max(cr.x1 + 10, pr.x0 + pr.width * 0.85)), max(top_y + 20, cr.y0 - 4))
                        candidates.append((vec_rc, ctxt))

                for rc, cap in candidates:
                    if fig_idx >= max_figs:
                        break
                    clip = fitz.Rect(
                        max(pr.x0 + 0.5, rc.x0 - 4),
                        max(pr.y0 + 0.5, rc.y0 - 4),
                        min(pr.x1 - 0.5, rc.x1 + 4),
                        min(pr.y1 - 0.5, rc.y1 + 4),
                    )
                    if clip.width < 40 or clip.height < 30:
                        continue
                    fig_idx += 1
                    fid = f"fig_{fig_idx:02d}"
                    out_dir.mkdir(parents=True, exist_ok=True)
                    out_png = out_dir / f"{fid}.png"
                    try:
                        with contextlib.redirect_stdout(sys.stderr):
                            pix = page.get_pixmap(clip=clip, dpi=dpi, alpha=False)
                            pix.save(str(out_png))
                        w, h = int(pix.width), int(pix.height)
                        results.append({
                            "figure_id": fid,
                            "source_pdf": rel_pdf,
                            "page": pno + 1,
                            "bbox_pt": [round(clip.x0, 1), round(clip.y0, 1), round(clip.x1, 1), round(clip.y1, 1)],
                            "box_norm": [
                                round(clip.x0 / pr.width, 4),
                                round(clip.y0 / pr.height, 4),
                                round(clip.x1 / pr.width, 4),
                                round(clip.y1 / pr.height, 4),
                            ],
                            "width_px": w,
                            "height_px": h,
                            "aspect_ratio": round(w / float(max(1, h)), 2),
                            "caption": cap[:220],
                            "work_rel": f"auto_figures/{fid}.png",
                            "sha256": sha256_file(out_png),
                        })
                    except Exception:
                        fig_idx -= 1
        finally:
            doc.close()
    return results


def _norm_num_token(raw: str) -> str:
    s = raw.replace(",", "").strip()
    if s.startswith("+"):
        s = s[1:]
    try:
        v = float(s)
        if abs(v - round(v)) < 1e-9 and "e" not in s.lower():
            return str(int(round(v)))
        return f"{v:.6g}"
    except ValueError:
        return s


def _extract_meaningful_numbers(text: str) -> list[str]:
    out: list[str] = []
    for m in NUM_TOKEN_RE.finditer(text or ""):
        raw = m.group(1)
        unit = m.group(2) or ""
        clean = raw.replace(",", "")
        # Skip trivial small plain integers (0..15) without decimal/percent/unit (e.g. slide numbers, step counts)
        if not unit and "." not in clean and "e" not in clean.lower():
            try:
                iv = abs(int(clean))
                if iv <= 15 or (1950 <= iv <= 2035):
                    continue
            except ValueError:
                pass
        tok = _norm_num_token(clean)
        if tok not in out:
            out.append(tok)
    return out


def audit_numeric_provenance(pptx_path: pathlib.Path, input_dir: pathlib.Path, work_dir: pathlib.Path, output_dir: pathlib.Path) -> dict[str, Any]:
    """Extract scientific numbers on each slide & notes and verify presence in source corpus -> content_map.json."""
    try:
        from pptx import Presentation
    except ImportError:
        return {"available": False}

    # Build corpus number bank from corpus-digest.md + all text/csv/json/md/pdf/pptx inputs
    corpus_chunks: list[str] = []
    digest_p = work_dir / "corpus-digest.md"
    if digest_p.is_file():
        corpus_chunks.append(digest_p.read_text(encoding="utf-8", errors="replace"))
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext in (".md", ".txt", ".csv", ".tsv", ".json", ".tex", ".xml"):
            try:
                corpus_chunks.append(p.read_text(encoding="utf-8", errors="replace")[:300000])
            except Exception:
                pass
        elif ext == ".pptx":
            try:
                d0 = Presentation(str(p))
                for sl in d0.slides:
                    for sh in sl.shapes:
                        if sh.has_text_frame:
                            corpus_chunks.append(sh.text)
                        if sh.has_table:
                            for r in sh.table.rows:
                                corpus_chunks.extend(c.text for c in r.cells)
            except Exception:
                pass
        elif ext == ".pdf":
            fitz = try_import_pymupdf()
            if fitz is not None:
                try:
                    with contextlib.redirect_stdout(sys.stderr):
                        doc = fitz.open(str(p))
                        for pg in doc:
                            corpus_chunks.append(pg.get_text("text"))
                        doc.close()
                except Exception:
                    pass

    corpus_text = "\n".join(corpus_chunks)
    corpus_nums = set(_extract_meaningful_numbers(corpus_text))
    # Also allow raw digits match with 1-decimal rounding tolerance
    corpus_floats: list[float] = []
    for tok in corpus_nums:
        try:
            corpus_floats.append(float(tok))
        except ValueError:
            pass

    def _is_grounded(tok: str) -> bool:
        if tok in corpus_nums:
            return True
        if tok in corpus_text:
            return True
        try:
            v = float(tok)
            return any(abs(v - cf) <= max(1e-4, 0.005 * abs(cf)) for cf in corpus_floats)
        except ValueError:
            return False

    prs = Presentation(str(pptx_path))
    slides_map: list[dict[str, Any]] = []
    tot_n = 0
    grounded_n = 0
    all_unsupported: list[dict[str, Any]] = []

    for idx, sl in enumerate(prs.slides, 1):
        texts = []
        for sh in sl.shapes:
            if sh.has_text_frame:
                texts.append(sh.text)
            if sh.has_table:
                for row in sh.table.rows:
                    texts.extend(cell.text for cell in row.cells)
        notes = ""
        try:
            if sl.has_notes_slide and sl.notes_slide.notes_text_frame:
                notes = sl.notes_slide.notes_text_frame.text or ""
        except Exception:
            pass
        nums = _extract_meaningful_numbers("\n".join(texts + [notes]))
        gr = [n for n in nums if _is_grounded(n)]
        un = [n for n in nums if n not in gr]
        tot_n += len(nums)
        grounded_n += len(gr)
        if un:
            all_unsupported.append({"slide": idx, "unsupported_numbers": un})
        slides_map.append({
            "slide_number": idx,
            "numbers_checked": len(nums),
            "grounded_numbers": gr,
            "unsupported_numbers": un,
        })

    ratio = round(grounded_n / float(tot_n), 4) if tot_n > 0 else 1.0
    report = {
        "pptx_name": pptx_path.name,
        "total_scientific_numbers": tot_n,
        "grounded_numbers_count": grounded_n,
        "grounding_ratio": ratio,
        "unsupported_by_slide": all_unsupported,
        "slides": slides_map,
    }
    write_json_lf(output_dir / "content_map.json", report)
    return report


def strip_autofit_on_prs(prs) -> int:
    """Remove <a:normAutofit> and <a:spAutoFit> from slide text frames to prevent silent font shrinkage."""
    stripped = 0
    try:
        from lxml import etree  # type: ignore
    except Exception:
        return 0
    tag_norm = f"{{{A_NS}}}normAutofit"
    tag_sp = f"{{{A_NS}}}spAutoFit"
    tag_no = f"{{{A_NS}}}noAutofit"
    for sl in prs.slides:
        for body_pr in sl._element.findall(f".//{{{A_NS}}}bodyPr"):
            removed = False
            for child in list(body_pr):
                if child.tag in (tag_norm, tag_sp):
                    body_pr.remove(child)
                    removed = True
                    stripped += 1
            if removed and body_pr.find(tag_no) is None:
                etree.SubElement(body_pr, tag_no)
    return stripped


def audit_independent_integrity(pptx_path: pathlib.Path, output_dir: pathlib.Path, template_path: pathlib.Path | None = None) -> dict[str, Any]:
    """Independent OOXML & image aspect-ratio integrity audit -> template_integrity.json & independent_audit.json."""
    autofit_hits: list[dict[str, Any]] = []
    missing_layout_rels: list[int] = []
    slidenum_pages: list[int] = []
    pic_ar_issues: list[dict[str, Any]] = []
    template_changed_parts: list[str] = []

    with zipfile.ZipFile(pptx_path, "r") as zf:
        slide_names = sorted(
            [n for n in zf.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)],
            key=lambda s: int(re.search(r"(\d+)", s).group(1)),
        )
        for sidx, sname in enumerate(slide_names, 1):
            xml_bytes = zf.read(sname)
            root = ET.fromstring(xml_bytes)
            # Check autofit tags
            af_cnt = len(root.findall(f".//{{{A_NS}}}normAutofit")) + len(root.findall(f".//{{{A_NS}}}spAutoFit"))
            if af_cnt:
                autofit_hits.append({"slide": sidx, "autofit_nodes": af_cnt})
            # Check slidenum field
            for fld in root.findall(f".//{{{A_NS}}}fld"):
                if fld.attrib.get("type") == "slidenum":
                    slidenum_pages.append(sidx)
                    break
            # Check real slideLayout relationship
            rels_name = f"ppt/slides/_rels/{pathlib.PurePosixPath(sname).name}.rels"
            has_layout = False
            rel_map: dict[str, str] = {}
            if rels_name in zf.namelist():
                r_root = ET.fromstring(zf.read(rels_name))
                for rel in r_root:
                    rid = rel.attrib.get("Id", "")
                    tgt = rel.attrib.get("Target", "")
                    rtyp = rel.attrib.get("Type", "")
                    rel_map[rid] = tgt
                    if rtyp.endswith("/slideLayout"):
                        has_layout = True
            if not has_layout:
                missing_layout_rels.append(sidx)

            # Check embedded picture aspect ratio distortion (>8% flagged)
            try:
                with contextlib.redirect_stdout(sys.stderr):
                    from PIL import Image
                for pic in root.findall(f".//{{{P_NS}}}pic"):
                    blip = pic.find(f".//{{{A_NS}}}blip")
                    ext = pic.find(f".//{{{P_NS}}}spPr/{{{A_NS}}}xfrm/{{{A_NS}}}ext")
                    if blip is None or ext is None:
                        continue
                    rid = blip.attrib.get(f"{{{R_NS}}}embed", "")
                    cx, cy = int(ext.attrib.get("cx", "0")), int(ext.attrib.get("cy", "0"))
                    if not rid or cx <= 0 or cy <= 0 or rid not in rel_map:
                        continue
                    target_rel = rel_map[rid]
                    # Resolve relative to ppt/slides/
                    media_part = str(pathlib.PurePosixPath("ppt/slides").joinpath(target_rel)).replace("ppt/slides/../", "ppt/")
                    if media_part.startswith("../"):
                        media_part = "ppt/" + media_part.lstrip("../")
                    if media_part not in zf.namelist():
                        continue
                    # Account for srcRect crop if present
                    crop = pic.find(f".//{{{P_NS}}}blipFill/{{{A_NS}}}srcRect")
                    l_c = int(crop.attrib.get("l", "0")) / 100000.0 if crop is not None else 0.0
                    r_c = int(crop.attrib.get("r", "0")) / 100000.0 if crop is not None else 0.0
                    t_c = int(crop.attrib.get("t", "0")) / 100000.0 if crop is not None else 0.0
                    b_c = int(crop.attrib.get("b", "0")) / 100000.0 if crop is not None else 0.0
                    with Image.open(io.BytesIO(zf.read(media_part))) as im:
                        iw = im.width * max(0.05, 1.0 - l_c - r_c)
                        ih = im.height * max(0.05, 1.0 - t_c - b_c)
                    nat_ar = iw / float(max(1.0, ih))
                    placed_ar = cx / float(cy)
                    rel_err = abs(placed_ar - nat_ar) / max(0.01, nat_ar)
                    if rel_err > 0.08:
                        pic_ar_issues.append({"slide": sidx, "media": media_part, "natural_ar": round(nat_ar, 3), "placed_ar": round(placed_ar, 3), "distortion_pct": round(rel_err * 100.0, 1)})
            except Exception:
                pass

        # Byte-identical master/layout/theme check against template_path if supplied
        if template_path and template_path.is_file():
            with zipfile.ZipFile(template_path, "r") as tzf:
                for part in tzf.namelist():
                    if part.startswith(("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/")) and part.endswith(".xml"):
                        if part not in zf.namelist():
                            template_changed_parts.append(f"missing:{part}")
                        elif hashlib.sha256(tzf.read(part)).hexdigest() != hashlib.sha256(zf.read(part)).hexdigest():
                            template_changed_parts.append(part)

    integrity = {
        "pptx_name": pptx_path.name,
        "pptx_sha256": sha256_file(pptx_path),
        "slide_count": len(slide_names),
        "autofit_free": len(autofit_hits) == 0,
        "autofit_hits": autofit_hits,
        "all_slides_have_layout_rel": len(missing_layout_rels) == 0,
        "missing_layout_rels": missing_layout_rels,
        "slidenum_field_slides": slidenum_pages,
        "picture_aspect_ratio_issues": pic_ar_issues,
        "template_parts_byte_identical": len(template_changed_parts) == 0,
        "template_changed_parts": template_changed_parts,
    }
    write_json_lf(output_dir / "template_integrity.json", integrity)
    write_json_lf(output_dir / "independent_audit.json", {
        "status": "PASS" if (integrity["all_slides_have_layout_rel"] and integrity["template_parts_byte_identical"] and not pic_ar_issues) else "WARN",
        "integrity": integrity,
    })
    return integrity


def record_version_and_reproduce(
    output_dir: pathlib.Path,
    spec_path: pathlib.Path,
    case_path: pathlib.Path,
    input_dir: pathlib.Path,
    index_path: pathlib.Path,
    work_dir: pathlib.Path,
    pptx_path: pathlib.Path,
    starting_pptx_path: pathlib.Path | None,
    engine_script: pathlib.Path,
    slide_count: int,
    warnings: list[str],
) -> dict[str, Any]:
    """Maintain output_dir/versions/v0_start.pptx..vK.pptx, change_log.md, and reproduce.sh."""
    ver_dir = output_dir / "versions"
    ver_dir.mkdir(parents=True, exist_ok=True)
    if starting_pptx_path and starting_pptx_path.is_file():
        v0 = ver_dir / "v0_start.pptx"
        if not v0.exists():
            shutil.copyfile(starting_pptx_path, v0)

    existing = sorted(
        [int(m.group(1)) for p in ver_dir.glob("v*.pptx") if (m := re.fullmatch(r"v(\d+)\.pptx", p.name))],
    )
    next_k = (existing[-1] + 1) if existing else 1
    vk_path = ver_dir / f"v{next_k}.pptx"
    shutil.copyfile(pptx_path, vk_path)
    sha = sha256_file(pptx_path)

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    log_p = output_dir / "change_log.md"
    header = "# Deck Version & Rollback Log\n\n" if not log_p.is_file() else log_p.read_text(encoding="utf-8")
    entry = (
        f"## v{next_k} ({ts})\n"
        f"- **Artifact**: `{pptx_path.name}` (archived at `versions/v{next_k}.pptx`, SHA-256 `{sha[:16]}`)\n"
        f"- **Slides**: `{slide_count}` | **Warnings**: `{len(warnings)}`\n"
        f"- **Rollback**: `cp versions/v{max(0, next_k - 1)}{'_start' if next_k == 1 and starting_pptx_path else ''}.pptx {pptx_path.name}`\n\n"
    )
    write_text_lf(log_p, header + entry)

    repro_sh = (
        "#!/usr/bin/env sh\n"
        "set -eu\n"
        f"python3 -B \"{engine_script}\" build "
        f"--spec \"{spec_path}\" --index \"{index_path}\" --case \"{case_path}\" "
        f"--input \"{input_dir}\" --work \"{work_dir}\" --output \"{output_dir}\"\n"
        f"python3 -B \"{output_dir / 'verify_pptx_deck.py'}\" \"{output_dir}\" \"{input_dir}\"\n"
    )
    write_text_lf(output_dir / "reproduce.sh", repro_sh)
    return {"version": f"v{next_k}", "version_file": f"versions/v{next_k}.pptx", "change_log": "change_log.md", "reproduce_sh": "reproduce.sh"}


def delete_slides_by_numbers(prs, delete_nums_1based: list[int]) -> list[int]:
    """Cleanly delete slides by 1-based index (descending order) via OOXML sldIdLst + relationship drop."""
    deleted: list[int] = []
    sld_id_lst = prs.slides._sldIdLst
    for n in sorted(set(delete_nums_1based), reverse=True):
        if 1 <= n <= len(sld_id_lst):
            sld_id = sld_id_lst[n - 1]
            rid = sld_id.rId
            prs.part.drop_rel(rid)
            sld_id_lst.remove(sld_id)
            deleted.append(n)
    return sorted(deleted)


def reorder_slides(prs, new_order_1based: list[int]) -> list[int]:
    """Reorder slides via OOXML sldIdLst given a permutation of 1..N."""
    sld_id_lst = prs.slides._sldIdLst
    n = len(sld_id_lst)
    if sorted(new_order_1based) != list(range(1, n + 1)):
        raise ValueError(f"slide_order must be a permutation of 1..{n}, got {new_order_1based}")
    elems = [sld_id_lst[i] for i in range(n)]
    for e in elems:
        sld_id_lst.remove(e)
    for pos in new_order_1based:
        sld_id_lst.append(elems[pos - 1])
    return list(new_order_1based)


def compute_final_slide_origin_map(
    orig_count: int,
    slides_spec: list[dict[str, Any]],
    slide_order: list[int] | None = None,
) -> list[int]:
    """Return 1-based pre-delete origin index for each final slide (1..M; > orig_count means appended)."""
    appended = sorted(int(s["slide_number"]) for s in slides_spec if isinstance(s, dict) and s.get("action") == "append")
    deleted = {int(s["slide_number"]) for s in slides_spec if isinstance(s, dict) and s.get("action") == "delete"}
    seq = [i for i in range(1, orig_count + 1) if i not in deleted] + appended
    if isinstance(slide_order, list) and slide_order:
        if len(slide_order) == len(seq) and sorted(int(x) for x in slide_order) == list(range(1, len(seq) + 1)):
            return [seq[int(pos) - 1] for pos in slide_order]
    return seq


def resolve_figure_ids_in_spec(spec: dict[str, Any], index_obj: dict[str, Any]) -> int:
    """Resolve slide-level `figure_id` (e.g. 'fig_01') into exact `pdf_crop` using init's auto_figures."""
    figs = index_obj.get("auto_figures") if isinstance(index_obj, dict) else None
    if not isinstance(figs, list) or not figs:
        return 0
    by_id = {f["figure_id"]: f for f in figs if isinstance(f, dict) and f.get("figure_id")}
    resolved = 0
    for sl in spec.get("slides", []) if isinstance(spec.get("slides"), list) else []:
        if not isinstance(sl, dict):
            continue
        fid = sl.pop("figure_id", None)
        if fid and fid in by_id and not sl.get("pdf_crop") and not sl.get("image_rel"):
            f = by_id[fid]
            sl["pdf_crop"] = {
                "source_rel": f["source_pdf"],
                "page": f["page"],
                "rect_pt": f["bbox_pt"],
            }
            resolved += 1
    return resolved


def post_build_v8_enrich(
    output_dir: pathlib.Path,
    work_dir: pathlib.Path,
    input_dir: pathlib.Path,
    spec_path: pathlib.Path,
    case_path: pathlib.Path,
    index_path: pathlib.Path,
    engine_script: pathlib.Path,
    spec: dict[str, Any],
    template_path: pathlib.Path | None = None,
    starting_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Run non-destructive post-build v8 audits (numeric provenance, OOXML integrity, versions & reproduce.sh)."""
    val_p = output_dir / "validation.json"
    if not val_p.is_file():
        return {}
    val = json.loads(val_p.read_text(encoding="utf-8"))
    if not val.get("passed"):
        return {}
    pptx_candidates = [p for p in sorted(output_dir.glob("*.pptx")) if "backup" not in p.name.lower()]
    if not pptx_candidates:
        return {}
    pptx_path = pptx_candidates[0]
    warnings = list(val.get("warnings") or [])

    cmap = audit_numeric_provenance(pptx_path, input_dir, work_dir, output_dir)
    integ = audit_independent_integrity(pptx_path, output_dir, template_path=template_path)
    ver = record_version_and_reproduce(
        output_dir=output_dir,
        spec_path=spec_path,
        case_path=case_path,
        input_dir=input_dir,
        index_path=index_path,
        work_dir=work_dir,
        pptx_path=pptx_path,
        starting_pptx_path=starting_path,
        engine_script=engine_script,
        slide_count=int(integ.get("slide_count", 0)),
        warnings=warnings,
    )
    return {"content_map": cmap, "integrity": integ, "version": ver}

