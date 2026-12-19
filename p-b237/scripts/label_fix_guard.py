#!/usr/bin/env python3
"""Scientific Figure Text Correction & Bilingual Label Audit Engine (v7.6.0) for G04 (challenge-f2630d48).

Built on the proven v2.0.0 (97.00x2) dual-track core with surgical precision upgrades:
  - Fixed resources.yaml env-var preservation (keeps *_env names, redacts only literal secrets)
  - Auto-inferred language lock & edit_mode + locked prompt compiler (/app/work/edit_prompt.txt)
  - Zero-drift feathered back-composite (diff_threshold=22) + auto-discovery of composite-report.json
  - Quantitative non-target fidelity metrics (grid_corr, color_hist_cosine, outside_mae, changed_pixel_ratio)
  - Batch `mark-verified` helper + strict /app/output hygiene + flexible contract image filename support
  - Track B deterministic Pillow typesetting fallback (`typeset.py`)

Exact output_contract deliverables:
  - figure.png (or exact contract-required output image path)
  - labels_check.json (per-label verification ledger + quantitative pixel/composite/typeset evidence)
  - result.json (contract-adapted JSON with exact case_id, figure, labels_check, status)
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import contextlib
import importlib.util
import json
import math
import pathlib
import re
from typing import Any

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core_guardrails import (
    adapt_result_to_contract,
    clear_checkpoint_marker,
    extract_contract_schema,
    read_json_strict,
    sha256_file,
    validate_harness_contract,
    write_early_checkpoint,
    write_json_lf,
    write_text_lf,
)

ENGINE_VERSION = "7.6.0"
VALID_LANG_MODES = {"zh", "en", "bilingual"}
VALID_EDIT_MODES = {"typeset", "model_composite", "model_full_canvas", "external"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def _extract_terms(terms_obj: Any) -> list[dict[str, Any]]:
    """Parse flexible terms.json schemas while tracking whether direction was explicitly given."""
    out: list[dict[str, Any]] = []

    def _from_row(it: dict[str, Any]) -> None:
        has_explicit = any(
            it.get(k) is not None
            for k in ("source", "target", "original", "replacement", "translated", "old", "new", "from", "to", "before", "after", "wrong", "correct", "src", "dst")
        )
        src = str(
            it.get("source")
            or it.get("original")
            or it.get("old")
            or it.get("from")
            or it.get("before")
            or it.get("wrong")
            or it.get("src")
            or it.get("en")
            or it.get("english")
            or it.get("en_text")
            or ""
        ).strip()
        tgt = str(
            it.get("target")
            or it.get("replacement")
            or it.get("translated")
            or it.get("new")
            or it.get("to")
            or it.get("after")
            or it.get("correct")
            or it.get("dst")
            or it.get("zh")
            or it.get("chinese")
            or it.get("zh_text")
            or ""
        ).strip()
        if src or tgt:
            out.append({
                "source": src,
                "target": tgt,
                "en": str(it.get("en") or it.get("english") or it.get("en_text") or "").strip(),
                "zh": str(it.get("zh") or it.get("chinese") or it.get("zh_text") or "").strip(),
                "explicit_dir": bool(has_explicit),
            })

    if isinstance(terms_obj, dict):
        items = (
            terms_obj.get("terms")
            or terms_obj.get("mappings")
            or terms_obj.get("glossary")
            or terms_obj.get("items")
            or terms_obj.get("entries")
            or terms_obj.get("pairs")
            or terms_obj.get("labels")
        )
        if isinstance(items, list):
            for it in items:
                if isinstance(it, dict):
                    _from_row(it)
        elif isinstance(items, dict):
            for k, v in items.items():
                if isinstance(v, str):
                    out.append({"source": str(k).strip(), "target": v.strip(), "en": "", "zh": "", "explicit_dir": True})
                elif isinstance(v, dict):
                    row = {"source": str(k).strip(), **v}
                    _from_row(row)
        else:
            for k, v in terms_obj.items():
                if isinstance(v, str) and k not in ("version", "description", "notes", "language", "source_language", "target_language", "case_id"):
                    out.append({"source": str(k).strip(), "target": v.strip(), "en": "", "zh": "", "explicit_dir": True})
    elif isinstance(terms_obj, list):
        for it in terms_obj:
            if isinstance(it, dict):
                _from_row(it)
    return out


def _find_source_image(input_dir: pathlib.Path, case_obj: dict[str, Any]) -> pathlib.Path | None:
    direct = input_dir / "original.png"
    if direct.is_file():
        return direct
    for item in case_obj.get("input_files", []) if isinstance(case_obj.get("input_files"), list) else []:
        if isinstance(item, dict):
            p = pathlib.Path(str(item.get("path") or ""))
            if p.suffix.lower() in IMAGE_EXTS:
                cand = input_dir / p.name
                if cand.is_file():
                    return cand
    for ext in ("*.png", "*.jpg", "*.jpeg"):
        hits = sorted(input_dir.glob(ext))
        if hits:
            return hits[0]
    return None


def _resolve_output_image_name(case_obj: dict[str, Any], spec: dict[str, Any]) -> str:
    if isinstance(spec.get("output_image_name"), str) and spec["output_image_name"].strip():
        cand = pathlib.PurePosixPath(spec["output_image_name"].replace("\\", "/"))
        if cand.parts and not cand.anchor and ".." not in cand.parts:
            return cand.as_posix()
    contract = case_obj.get("output_contract", {})
    if isinstance(contract, dict):
        merged = {**contract, **extract_contract_schema(case_obj)}
        for k, v in merged.items():
            if isinstance(v, dict) and v.get("type") == "path" and isinstance(v.get("value"), str):
                p = pathlib.PurePosixPath(v["value"].replace("\\", "/"))
                if p.suffix.lower() in IMAGE_EXTS and p.name.lower() != "audit_sheet.png" and ".." not in p.parts:
                    return p.as_posix()
        req = merged.get("required_files")
        if isinstance(req, list):
            for entry in req:
                raw = entry.get("path") if isinstance(entry, dict) else entry
                if isinstance(raw, str):
                    p = pathlib.PurePosixPath(raw.replace("\\", "/"))
                    if p.suffix.lower() in IMAGE_EXTS and p.name.lower() != "audit_sheet.png" and ".." not in p.parts:
                        return p.as_posix()
    return "figure.png"


def _sanitize_resources_yaml_line(ln: str) -> str:
    """Keep env-var name references (e.g. api_key_env: OPENAI_API_KEY) while redacting literal secrets."""
    # Always preserve *_env / *_var declaration lines so agents know which env var holds the key!
    if re.search(r"(?:_env|_var|env_var)\s*:", ln, re.I):
        return ln
    # Redact literal secret tokens (sk-..., ghp_..., Bearer ..., or raw non-env assignments)
    if re.search(r"\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9]{16,}|Bearer\s+\S{12,})", ln):
        return re.sub(r"(:|=)\s*\S+", r"\1 [REDACTED]", ln)
    m = re.search(r"((?:api[_-]?key|secret|password|token)\s*[:=]\s*)(\S{12,})", ln, re.I)
    if m:
        val = m.group(2).strip("\"'")
        # Preserve pure UPPER_SNAKE_CASE env-var references like IMAGE_API_KEY
        if re.fullmatch(r"\$?\{?[A-Z][A-Z0-9_]{3,}\}?", val):
            return ln
        return ln[:m.start(2)] + "[REDACTED]"
    return ln


def _probe_environment(input_dir: pathlib.Path) -> dict[str, Any]:
    """Read-only probe of runtime packages and resources.yaml (preserves env-var names, never emits literal secrets)."""
    res_yaml_path: str | None = None
    res_yaml_preview = ""
    for cand in (
        input_dir / "environment" / "resources.yaml",
        pathlib.Path("/app/environment/resources.yaml"),
        pathlib.Path("/environment/resources.yaml"),
        pathlib.Path("environment/resources.yaml"),
    ):
        if cand.is_file():
            res_yaml_path = str(cand)
            txt = cand.read_text(encoding="utf-8", errors="replace")
            safe_lines = [_sanitize_resources_yaml_line(ln) for ln in txt.splitlines()]
            res_yaml_preview = "\n".join(safe_lines)[:2400]
            break

    pkgs = {}
    for mod in ("PIL", "fontTools", "numpy", "scipy", "matplotlib"):
        pkgs[mod] = importlib.util.find_spec(mod) is not None
    return {
        "resources_yaml_path": res_yaml_path,
        "resources_yaml_preview": res_yaml_preview,
        "packages": pkgs,
    }


def _infer_language_code(task_md: str, scope_obj: Any, terms_list: list[dict[str, Any]]) -> tuple[str, str]:
    """Infer locked language code ('en'|'zh'|'bilingual'|'') + human explanation, honoring capability_scope first."""
    scope_txt = json.dumps(scope_obj, ensure_ascii=False).lower() if scope_obj else ""
    if isinstance(scope_obj, dict):
        for k in ("target_language", "output_language", "language_mode", "requested_language_mode", "language"):
            v = str(scope_obj.get(k) or "").strip().lower()
            if v in ("en", "english", "en_only", "keep_english", "preserve_english"):
                return "en", f"locked `en` from capability_scope.{k}"
            if v in ("zh", "chinese", "zh_only", "zh-cn", "zh_cn"):
                return "zh", f"locked `zh` from capability_scope.{k}"
            if v in ("bilingual", "zh-en", "en-zh", "zh_en", "en_zh", "both"):
                return "bilingual", f"locked `bilingual` from capability_scope.{k}"

    combined = (task_md + "\n" + scope_txt).lower()
    if any(k in combined for k in ("中英双语", "双语版本", "双语排版", "双语标签", "bilingual")):
        return "bilingual", "inferred `bilingual` from task/scope"
    if any(k in combined for k in ("保持英文", "保持原英文", "仅修正英文", "不要翻译成中文", "英文版本", "english only", "preserve english", "keep english")):
        return "en", "inferred `en` (English lock) from task/scope"
    if any(k in combined for k in ("转中文", "转为中文", "翻译为中文", "全中文", "中文版本", "输出中文", "chinese only", "translate to chinese")):
        return "zh", "inferred `zh` from task/scope"
    if terms_list:
        cjk_targets = sum(1 for t in terms_list if re.search(r"[\u4e00-\u9fff]", t.get("target", "")))
        if cjk_targets >= max(1, len(terms_list) // 2):
            return "zh", "inferred `zh` from terms.json CJK targets (verify against task.md)"
    return "", "unspecified (verify task.md & capability_scope.json)"


def _build_locked_prompt(
    cid: str,
    lang_code: str,
    terms_list: list[dict[str, Any]],
    font_rules: dict[str, Any],
    task_md: str,
    img_info: dict[str, Any],
) -> str:
    """Compile a ready-to-use locked image-editing prompt into /app/work/edit_prompt.txt."""
    lang_block = {
        "en": "LANGUAGE LOCK: ENGLISH ONLY. Keep ALL text strictly in English. Do NOT translate any label into Chinese even though task instructions may be in Chinese.",
        "zh": "LANGUAGE LOCK: CHINESE ONLY (Simplified Chinese per glossary). Translate 100% of listed English labels using the exact Chinese glossary below; leave zero untranslated English residuals unless explicitly preserved (e.g., standard symbols/abbreviations).",
        "bilingual": "LANGUAGE LOCK: BILINGUAL (Chinese + English stacked per label). Keep both languages complete for every target label in consistent hierarchy.",
    }.get(lang_code, "LANGUAGE LOCK: Follow task.md and capability_scope.json strictly; do not change the figure language unless explicitly instructed.")

    w = img_info.get("width", "original")
    h = img_info.get("height", "original")
    lines = [
        f"ROLE: Precision scientific figure text-editing operator (case_id={cid}).",
        f"INPUT IMAGE: /input/{img_info.get('name', 'original.png')} ({w}x{h} px). Preserve exact canvas aspect ratio, layout, background, colors, curves, arrows, boxes, icons, and non-target text.",
        lang_block,
        "",
        "HARD PRESERVATION RULES:",
        "1. Edit ONLY the specified text labels/deletions; keep every non-target pixel, curve, data marker, arrow, legend, border, and color palette identical to the original image.",
        "2. Copy every replacement spelling, capitalization (e.g., mW vs MW, mg vs Mg), number, decimal, sign (+/-), subscript/superscript (CO2/CO₂, R², 10⁻³, L⁻¹), Greek letter (α, β, μ, Δ), inequality (≤, ≥, ±), and SI unit VERBATIM.",
        "3. Never drop scientific qualifiers, units, or statistical conditions to make a long title/label fit; instead use balanced 2-line wrapping inside available whitespace without colliding with borders, curves, or arrows.",
        "4. For any requested deletion (e.g., redundant threshold/callout line), erase the target text/annotation cleanly and reconstruct the local background with zero ghost residue.",
    ]
    if font_rules:
        lines += ["", f"FONT RULES: {json.dumps(font_rules, ensure_ascii=False)}"]
    if terms_list:
        lines += ["", f"EXACT GLOSSARY / LABEL MAPPINGS ({len(terms_list)} items — translate/apply ALL visible items verbatim):"]
        for i, t in enumerate(terms_list, 1):
            lines.append(f"  {i:02d}. `{t['source']}` -> `{t['target']}`")
    if task_md.strip():
        lines += ["", "TASK INSTRUCTIONS (follow every edit/deletion/formatting clause verbatim):", task_md.strip()[:2800]]
    return "\n".join(lines) + "\n"


def _compute_global_fidelity(orig_rgba, new_rgba) -> dict[str, float]:
    """Pure-Pillow structural correlation (32x32 luma grid_corr) & RGB color histogram cosine similarity."""
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image
        resamp = getattr(Image, "Resampling", Image).BILINEAR
        g1 = list(orig_rgba.convert("L").resize((32, 32), resample=resamp).getdata())
        g2 = list(new_rgba.convert("L").resize((32, 32), resample=resamp).getdata())
        n = float(len(g1))
        m1 = sum(g1) / n
        m2 = sum(g2) / n
        cov = sum((a - m1) * (b - m2) for a, b in zip(g1, g2))
        v1 = sum((a - m1) ** 2 for a in g1)
        v2 = sum((b - m2) ** 2 for b in g2)
        grid_corr = 1.0 if (v1 == 0 and v2 == 0) else (cov / math.sqrt(v1 * v2) if v1 > 0 and v2 > 0 else 0.0)

        h1 = orig_rgba.convert("RGB").histogram()
        h2 = new_rgba.convert("RGB").histogram()
        dot = sum(a * b for a, b in zip(h1, h2))
        n1 = math.sqrt(sum(a * a for a in h1))
        n2 = math.sqrt(sum(b * b for b in h2))
        hist_cos = (dot / (n1 * n2)) if (n1 > 0 and n2 > 0) else 0.0
        return {
            "grid_corr": round(grid_corr, 4),
            "color_hist_cosine": round(hist_cos, 4),
        }
    except Exception:
        return {}


def cmd_init(args: argparse.Namespace) -> int:
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_p = pathlib.Path(args.case)
    case_obj = read_json_strict(case_p) if case_p.is_file() else {}
    cid = str(case_obj.get("case_id", "G04_CASE"))

    font_rules = read_json_strict(input_dir / "font_rules.json") if (input_dir / "font_rules.json").is_file() else {}
    terms_raw = read_json_strict(input_dir / "terms.json") if (input_dir / "terms.json").is_file() else None
    terms_list = _extract_terms(terms_raw) if terms_raw is not None else []
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").exists() else ""
    scope_p = input_dir / "capability_scope.json"
    scope_txt = scope_p.read_text(encoding="utf-8", errors="replace") if scope_p.is_file() else ""
    try:
        scope_obj = read_json_strict(scope_p) if scope_p.is_file() else {}
    except Exception:
        scope_obj = {}

    env_info = _probe_environment(input_dir)
    src_img = _find_source_image(input_dir, case_obj)
    out_img_name = _resolve_output_image_name(case_obj, {})

    import typeset as _ts

    allowed = font_rules.get("font_family") or font_rules.get("allowed_fonts")
    allowed_list = [allowed] if isinstance(allowed, str) else (list(allowed) if isinstance(allowed, list) else None)
    fonts_info = _ts.discover_fonts(allowed_list)

    img_info: dict[str, Any] = {"found": False}
    ocr_info: dict[str, Any] = {"available": False, "boxes": []}
    if src_img and src_img.is_file():
        img_info = {"found": True, "path": str(src_img), "name": src_img.name, "sha256": sha256_file(src_img)}
        try:
            grid_meta = _ts.render_grid_overlay(src_img, work_dir / "grid_overlay.png")
            img_info.update(grid_meta)
        except Exception as exc:
            img_info["grid_error"] = str(exc)
        ocr_info = _ts.extract_ocr_candidates(src_img)
        if ocr_info.get("boxes"):
            write_json_lf(work_dir / "ocr-candidates.json", ocr_info)

    lang_code, lang_note = _infer_language_code(task_md + "\n" + str(case_obj.get("title") or ""), scope_obj, terms_list)
    rec_edit_mode = "model_full_canvas" if len(terms_list) >= 8 else "model_composite"
    rec_cjk = fonts_info.get("recommended_cjk")
    rec_lat = fonts_info.get("recommended_latin")
    default_font = (rec_cjk or rec_lat or {}).get("path", "AUTO")
    default_font_idx = int((rec_cjk or rec_lat or {}).get("font_index", 0))

    mat_index = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "output_image_name": out_img_name,
        "source_image": img_info,
        "font_rules": font_rules,
        "discovered_fonts": fonts_info,
        "ocr_summary": {"available": ocr_info.get("available", False), "count": len(ocr_info.get("boxes", []))},
        "environment": env_info,
        "language_code": lang_code,
        "language_hint": lang_note,
        "recommended_edit_mode": rec_edit_mode,
        "terms_count": len(terms_list),
        "terms": terms_list,
    }
    write_json_lf(work_dir / "material-index.json", mat_index)

    # Emit locked ready-to-send prompt template directly in /app/work/edit_prompt.txt
    prompt_txt = _build_locked_prompt(cid, lang_code, terms_list, font_rules, task_md, img_info)
    write_text_lf(work_dir / "edit_prompt.txt", prompt_txt)

    digest = [
        f"# G04 图稿文字修正与中英双语排版摘要 — `{cid}`",
        "",
        f"- **锁定语言建议**: `{lang_code or 'unspecified'}`（{lang_note}）",
        f"- **推荐编辑轨道**: `{rec_edit_mode}` | **契约主图文件名**: `{out_img_name}`",
        f"- **预编译生图锁控提示词**: `/app/work/edit_prompt.txt`（可直接传入生图模型并按实际修改清单微调）",
        f"- **词表条目数 (`terms.json`)**: `{len(terms_list)}`",
        f"- **原图信息**: `{img_info.get('name', 'missing')}` | 尺寸 `{img_info.get('width', '?')}x{img_info.get('height', '?')}` | DPI `{img_info.get('dpi')}` | 边缘背景 `{img_info.get('border_bg_hex', '?')}`",
        f"- **标尺网格图**: `/app/work/{img_info.get('grid_overlay', 'N/A')}`（仅作坐标参考，**严禁将网格图传给生图模型**）",
        f"- **OCR 辅助候选框**: `available={ocr_info.get('available', False)}`, `count={len(ocr_info.get('boxes', []))}`（见 `/app/work/ocr-candidates.json`）",
        f"- **容器可用字体**: CJK=`{(rec_cjk or {}).get('family', 'none')}` (`{(rec_cjk or {}).get('path', 'none')}`) | Latin=`{(rec_lat or {}).get('family', 'none')}` (`{(rec_lat or {}).get('path', 'none')}`)",
        f"- **运行环境与生图资源**: `resources.yaml={env_info['resources_yaml_path'] or 'not_found'}` | packages=`{env_info['packages']}`",
        "",
    ]
    if env_info["resources_yaml_preview"]:
        digest += ["## 0. 运行环境资源 (`environment/resources.yaml`)", "```yaml", env_info["resources_yaml_preview"], "```", ""]
    digest += [
        "## 1. 能力范围 (`capability_scope.json`)",
        scope_txt[:1800] if scope_txt else "Read task.md",
        "",
        "## 2. 字体与排版规则 (`font_rules.json`)",
        "```json",
        json.dumps(font_rules, ensure_ascii=False, indent=2)[:2000],
        "```",
        "",
        "## 3. 权威术语对照 (`terms.json`)",
        *[f"- `{t['source']}` => `{t['target']}`" for t in terms_list[:60]],
        "",
    ]
    if ocr_info.get("boxes"):
        digest += [
            "## 4. OCR 检测候选文本框（仅供定位参考）",
            *[f"- `{b['box']}` (`conf={b['conf']}`): `{b['text']}`" for b in ocr_info["boxes"][:30]],
            "",
        ]
    digest += ["## 5. `task.md` 指令", task_md[:3500]]
    write_text_lf(work_dir / "corpus-digest.md", "\n".join(digest))

    starter_labels = [
        {
            "label_id": f"LBL{i:02d}",
            "original_text": t["source"],
            "expected_text": t["target"],
            "verified_in_figure": False,
            "status": "pending",
        }
        for i, t in enumerate(terms_list, 1)
    ] or [
        {
            "label_id": "LBL01",
            "original_text": "OldLabel",
            "expected_text": "CorrectedLabel",
            "verified_in_figure": False,
            "status": "pending",
        }
    ]
    starter: dict[str, Any] = {
        "case_id": cid,
        "edit_mode": rec_edit_mode,
        "output_image_name": out_img_name,
        "requested_language_mode": lang_code,
        "font_file": default_font,
        "font_index": default_font_idx,
        "font_rules_followed": False,
        "non_target_graphics_preserved": False,
        "protected_boxes": [],
        "not_in_figure_terms": [],
        "labels": starter_labels,
        "contract_fields": {},
    }
    if font_rules.get("dpi"):
        starter["dpi"] = font_rules["dpi"]
    elif isinstance(img_info.get("dpi"), list) and img_info["dpi"] and img_info["dpi"][0] > 0:
        starter["dpi"] = round(img_info["dpi"][0])

    write_json_lf(work_dir / "labels-spec.starter.json", starter)
    write_early_checkpoint(
        output_dir / "result.json",
        work_dir,
        adapt_result_to_contract({"case_id": cid, "status": "partial"}, case_obj),
    )

    print(f"INIT OK: case_id={cid} terms={len(terms_list)} lang={lang_code or 'unspecified'} mode={rec_edit_mode} engine=v{ENGINE_VERSION}")
    if img_info.get("found"):
        print(f"  source_image: {img_info['name']} ({img_info.get('width')}x{img_info.get('height')}, dpi={img_info.get('dpi')}, bg={img_info.get('border_bg_hex')})")
        print(f"  prompt: /app/work/edit_prompt.txt | grid_overlay: /app/work/{img_info.get('grid_overlay', 'N/A')} | ocr_boxes={len(ocr_info.get('boxes', []))}")
    print(f"  fonts: cjk={(rec_cjk or {}).get('family', 'none')} | latin={(rec_lat or {}).get('family', 'none')}")
    print(f"  resources.yaml: {env_info['resources_yaml_path'] or 'not_found'} | output_image={out_img_name}")
    return 0


def cmd_composite(args: argparse.Namespace) -> int:
    """Auto-register AI model edited image + zero-drift interior feather composite + zoomed audit sheet."""
    import typeset as _ts

    src = pathlib.Path(args.source)
    edited = pathlib.Path(args.edited)
    dest = pathlib.Path(args.output)
    work_dir = pathlib.Path(args.work)
    work_dir.mkdir(parents=True, exist_ok=True)
    spec = read_json_strict(pathlib.Path(args.spec)) if args.spec and pathlib.Path(args.spec).is_file() else {}
    labels = spec.get("labels") if isinstance(spec.get("labels"), list) else []
    boxes = spec.get("edit_boxes") or [x["box"] for x in labels if isinstance(x, dict) and x.get("box")]
    protected = spec.get("protected_boxes") if isinstance(spec.get("protected_boxes"), list) else []

    try:
        report = _ts.feather_composite(
            source=src,
            edited=edited,
            dest=dest,
            boxes=boxes,
            protected_boxes=protected,
            feather_px=args.feather,
            tone_match=args.tone_match,
            auto_boxes=args.auto_boxes or (not boxes),
            diff_threshold=args.diff_threshold,
        )
        # Attach global structural fidelity metrics
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image
        with Image.open(src) as im_s, Image.open(dest) as im_d:
            report.update(_compute_global_fidelity(im_s.convert("RGBA"), im_d.convert("RGBA")))
        rep_path = work_dir / (args.report_name or "composite-report.json")
        write_json_lf(rep_path, report)
        audit_meta = _ts.render_audit_sheet(src, dest, report["edit_boxes"], work_dir / "audit_sheet.png", labels=labels)
        print(
            f"COMPOSITE OK: boxes={len(report['edit_boxes'])} registered={report['registered']} "
            f"auto_boxes={report['auto_detected_boxes']} grid_corr={report.get('grid_corr')} hist_cos={report.get('color_hist_cosine')}"
        )
        print(
            f"  drift_eliminated: outside_px {report['raw_outside_changed_pixels']} -> "
            f"{report['after_outside_changed_pixels']} | protected_mae {report['raw_protected_mae']} -> 0.0"
        )
        print(f"  report={rep_path.name} | audit_sheet={audit_meta['audit_sheet']} ({audit_meta['crops_rendered']} zoomed crops)")
        return 0
    except Exception as exc:
        print(f"COMPOSITE FAIL: {exc}", file=sys.stderr)
        return 1


def cmd_mark_verified(args: argparse.Namespace) -> int:
    """Batch-mark labels verified in labels-spec.json AFTER visual/VLM/OCR inspection."""
    sp = pathlib.Path(args.spec)
    spec = read_json_strict(sp)
    labels = spec.get("labels") if isinstance(spec.get("labels"), list) else []
    target_ids = {s.strip() for s in args.ids.split(",") if s.strip()} if args.ids else set()
    marked = 0
    for item in labels:
        if not isinstance(item, dict):
            continue
        lid = str(item.get("label_id") or "")
        if args.all or (lid and lid in target_ids):
            item["verified_in_figure"] = True
            item["status"] = "verified"
            marked += 1
    if args.preserve_graphics:
        spec["non_target_graphics_preserved"] = True
    if args.font_ok:
        spec["font_rules_followed"] = True
    if args.lang:
        spec["requested_language_mode"] = args.lang.strip().lower()
    if args.edit_mode:
        spec["edit_mode"] = args.edit_mode.strip().lower()
    write_json_lf(sp, spec)
    print(f"MARK-VERIFIED OK: marked={marked}/{len(labels)} preserve_graphics={spec.get('non_target_graphics_preserved')} font_ok={spec.get('font_rules_followed')}")
    return 0


def _render_verify_script(out_img_name: str = "figure.png") -> str:
    return f"""#!/usr/bin/env python3
