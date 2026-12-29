"""Scrub API keys, tokens, and URL credentials from logs and history.

Adapted from Freefall v0.4.0 (src/freefall/redact.py)
Copyright (c) 2026 Freefall contributors — MIT License.
"""

from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import quote

MARK = "[redacted]"
MAX_SCAN = 64 * 1024
_MIN_SECRET_LEN = 8
_SECRET_SUFFIXES = ("_API_KEY", "_KEY", "_TOKEN", "_SECRET")

_TOKEN = re.compile(r"\S+")
_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=\-]{6,}", re.I), r"\1 " + MARK),
    (
        re.compile(
            r"([?&;](?:key|api[_-]?key|apikey|access[_-]?token|token|secret|sig|signature)=)[^&\s\"'<>]+",
            re.I,
        ),
        r"\1" + MARK,
    ),
    (
        re.compile(
            r"((?:x-goog-api-key|x-api-key|api[_-]?key|access[_-]?token|authorization)[\"']?\s*[:=]\s*[\"']?)"
            r"(?!Bearer\b|Basic\b)[^\s\"',;&}]{6,}",
            re.I,
        ),
        r"\1" + MARK,
    ),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"), MARK),
    (re.compile(r"\bxox[abposr]-[A-Za-z0-9\-]{8,}"), MARK),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{25,}"), MARK),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}"), MARK),
]


def _scrub_url_credentials(match: re.Match[str]) -> str:
    token = match.group(0)
    start = token.find("://")
    if start < 0:
        return token
    at = token.rfind("@")
    if at < start + 3:
        return token
    return token[: start + 3] + MARK + token[at:]


def _configured_secrets(extra: tuple[str, ...] | list[str] = ()) -> list[str]:
    values: set[str] = set()
    for name, val in os.environ.items():
        if name.upper().endswith(_SECRET_SUFFIXES) and val:
            for v in (val, val.strip()):
                if len(v) >= _MIN_SECRET_LEN:
                    values.add(v)
                    values.add(quote(v, safe=""))
    for v in extra:
        if v and len(v) >= _MIN_SECRET_LEN:
            values.add(v)
    return sorted(values, key=len, reverse=True)


def redact_text(text: str, extra: tuple[str, ...] | list[str] = ()) -> str:
    """Return `text` with known API key shapes, URL credentials, and env secrets scrubbed."""
    if not text:
        return text
    out = text[:MAX_SCAN]
    folded = out.lower()
    for secret in _configured_secrets(extra):
        if secret.lower() in folded:
            out = re.sub(re.escape(secret), MARK, out, flags=re.I)
            folded = out.lower()
    if "://" in out:
        out = _TOKEN.sub(_scrub_url_credentials, out)
    for pattern, repl in _PATTERNS:
        out = pattern.sub(repl, out)
    return out


def redact_value(value: Any, extra: tuple[str, ...] | list[str] = ()) -> Any:
    """Recursively redact strings inside dicts, lists, tuples, or exceptions."""
    if isinstance(value, str):
        return redact_text(value, extra)
    if isinstance(value, dict):
        return {k: redact_value(v, extra) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(v, extra) for v in value]
    if isinstance(value, BaseException):
        return redact_text(f"{type(value).__name__}: {value}", extra)
    return value
