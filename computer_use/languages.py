"""Spoken-language helpers for English, Tamil, and Tanglish commands.

Language normalization adapted from Freefall v0.4.0 (src/freefall/audio/languages.py)
Copyright (c) 2026 Freefall contributors — MIT License.
Extended for KIRAHT AI with Tamil (ta), Tanglish (ta-en), and natural command normalization.
"""

from __future__ import annotations

import re

LANGUAGES: dict[str, str] = {
    "en": "English",
    "ta": "Tamil",
    "hi": "Hindi",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "pt": "Portuguese",
    "ar": "Arabic",
    "zh": "Chinese",
    "ja": "Japanese",
    "ko": "Korean",
    "ru": "Russian",
    "it": "Italian",
    "nl": "Dutch",
    "pl": "Polish",
    "tr": "Turkish",
    "uk": "Ukrainian",
}

_CODE = re.compile(r"^[a-z]{2,3}$")


def normalize_language(code: str | None) -> str:
    """Normalize language codes: 'ta-IN' -> 'ta', 'EN+TA' / 'tanglish' -> 'ta-en', 'auto' -> ''."""
    raw = (code or "").strip().lower().replace("_", "-")
    if raw in {"", "auto", "detect"}:
        return ""
    if raw in {"en+ta", "ta+en", "en-ta", "ta-en", "tanglish", "bilingual"}:
        return "ta-en"
    base = raw.split("-", 1)[0]
    if not _CODE.match(base):
        raise ValueError(f"Unknown language code {code!r}; use ISO 639-1 (e.g. en, ta, en-IN) or auto.")
    return base


def language_name(code: str | None) -> str:
    base = normalize_language(code)
    if base == "ta-en":
        return "English + Tamil (Tanglish)"
    return LANGUAGES.get(base, base or "Auto")


def whisper_language_hint(code: str | None) -> str | None:
    """Return the language code suitable for faster-whisper (None lets Whisper auto-detect)."""
    norm = normalize_language(code)
    if norm in {"", "ta-en"}:
        return None
    return norm


# Ordered Tanglish -> English intent phrase patterns.
# Preserves original casing of search queries, app names, and contact names.
_TANGLISH_SEARCH_RE = re.compile(
    r"^(?P<site>[a-zA-Z0-9_\-\s\.]+?)\s+(?:la|le|il)\s+(?P<query>.+?)\s+"
    r"(?:search|thedu|thedi|find|play)\s*(?:pannu|panna|pannunga|panu|pannidu|paaru)?[.!?]*$",
    re.IGNORECASE,
)

_TANGLISH_OPEN_MSG_RE = re.compile(
    r"^(?P<app>whatsapp|instagram|telegram|discord|mail|gmail)\s+"
    r"(?:open|launch|start)\s*(?:pannitu|pannittu|panni|pannu)?\s*"
    r"(?P<contact>[a-zA-Z0-9_\-\s]+?)\s+(?:ku|kku|ke|ukku)\s+"
    r"(?P<msg_action>message|msg|chat)\s+(?P<verb>type|send|anuppu|anupu|podu)\s*"
    r"(?:pannu|panna|pannunga|panu|pannidu)?(?:\s*[:\-]\s*(?P<payload>.+))?[.!?]*$",
    re.IGNORECASE,
)

_TANGLISH_OPEN_TYPE_RE = re.compile(
    r"^(?P<app>[a-zA-Z0-9_\-\s]+?)\s+(?:open|launch|start)\s*(?:pannitu|pannittu|panni)\s+"
    r"(?P<payload>.+?)\s+(?:type|write|enter)\s*(?:pannu|panna|pannunga|panu)?[.!?]*$",
    re.IGNORECASE,
)

_TANGLISH_OPEN_RE = re.compile(
    r"^(?P<app>[a-zA-Z0-9_\-\s\.]+?)\s+(?:open|launch|start|thirakku|thira)\s*"
    r"(?:pannu|panna|pannunga|panu|pannidu|pannirunga|kattu)?[.!?]*$",
    re.IGNORECASE,
)

_TANGLISH_SCREEN_RE = re.compile(
    r"^(?:indha\s+|intha\s+)?screen\s+(?:la\s+enna\s+iruku|enna\s+irukku|paaru|analyze\s+pannu|read\s+pannu)[.!?]*$",
    re.IGNORECASE,
)

_TANGLISH_CLOSE_RE = re.compile(
    r"^(?P<app>[a-zA-Z0-9_\-\s\.]+?)\s+(?:close|moodu|shut|quit|exit)\s*"
    r"(?:pannu|panna|pannunga|panu|pannidu)?[.!?]*$",
    re.IGNORECASE,
)


def normalize_tanglish_command(text: str) -> str:
    """Translate common natural Tanglish desktop commands into clean English forms.

    Leaves plain English and non-matching Tamil sentences untouched.
    """
    raw = (text or "").strip()
    if not raw:
        return ""

    if _TANGLISH_SCREEN_RE.match(raw):
        return "what is on the screen"

    m = _TANGLISH_OPEN_MSG_RE.match(raw)
    if m:
        app = m.group("app").strip()
        contact = m.group("contact").strip()
        verb = m.group("verb").strip().lower()
        payload = (m.group("payload") or "").strip()
        action = "send" if verb in {"send", "anuppu", "anupu"} else "type"
        if payload:
            return f"open {app} and {action} message to {contact}: {payload}"
        return f"open {app} and {action} message to {contact}"

    m = _TANGLISH_SEARCH_RE.match(raw)
    if m:
        site = m.group("site").strip()
        query = m.group("query").strip()
        return f"open {site} and search for {query}"

    m = _TANGLISH_OPEN_TYPE_RE.match(raw)
    if m:
        app = m.group("app").strip()
        payload = m.group("payload").strip()
        return f"open {app} and type {payload}"

    m = _TANGLISH_OPEN_RE.match(raw)
    if m:
        app = m.group("app").strip()
        return f"open {app}"

    m = _TANGLISH_CLOSE_RE.match(raw)
    if m:
        app = m.group("app").strip()
        return f"close {app}"

    return raw
