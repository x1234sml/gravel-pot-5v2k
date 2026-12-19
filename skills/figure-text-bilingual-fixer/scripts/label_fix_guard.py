#!/usr/bin/env python3
"""Scientific figure text correction & bilingual typography toolkit (v7.2.0) for G04.

Pure-stdlib-first CLI with three subcommands:
  - inspect   : probe inputs, heterogeneous output_contract, source figures (raster + SVG),
                quantitative visual-width pre-budgeting (atomic wrap + 3-tier layout + LaTeX->Unicode),
                environment/font capabilities, and 4-channel routing (G / V / P / D).
  - patch-svg : optional lossless Channel-V helper for editable SVG <text>/<tspan> updates
                with panel/occurrence disambiguation, atomic multi-line wrapping, and raster export.
  - audit     : deterministic post-delivery verifier (contract schema, zero meta-key leaks,
                scalar 0/False preservation, binary image/SVG integrity, equivalence-folded
                scientific symbols/units/qualifiers, single-language hygiene, honest degradation).
"""

from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import contextlib
import csv
import importlib.util
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from typing import Any

ENGINE_VERSION = "7.3.0"

SCHEMA_META_KEYS = {
    "$schema", "$id", "$defs", "definitions", "type", "properties", "required",
    "additionalProperties", "items", "description", "title", "enum", "default",
    "allOf", "anyOf", "oneOf", "$ref", "examples", "format", "minItems", "maxItems",
}
IMG_OUT_FIELDS = (
    "figure", "output_image", "updated_image", "output_images", "image_path",
    "images", "edited_image", "edited_figure_path", "revised_image", "figure_path",
    "output_figure", "final_image", "result_image", "artifacts",
)
CHECK_OUT_FIELDS = (
    "label_checks", "label_verification", "labels_check", "label_audit_table",
    "audit_table", "label_results", "text_checks", "checks", "labels", "verification",
)
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".svg", ".pdf", ".bmp", ".tif", ".tiff")
RASTER_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
LATIN_RE = re.compile(r"[A-Za-z]")
NUM_UNIT_RE = re.compile(
    r"(?<!\d)\d+(?:\.\d+)?(?:\s*[×x]\s*10[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+)?"
    r"(?:\s*(?:mg/mL|μg/mL|µg/mL|cm⁻²|cm\^-2|m²|m\^2|L⁻¹|L\^-1|s⁻¹|s\^-1|"
    r"kHz|MHz|GHz|keV|MeV|kPa|MPa|GPa|mmol|µM|μM|mM|nM|pM|µm|μm|nm|ms|min|"
    r"Hz|eV|mV|mA|mW|MW|kW|Pa|mol|kg|mg|µg|μg|mL|µL|μL|℃|°C|%|‰|ppm|ppb|Ω|s|h|V|A|K|g|L|W))?"
    r"(?![A-Za-z0-9])"
)
STAT_P_RE = re.compile(r"(?i)(?<![A-Za-z0-9])p\s*[<≤=>]\s*\d+(?:\.\d+)?")
STAT_N_RE = re.compile(r"(?i)(?<![A-Za-z0-9])n\s*=\s*\d+")
STAT_R2_RE = re.compile(r"(?i)(?<![A-Za-z0-9])r(?:²|\^2)\s*=\s*\d+(?:\.\d+)?")
PAREN_COND_RE = re.compile(r"[\(（]([^()（）]{1,72})[\)）]")

CORE_SYMBOLS = set("%‰℃°µμ±×Ω≤≥≈Δαβγλσρ⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻₀₁₂₃₄₅₆₇₈₉")

LATEX_TO_UNICODE: list[tuple[str, str]] = [
    (r"\Delta", "Δ"), (r"\alpha", "α"), (r"\beta", "β"), (r"\gamma", "γ"),
    (r"\lambda", "λ"), (r"\sigma", "σ"), (r"\mu", "µ"), (r"\um", "µm"),
    (r"\uM", "µM"), (r"\pm", "±"), (r"\times", "×"), (r"\leq", "≤"),
    (r"\geq", "≥"), (r"\approx", "≈"), (r"\Omega", "Ω"),
    (r"^{\circ}C", "°C"), (r"^\circ C", "°C"), (r"^{\circ}", "°"),
    ("CO_2", "CO₂"), ("H_2O", "H₂O"), ("O_2", "O₂"), ("N_2", "N₂"),
    ("Fe_2O_3", "Fe₂O₃"), ("TiO_2", "TiO₂"), ("SiO_2", "SiO₂"),
    ("cm^{-2}", "cm⁻²"), ("cm^-2", "cm⁻²"), ("m^{-2}", "m⁻²"),
    ("L^{-1}", "L⁻¹"), ("L^-1", "L⁻¹"), ("s^{-1}", "s⁻¹"),
    ("m^2", "m²"), ("cm^2", "cm²"), ("^{-1}", "⁻¹"), ("^-1", "⁻¹"),
    ("^2", "²"), ("^3", "³"),
]

ATOMIC_UNIT_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?(?:\s*[×x]\s*10[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+)?(?:[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+)?)\s+"
    r"(mg/mL|μg/mL|µg/mL|cm⁻²|cm\^-2|m²|m\^2|L⁻¹|s⁻¹|kPa|MPa|GPa|kHz|MHz|keV|MeV|"
    r"mmol|µM|μM|mM|nM|pM|µm|μm|ms|min|mL|µL|μL|Pa|Hz|eV|mol|mW|MW|kW|℃|°C|%|‰|Ω|nm|s|h|V|A|K|g|L|W)"
)
ATOMIC_STAT_PATTERN = re.compile(r"(?i)\b([pn]|r²|r\^2)\s*([<≤=>])\s*(\d+(?:\.\d+)?)")


def _is_empty_val(val: Any) -> bool:
    return val is None or val == "" or val == [] or val == {}


def _is_img_field(name: str) -> bool:
    nl = name.lower()
    if any(x in nl for x in ("label", "check", "audit", "verif", "table", "input", "source", "original")):
        return False
    return any(x in nl for x in ("image", "figure", "fig", "img", "artifact", "path", "png", "svg"))


def _is_check_field(name: str) -> bool:
    nl = name.lower()
    return any(x in nl for x in ("label", "check", "audit", "verif", "table"))


def _is_literal_secret(line: str) -> bool:
    """Return True only for literal hardcoded secrets; preserve api_key_env and ${ENV_VAR} pointers."""
    s = line.strip()
    if not s or s.startswith("#"):
        return False
    m = re.match(r"^([A-Za-z0-9_.-]+)\s*[:=]\s*(.+)$", s)
    if not m:
        return False
    k, val = m.group(1).strip().lower(), m.group(2).strip().strip("\"'")
    if k.endswith(("_env", "_var", "_name")):
        return False
    if not any(tok in k for tok in ("api_key", "apikey", "token", "secret", "password", "passwd")):
        return False
    if not val or val.startswith(("$", "${", "<", "YOUR_", "REPLACE_")) or re.fullmatch(r"[A-Z][A-Z0-9_]{2,}", val):
        return False
    return len(val) >= 8


def resolve_io_paths(input_arg: str, output_arg: str, work_arg: str) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, pathlib.Path, pathlib.Path]:
    inp = pathlib.Path(input_arg)
    outp = pathlib.Path(output_arg)
    in_dir, case_j = (inp.parent, inp) if (inp.is_file() or inp.suffix.lower() == ".json") else (inp, inp / "case.json")
    out_dir, res_j = (outp.parent, outp) if (outp.is_file() or outp.suffix.lower() == ".json") else (outp, outp / "result.json")
    return in_dir, case_j, out_dir, res_j, pathlib.Path(work_arg)


def resolve_input_ref(ref: str, input_dir: pathlib.Path) -> pathlib.Path:
    p = pathlib.Path(ref)
    if p.is_absolute():
        return p
    cand = input_dir / p
    return cand if (cand.exists() or not (pathlib.Path.cwd() / p).exists()) else (pathlib.Path.cwd() / p)


def resolve_output_ref(ref: str, out_dir: pathlib.Path, work_dir: pathlib.Path) -> pathlib.Path:
    p = pathlib.Path(ref)
    if p.is_absolute():
        return p
    for base in (out_dir, out_dir.parent, work_dir, pathlib.Path.cwd()):
        if (base / p).exists():
            return base / p
    return out_dir / p


def load_json_safe(path: pathlib.Path) -> tuple[Any, str | None]:
    if not path.is_file():
        return None, f"missing file: {path}"
    try:
        return json.loads(path.read_text(encoding="utf-8-sig")), None
    except Exception as exc:
        return None, f"invalid json ({path}): {exc}"


def write_json_lf(path: pathlib.Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2).replace("\r\n", "\n") + "\n"
    path.write_bytes(text.encode("utf-8"))


