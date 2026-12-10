"""Dependency-free parser/serialiser for the YAML subset OKF needs.

Supported: flat ``key: value`` mappings, inline lists ``[a, b]``, block lists
(``key:`` followed by ``- item``), quoted strings, ints, floats, booleans.
Nested mappings are deliberately unsupported: OKF frontmatter stays flat.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

KEY_RE = re.compile(r"^([A-Za-z0-9_][A-Za-z0-9_.\-]*)\s*:\s*(.*)$")
ITEM_RE = re.compile(r"^\s*-\s+(.*)$")
INT_RE = re.compile(r"^-?\d+$")
FLOAT_RE = re.compile(r"^-?\d+\.\d+$")
UNQUOTED_SAFE_RE = re.compile(r"^[^\s:#\[\]{}&*!|>'\"%@`,][^:#\[\]{}]*$")


def _unquote(raw: str) -> str:
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ("'", '"'):
        return raw[1:-1]
    return raw


def _split_inline_list(raw: str) -> List[str]:
    items, buf, quote = [], [], ""
    for ch in raw:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = ""
        elif ch in ("'", '"'):
            quote = ch
            buf.append(ch)
        elif ch == ",":
            items.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf)
    if tail.strip():
        items.append(tail)
    return [item for item in items if item.strip()]


def parse_scalar(raw: str) -> Any:
    value = raw.strip()
    if not value:
        return ""
    if value[0] in ("'", '"') and len(value) >= 2 and value[-1] == value[0]:
        return value[1:-1]
    if value.startswith("[") and value.endswith("]"):
        return [parse_scalar(item) for item in _split_inline_list(value[1:-1])]
    lowered = value.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if INT_RE.match(value):
        return int(value)
    if FLOAT_RE.match(value):
        return float(value)
    return value


def parse_document(text: str) -> Tuple[Dict[str, Any], str, int]:
    """Split a Markdown document into (frontmatter, body, first_body_line).

    ``first_body_line`` is 1-based so compiled chunks can point back to real
    lines in the file. Documents without frontmatter yield ``({}, text, 1)``.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text, 1

    closing = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            closing = idx
            break
    if closing is None:
        return {}, text, 1

    meta: Dict[str, Any] = {}
    pending_key = None
    for raw in lines[1:closing]:
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        item = ITEM_RE.match(raw)
        if item and pending_key:
            bucket = meta.get(pending_key)
            if not isinstance(bucket, list):
                bucket = []
                meta[pending_key] = bucket
            bucket.append(parse_scalar(item.group(1)))
            continue
        match = KEY_RE.match(raw.strip())
        if not match:
            continue
        key, rest = match.group(1), match.group(2)
        value = parse_scalar(rest)
        meta[key] = value
        pending_key = key

    body_lines = lines[closing + 1 :]
    first_body_line = closing + 2
    while body_lines and not body_lines[0].strip():
        body_lines = body_lines[1:]
        first_body_line += 1
    body = "\n".join(body_lines)
    if text.endswith("\n") and body:
        body += "\n"
    return meta, body, first_body_line


def _format_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    if text == "" or ":" in text or "#" in text or not UNQUOTED_SAFE_RE.match(text):
        return '"' + text.replace('"', '\\"') + '"'
    return text


def dumps(meta: Dict[str, Any]) -> str:
    """Render a flat mapping as frontmatter lines (without the ``---`` fences)."""
    lines = []
    for key, value in meta.items():
        if isinstance(value, (list, tuple)):
            rendered = ", ".join(_format_value(item) for item in value)
            lines.append(f"{key}: [{rendered}]")
        else:
            lines.append(f"{key}: {_format_value(value)}")
    return "\n".join(lines) + "\n"