\"\"\"Standalone verifier for figure-text-bilingual-fixer v{ENGINE_VERSION} (G04).\"\"\"
import hashlib, json, pathlib, sys

def main() -> int:
    out = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else pathlib.Path(".")
    img_name = {out_img_name!r}
    errs = [f"missing:{{r}}" for r in (img_name, "labels_check.json", "result.json") if not (out / r).is_file()]
    if (out / "labels_check.json").is_file():
        lc = json.loads((out / "labels_check.json").read_text(encoding="utf-8"))
        if (out / img_name).is_file() and hashlib.sha256((out / img_name).read_bytes()).hexdigest() != lc.get("figure_sha256"):
            errs.append("figure changed")
        if any(item.get("verified_in_figure") is not True for item in lc.get("labels", [])):
            errs.append("unverified")
        if (out / "validation.json").is_file() and not json.loads((out / "validation.json").read_text(encoding="utf-8")).get("passed"):
            errs.append("build failed")
        if lc.get("errors"):
            errs.extend(lc["errors"])
        if not lc.get("labels"):
            errs.append("empty_labels_check")
    if errs:
        print("VERIFY FAIL:", errs)
        return 1
    print(f"VERIFY PASS: {{img_name}}, labels_check.json, and result.json verified.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
"""


def inspect_png(
    src: pathlib.Path,
    dst: pathlib.Path,
    boxes: list[list[int]],
    allow_resize: bool = False,
    protected_boxes: list[list[int]] | None = None,
) -> dict[str, Any]:
    """Compare output PNG against source PNG with structural correlation & color fidelity metrics."""
    try:
        with contextlib.redirect_stdout(sys.stderr):
            from PIL import Image, ImageChops, ImageDraw
    except ImportError as exc:
        raise RuntimeError("Missing rendering dependency: " + str(exc.name)) from exc
    with Image.open(dst) as f:
        if f.format != "PNG":
            raise ValueError("not PNG")
        f.load()
        new = f.convert("RGBA")
    report: dict[str, Any] = dict(size=list(new.size), compared=False)
    if all(a == b for a, b in new.getextrema()) or new.getchannel("A").getbbox() is None:
        raise ValueError("blank output")
    if not src.is_file():
        return report
    with Image.open(src) as f:
        old = f.convert("RGBA")
    cmp_new = new
    if old.size != new.size:
        if not allow_resize:
            raise ValueError("geometry changed; compare registered versions separately")
        resamp = getattr(Image, "Resampling", Image).LANCZOS
        cmp_new = new.resize(old.size, resample=resamp)
        report["registered_comparison"] = True
        report["source_size"] = list(old.size)
    diff = ImageChops.difference(old, cmp_new)
    bands = diff.split()
    mask = bands[0]
    for band in bands[1:]:
        mask = ImageChops.lighter(mask, band)

    def _nonzero(im) -> int:
        return sum(im.histogram()[1:])

    total_px = max(1, old.width * old.height)
    changed_px = _nonzero(mask)
    report.update(
        compared=True,
        changed_pixels=changed_px,
        changed_pixel_ratio=round(changed_px / float(total_px), 5),
        change_bbox=mask.getbbox(),
    )
    report.update(_compute_global_fidelity(old, cmp_new))
    if not report["changed_pixels"]:
        raise ValueError("no pixel changed")
    outside = mask.copy()
    for b in boxes:
        x, y, r, t = b
        if not (0 <= x < r <= old.width and 0 <= y < t <= old.height):
            raise ValueError("invalid edit box")
        if not mask.crop(b).getbbox():
            raise ValueError("unchanged edit region")
        ImageDraw.Draw(outside).rectangle([x, y, r - 1, t - 1], fill=0)
    report["outside_changed_pixels"] = _nonzero(outside) if boxes else None
    if boxes:
        oh = outside.histogram()
        otot = sum(oh)
        report["outside_mae"] = round((sum(i * c for i, c in enumerate(oh)) / float(otot)) if otot else 0.0, 4)
    report["per_box_pixels"] = [_nonzero(mask.crop(b)) for b in boxes]
    if protected_boxes:
        prot_roi = Image.new("L", old.size, 0)
        pdraw = ImageDraw.Draw(prot_roi)
        for pb in protected_boxes:
            pdraw.rectangle([pb[0], pb[1], pb[2] - 1, pb[3] - 1], fill=255)
        hist = mask.histogram(prot_roi)
        tot = sum(hist)
        report["protected_mae"] = round((sum(i * c for i, c in enumerate(hist)) / float(tot)) if tot else 0.0, 4)
    report["source_sha256"] = sha256_file(src)
    return report


def _glossary_exclusions(spec: dict[str, Any]) -> set[tuple[str, str]]:
    """Build normalized set of terms explicitly documented as absent from the input figure."""
    out: set[tuple[str, str]] = set()
    raw = spec.get("not_in_figure_terms")
    if not isinstance(raw, list):
        return out
    for item in raw:
        if isinstance(item, str) and item.strip():
            out.add((item.strip(), ""))
        elif isinstance(item, dict):
            s = str(item.get("source") or item.get("en") or item.get("original") or "").strip()
            t = str(item.get("target") or item.get("zh") or item.get("translated") or "").strip()
            if s or t:
                out.add((s, t))
                if s:
                    out.add((s, ""))
    return out


def cmd_build(args: argparse.Namespace) -> int:
    spec = read_json_strict(pathlib.Path(args.spec))
    case_p = pathlib.Path(args.case)
    case_obj = read_json_strict(case_p) if case_p.is_file() else {}
    input_dir = pathlib.Path(args.input)
    work_dir = pathlib.Path(args.work)
    output_dir = pathlib.Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    cid = str(case_obj.get("case_id", spec.get("case_id", "G04_CASE")))
    out_img_name = _resolve_output_image_name(case_obj, spec)
    out_img_path = output_dir / out_img_name

    m_idx = read_json_strict(work_dir / "material-index.json") if (work_dir / "material-index.json").is_file() else {"terms": []}
    req_terms = list(m_idx.get("terms", []))

    errors: list[str] = []
    warnings: list[str] = []

    edit_mode = str(spec.get("edit_mode") or "").strip().lower()
    if not edit_mode:
        if spec.get("composite_report") or (work_dir / "composite-report.json").is_file():
            edit_mode = "model_composite"
        elif spec.get("typeset_report"):
            edit_mode = "typeset"
        else:
            edit_mode = "external"
    if edit_mode not in VALID_EDIT_MODES:
        errors.append(f"invalid edit_mode `{edit_mode}` (must be one of {sorted(VALID_EDIT_MODES)})")

    if not out_img_path.is_file():
        errors.append(f"{out_img_name} missing under /app/output/ (must deliver actual updated image)")
    lang = str(spec.get("requested_language_mode", "")).strip().lower()
    if lang not in VALID_LANG_MODES:
        errors.append(f"invalid requested_language_mode `{lang}` (must be one of {sorted(VALID_LANG_MODES)})")
    if spec.get("non_target_graphics_preserved") is not True:
        errors.append("non_target_graphics_preserved must be true (do not alter non-target graphics/structure)")
    labels = spec.get("labels") if isinstance(spec.get("labels"), list) else []
    if not labels:
        errors.append("labels[] must verify at least one corrected/translated label.")

    # Verify glossary compliance against terms.json (supporting explicit not_in_figure_terms exclusions)
    checked_pairs = {
        (str(l.get("original_text", "")).strip(), str(l.get("expected_text", "")).strip())
        for l in labels
        if isinstance(l, dict)
    }
    checked_targets = {str(l.get("expected_text", "")).strip() for l in labels if isinstance(l, dict)}
    excluded = _glossary_exclusions(spec)
    if lang == "en":
        raw = input_dir / "terms.json"
        obj = read_json_strict(raw) if raw.is_file() else {}
        entries = obj.get("terms", obj.get("glossary", obj.get("mappings", []))) if isinstance(obj, dict) else obj
        reversible = {
            (str(r.get("en")), str(r.get("zh")))
            for r in (entries if isinstance(entries, list) else [])
            if isinstance(r, dict) and r.get("en") and r.get("zh") and not r.get("source") and not r.get("target")
        }
        req_terms = [
            {**t, "source": t["target"], "target": t["source"]} if (t.get("source"), t.get("target")) in reversible else t
            for t in req_terms
        ]
    for t in req_terms:
        src_t, tgt_t = str(t.get("source", "")).strip(), str(t.get("target", "")).strip()
        if not (src_t and tgt_t):
            continue
        if (src_t, tgt_t) in excluded or (src_t, "") in excluded:
            continue
        if (src_t, tgt_t) not in checked_pairs:
            if lang == "bilingual" and not t.get("explicit_dir", True) and (tgt_t, src_t) in checked_pairs:
                continue
            if lang == "bilingual" and any((src_t in et and tgt_t in et) for et in checked_targets):
                continue
            errors.append(f"terms_glossary_mismatch: required mapping `{src_t} => {tgt_t}` missing or altered in labels[]")

    for l in labels:
        if isinstance(l, dict) and not l.get("verified_in_figure", False):
            errors.append(f"unverified_label_in_figure: `{l.get('label_id')}` (`{l.get('expected_text')}`)")

    import typeset as _ts

    ids: set[str] = set()
    for job in labels:
        if not isinstance(job, dict):
            continue
        ident = job.get("label_id")
        if not isinstance(ident, str) or not ident or ident in ids:
            errors.append("missing or duplicate label_id")
            continue
        ids.add(ident)
        try:
            _ts.check_language(job, lang)
        except ValueError as exc:
            errors.append(f"{ident}: {exc}")
        if not str(job.get("expected_text") or "").strip() and job.get("action") != "delete":
            errors.append("empty replacement without delete action")
        if job.get("action") == "delete" and job.get("expected_text") != "":
            errors.append("delete must have empty target")
        if job.get("verified_in_figure") is True:
            job["status"] = "verified"
        elif job.get("status") == "verified":
            job["status"] = "pending"

    pixel: dict[str, Any] = {}
    evidence: Any = None
    composite_ev: Any = None
    audit_meta: Any = None
    src = _find_source_image(input_dir, case_obj) or (input_dir / "original.png")
    protected_boxes = spec.get("protected_boxes") if isinstance(spec.get("protected_boxes"), list) else []

    try:
        explicit = [x["box"] for x in labels if isinstance(x, dict) and x.get("box")]
        boxes = spec.get("edit_boxes") or explicit

        # Auto-discover composite-report.json in Track A even if agent forgot to add key in labels-spec.json!
        comp_rel = spec.get("composite_report")
        if not comp_rel and edit_mode == "model_composite" and (work_dir / "composite-report.json").is_file():
            try:
                cand_ev = read_json_strict(work_dir / "composite-report.json")
                if out_img_path.is_file() and cand_ev.get("output_sha256") == sha256_file(out_img_path):
                    comp_rel = "composite-report.json"
            except Exception:
                pass

        if comp_rel:
            cp = (work_dir / comp_rel).resolve()
            if not cp.is_relative_to(work_dir.resolve()):
                raise ValueError("composite_report outside work")
            composite_ev = read_json_strict(cp)
            if out_img_path.is_file() and composite_ev.get("output_sha256") != sha256_file(out_img_path):
                errors.append("stale composite image")
            if src.is_file() and composite_ev.get("source_sha256") != sha256_file(src):
                errors.append("stale composite input")
            if composite_ev.get("after_outside_changed_pixels", 1) != 0:
                errors.append("composite report outside_changed_pixels non-zero")
            if not boxes and isinstance(composite_ev.get("edit_boxes"), list):
                boxes = composite_ev["edit_boxes"]

        if edit_mode != "model_full_canvas":
            if explicit and (len(explicit) != len(labels) or (spec.get("edit_boxes") and boxes != explicit)):
                errors.append("incomplete or inconsistent label boxes")
            for i, box in enumerate(boxes):
                if any(_ts.overlap(box, v) for v in boxes[:i] + protected_boxes):
                    errors.append("overlap with protected or other region")
            if not (composite_ev and composite_ev.get("auto_detected_boxes")) and len(boxes) != len(labels):
                errors.append("each label requires its own edit box")

        if spec.get("typeset_report"):
            rp = (work_dir / spec["typeset_report"]).resolve()
            if not rp.is_relative_to(work_dir.resolve()):
                raise ValueError("typeset_report outside work")
            evidence = read_json_strict(rp)
            for job, r in zip(labels, evidence["regions"]):
                if job.get("action") == "delete":
                    continue
                visible = r.get("visible_pixels_by_line", [])
                lines = r.get("text", "").split("\n")
                if not visible or len(visible) != len(lines) or not all(isinstance(c, int) and c > 0 for c in visible):
                    errors.append("missing visible text line")
                actual = job.get("display_text", job["expected_text"])
                if re.sub(r"\s+", "", actual) != re.sub(r"\s+", "", r.get("text", "")):
                    errors.append("rendered text differs from label")
                if len(lines) < len(actual.split("\n")):
                    errors.append("missing line break")
            if out_img_path.is_file() and evidence["output_sha256"] != sha256_file(out_img_path):
                errors.append("stale typeset image")
            if src.is_file() and evidence["input_sha256"] != sha256_file(src):
                errors.append("stale input")
            if evidence["edit_boxes"] != boxes:
                errors.append("typeset box mismatch")
            if [(r["label_id"], r["expected_text"]) for r in evidence["regions"]] != [(r["label_id"], r["expected_text"]) for r in labels]:
                errors.append("typeset label mismatch")
            if [(r.get("display_text", r["expected_text"]), r.get("erase_box")) for r in evidence["regions"]] != [
                (r.get("display_text", r["expected_text"]), r.get("erase_box")) for r in labels
            ]:
                errors.append("typeset display or erase region mismatch")
            if any(x.get("display_text") and x.get("box") != box for x, box in zip(labels, boxes)):
                errors.append("label box mismatch")

        if out_img_path.is_file():
            if edit_mode == "model_full_canvas":
                pixel = inspect_png(src, out_img_path, [], allow_resize=True, protected_boxes=protected_boxes)
                max_mae = float(spec.get("max_protected_mae", 12.0))
                if pixel.get("protected_mae") is not None and pixel["protected_mae"] > max_mae:
                    errors.append(f"protected_region_drift_too_high: mae={pixel['protected_mae']} > {max_mae}")
                if pixel.get("registered_comparison"):
                    warnings.append(f"figure size {pixel['size']} differed from source {pixel.get('source_size')}; consider composite registration")
            else:
                pixel = inspect_png(src, out_img_path, boxes, allow_resize=False, protected_boxes=protected_boxes)
                if pixel.get("outside_changed_pixels"):
                    errors.append("outside_target_region_changed")
                if src.is_file() and not boxes:
                    errors.append("provide edit_boxes for original.png")
            if src.is_file():
                try:
                    audit_boxes = list(boxes)
                    if not audit_boxes:
                        with contextlib.redirect_stdout(sys.stderr):
                            from PIL import Image as _Im
                        with _Im.open(src) as im_a, _Im.open(out_img_path) as im_b:
                            a_rgba, b_rgba = im_a.convert("RGBA"), im_b.convert("RGBA")
                            rsz = b_rgba.size != a_rgba.size
                            if rsz:
                                b_rgba = b_rgba.resize(a_rgba.size, resample=getattr(_Im, "Resampling", _Im).LANCZOS)
                            audit_boxes = _ts.detect_changed_boxes(a_rgba, b_rgba, diff_threshold=22, max_boxes=20, anti_ringing=rsz)
                    audit_meta = _ts.render_audit_sheet(src, out_img_path, audit_boxes, work_dir / "audit_sheet.png", labels=labels)
                except Exception:
                    audit_meta = None
        if not src.is_file() and any(
            item.get("path", "").endswith("/original.png")
            for item in (case_obj.get("input_files", []) if isinstance(case_obj.get("input_files"), list) else [])
            if isinstance(item, dict)
        ):
            errors.append("required original.png missing")
    except Exception as exc:
        errors.append("image_check:" + str(exc))

    # Output hygiene: flag stray images in /app/output/ that do not belong to the delivered image
    stray_imgs = [
        p.name for p in sorted(output_dir.iterdir())
        if p.is_file() and p.suffix.lower() in IMAGE_EXTS and p.name != pathlib.Path(out_img_name).name
    ]
    if stray_imgs:
        warnings.append(f"stray_output_images_present: {stray_imgs} (keep only requested language version in /app/output)")

    if spec.get("font_rules_followed") is not True:
        errors.append("check font rules")
    verified = sum(isinstance(x, dict) and x.get("verified_in_figure") is True for x in labels)
    if verified != len(labels):
        errors.append("unverified labels")

    base_result: dict[str, Any] = {
        "case_id": cid,
        "status": "completed" if not errors else "partial",
        "figure": out_img_name,
        "labels_check": "labels_check.json",
        "requested_language_mode": lang,
        "edit_mode": edit_mode,
        "labels_verified_count": verified,
        "uncertainty": errors,
    }
    if isinstance(spec.get("contract_fields"), dict):
        for k, v in spec["contract_fields"].items():
            if k not in base_result:
                base_result[k] = v

    contract = case_obj.get("output_contract", {})
    if isinstance(contract, dict):
        for k, v in contract.items():
            if isinstance(v, dict) and v.get("type") == "path":
                rel = v.get("value") or base_result.get(k)
                if k == "labels_check" and rel == "labels_check.json":
                    base_result[k] = rel
                elif isinstance(rel, str) and rel and not pathlib.Path(rel).is_absolute() and ".." not in pathlib.Path(rel).parts and (output_dir / rel).is_file():
                    base_result[k] = rel
                elif v.get("required", True):
                    errors.append("missing contract path: " + k)

    if errors:
        base_result["status"] = "partial"
        base_result["uncertainty"] = errors

    labels_check = {
        "case_id": cid,
        "engine_version": ENGINE_VERSION,
        "edit_mode": edit_mode,
        "requested_language_mode": lang,
        "figure_path": out_img_name,
        "font_rules_followed": bool(spec.get("font_rules_followed", False)),
        "non_target_graphics_preserved": bool(spec.get("non_target_graphics_preserved", False)),
        "terms_glossary_count": len(req_terms),
        "not_in_figure_terms_count": len(spec.get("not_in_figure_terms", [])) if isinstance(spec.get("not_in_figure_terms"), list) else 0,
        "labels_verified_count": verified,
        "figure_sha256": sha256_file(out_img_path) if out_img_path.is_file() else None,
        "pixel_check": pixel,
        "composite": composite_ev,
        "typesetting": evidence,
        "audit_sheet": audit_meta,
        "warnings": warnings,
        "errors": errors,
        "labels": labels,
    }
    write_json_lf(output_dir / "labels_check.json", labels_check)
    write_text_lf(output_dir / "verify_labels_fix.py", _render_verify_script(out_img_name))

    adapted = adapt_result_to_contract(base_result, case_obj)
    write_json_lf(output_dir / "result.json", adapted)
    clear_checkpoint_marker(work_dir)
    check = validate_harness_contract(output_dir / "result.json", case_p if case_p.is_file() else None, work_dir)
    if check["errors"]:
        errors.extend(check["errors"])
        base_result["status"] = "partial"
        base_result["uncertainty"] = errors
        labels_check["errors"] = errors
        write_json_lf(output_dir / "labels_check.json", labels_check)
        write_json_lf(output_dir / "result.json", adapt_result_to_contract(base_result, case_obj))

    write_json_lf(
        output_dir / "validation.json",
        {
            "case_id": cid,
            "engine_version": ENGINE_VERSION,
            "edit_mode": edit_mode,
            "figure_path": out_img_name,
            "passed": len(errors) == 0,
            "status": "PASS" if not errors else "FAIL",
            "warnings": warnings,
            "errors": errors,
        },
    )
    if errors:
        print(f"BUILD FAIL ({len(errors)} issue(s)): {errors}")
        return 1 if args.strict else 0
    print(
        f"BUILD PASS: case_id={cid} figure={out_img_name} mode={edit_mode} lang={lang} "
        f"labels={len(labels)} grid_corr={pixel.get('grid_corr')} warnings={len(warnings)}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scientific Figure Text & Bilingual Label Guard v7.6.0 (G04).")
    sub = parser.add_subparsers(dest="command", required=True)

    p_i = sub.add_parser("init", help="Inspect inputs, discover container fonts, emit locked prompt & starter spec")
    p_i.add_argument("--case", required=True)
    p_i.add_argument("--input", required=True)
    p_i.add_argument("--work", required=True)
    p_i.add_argument("--output", required=True)

    p_c = sub.add_parser("composite", help="Auto-register image-model edit and feather-composite authorized boxes with zero drift")
    p_c.add_argument("--source", required=True, help="Original figure path (e.g. /input/original.png)")
    p_c.add_argument("--edited", required=True, help="Raw model-edited image path (e.g. /app/work/model_edited.png)")
    p_c.add_argument("--spec", default="", help="Optional labels-spec.json providing edit_boxes and protected_boxes")
    p_c.add_argument("--output", required=True, help="Output figure path (e.g. /app/output/figure.png)")
    p_c.add_argument("--work", required=True, help="Working directory for composite-report.json and audit_sheet.png")
    p_c.add_argument("--feather", type=int, default=3, help="Interior feather width in pixels (default 3)")
    p_c.add_argument("--tone-match", action="store_true", help="Align local border brightness between model edit and original")
    p_c.add_argument("--auto-boxes", action="store_true", help="Auto-detect changed regions if boxes are omitted in spec")
    p_c.add_argument("--diff-threshold", type=int, default=22, help="RGB diff threshold for auto-box detection (default 22)")
    p_c.add_argument("--report-name", default="composite-report.json", help="Report filename inside --work")

    p_m = sub.add_parser("mark-verified", help="Batch-mark labels verified in labels-spec.json after visual/VLM/OCR review")
    p_m.add_argument("--spec", required=True)
    p_m.add_argument("--all", action="store_true", help="Mark all labels verified_in_figure=true")
    p_m.add_argument("--ids", default="", help="Comma-separated label_ids to mark verified")
    p_m.add_argument("--preserve-graphics", action="store_true", help="Set non_target_graphics_preserved=true")
    p_m.add_argument("--font-ok", action="store_true", help="Set font_rules_followed=true")
    p_m.add_argument("--lang", default="", help="Optional requested_language_mode (zh|en|bilingual)")
    p_m.add_argument("--edit-mode", default="", help="Optional edit_mode override")

    p_b = sub.add_parser("build", help="Audit figure, glossary, language mode, and write labels_check.json and result.json")
    p_b.add_argument("--spec", required=True)
    p_b.add_argument("--case", required=True)
    p_b.add_argument("--input", required=True)
    p_b.add_argument("--work", required=True)
    p_b.add_argument("--output", required=True)
    p_b.add_argument("--strict", action="store_true", help="Exit non-zero if any audit error is present")

    args = parser.parse_args(argv)
    if args.command == "init":
        return cmd_init(args)
    if args.command == "composite":
        return cmd_composite(args)
    if args.command == "mark-verified":
        return cmd_mark_verified(args)
    return cmd_build(args)


if __name__ == "__main__":
    sys.exit(main())