def write_text_lf(path: pathlib.Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = content.replace("\r\n", "\n")
    if not text.endswith("\n"):
        text += "\n"
    path.write_bytes(text.encode("utf-8"))


def fold_canonical(text: str) -> str:
    """Fold equivalent scientific glyphs & whitespace for zero-false-positive comparison."""
    s = (
        str(text or "")
        .replace("\u03bc", "\u00b5")  # Greek mu -> micro sign
        .replace("\u2103", "°C")      # ℃ -> °C
        .replace("\u2212", "-")       # minus -> hyphen-minus
        .replace("\u2013", "-")       # en-dash -> hyphen-minus
        .replace("\u2014", "-")       # em-dash -> hyphen-minus
        .replace("\u00a0", " ")       # nbsp -> space
    )
    return re.sub(r"\s+", "", s)


def has_equiv_glyph_diff(a: str, b: str) -> bool:
    return a != b and fold_canonical(a) == fold_canonical(b) and any(
        c in (a + b) for c in ("\u03bc", "\u2103", "\u2212", "\u2013", "\u2014")
    )


def extract_num_units(text: str) -> list[str]:
    return [fold_canonical(m.group(0)) for m in NUM_UNIT_RE.finditer(text)]


def extract_core_symbols(text: str) -> list[str]:
    return sorted({c for c in fold_canonical(text) if c in CORE_SYMBOLS})


def extract_qualifiers(text: str) -> list[str]:
    out = [fold_canonical(m.group(0)) for m in STAT_P_RE.finditer(text)]
    out += [fold_canonical(m.group(0)) for m in STAT_N_RE.finditer(text)]
    out += [fold_canonical(m.group(0)) for m in STAT_R2_RE.finditer(text)]
    for m in PAREN_COND_RE.finditer(text):
        inner = m.group(1)
        if re.search(r"\d|vs\.?|ctrl|control|对照|℃|°C|%|h|min|mg|µM|μM|mL|wt%", inner, re.I):
            out.append(fold_canonical(inner))
    return out


def calc_visual_width(text: str) -> float:
    total = 0.0
    for ch in text:
        if ch.isspace():
            total += 0.30
        elif ord(ch) >= 0x2E80:
            total += 1.00
        elif ("A" <= ch <= "Z") or (ch in CORE_SYMBOLS):
            total += 0.72
        else:
            total += 0.55
    return round(total, 2)


def normalize_latex_unicode(text: str) -> tuple[str, list[dict[str, str]]]:
    cur = text
    hints: list[dict[str, str]] = []
    for pat, uni in LATEX_TO_UNICODE:
        if pat in cur:
            hints.append({"source": pat, "unicode": uni})
            cur = cur.replace(pat, uni)
    return cur, hints


def atomic_wrap_label(text: str, tier: str) -> str:
    """Wrap long or bilingual labels strictly at non-scientific-token boundaries."""
    if "\n" in text or tier == "normal":
        return text
    # Split CJK primary / Latin secondary cleanly onto two lines for bilingual labels
    if CJK_RE.search(text) and LATIN_RE.search(text):
        m_bi = re.search(r"([\u4e00-\u9fff][^\n]*?)\s+([A-Za-z(])", text)
        if m_bi:
            return text[:m_bi.start(2)].rstrip() + "\n" + text[m_bi.start(2):].lstrip()
        m_en_zh = re.search(r"([A-Za-z0-9)%°C][^\n]*?)\s+([\u4e00-\u9fff])", text)
        if m_en_zh:
            return text[:m_en_zh.start(2)].rstrip() + "\n" + text[m_en_zh.start(2):].lstrip()

    # Protect atomic numeric+unit and statistical tokens with NBSP
    prot = ATOMIC_UNIT_PATTERN.sub(lambda m: f"{m.group(1)}\u00a0{m.group(2)}", text)
    prot = ATOMIC_STAT_PATTERN.sub(lambda m: f"{m.group(1)}\u00a0{m.group(2)}\u00a0{m.group(3)}", prot)
    tokens = prot.split(" ")
    if len(tokens) <= 1:
        return text
    target_line_w = max(calc_visual_width(text) * 0.55, 10.0)
    lines: list[str] = []
    cur = ""
    for tok in tokens:
        cand = f"{cur} {tok}".strip() if cur else tok
        if cur and calc_visual_width(cand) > target_line_w:
            lines.append(cur.replace("\u00a0", " "))
            cur = tok
        else:
            cur = cand
    if cur:
        lines.append(cur.replace("\u00a0", " "))
    return "\n".join(lines)


def extract_case_id(case_data: Any) -> tuple[str, bool]:
    if not isinstance(case_data, dict):
        return "unknown", True
    for obj in [case_data] + [case_data[k] for k in ("meta", "case", "task", "metadata") if isinstance(case_data.get(k), dict)]:
        for k in ("case_id", "id", "task_id"):
            if isinstance(obj.get(k), str) and obj[k].strip():
                return obj[k].strip(), False
    return "unknown", True


def detect_target_language(case_data: Any, cap_scope: Any, task_md: str) -> tuple[str, str]:
    raw_vals: list[str] = []
    sources: list[dict[str, Any]] = []
    if isinstance(cap_scope, dict):
        sources.append(cap_scope)
    if isinstance(case_data, dict):
        sources.append(case_data)
        for subk in ("requirements", "constraints", "config", "meta", "capability_scope"):
            if isinstance(case_data.get(subk), dict):
                sources.append(case_data[subk])
    for obj in sources:
        for k in ("requested_language_mode", "target_language", "output_language", "language_mode", "language", "lang"):
            v = obj.get(k)
            if isinstance(v, str) and v.strip():
                raw_vals.append(v.strip())
    joined = " | ".join(raw_vals)
    low = joined.lower()
    if any(tok in low for tok in ("bilingual", "zh-en", "zh_en", "zh+en", "en+zh", "中英", "双语")):
        return "bilingual", joined or "bilingual"
    if any(tok == low or tok in low for tok in ("english only", "keep english")) or low in ("en", "english", "en-us", "en_us", "en_only"):
        return "en", joined
    if any(tok == low or tok in low for tok in ("chinese only", "zh_only")) or low in ("zh", "zh-cn", "zh_cn", "chinese", "cn"):
        return "zh", joined

    tlow = task_md.lower()
    if re.search(r"(中英双语|双语版本|双语图|bilingual)", tlow):
        return "bilingual", "task.md:bilingual"
    if re.search(r"(保持英文|英文版本|仅英文|保留英文|纯英文|english only|keep english|in english)", tlow):
        return "en", "task.md:en_directive"
    if re.search(r"(改译为中文|转为中文|中文版本|仅中文|输出中文|全中文|chinese only|in chinese)", tlow):
        return "zh", "task.md:zh_directive"
    return "unspecified", joined or "none"


def _is_schema_node(val: Any) -> bool:
    return isinstance(val, dict) and any(
        isinstance(val.get(k), t)
        for k, t in (("properties", dict), ("required", list), ("allOf", list), ("$defs", dict), ("definitions", dict))
    )


def _merge_json_schema(node: dict[str, Any], defs: dict[str, Any], depth: int = 0) -> tuple[dict[str, Any], list[str]]:
    if depth > 4 or not isinstance(node, dict):
        return {}, []
    ref = node.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/") and len(ref[2:].split("/")) == 2:
        sec, name = ref[2:].split("/")
        if sec in ("$defs", "definitions") and isinstance(defs.get(name), dict):
            node = defs[name]
    props = dict(node.get("properties", {})) if isinstance(node.get("properties"), dict) else {}
    raw_req = node.get("required")
    reqs = [str(r) for r in raw_req if isinstance(r, str)] if isinstance(raw_req, list) else []
    for sub in (node.get("allOf") or []) if isinstance(node.get("allOf"), list) else []:
        if isinstance(sub, dict):
            sp, sr = _merge_json_schema(sub, defs, depth + 1)
            props.update(sp)
            for r in sr:
                if r not in reqs:
                    reqs.append(r)
    return props, reqs


def extract_output_contract(case_data: Any) -> dict[str, Any]:
    raw = None
    if isinstance(case_data, dict):
        for k in ("output_contract", "contract", "output_schema", "expected_output", "schema"):
            if case_data.get(k) is not None:
                raw = case_data[k]
                break

    req: list[str] = []
    opt: list[str] = []
    all_fields: dict[str, str] = {}
    required_files: list[str] = []
    required_path_fields: dict[str, str] = {}
    status_enum: list[str] = []
    mode = "fallback_default"

    if isinstance(raw, list):
        mode = "field_list"
        req = [x for x in dict.fromkeys(raw) if isinstance(x, str) and x not in SCHEMA_META_KEYS]
        all_fields = {k: "field" for k in req}
    elif isinstance(raw, dict):
        defs = {
            k: v
            for sd in [raw] + [x for x in raw.values() if isinstance(x, dict)]
            for dk in ("$defs", "definitions")
            if isinstance(sd.get(dk), dict)
            for k, v in sd[dk].items()
        }
        if _is_schema_node(raw) or any(k in raw for k in ("$schema", "$ref")) or any(_is_schema_node(v) for v in raw.values()):
            mode = "json_schema"
            props, reqs = _merge_json_schema(raw, defs)
            if not props and not reqs:
                for v in raw.values():
                    if _is_schema_node(v):
                        props, reqs = _merge_json_schema(v, defs)
                        break
            req = list(dict.fromkeys(reqs))
            for k, v in props.items():
                if k in SCHEMA_META_KEYS:
                    continue
                if k == "status" and isinstance(v, dict) and isinstance(v.get("enum"), list):
                    status_enum = [str(x) for x in v["enum"] if isinstance(x, str)]
                t = v.get("type", "any") if isinstance(v, dict) else "any"
                d = str(v.get("description", ""))[:60] if isinstance(v, dict) else ""
                all_fields[k] = f"{t}: {d}".strip(": ")
                if k not in req:
                    opt.append(k)
            if not req and props:
                req = [k for k in props if k not in SCHEMA_META_KEYS]
                opt = []
        else:
            mode = "kv_dict"
            for k, v in raw.items():
                if k in SCHEMA_META_KEYS:
                    continue
                if k == "required_files" and isinstance(v, list):
                    for item in v:
                        if isinstance(item, str) and item.strip():
                            required_files.append(item.strip())
                        elif isinstance(item, dict) and item.get("required", True) and item.get("path"):
                            required_files.append(str(item["path"]).strip())
                    continue
                if k == "required_fields" and isinstance(v, list):
                    for f in v:
                        if isinstance(f, str) and f not in req:
                            req.append(f)
                            all_fields.setdefault(f, "required_field")
                    continue
                all_fields[k] = type(v).__name__
                if isinstance(v, dict):
                    if v.get("type") == "path" and v.get("value") and v.get("required", True):
                        p_val = str(v["value"]).strip()
                        required_files.append(p_val)
                        required_path_fields[k] = p_val
                    if k == "status" and isinstance(v.get("enum"), list):
                        status_enum = [str(x) for x in v["enum"] if isinstance(x, str)]
                    if v.get("required") is False:
                        opt.append(k)
                    elif k not in req:
                        req.append(k)
                else:
                    if k not in req:
                        req.append(k)

    if not req and not opt:
        mode = "fallback_default"
        req = ["case_id", "status", "output_image", "label_checks"]
        opt = ["uncertainty", "notes"]
        all_fields = {k: "default" for k in req + opt}

    all_keys = list(all_fields.keys()) or (req + opt)
    img_field = next((c for c in IMG_OUT_FIELDS if c in all_keys), None) or next((k for k in all_keys if _is_img_field(k)), "output_image")
    chk_field = next((c for c in CHECK_OUT_FIELDS if c in all_keys), None) or next((k for k in all_keys if _is_check_field(k)), "label_checks")
    return {
        "mode": mode,
        "required_fields": req,
        "optional_fields": opt,
        "all_fields": all_fields,
        "required_files": list(dict.fromkeys(required_files)),
        "required_path_fields": required_path_fields,
        "status_enum": status_enum,
        "image_output_field": img_field,
        "label_check_field": chk_field,
    }


def _norm_label_task(item: dict[str, Any], idx: int, target_lang: str) -> dict[str, Any]:
    lid = str(item.get("label_id") or item.get("id") or f"L{idx:02d}")
    src = str(
        item.get("source_text") or item.get("source") or item.get("old")
        or item.get("original") or item.get("original_text") or item.get("wrong")
        or item.get("before") or item.get("from") or ""
    ).strip()
    zh = item.get("zh_text") or item.get("zh") or item.get("chinese") or item.get("cn")
    en = item.get("en_text") or item.get("en") or item.get("english")
    zh_s = str(zh).strip() if isinstance(zh, str) and zh.strip() else None
    en_s = str(en).strip() if isinstance(en, str) and en.strip() else None
    tgt = (
        item.get("target_text") or item.get("target") or item.get("expected_text")
        or item.get("new") or item.get("corrected") or item.get("replacement")
        or item.get("after") or item.get("to")
    )
    tgt_s = str(tgt).strip() if isinstance(tgt, str) and tgt.strip() else ""
    # Handle en/zh bilingual glossary tables (e.g. G04-R02 terms.json without explicit source/target keys)
    if not src and (en_s or zh_s):
        if target_lang == "zh" and en_s:
            src = en_s
        elif target_lang == "en" and zh_s:
            src = zh_s
        else:
            src = en_s or zh_s or ""
    if not tgt_s:
        if target_lang == "bilingual" and zh_s and en_s:
            tgt_s = f"{zh_s}\n{en_s}"
        elif target_lang == "zh" and zh_s:
            tgt_s = zh_s
        elif target_lang == "en" and en_s:
            tgt_s = en_s
        else:
            tgt_s = zh_s or en_s or ""
    occ = item.get("occurrence_index")
    return {
        "label_id": lid,
        "source_text": src,
        "target_text": tgt_s,
        "zh_text": zh_s,
        "en_text": en_s,
        "expected_language": str(item.get("expected_language") or item.get("language") or target_lang),
        "location_hint": str(item.get("location_hint") or item.get("location") or item.get("region") or ""),
        "panel": str(item["panel"]) if item.get("panel") is not None else None,
        "occurrence_index": int(occ) if isinstance(occ, int) else None,
    }


def _parse_markdown_tables(task_md: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    lines = task_md.splitlines()
    i = 0
    while i < len(lines) - 1:
        if "|" in lines[i] and "|" in lines[i + 1] and re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", lines[i + 1]):
            headers = [h.strip().lower() for h in lines[i].strip().strip("|").split("|")]
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                rec: dict[str, Any] = {}
                for h, val in zip(headers, cells):
                    if not val:
                        continue
                    if any(k in h for k in ("source", "old", "orig", "原", "错")):
                        rec["source_text"] = val
                    elif any(k in h for k in ("target", "new", "expect", "正", "修正", "替换", "规范")):
                        rec["target_text"] = val
                    elif any(k in h for k in ("zh", "中文", "汉")):
                        rec["zh_text"] = val
                    elif any(k in h for k in ("en", "英文", "英")):
                        rec["en_text"] = val
                    elif "panel" in h or "子图" in h:
                        rec["panel"] = val
                    elif any(k in h for k in ("loc", "region", "位置", "区域")):
                        rec["location_hint"] = val
                if rec:
                    rows.append(rec)
                i += 1
            continue
        i += 1
    return rows


def _load_table_file(path: pathlib.Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    suf = path.suffix.lower()
    if suf == ".json":
        jd, _ = load_json_safe(path)
        if isinstance(jd, list):
            out.extend(x for x in jd if isinstance(x, dict))
        elif isinstance(jd, dict):
            for wrap_k in ("terms", "labels", "entries", "items", "glossary", "replacements", "corrections"):
                if isinstance(jd.get(wrap_k), list):
                    out.extend(x for x in jd[wrap_k] if isinstance(x, dict))
                    break
            else:
                for sk, sv in jd.items():
                    if isinstance(sv, dict):
                        out.append({"source_text": sk, **sv})
                    elif isinstance(sv, str):
                        out.append({"source_text": sk, "target_text": sv})
    elif suf in (".csv", ".tsv"):
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as fh:
                reader = csv.DictReader(fh, delimiter="\t" if suf == ".tsv" else ",")
                for row in reader:
                    clean = {k.strip(): v for k, v in row.items() if k and k.strip()}
                    if clean:
                        out.append(clean)
        except Exception:
            pass
    return out


def extract_label_tasks(case_data: Any, input_dir: pathlib.Path, task_md: str, target_lang: str) -> list[dict[str, Any]]:
    raw: list[dict[str, Any]] = []
    loaded_files: set[pathlib.Path] = set()

    if isinstance(case_data, dict):
        for k in (
            "labels", "label_pairs", "replacements", "bilingual_table", "corrections",
            "targets", "glossary", "label_tasks", "edits", "text_replacements",
            "terms", "glossary_file", "labels_file", "terms_file",
        ):
            val = case_data.get(k)
            if isinstance(val, list):
                raw.extend(x for x in val if isinstance(x, dict))
            elif isinstance(val, dict):
                for sk, sv in val.items():
                    raw.append({"source_text": sk, **(sv if isinstance(sv, dict) else {"target_text": str(sv)})})
            elif isinstance(val, str) and val.strip():
                ep = resolve_input_ref(val.strip(), input_dir)
                if ep.is_file() and ep.resolve() not in loaded_files:
                    loaded_files.add(ep.resolve())
                    raw.extend(_load_table_file(ep))

    # Also auto-discover standard glossary/terms files in input_dir if not yet loaded
    if input_dir.is_dir() and not raw:
        for cand in sorted(input_dir.iterdir()):
            if not cand.is_file():
                continue
            nl = cand.name.lower()
            if cand.suffix.lower() in (".json", ".csv", ".tsv") and any(
                tok in nl for tok in ("term", "gloss", "label", "bilingual", "correction", "replace")
            ) and nl not in ("case.json", "capability_scope.json", "font_rules.json"):
                if cand.resolve() not in loaded_files:
                    loaded_files.add(cand.resolve())
                    raw.extend(_load_table_file(cand))

    if not raw and task_md:
        raw = _parse_markdown_tables(task_md)
    return [_norm_label_task(it, idx, target_lang) for idx, it in enumerate(raw, 1)]


def extract_source_figures(case_data: Any, input_dir: pathlib.Path) -> list[pathlib.Path]:
    cands: list[str] = []
    if isinstance(case_data, dict):
        for k in ("input_image", "source_image", "figure", "image", "figures", "images", "input_images", "files", "input_files"):
            v = case_data.get(k)
            if isinstance(v, str) and v.strip():
                cands.append(v.strip())
            elif isinstance(v, list):
                for x in v:
                    if isinstance(x, str) and x.strip():
                        cands.append(x.strip())
                    elif isinstance(x, dict) and isinstance(x.get("path"), str) and x["path"].strip():
                        raw_p = x["path"].strip()
                        cands.append(pathlib.PurePosixPath(raw_p).name if raw_p.startswith("/input/") else raw_p)
            elif isinstance(v, dict):
                cands.extend(str(sv).strip() for sv in v.values() if isinstance(sv, str) and sv.strip())
    paths = list(dict.fromkeys(
        p for p in (resolve_input_ref(c, input_dir) for c in cands)
        if p.suffix.lower() in IMAGE_EXTS and p.is_file()
    ))
    if not paths and input_dir.is_dir():
        paths = [f for f in sorted(input_dir.iterdir()) if f.is_file() and f.suffix.lower() in IMAGE_EXTS]
    return paths


def _probe_raster_magic(data: bytes, ext: str) -> tuple[bool, str, int | None, int | None]:
    if ext == ".png" and data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24 and data[12:16] == b"IHDR":
        w, h = struct.unpack(">II", data[16:24])
        return (w > 0 and h > 0), "png", w, h
    if ext in (".jpg", ".jpeg") and data.startswith(b"\xff\xd8\xff"):
        i = 2
        while i + 9 < len(data) and data[i] == 0xFF:
            marker = data[i + 1]
            if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
                i += 2
                continue
            slen = struct.unpack(">H", data[i + 2:i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC) and i + 9 <= len(data):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return (w > 0 and h > 0), "jpeg", w, h
            i += 2 + max(slen, 2)
        return True, "jpeg", None, None
    if ext == ".webp" and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return True, "webp", None, None
    if ext == ".pdf" and data.startswith(b"%PDF-"):
        return True, "pdf", None, None
    return False, "unknown", None, None


def _parse_svg_dim(raw: str | None) -> int | None:
    if not raw:
        return None
    m = re.match(r"^\s*(\d+(?:\.\d+)?)", str(raw))
    return int(round(float(m.group(1)))) if m else None


def probe_figure(path: pathlib.Path, label_tasks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    ext = path.suffix.lower()
    info: dict[str, Any] = {
        "path": str(path),
        "ext": ext,
        "size_bytes": 0,
        "width": None,
        "height": None,
        "aspect_ratio": None,
        "valid_header": False,
        "format_detected": "missing",
        "pil_error": None,
        "is_monochrome_suspect": False,
        "svg_editable_text_count": 0,
        "svg_has_target_matches": False,
        "svg_text_nodes": [],
    }
    if not path.is_file():
        return info
    data = path.read_bytes()
    info["size_bytes"] = len(data)
    if not data:
        return info

    if ext == ".svg":
        try:
            root = ET.fromstring(data.decode("utf-8-sig", errors="strict"))
            if root.tag.split("}")[-1].lower() != "svg":
                return info
            info["valid_header"] = True
            info["format_detected"] = "svg"
            w = _parse_svg_dim(root.attrib.get("width"))
            h = _parse_svg_dim(root.attrib.get("height"))
            if (w is None or h is None) and root.attrib.get("viewBox"):
                vb = re.split(r"[\s,]+", root.attrib["viewBox"].strip())
                if len(vb) == 4:
                    w = w or _parse_svg_dim(vb[2])
                    h = h or _parse_svg_dim(vb[3])
            nodes = []
            for el in root.iter():
                if el.tag.split("}")[-1] == "text":
                    txt = "".join(el.itertext()).strip()
                    if txt:
                        nodes.append({
                            "id": el.attrib.get("id", ""),
                            "text": txt,
                            "x": el.attrib.get("x"),
                            "y": el.attrib.get("y"),
                            "font_size": el.attrib.get("font-size"),
                            "font_family": el.attrib.get("font-family"),
                        })
            info["width"] = w
            info["height"] = h
            info["aspect_ratio"] = round(w / h, 4) if (w and h) else None
            info["svg_text_nodes"] = nodes
            info["svg_editable_text_count"] = len(nodes)
            if label_tasks and nodes:
                folded_svg = fold_canonical(" ".join(n["text"] for n in nodes))
                info["svg_has_target_matches"] = any(
                    fold_canonical(t["source_text"]) in folded_svg
                    for t in label_tasks if t.get("source_text")
                )
        except Exception:
            info["valid_header"] = False
        return info

    valid, fmt, w, h = _probe_raster_magic(data, ext)
    info.update({"valid_header": valid, "format_detected": fmt, "width": w, "height": h})
    if ext in RASTER_EXTS:
        try:
            with contextlib.redirect_stdout(sys.stderr):
                from PIL import Image
            with Image.open(path) as im:
                im.load()
                info["width"], info["height"] = im.size
                if im.size[0] >= 32 and im.size[1] >= 32:
                    if all(lo == hi for lo, hi in im.convert("RGB").getextrema()):
                        info["is_monochrome_suspect"] = True
        except ImportError:
            pass
        except Exception as exc:
            info["pil_error"] = str(exc)
            info["valid_header"] = False
    if info["width"] and info["height"]:
        info["aspect_ratio"] = round(info["width"] / info["height"], 4)
    return info


def build_layout_budget(label_tasks: list[dict[str, Any]], target_lang: str) -> list[dict[str, Any]]:
    budgets: list[dict[str, Any]] = []
    for t in label_tasks:
        src = t.get("source_text", "")
        raw_tgt = t.get("target_text", "")
        uni_tgt, hints = normalize_latex_unicode(raw_tgt)
        ws = calc_visual_width(src)
        wt = calc_visual_width(uni_tgt)
        ratio = round(wt / max(ws, 1.0), 3) if ws > 0 else 1.0
        is_mixed_bi = bool(CJK_RE.search(uni_tgt) and LATIN_RE.search(uni_tgt))
        if target_lang in ("zh", "en"):
            # Never emit bilingual callout directives on monolingual zh/en tasks (e.g. G04-R02)
            if ratio <= 1.25:
                tier = "normal"
                directive = "原位等宽替换，保持原锚点、字号与对齐，0% 删减科学限定语。"
            else:
                tier = "wrap"
                directive = "在原框内按 atomic_wrapped_text 安全断行并微缩字号（85%–90%），禁止劈裂数值+单位，不改变原图结构与配色。"
        else:
            if ratio <= 1.20 and not is_mixed_bi:
                tier = "normal"
                directive = "原位等宽替换，保持原锚点、字号与对齐，0% 删减科学限定语。"
            elif ratio <= 2.20:
                tier = "wrap"
                directive = "按 atomic_wrapped_text 断行并微缩字号（85%–90%），禁止劈裂数值+单位与统计标记。"
            else:
                tier = "callout_bilingual"
                directive = "采用双行主副层级（主行 100% 字号，副行约 80% 字号），若空间拥挤向空白区外移并加细引导线，0% 删减科学限定语。"
        budgets.append({
            "label_id": t["label_id"],
            "source_text": src,
            "target_text": uni_tgt,
            "panel": t.get("panel"),
            "occurrence_index": t.get("occurrence_index"),
            "location_hint": t.get("location_hint", ""),
            "equiv_width_source": ws,
            "equiv_width_target": wt,
            "width_ratio": ratio,
            "layout_tier": tier,
            "atomic_wrapped_text": atomic_wrap_label(uni_tgt, tier),
            "latex_to_unicode_hints": hints,
            "layout_directive": directive,
        })
    return budgets


def _find_resources_yaml(input_dir: pathlib.Path, explicit: str | None) -> pathlib.Path | None:
    if explicit:
        p = pathlib.Path(explicit)
        return p if p.is_file() else None
    for cand in (
        input_dir / "environment" / "resources.yaml",
        pathlib.Path("/app/environment/resources.yaml"),
        pathlib.Path("/environment/resources.yaml"),
        pathlib.Path("environment/resources.yaml"),
        input_dir.parent / "environment" / "resources.yaml",
    ):
        if cand.is_file():
            return cand
    return None


def probe_environment(res_path: pathlib.Path | None) -> dict[str, Any]:
    safe_yaml_preview = ""
    img_cands: list[str] = []
    if res_path and res_path.is_file():
        raw_txt = res_path.read_text(encoding="utf-8", errors="replace")
        safe_lines = [ln for ln in raw_txt.splitlines() if not _is_literal_secret(ln)]
        safe_yaml_preview = "\n".join(safe_lines)[:2400]
        for ln in safe_lines:
            low = ln.lower()
            if any(k in low for k in ("image", "img", "gen", "edit", "flux", "diffusion", "dall", "imagen", "seedream", "nano", "gpt-image", "gemini")):
                val = ln.split(":", 1)[1].strip().strip("'\"") if ":" in ln else ln.strip()
                if val:
                    img_cands.append(val)
    for cli in ("image-gen", "img-edit", "flux", "sd"):
        if shutil.which(cli):
            img_cands.append(f"cli:{cli}")
    for envk in ("IMAGE_GEN_CMD", "IMAGE_EDIT_CMD"):
        if os.environ.get(envk):
            img_cands.append(f"env:{envk}")

    vec_engines = [c for c in ("rsvg-convert", "resvg", "cairosvg", "inkscape", "pdftoppm") if shutil.which(c)]
    if importlib.util.find_spec("cairosvg") and "cairosvg" not in vec_engines:
        vec_engines.append("python:cairosvg")
    bitmap_libs = [m for m in ("PIL", "matplotlib") if importlib.util.find_spec(m)]

    cjk_fonts: list[str] = []
    math_fonts: list[str] = []
    if shutil.which("fc-list"):
        try:
            proc = subprocess.run(
                ["fc-list", ":lang=zh", "family"],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5,
            )
            cjk_fonts = sorted({ln.split(",")[0].strip() for ln in proc.stdout.splitlines() if ln.strip()})[:12]
        except Exception:
            pass
    for fdir in (pathlib.Path("/usr/share/fonts"), pathlib.Path("C:/Windows/Fonts")):
        if not fdir.is_dir():
            continue
        try:
            for p in fdir.rglob("*"):
                if p.suffix.lower() not in (".ttf", ".ttc", ".otf"):
                    continue
                nl = p.name.lower()
                if any(k in nl for k in ("noto", "wqy", "simhei", "simsun", "msyh", "yahei", "pingfang", "sourcehan")) and len(cjk_fonts) < 10:
                    cjk_fonts.append(p.stem)
                if any(k in nl for k in ("stix", "dejavu", "cambria", "latinmodern", "symbol", "arial")) and len(math_fonts) < 10:
                    math_fonts.append(p.stem)
        except OSError:
            pass

    return {
        "resources_yaml_path": str(res_path) if res_path else None,
        "resources_yaml_preview": safe_yaml_preview,
        "image_gen_candidates": list(dict.fromkeys(img_cands))[:12],
        "vector_engines": vec_engines,
        "bitmap_libs": bitmap_libs,
        "cjk_fonts": list(dict.fromkeys(cjk_fonts)),
        "math_fonts": sorted(set(math_fonts)),
    }


def recommend_channel(figs: list[dict[str, Any]], env: dict[str, Any], task_md: str) -> tuple[str, bool, str]:
    if not figs or not any(f.get("valid_header") for f in figs):
        return "D", False, "no valid source figure detected"
    force_gen = bool(re.search(r"(必须使用生图|强制生图|调用生图模型|image generation model)", task_md.lower()))
    if any(f.get("ext") == ".svg" and f.get("svg_editable_text_count", 0) > 0 and f.get("svg_has_target_matches") for f in figs) and not force_gen:
        return "V", False, "editable SVG with matching <text> nodes detected"
    if env.get("image_gen_candidates"):
        return "G", False, "image generation/edit resource detected in environment/resources.yaml"
    if "PIL" in env.get("bitmap_libs", []):
        return "G_if_agent_tool_else_P", True, "upgrade to Channel G if runtime mounts an image-edit/gen MCP or built-in tool; otherwise Pillow fallback (P)"
    return "G_if_agent_tool_else_D", True, "upgrade to Channel G if runtime mounts an image-edit/gen MCP or built-in tool; otherwise honest degradation (D)"


def _run_inspect_core(input_arg: str, work_arg: str, output_arg: str, res_arg: str | None) -> tuple[dict[str, Any], int]:
    input_dir, case_json, _, _, _ = resolve_io_paths(input_arg, output_arg, work_arg)
    if not input_dir.exists() and not case_json.exists():
        return {"error": f"input path does not exist: {input_arg}"}, 1
    case_data, case_err = load_json_safe(case_json)
    cap_scope, _ = load_json_safe(input_dir / "capability_scope.json")
    font_rules, _ = load_json_safe(input_dir / "font_rules.json")
    task_md = (input_dir / "task.md").read_text(encoding="utf-8", errors="replace") if (input_dir / "task.md").is_file() else ""
    if case_data is None and not task_md and not (input_dir.is_dir() and any(input_dir.iterdir())):
        return {"error": case_err or f"cannot read case input under {input_arg}"}, 1

    warnings = [f"CASE_JSON_WARNING: {case_err}"] if case_err else []
    case_id, id_missing = extract_case_id(case_data)
    if id_missing:
        warnings.append("CASE_ID_MISSING")
    target_lang, lang_hint = detect_target_language(case_data, cap_scope, task_md)
    contract = extract_output_contract(case_data)
    label_tasks = extract_label_tasks(case_data, input_dir, task_md, target_lang)
    source_figures = [probe_figure(p, label_tasks) for p in extract_source_figures(case_data, input_dir)]
    for fig in source_figures:
        if fig["ext"] == ".svg" and (fig["svg_editable_text_count"] == 0 or (label_tasks and not fig["svg_has_target_matches"])):
            if "SVG_NO_EDITABLE_TEXT" not in warnings:
                warnings.append("SVG_NO_EDITABLE_TEXT")
    layout_budget = build_layout_budget(label_tasks, target_lang)
    env = probe_environment(_find_resources_yaml(input_dir, res_arg))
    rec_ch, override_hint, ch_reason = recommend_channel(source_figures, env, task_md)

    # Build exact contract-aligned result.json template for zero-friction delivery
    default_status = contract["status_enum"][0] if contract.get("status_enum") else "completed"
    res_template: dict[str, Any] = {"case_id": case_id, "status": default_status}
    for k, p_val in (contract.get("required_path_fields") or {}).items():
        res_template[k] = p_val
    for rk in contract.get("required_fields", []):
        if rk not in res_template:
            if rk == contract.get("image_output_field"):
                res_template[rk] = "figure.png"
            elif rk == contract.get("label_check_field"):
                res_template[rk] = []
            else:
                res_template[rk] = ""

    return {
        "engine_version": ENGINE_VERSION,
        "case_id": case_id,
        "target_language": target_lang,
        "raw_language_hint": lang_hint,
        "font_rules": font_rules if isinstance(font_rules, dict) else {},
        "output_contract": contract,
        "result_json_template": res_template,
        "source_figures": source_figures,
        "label_tasks": label_tasks,
        "layout_budget": layout_budget,
        "env": env,
        "recommended_channel": rec_ch,
        "agent_tool_override_hint": override_hint,
        "channel_reason": ch_reason,
        "warnings": warnings,
    }, 0


def cmd_inspect(args: argparse.Namespace) -> int:
    _, _, _, _, work_dir = resolve_io_paths(args.input, args.output, args.work)
    report, rc = _run_inspect_core(args.input, args.work, args.output, args.resources)
    out_path = pathlib.Path(args.out) if args.out else (work_dir / "inspect_report.json")
    write_json_lf(out_path, report)
    if rc != 0:
        print(f"[ERROR] inspect failed: {report.get('error')}")
        return rc

    # Also write concise markdown summary for rapid LLM consumption (no term truncation)
    md = [
        f"# G04 Inspect Summary — `{report['case_id']}` (v{ENGINE_VERSION})",
        "",
        f"- **Target Language**: `{report['target_language']}` (`{report['raw_language_hint']}`)",
        f"- **Recommended Channel**: `{report['recommended_channel']}` | `agent_tool_override_hint={report['agent_tool_override_hint']}` ({report['channel_reason']})",
        f"- **Required Fields**: `{report['output_contract']['required_fields']}` | **Required Files**: `{report['output_contract']['required_files']}`",
        f"- **Source Figures**: `{[f['path'] for f in report['source_figures']]}`",
        f"- **Labels**: `{len(report['label_tasks'])}` | **Font Rules**: `{report['font_rules']}`",
        "",
    ]
    if report["env"].get("resources_yaml_preview"):
        md += ["## Environment (`resources.yaml`)", "```yaml", report["env"]["resources_yaml_preview"], "```", ""]
    if report["layout_budget"]:
        md += [
            "## Typography Layout Budget",
            "| ID | Source | Atomic Wrapped Target | Ratio | Tier | Panel/Hint |",
            "|---|---|---|---:|---|---|",
        ]
        for b in report["layout_budget"][:200]:
            wtxt = b["atomic_wrapped_text"].replace("\n", " \\n ")
            ph = f"{b.get('panel') or ''} {b.get('location_hint') or ''}".strip() or "-"
            md.append(f"| `{b['label_id']}` | `{b['source_text']}` | `{wtxt}` | {b['width_ratio']} | `{b['layout_tier']}` | {ph} |")
    write_text_lf(work_dir / "inspect_summary.md", "\n".join(md))

    print(
        f"[OK] inspect -> {out_path} | case_id={report['case_id']} lang={report['target_language']} "
        f"labels={len(report['label_tasks'])} channel={report['recommended_channel']} override={report['agent_tool_override_hint']}"
    )
    return 0


def cmd_patch_svg(args: argparse.Namespace) -> int:
    """Lossless Channel-V SVG <text>/<tspan> updater with panel/occurrence disambiguation and atomic wrapping."""
    src_p = pathlib.Path(args.input_svg)
    dst_p = pathlib.Path(args.output_svg)
    edits_data, err = load_json_safe(pathlib.Path(args.edits))
    if err or not src_p.is_file():
        print(f"[ERROR] patch-svg: {err or f'missing svg {src_p}'}")
        return 1
    edits = edits_data if isinstance(edits_data, list) else (edits_data.get("edits") or edits_data.get("labels") or [])
    SVG_NS = "http://www.w3.org/2000/svg"
    ET.register_namespace("", SVG_NS)
    root = ET.fromstring(src_p.read_text(encoding="utf-8-sig"))
    ns = f"{{{SVG_NS}}}" if root.tag.startswith("{") else ""
    text_els = [el for el in root.iter() if el.tag.split("}")[-1] == "text"]

    applied = 0
    for ed in edits:
        if not isinstance(ed, dict):
            continue
        src_txt = str(ed.get("source_text") or ed.get("source") or "").strip()
        tgt_txt = str(ed.get("atomic_wrapped_text") or ed.get("target_text") or ed.get("target") or "").strip()
        if not (src_txt and tgt_txt):
            continue
        occ = ed.get("occurrence_index")
        tier = str(ed.get("layout_tier") or "normal")
        folded_src = fold_canonical(src_txt)
        matches = [el for el in text_els if fold_canonical("".join(el.itertext()).strip()) == folded_src]
        if not matches:
            matches = [el for el in text_els if folded_src in fold_canonical("".join(el.itertext()).strip())]
        if not matches:
            continue
        chosen = [matches[occ]] if (isinstance(occ, int) and 0 <= occ < len(matches)) else matches
        for el in chosen:
            base_fs_raw = el.get("font-size") or "14"
            m_fs = re.match(r"^\s*([0-9.]+)(.*)$", base_fs_raw)
            fs_num = float(m_fs.group(1)) if m_fs else 14.0
            fs_unit = m_fs.group(2) if m_fs else "px"
            if CJK_RE.search(tgt_txt) and not el.get("font-family"):
                el.set("font-family", "Noto Sans CJK SC, WenQuanYi Micro Hei, Microsoft YaHei, SimHei, DejaVu Sans, sans-serif")
            lines = tgt_txt.splitlines()
            if len(lines) == 1:
                for ch in list(el):
                    el.remove(ch)
                el.text = lines[0]
                if tier == "wrap":
                    el.set("font-size", f"{round(fs_num * 0.88, 2):g}{fs_unit}")
            else:
                x_pos = el.get("x") or "0"
                for ch in list(el):
                    el.remove(ch)
                el.text = None
                primary_fs = round(fs_num * (0.88 if tier == "wrap" else 0.95), 2)
                secondary_fs = round(primary_fs * (0.80 if tier == "callout_bilingual" else 1.0), 2)
                el.set("font-size", f"{primary_fs:g}{fs_unit}")
                for idx_l, ln in enumerate(lines):
                    attrs = {"x": x_pos, "dy": "0" if idx_l == 0 else "1.18em"}
                    if idx_l > 0 and secondary_fs != primary_fs:
                        attrs["font-size"] = f"{secondary_fs:g}{fs_unit}"
                    ts = ET.SubElement(el, ns + "tspan", attrs)
                    ts.text = ln
            applied += 1

    out_svg = ET.tostring(root, encoding="unicode")
    write_text_lf(dst_p, out_svg)

    rendered = None
    if args.render_png:
        png_p = pathlib.Path(args.render_png)
        png_p.parent.mkdir(parents=True, exist_ok=True)
        for bin_name, cmd_fn in (
            ("rsvg-convert", lambda b: [b, "-z", "2", "-o", str(png_p), str(dst_p)]),
            ("resvg", lambda b: [b, "--zoom", "2", str(dst_p), str(png_p)]),
        ):
            exe = shutil.which(bin_name)
            if exe:
                p = subprocess.run(cmd_fn(exe), stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
                if p.returncode == 0 and png_p.is_file() and png_p.stat().st_size > 0:
                    rendered = bin_name
                    break
        if not rendered:
            try:
                import cairosvg
                cairosvg.svg2png(url=str(dst_p), write_to=str(png_p), scale=2)
                rendered = "cairosvg"
            except Exception:
                pass
    print(f"[OK] patch-svg -> {dst_p} | applied={applied} rendered_png={rendered or 'none'}")
    return 0


def _collect_paths(val: Any) -> list[str]:
    out: list[str] = []
    if isinstance(val, str) and val.strip():
        out.append(val.strip())
    elif isinstance(val, list):
        for it in val:
            if isinstance(it, str) and it.strip():
                out.append(it.strip())
            elif isinstance(it, dict):
                p = it.get("path") or it.get("file") or it.get("image_path")
                if isinstance(p, str) and p.strip():
                    out.append(p.strip())
    elif isinstance(val, dict):
        p = val.get("path") or val.get("file") or val.get("image_path")
        if isinstance(p, str) and p.strip():
            out.append(p.strip())
    return out


def _extract_output_image_refs(result: dict[str, Any], contract: dict[str, Any]) -> list[str]:
    ordered = [contract.get("image_output_field", "output_image")] + [
        k for k in IMG_OUT_FIELDS if k != contract.get("image_output_field")
    ]
    for k in ordered:
        if k in result:
            refs = _collect_paths(result[k])
            if refs:
                return list(dict.fromkeys(refs))
    skip = {"case_id", "status", "target_language", "requested_language_mode", "uncertainty", "limitations", "reason", "notes", "renderer"}
    for k, val in result.items():
        if k in skip or _is_check_field(k):
            continue
        cands = _collect_paths(val)
        if cands and (_is_img_field(k) or any(c.lower().endswith(IMAGE_EXTS) for c in cands)):
            return list(dict.fromkeys(cands))
    return []


def _norm_check_status(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    if s in ("ok", "pass", "passed", "verified", "done", "true"):
        return "passed"
    if s in ("partial", "warn", "warning"):
        return "partial"
    if s in ("needs_review", "review", "pending", "待核"):
        return "needs_review"
    if s in ("fail", "failed", "error", "false"):
        return "failed"
    return s or "unknown"


def _extract_label_checks(result: dict[str, Any], contract: dict[str, Any], out_dir: pathlib.Path) -> tuple[list[dict[str, Any]], bool]:
    ordered = [contract.get("label_check_field", "label_checks")] + [
        k for k in CHECK_OUT_FIELDS if k != contract.get("label_check_field")
    ]
    raw_list = None
    from_external_file = False
    for k in ordered:
        v = result.get(k)
        if isinstance(v, list):
            raw_list = v
            break
        if isinstance(v, str) and v.strip().lower().endswith(".json"):
            jp = resolve_output_ref(v.strip(), out_dir, out_dir)
            jd, _ = load_json_safe(jp)
            from_external_file = True
            if isinstance(jd, list):
                raw_list = jd
                break
            if isinstance(jd, dict):
                for subk in ("labels", "label_checks", "checks", "items", "records", "entries", "results"):
                    if isinstance(jd.get(subk), list):
                        raw_list = jd[subk]
                        break
                if raw_list is not None:
                    break
    if raw_list is None:
        chk_keys = {"label_id", "id", "source_text", "source", "original", "expected_text", "target_text", "actual_text", "rendered_text", "status"}
        for k, v in result.items():
            if isinstance(v, list) and v and isinstance(v[0], dict) and (_is_check_field(k) or len(chk_keys & set(v[0].keys())) >= 2):
                raw_list = v
                break
    raw_list = raw_list or []
    out: list[dict[str, Any]] = []
    for idx, it in enumerate(raw_list, 1):
        if not isinstance(it, dict):
            continue
        exp_val = str(
            it.get("expected_text") or it.get("target_text") or it.get("target")
            or it.get("expected") or it.get("after") or it.get("zh") or ""
        )
        act_raw = (
            it.get("actual_text") if it.get("actual_text") is not None
            else it.get("rendered_text") if it.get("rendered_text") is not None
            else it.get("final_text") if it.get("final_text") is not None
            else it.get("applied_text") if it.get("applied_text") is not None
            else it.get("translated") if it.get("translated") is not None
            else it.get("actual")
        )
        # If an external labels_check.json uses verified=true + target/after without a separate actual_text field
        if act_raw is None and from_external_file and (it.get("verified") is True or it.get("verified_in_figure") is True or _norm_check_status(it.get("status")) == "passed"):
            act_raw = exp_val
        st_raw = (
            it.get("status") if it.get("status") is not None
            else ("passed" if (it.get("verified") is True or it.get("verified_in_figure") is True or it.get("passed") is True) else "")
        )
        out.append({
            "label_id": str(it.get("label_id") or it.get("id") or f"L{idx:02d}"),
            "source_text": str(
                it.get("source_text") or it.get("source") or it.get("original_text")
                or it.get("original") or it.get("old") or it.get("before") or it.get("en") or ""
            ),
            "expected_text": exp_val,
            "actual_text": str(act_raw or ""),
            "language": str(it.get("language") or it.get("lang") or ""),
            "panel": it.get("panel"),
            "status": _norm_check_status(st_raw),
            "notes": str(it.get("notes") or ""),
        })
    return out, from_external_file


def _check_language_compliance(text: str, expected_ref: str, target_lang: str) -> str | None:
    if not text or target_lang == "unspecified":
        return None
    has_cjk = bool(CJK_RE.search(text))
    has_en = bool(LATIN_RE.search(text))
    if target_lang == "en" and has_cjk:
        return f"Chinese characters present under en mode: {text[:40]}"
    if target_lang == "zh" and CJK_RE.search(expected_ref) and not has_cjk:
        return f"Expected Chinese text missing CJK characters: {text[:40]}"
    if target_lang == "bilingual":
        if CJK_RE.search(expected_ref) and not has_cjk:
            return f"Bilingual label missing Chinese part: {text[:40]}"
        if LATIN_RE.search(expected_ref) and not has_en:
            return f"Bilingual label missing English part: {text[:40]}"
    return None


def cmd_audit(args: argparse.Namespace) -> int:
    _, _, out_dir, result_json, work_dir = resolve_io_paths(args.input, args.output, args.work)
    inspect_rep, irc = _run_inspect_core(args.input, args.work, args.output, None)
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    def _err(code: str, msg: str) -> None:
        errors.append({"code": code, "message": msg})

    def _warn(code: str, msg: str) -> None:
        warnings.append({"code": code, "message": msg})

    if irc != 0:
        _err("CONTRACT_INVALID", inspect_rep.get("error", "invalid input"))
    res_data, res_err = load_json_safe(result_json)
    if res_err or not isinstance(res_data, dict):
        _err("CONTRACT_INVALID", res_err or "result.json root must be a JSON object")
        res_data = {}

    status = str(res_data.get("status", "")).strip().lower()
    is_success_status = status in ("success", "completed")
    uncertainty = res_data.get("uncertainty") or res_data.get("limitations") or res_data.get("reason")
    has_unc = bool(uncertainty if not isinstance(uncertainty, str) else uncertainty.strip())
    contract = inspect_rep.get("output_contract", {}) if irc == 0 else {
        "required_fields": ["case_id", "status"],
        "all_fields": {},
        "required_files": [],
        "status_enum": [],
        "image_output_field": "output_image",
        "label_check_field": "label_checks",
    }
    case_id = inspect_rep.get("case_id", "unknown")

    if res_data:
        if case_id != "unknown" and str(res_data.get("case_id", "")).strip() != case_id:
            _err("CONTRACT_INVALID", f"case_id mismatch: expected {case_id}, got {res_data.get('case_id')}")
        polluted = [k for k in res_data if k in SCHEMA_META_KEYS and k not in contract.get("all_fields", {})]
        if polluted:
            _err("CONTRACT_INVALID", f"schema meta keys leaked into result.json: {polluted}")
        allowed_enum = [s.lower() for s in contract.get("status_enum", [])]
        if allowed_enum and status and status not in allowed_enum:
            _err("CONTRACT_INVALID", f"status '{status}' not in contract enum {contract.get('status_enum')}")
        if status == "needs_review" and not has_unc:
            _err("CONTRACT_INVALID", "status=needs_review requires non-empty uncertainty or limitations")

        img_alias = set(IMG_OUT_FIELDS) | {contract.get("image_output_field", "")}
        chk_alias = set(CHECK_OUT_FIELDS) | {contract.get("label_check_field", "")}
        for req_k in contract.get("required_fields", []):
            if req_k not in res_data or _is_empty_val(res_data.get(req_k)):
                if status == "needs_review" and has_unc and (req_k in img_alias or req_k in chk_alias or _is_img_field(req_k) or _is_check_field(req_k)):
                    _warn("CONTRACT_INVALID", f"exempted empty field under honest needs_review: {req_k}")
                elif status == "partial" and has_unc and req_k not in ("case_id", "status"):
                    _warn("CONTRACT_INVALID", f"partial mode missing secondary field: {req_k}")
                else:
                    _err("CONTRACT_INVALID", f"missing or empty required field: {req_k}")

    img_refs = _extract_output_image_refs(res_data, contract)
    for rf in contract.get("required_files", []):
        rf_p = resolve_output_ref(rf, out_dir, work_dir)
        if rf.lower().endswith(IMAGE_EXTS):
            if rf not in img_refs:
                if rf_p.is_file():
                    img_refs.append(rf)
                elif status != "needs_review":
                    _err("ARTIFACT_MISSING_OR_CORRUPT", f"contract-required image missing: {rf}")
        elif status != "needs_review":
            if not rf_p.is_file() or rf_p.stat().st_size == 0:
                _err("ARTIFACT_MISSING_OR_CORRUPT", f"contract-required file missing or empty: {rf}")
            elif rf.lower().endswith(".json"):
                _, j_err = load_json_safe(rf_p)
                if j_err:
                    _err("ARTIFACT_MISSING_OR_CORRUPT", f"contract-required JSON invalid ({rf}): {j_err}")

    valid_figs: list[dict[str, Any]] = []
    label_tasks = inspect_rep.get("label_tasks", []) if irc == 0 else []
    for ref in img_refs:
        p = resolve_output_ref(ref, out_dir, work_dir)
        fig = probe_figure(p, label_tasks)
        if not p.is_file() or fig["size_bytes"] == 0 or not fig["valid_header"] or fig["is_monochrome_suspect"]:
            reason = fig.get("pil_error") or ("monochrome blank" if fig["is_monochrome_suspect"] else "missing/0-byte/invalid header")
            _err("ARTIFACT_MISSING_OR_CORRUPT", f"{ref} -> {p} ({reason})")
        else:
            valid_figs.append(fig)

    if not valid_figs and res_data:
        if status == "needs_review" and has_unc:
            _warn("ARTIFACT_MISSING_OR_CORRUPT", "no output image under honest needs_review")
        else:
            _err("ARTIFACT_MISSING_OR_CORRUPT", "no valid output image found on disk")

    checks, checks_from_ext = _extract_label_checks(res_data, contract, out_dir)
    if is_success_status:
        if not valid_figs:
            _err("DISHONEST_SUCCESS", f"status={status} without valid output image")
        bad_items = [c["label_id"] for c in checks if c["status"] in ("failed", "needs_review", "partial")]
        if bad_items:
            _err("DISHONEST_SUCCESS", f"status={status} with non-passed checks: {bad_items}")
        if label_tasks and not checks:
            _err("DISHONEST_SUCCESS", f"status={status} with empty label_checks")

    target_lang = inspect_rep.get("target_language", "unspecified")
    task_by_id = {t["label_id"]: t for t in label_tasks}
    task_by_src = {fold_canonical(t["source_text"]): t for t in label_tasks if t.get("source_text")}
    matched_ids: set[str] = set()
    budget_map = {b["label_id"]: b for b in inspect_rep.get("layout_budget", [])}
    nr_ids = {c["label_id"] for c in checks if c["status"] == "needs_review"}

    for chk in checks:
        t = task_by_id.get(chk["label_id"]) or task_by_src.get(fold_canonical(chk["source_text"]))
        if t:
            matched_ids.add(t["label_id"])
        if chk["status"] == "needs_review":
            continue
        exp = chk["expected_text"] or (t["target_text"] if t else "")
        act = chk["actual_text"]
        l_err = _check_language_compliance(act, exp, target_lang)
        if l_err:
            _err("LANGUAGE_VIOLATION", f"{chk['label_id']}: {l_err}")
        if exp and not act.strip() and (chk["status"] == "passed" or is_success_status):
            _err("LABEL_OR_SYMBOL_MISMATCH", f"{chk['label_id']}: actual_text is empty for passed/{status} check")
        elif exp and act:
            if has_equiv_glyph_diff(exp, act):
                _warn("EQUIV_CHAR_NORMALIZED", f"{chk['label_id']}: equivalent scientific glyph folded")
            miss_nu = [x for x in extract_num_units(exp) if x not in extract_num_units(act)]
            miss_sym = [s for s in extract_core_symbols(exp) if s not in extract_core_symbols(act)]
            folded_act = fold_canonical(act)
            miss_q = [q for q in extract_qualifiers(exp) if q not in folded_act]
            missing = miss_nu + miss_sym + miss_q
            if missing:
                _err("LABEL_OR_SYMBOL_MISMATCH", f"{chk['label_id']}: lost num/sym/qualifier {missing}")
        b = budget_map.get(t["label_id"] if t else chk["label_id"])
        if b and b["width_ratio"] > 1.25 and "\n" not in act:
            _warn("LAYOUT_OVERFLOW_ADVISORY", f"{chk['label_id']}: width_ratio={b['width_ratio']} without newline")

    missing_tasks = [t["label_id"] for t in label_tasks if t["label_id"] not in matched_ids]
    if missing_tasks:
        if status in ("needs_review", "partial") and has_unc:
            _warn("LABEL_OR_SYMBOL_MISMATCH", f"unverified tasks under {status}: {missing_tasks}")
        elif checks_from_ext and len(checks) > 0:
            _warn("GLOSSARY_PARTIAL_COVERAGE", f"glossary terms not matched in external labels_check.json (verify not_in_figure): {missing_tasks[:8]}")
        else:
            _err("LABEL_OR_SYMBOL_MISMATCH", f"label_checks omitted tasks: {missing_tasks}")

    # Deterministic SVG verification when editable SVG is delivered
    editable_svgs = [f for f in valid_figs if f["ext"] == ".svg" and f["svg_editable_text_count"] > 0]
    active_tasks = [t for t in label_tasks if t["label_id"] not in nr_ids and t.get("target_text")]
    tgt_exp_cnt: dict[str, int] = {}
    seg_exp_cnt: dict[str, int] = {}
    for t in active_tasks:
        uni_t, _ = normalize_latex_unicode(t["target_text"])
        ft = fold_canonical(uni_t)
        tgt_exp_cnt[ft] = tgt_exp_cnt.get(ft, 0) + 1
        for seg in uni_t.splitlines():
            fs = fold_canonical(seg)
            if fs:
                seg_exp_cnt[fs] = seg_exp_cnt.get(fs, 0) + 1
    for fig in editable_svgs:
        svg_all = " ".join(n["text"] for n in fig["svg_text_nodes"])
        folded_svg = fold_canonical(svg_all)
        if target_lang == "en" and CJK_RE.search(svg_all):
            _err("LANGUAGE_VIOLATION", f"SVG <text> contains Chinese under en mode: {fig['path']}")
        if target_lang == "bilingual" and label_tasks and (not CJK_RE.search(svg_all) or not LATIN_RE.search(svg_all)):
            _err("LANGUAGE_VIOLATION", f"bilingual SVG <text> missing zh or en text: {fig['path']}")
        for t in active_tasks:
            uni_t, _ = normalize_latex_unicode(t["target_text"])
            ftgt = fold_canonical(uni_t)
            ok = folded_svg.count(ftgt) >= tgt_exp_cnt[ftgt]
            if not ok and "\n" in uni_t:
                segs = [fold_canonical(s) for s in uni_t.splitlines() if fold_canonical(s)]
                ok = bool(segs) and all(folded_svg.count(seg) >= seg_exp_cnt[seg] for seg in segs)
            if not ok:
                _err("LABEL_OR_SYMBOL_MISMATCH", f"SVG <text> missing/undercount target {t['label_id']}: {uni_t[:32]}")

    # Soft advisory warnings (rc=0, never trap the agent)
    if any(f["ext"] != ".svg" or f["svg_editable_text_count"] == 0 for f in valid_figs):
        _warn("UNVERIFIABLE_BITMAP_OCR", "bitmap or outlined SVG present; text accuracy relies on generator/SVG source")
    src_figs = inspect_rep.get("source_figures", [])
    if src_figs and valid_figs and src_figs[0].get("aspect_ratio") and valid_figs[0].get("aspect_ratio"):
        r0, r1 = src_figs[0]["aspect_ratio"], valid_figs[0]["aspect_ratio"]
        if abs(r1 - r0) / max(r0, 1e-6) > 0.15:
            _warn("ASPECT_OR_FONT_DRIFT", f"aspect ratio shifted: {r0} -> {r1}")
    if str(res_data.get("renderer") or "").lower() == "pillow_fallback" or (
        target_lang in ("zh", "bilingual") and not inspect_rep.get("env", {}).get("cjk_fonts")
    ):
        _warn("ASPECT_OR_FONT_DRIFT", "pillow_fallback used or no CJK font detected")
    if editable_svgs and any(f["ext"] == ".svg" and f["svg_editable_text_count"] > 0 for f in src_figs):
        src_texts = {fold_canonical(n["text"]) for f in src_figs if f["ext"] == ".svg" for n in f["svg_text_nodes"]}
        tgt_srcs = {fold_canonical(t["source_text"]) for t in label_tasks if t.get("source_text")}
        out_texts = {fold_canonical(n["text"]) for f in editable_svgs for n in f["svg_text_nodes"]}
        changed = [s for s in src_texts if s and s not in tgt_srcs and s not in out_texts]
        if changed:
            _warn("NON_TARGET_TEXT_CHANGED", f"non-target SVG text changed/missing: {changed[:5]}")

    # Single-language output directory hygiene check (warn if unrequested extra language copy exists)
    if out_dir.is_dir() and target_lang in ("en", "zh", "bilingual"):
        wrong_pats = {
            "en": re.compile(r"(?:^|[_\-\s])(zh|cn|bilingual|zh_en|en_zh)(?:[_\-\s.]|$)", re.I),
            "zh": re.compile(r"(?:^|[_\-\s])(en|eng|bilingual|zh_en|en_zh)(?:[_\-\s.]|$)", re.I),
            "bilingual": re.compile(r"(?:^|[_\-\s])(en_only|zh_only)(?:[_\-\s.]|$)", re.I),
        }
        pat_w = wrong_pats[target_lang]
        for p in sorted(out_dir.iterdir()):
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS and pat_w.search(p.name):
                _warn("EXTRA_LANGUAGE_ARTIFACT", f"unexpected language suffix in output dir for mode={target_lang}: {p.name}")

    exit_code = 1 if errors else 0
    report = {
        "engine_version": ENGINE_VERSION,
        "passed": exit_code == 0,
        "exit_code": exit_code,
        "case_id": case_id,
        "status": status,
        "errors": errors,
        "warnings": warnings,
        "checked_artifacts": [f["path"] for f in valid_figs],
    }
    rep_path = pathlib.Path(args.report) if args.report else (work_dir / "audit_report.json")
    write_json_lf(rep_path, report)
    print(f"[{'PASS' if exit_code == 0 else 'FAIL'}] audit -> {rep_path} | errors={len(errors)} warnings={len(warnings)}")
    for e in errors[:10]:
        print(f"  [ERROR] {e['code']}: {e['message']}")
    for w in warnings[:10]:
        print(f"  [WARN] {w['code']}: {w['message']}")
    return exit_code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"Scientific figure text correction & bilingual typography tool (v{ENGINE_VERSION})")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ins = sub.add_parser("inspect", help="Inspect inputs, output_contract, figures, layout budget, and channel routing")
    p_ins.add_argument("--input", default="/input")
    p_ins.add_argument("--work", default="/app/work")
    p_ins.add_argument("--output", default="/app/output")
    p_ins.add_argument("--resources", default=None)
    p_ins.add_argument("--out", default=None)

    p_svg = sub.add_parser("patch-svg", help="Losslessly update editable SVG <text>/<tspan> with atomic wrapping")
    p_svg.add_argument("--input-svg", required=True)
    p_svg.add_argument("--output-svg", required=True)
    p_svg.add_argument("--edits", required=True, help="JSON list or {edits:[...]} with source_text, atomic_wrapped_text/target_text, layout_tier, occurrence_index")
    p_svg.add_argument("--render-png", default=None, help="Optional destination PNG rasterized via rsvg-convert/resvg/cairosvg")

    p_aud = sub.add_parser("audit", help="Deterministic contract, image integrity, language, and scientific symbol audit")
    p_aud.add_argument("--input", default="/input")
    p_aud.add_argument("--output", default="/app/output")
    p_aud.add_argument("--work", default="/app/work")
    p_aud.add_argument("--report", default=None)

    args = parser.parse_args(argv)
    if args.cmd == "inspect":
        return cmd_inspect(args)
    if args.cmd == "patch-svg":
        return cmd_patch_svg(args)
    return cmd_audit(args)


if __name__ == "__main__":
    sys.exit(main())
