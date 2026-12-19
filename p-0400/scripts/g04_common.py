#!/usr/bin/env python3
"""Shared, dependency-light helpers for the G04 text-correction skill.

Only Python's standard library is required for text layout and case
inspection. Pillow is imported lazily by the raster helpers.
"""

from __future__ import annotations
import sys as _sys; _sys.dont_write_bytecode = True

import hashlib
import json
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Iterator, Sequence


SCHEMA_PLAN = "g04-label-plan/v1"
SCHEMA_AUDIT = "g04-audit/v1"
SCHEMA_RENDER = "g04-text-render/v1"

IMAGE_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".bmp",
    ".tif",
    ".tiff",
    ".gif",
}
VECTOR_SUFFIXES = {".svg"}
DOCUMENT_SUFFIXES = IMAGE_SUFFIXES | VECTOR_SUFFIXES | {".pdf"}


def read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path: str | Path, obj: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def walk_json(value: Any, path: tuple[str, ...] = ()) -> Iterator[tuple[tuple[str, ...], Any]]:
    """Yield (path, value) for every node in a JSON-like object."""
    yield path, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from walk_json(child, path + (str(key),))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from walk_json(child, path + (str(index),))


def json_path(path: Sequence[str]) -> str:
    text = ""
    for part in path:
        if part.isdigit():
            text += f"[{part}]"
        else:
            text += ("." if text else "") + part
    return text or "$"


def compact_preview(value: Any, limit: int = 360) -> str:
    if isinstance(value, str):
        text = value.replace("\r\n", "\n").replace("\n", "\\n")
    else:
        try:
            text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError):
            text = str(value)
    if len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def find_first(obj: Any, candidate_keys: Iterable[str]) -> Any:
    """Return the first value whose normalized key matches a candidate."""
    wanted = {normalize_key(k) for k in candidate_keys}
    if not isinstance(obj, dict):
        return None
    for key, value in obj.items():
        if normalize_key(str(key)) in wanted and value not in (None, ""):
            return value
    return None


