"""Minimal, dependency-free YAML frontmatter parsing/serialisation.

Supports the subset used by OKF documents: scalar values, quoted strings,
booleans/numbers, inline lists (``[a, b]``) and block string lists
(``- item`` lines).  Full YAML is intentionally out of scope so the project
stays runnable with only the Python standard library.
"""

from __future__ import annotations

import re
from typing import Any

_FENCE = re.compile(r"^---\s*$")
_KEY = re.compile(r"^([A-Za-z0-9_.\-]+)\s*:\s*(.*)$")


class FrontmatterError(ValueError):
    pass


def _scalar(raw: str) -> Any:
    value = raw.strip()
    if value == "":
        return ""
    if (value.startswith('"') and value.endswith('"')) or (
            value.startswith("'") and value.endswith("'")):
        return value[1:-1]
    low = value.lower()
    if low in ("true", "false"):
        return low == "true"
    if low in ("null", "~"):
        return None
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        return [_scalar(part) for part in inner.split(",")]
    try:
        if re.fullmatch(r"-?\d+", value):
            return int(value)
        if re.fullmatch(r"-?\d+\.\d+", value):
            return float(value)
    except ValueError:  # pragma: no cover - defensive
        pass
    return value


def parse(text: str) -> tuple[dict[str, Any], str]:
    """Split a markdown document into (frontmatter dict, body)."""
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines(keepends=True)
    if not _FENCE.match(lines[0].rstrip("\r\n")):
        return {}, text
    end = None
    for idx in range(1, len(lines)):
        if _FENCE.match(lines[idx].rstrip("\r\n")):
            end = idx
            break
    if end is None:
        raise FrontmatterError("unterminated frontmatter block")

    meta: dict[str, Any] = {}
    current_key: str | None = None
    for raw_line in lines[1:end]:
        line = raw_line.rstrip("\r\n")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.lstrip().startswith("- ") and current_key is not None:
            bucket = meta.setdefault(current_key, [])
            if not isinstance(bucket, list):
                bucket = []
                meta[current_key] = bucket
            bucket.append(_scalar(line.strip()[2:]))
            continue
        match = _KEY.match(line)
        if not match:
            raise FrontmatterError(f"cannot parse frontmatter line: {line!r}")
        key, raw_value = match.group(1), match.group(2)
        current_key = key
        if raw_value.strip() == "":
            meta[key] = []
        else:
            meta[key] = _scalar(raw_value)
    body = "".join(lines[end + 1:])
    return meta, body


def _render(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_render(v) for v in value) + "]"
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    special = any(ch in text for ch in ":#[]{}\n\r\"'")
    if (not text or text != text.strip() or special
            or text.lower() in ("true", "false", "null", "~")):
        import json
        return json.dumps(text, ensure_ascii=False)
    return text


def dump(meta: dict[str, Any]) -> str:
    """Render a minimal frontmatter block (without the body)."""
    out = ["---"]
    for key, value in meta.items():
        out.append(f"{key}: {_render(value)}")
    out.append("---")
    return "\n".join(out) + "\n"