def normalize_key(text: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", text.lower())


def looks_like_case_id(value: Any) -> bool:
    if isinstance(value, (str, int)) and str(value).strip():
        text = str(value).strip()
        return len(text) <= 120 and "\n" not in text
    return False


def extract_case_id(case: Any, fallback: str = "") -> str:
    if isinstance(case, dict):
        for key in (
            "case_id",
            "caseId",
            "id",
            "task_id",
            "sample_id",
            "example_id",
            "uid",
        ):
            value = case.get(key)
            if looks_like_case_id(value):
                return str(value).strip()
    return fallback


def extract_required_outputs(case: Any) -> list[str]:
    """Conservatively collect output paths from an output contract.

    The public task does not fix a schema for hidden case.json files. This
    function therefore handles several common shapes, but the operator must
    still read the raw contract: detection is a convenience, not authority.
    """
    roots: list[Any] = []
    if isinstance(case, dict):
        for key in (
            "output_contract",
            "outputContract",
            "result_contract",
            "deliverables",
            "required_outputs",
            "expected_outputs",
        ):
            if key in case:
                roots.append(case[key])
        if not roots:
            roots.append(case)
    else:
        roots.append(case)

    found: list[str] = []
    path_scalar = re.compile(
        r"(?i)(?:^|/)[^/\n]+\.(?:png|jpe?g|webp|svg|pdf|json|jsonl|csv|tsv|md|txt)$"
    )

    def add(value: Any) -> None:
        if isinstance(value, str):
            value = value.strip()
            if value and "\n" not in value and path_scalar.search(value):
                # Ignore explicit input paths and non-output reference folders.
                if not re.match(r"(?i)^(?:/input|input/|refs?/|references?/)", value):
                    if value not in found:
                        found.append(value)

    def visit(node: Any, depth: int = 0) -> None:
        if depth > 8:
            return
        if isinstance(node, str):
            add(node)
        elif isinstance(node, list):
            for item in node:
                visit(item, depth + 1)
        elif isinstance(node, dict):
            normkeys = {normalize_key(str(k)): k for k in node}
            # Explicit path-like fields take priority over prose values.
            for candidate in (
                "path",
                "file",
                "filename",
                "output",
                "outputpath",
                "target",
                "name",
            ):
                key = normkeys.get(candidate)
                if key is not None and isinstance(node[key], str):
                    add(node[key])
            # Common containers.
            for candidate in (
                "requiredoutputs",
                "requiredfiles",
                "files",
                "outputs",
                "images",
                "figures",
                "artifacts",
                "requiredartifacts",
                "expectedartifacts",
                "deliverables",
                "labelchecks",
                "labelcheckfile",
                "labelchecksfile",
                "labelcheckresults",
                "labelverification",
                "labelverificationfile",
                "verificationfile",
            ):
                key = normkeys.get(candidate)
                if key is not None:
                    visit(node[key], depth + 1)
            # A mapping such as {"figure_en.png": "corrected English figure"}
            # can also declare required output names through its keys.
            for key in node:
                if isinstance(key, str) and path_scalar.search(key.strip()):
                    add(key)
            # Do not descend into result-json field enumeration as file paths.

    for root in roots:
        visit(root)
    return found


def extract_result_field_spec(case: Any) -> dict[str, Any]:
    """Collect required result.json keys and an optional property schema."""
    if not isinstance(case, dict):
        return {"required": [], "properties": {}}
    contract = case.get("output_contract", case.get("outputContract", case))
    if not isinstance(contract, dict):
        return {"required": [], "properties": {}}
    nested = (
        contract.get("result_json")
        or contract.get("resultJson")
        or contract.get("result")
        or contract.get("result_contract")
    )
    if isinstance(nested, list):
        return {"required": [str(x) for x in nested], "properties": {}}
    if isinstance(nested, dict):
        required = (
            nested.get("required")
            or nested.get("required_fields")
            or nested.get("requiredFields")
            or []
        )
        properties = (
            nested.get("properties")
            or nested.get("fields")
            or nested.get("schema", {}).get("properties", {})
            if isinstance(nested.get("schema"), dict)
            else nested.get("properties") or nested.get("fields") or {}
        )
        if isinstance(properties, list):
            properties = {str(k): {} for k in properties}
        return {
            "required": [str(x) for x in required] if isinstance(required, list) else [],
            "properties": properties if isinstance(properties, dict) else {},
        }
    # Some contracts put required result keys directly on output_contract.
    required = (
        contract.get("required_result_fields")
        or contract.get("required_result_keys")
        or contract.get("result_required")
        or []
    )
    return {
        "required": [str(x) for x in required] if isinstance(required, list) else [],
        "properties": {},
    }


def flatten_strings(obj: Any, limit: int = 2000) -> list[str]:
    result: list[str] = []
    for _, value in walk_json(obj):
        if isinstance(value, str):
            result.append(value)
            if len(result) >= limit:
                break
    return result


def detect_language_hint(case: Any, task_text: str = "") -> dict[str, Any]:
    """Find explicit target-language statements without overriding raw text."""
    value = None
    if isinstance(case, dict):
        for key in (
            "target_language",
            "output_language",
            "language",
            "language_mode",
            "language_variant",
            "locale",
        ):
            if key in case and isinstance(case[key], (str, dict, list)):
                value = case[key]
                break
    return {
        "declared_in_case": value,
        "authority": "Read /input/task.md and output_contract; this is only a hint.",
        "task_text_language_may_differ_from_output": True,
    }


# ---------------------------------------------------------------------------
# Display width, wrapping, and rich scientific text
# ---------------------------------------------------------------------------


SCRIPT_MARKUP = re.compile(r"([_^])\{([^{}]*)\}")
COMBINING = {"Mn", "Me", "Cf"}
WIDE = {"W", "F"}


def strip_rich_markup(text: str) -> str:
    """Return semantic plain text from the optional ``_{}``/``^{}`` markup."""
    return SCRIPT_MARKUP.sub(lambda m: m.group(2), text)


def display_width(text: str) -> int:
    """Approximate typographic width in Latin-character units.

    East-Asian wide/fullwidth glyphs count 2, combining marks 0, others 1.
    This is used only to compare candidate wrappings, never to replace exact
    string-equivalence checks.
    """
    plain = strip_rich_markup(text)
    width = 0
    for char in plain:
        if unicodedata.combining(char):
            continue
        if unicodedata.category(char) in COMBINING:
            continue
        width += 2 if unicodedata.east_asian_width(char) in WIDE else 1
    return width


@dataclass
class _Token:
    text: str
    space_before: bool = False


_NO_LINE_START = set("，。、；：？！）】》」』”’.,;:!?%)]}›»")
_NO_LINE_END = set("（【《「『“‘([{‹«")
_UNIT_WORDS = {
    "%",
    "°C",
    "°F",
    "K",
    "Pa",
    "kPa",
    "MPa",
    "GPa",
    "bar",
    "mbar",
    "m",
    "cm",
    "mm",
    "µm",
    "μm",
    "nm",
    "km",
    "kg",
    "mg",
    "µg",
    "μg",
    "g",
    "L",
    "mL",
    "µL",
    "μL",
    "s",
    "ms",
    "min",
    "h",
    "Hz",
    "kHz",
    "MHz",
    "GHz",
    "V",
    "mV",
    "A",
    "mA",
    "W",
    "mW",
    "J",
    "kJ",
    "mol",
    "mmol",
    "µmol",
    "μmol",
    "M",
    "mM",
    "µM",
    "μM",
    "nM",
    "a.u.",
    "rpm",
    "g/L",
    "mg/L",
    "mg/mL",
    "µg/mL",
    "μg/mL",
}


def _tokenize_for_wrap(text: str) -> list[_Token]:
    """Tokenize for line breaking while keeping number-unit pairs together."""
    # Explicit newlines always remain hard breaks; callers handle them first.
    tokens: list[_Token] = []
    raw = re.findall(r"\s+|[^\s]+", text.strip())
    pending_space = False
    for part in raw:
        if part.isspace():
            pending_space = True
            continue
        # CJK runs break per glyph; Latin/digit runs remain words.
        pieces = re.findall(r"[\u3400-\u9fff]|[^\u3400-\u9fff]+", part)
        for piece in pieces:
            if not piece:
                continue
            piece_space = pending_space
            pending_space = False
            if tokens and piece in _NO_LINE_START:
                tokens[-1].text += piece
                continue
            if tokens and tokens[-1].text and tokens[-1].text[-1] in _NO_LINE_END:
                tokens[-1].text += piece
                continue
            # Number + unit should never split across lines.
            if (
                tokens
                and piece_space
                and piece in _UNIT_WORDS
                and re.fullmatch(r"[-+−–]?\d+(?:[.,]\d+)?(?:[eE][+-]?\d+)?", tokens[-1].text)
            ):
                tokens[-1].text += " " + piece
                continue
            tokens.append(_Token(piece, piece_space))
    return tokens


def _split_overlong(token: _Token, max_units: int) -> list[_Token]:
    if display_width(token.text) <= max_units:
        return [token]
    # Prefer breaking at hyphen/slash, otherwise per character.
    pieces: list[_Token] = []
    remaining = token.text
    first = True
    while remaining:
        if display_width(remaining) <= max_units:
            pieces.append(_Token(remaining, token.space_before if first else False))
            break
        cut = 0
        width = 0
        last_break = None
        for index, char in enumerate(remaining):
            width += 2 if unicodedata.east_asian_width(char) in WIDE else 1
            if width > max_units:
                break
            cut = index + 1
            if char in "-/·–—":
                last_break = index + 1
        if last_break and last_break > 0:
            cut = last_break
        cut = max(cut, 1)
        pieces.append(_Token(remaining[:cut], token.space_before if first else False))
        remaining = remaining[cut:]
        first = False
    return pieces


def wrap_text(text: str, max_units: int = 28, max_lines: int | None = None) -> list[str]:
    """Wrap one logical line into balanced lines of at most ``max_units``.

    The returned strings preserve every non-whitespace character and internal
    word order. Existing newlines are hard breaks. This function only suggests
    line breaks; the caller remains responsible for matching the exact text
    supplied by the case.
    """
    if max_units < 4:
        raise ValueError("max_units must be at least 4")
    logical_lines = text.splitlines() or [text]
    output: list[str] = []
    for logical in logical_lines:
        logical = re.sub(r"[ \t]+", " ", logical.strip())
        if not logical:
            output.append("")
            continue
        if display_width(logical) <= max_units:
            output.append(logical)
            continue
        tokens: list[_Token] = []
        for token in _tokenize_for_wrap(logical):
            tokens.extend(_split_overlong(token, max_units))
        if not tokens:
            output.append("")
            continue
        # Greedy first-fit yields a feasible upper bound on line count.
        greedy: list[list[_Token]] = [[]]
        width = 0
        for token in tokens:
            tw = display_width(token.text)
            extra = (1 if token.space_before and greedy[-1] else 0) + tw
            if greedy[-1] and width + extra > max_units:
                greedy.append([token])
                width = tw
            else:
                greedy[-1].append(token)
                width += extra
        line_count = len(greedy)
        if max_lines is not None and line_count > max_lines:
            raise ValueError(
                f"Text needs {line_count} lines at width {max_units}, exceeding max_lines={max_lines}: {logical!r}"
            )
        # Dynamic programming minimises squared raggedness for balanced lines.
        widths_cache: dict[tuple[int, int], int] = {}

        def span_width(i: int, j: int) -> int:
            key = (i, j)
            if key not in widths_cache:
                total = 0
                for k in range(i, j):
                    if k > i and tokens[k].space_before:
                        total += 1
                    total += display_width(tokens[k].text)
                widths_cache[key] = total
            return widths_cache[key]

        n = len(tokens)
        inf = float("inf")
        # dp[k][i] = best cost for first i tokens in k lines.
        dp = [[inf] * (n + 1) for _ in range(line_count + 1)]
        back = [[-1] * (n + 1) for _ in range(line_count + 1)]
        dp[0][0] = 0.0
        for k in range(1, line_count + 1):
            for i in range(1, n + 1):
                for j in range(i - 1, -1, -1):
                    w = span_width(j, i)
                    if w > max_units:
                        break
                    if dp[k - 1][j] == inf:
                        continue
                    slack = max_units - w
                    # Penalise very short last lines and tiny non-final lines.
                    penalty = slack * slack
                    if k == line_count and i == n and w < max_units * 0.35:
                        penalty += (max_units * 0.35 - w) ** 2 * 1.5
                    candidate = dp[k - 1][j] + penalty
                    if candidate < dp[k][i]:
                        dp[k][i] = candidate
                        back[k][i] = j
        if dp[line_count][n] == inf:
            # Fall back to greedy if a hard-to-break token prevented optimum.
            chosen = greedy
        else:
            chosen = []
            i = n
            for k in range(line_count, 0, -1):
                j = back[k][i]
                chosen.append(tokens[j:i])
                i = j
            chosen.reverse()
        for line_tokens in chosen:
            pieces = []
            for idx, tok in enumerate(line_tokens):
                if idx > 0 and tok.space_before:
                    pieces.append(" ")
                pieces.append(tok.text)
            output.append("".join(pieces).strip())
    return output


def semantic_plain(text: str) -> str:
    """Compare-ready text: retain characters, normalize only whitespace/CRLF."""
    plain = strip_rich_markup(text).replace("\r\n", "\n").replace("\r", "\n")
    # Remove breaks introduced around whitespace, but do not remove spaces
    # between Latin words. CJK line breaks are already adjacent glyphs.
    return "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in plain.split("\n")).strip()


def semantic_equal(actual: str, expected: str) -> bool:
    """Exact-character semantic equality after line-break normalization.

    For wrapped text the caller may join lines with either a space or an empty
    string depending on script adjacency. We accept only the two predictable
    reflow forms, never spelling or punctuation substitutions.
    """
    if semantic_plain(actual) == semantic_plain(expected):
        return True
    actual_plain = semantic_plain(actual)
    expected_plain = semantic_plain(expected)
    actual_join_space = re.sub(r"\n+", " ", actual_plain)
    expected_join_space = re.sub(r"\n+", " ", expected_plain)
    actual_join_tight = re.sub(r"\n+", "", actual_plain)
    expected_join_tight = re.sub(r"\n+", "", expected_plain)
    return (
        actual_join_space == expected_join_space
        or actual_join_tight == expected_join_tight
    )


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def safe_relative(path: str) -> Path:
    """Reject absolute paths and traversal for contract output checks."""
    value = path.strip().replace("\\", "/")
    if value.startswith("/"):
        value = value.lstrip("/")
        if value.startswith("app/output/"):
            value = value[len("app/output/") :]
        elif value.startswith("output/"):
            value = value[len("output/") :]
    candidate = Path(value)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError(f"Unsafe relative contract path: {path!r}")
    return candidate


def python_version() -> str:
    return ".".join(str(x) for x in sys.version_info[:3])
