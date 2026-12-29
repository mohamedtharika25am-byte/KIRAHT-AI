"""
KIRAHT AI — Intent-First Planner

Classifies natural-language user requests BEFORE greedy regex tools run so KIRAHT
understands true user intention -> target -> action -> execute (and never fakes success
by copying/typing the user's instruction text verbatim).
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Optional


@dataclass
class IntentPlan:
    intent: str
    app: str = ""
    target: str = ""
    browser: str = ""
    payload: str = ""
    needs_llm: bool = False
    reason: str = ""


_READ_MSG_PATTERNS = (
    # "open whatsapp and copy/read/get the message from cd group"
    re.compile(
        r"(?:open\s+)?(?P<app>whatsapp|instagram|telegram|discord|mail|gmail|outlook)?\s*"
        r"(?:and\s+|then\s+|,\s*)?"
        r"(?:copy|read|get|fetch|grab|show|check)\s+"
        r"(?:the\s+|last\s+|latest\s+|recent\s+|new\s+)?(?:message|msg|chat|reply|messages)\s+"
        r"(?:from|in|of)\s+(?P<target>[a-zA-Z0-9_\-\s]+?)(?:\s+group|\s+chat)?$",
        re.IGNORECASE,
    ),
)

_BROWSER_TARGET_RE = re.compile(
    r"^(?:(?:please|then|now|just|also|okay|ok)\s+)*(?:open|launch|start|opwn)\s+"
    r"(?P<target>.+?)\s+(?:in|on|using|with|via)\s+"
    r"(?P<browser>chrome|google chrome|brave|brave browser|edge|web|browser|default browser)$",
    re.IGNORECASE,
)

_OPEN_WRITE_RE = re.compile(
    r"^(?:please\s+)?(?:open|launch|start|run)\s+(?P<app>[a-zA-Z0-9_\-\s]+?)"
    r"(?:\s+(?:and|then|&)\s+|[\s,]+(?=(?:type|write|enter|input|fill|compose|draft)\b))"
    r"(?:type|write|enter|input|fill|compose|draft)(?:\s+(?:this|text|the\s+message))?[\s:]+(?P<payload>.+)$",
    re.IGNORECASE | re.DOTALL,
)

_SEARCH_SITE_RE = re.compile(
    r"^(?:please\s+)?(?:open|launch|go\s+to)\s+(?P<site>[a-zA-Z0-9_\-\s\.]+?)\s+"
    r"(?:and|then)\s+(?:search|find|look\s+up)(?:\s+for)?\s+(?P<query>.+)$",
    re.IGNORECASE,
)

_MSG_APP_RE = re.compile(
    r"^(?:please\s+)?(?:open|launch)\s+(?P<app>whatsapp|instagram|telegram|discord|mail|gmail)\s+"
    r"(?:and|then)\s+(?P<verb>type|send)\s+(?:a\s+)?(?:message|msg)\s+to\s+"
    r"(?P<contact>[a-zA-Z0-9_\-\s]+?)(?:\s*[:\-]\s*(?P<payload>.+))?$",
    re.IGNORECASE,
)


def classify_user_intent(user_text: str) -> IntentPlan:
    """
    Fast, deterministic Intent-First classifier run before legacy greedy regexes.
    Returns an explicit IntentPlan describing what the user actually meant.
    """
    raw = (user_text or "").strip()
    if not raw:
        return IntentPlan(intent="empty", reason="blank input")

    try:
        from computer_use.languages import normalize_tanglish_command
        normalized = normalize_tanglish_command(raw)
        if normalized:
            raw = normalized
    except Exception:
        pass

    low = raw.lower()

    # 1. AI Mind Space memory commands
    if re.match(r"^(?:/remember|remember(?:\s+that)?|save\s+to\s+memory|mind\s+space\s+(?:add|save)|note\s+panniko|/forget|forget\b|/mindspace|what\s+do\s+you\s+remember)", low):
        return IntentPlan(intent="mind_space", payload=raw, reason="persistent memory command")

    # 1b. Open <site> and search for <query> (also handles Tanglish "YouTube la X search pannu")
    m_ss = _SEARCH_SITE_RE.match(raw)
    if m_ss:
        return IntentPlan(
            intent="search_site",
            app=m_ss.group("site").strip().lower(),
            payload=m_ss.group("query").strip(),
            reason="open site and search query",
        )

    # 1c. Open <messaging app> and type/send message to <contact>
    m_ma = _MSG_APP_RE.match(raw)
    if m_ma:
        verb = m_ma.group("verb").lower()
        return IntentPlan(
            intent="send_app_message" if verb == "send" else "type_app_message",
            app=m_ma.group("app").strip().lower(),
            target=m_ma.group("contact").strip(),
            payload=(m_ma.group("payload") or "").strip(),
            reason=f"{verb} message in app",
        )

    # 2. Read/Copy Message from a messaging app (MUST NOT be hijacked by literal 'copy')
    for pat in _READ_MSG_PATTERNS:
        m = pat.search(raw)
        if m:
            app_val = (m.group("app") or "").strip().lower()
            if not app_val:
                app_val = "whatsapp" if "whatsapp" in low else ("instagram" if "instagram" in low else "whatsapp")
            tgt = (m.group("target") or "").strip()
            # Keep "group" if part of name like "cd group", but strip trailing "on/in whatsapp"
            full_after = re.search(r"\b(?:from|in|of)\s+(.+)$", raw, re.IGNORECASE)
            if full_after:
                tgt = full_after.group(1).strip().strip(".").strip()
            trail_app = re.search(
                r"\s+(?:on|in)\s+(whatsapp|instagram|telegram|discord|mail|gmail|outlook)$",
                tgt,
                re.IGNORECASE,
            )
            if trail_app:
                app_val = trail_app.group(1).lower()
                tgt = tgt[:trail_app.start()].strip()
            if tgt:
                return IntentPlan(
                    intent="read_app_message",
                    app=app_val,
                    target=tgt,
                    reason="semantic read/copy message from app chat",
                )

    # 3. Open <site/app> in/on/using/with/via <browser>
    m_br = _BROWSER_TARGET_RE.match(raw)
    if m_br:
        b_raw = m_br.group("browser").lower()
        b_norm = "chrome" if "chrome" in b_raw else ("brave" if "brave" in b_raw else ("edge" if "edge" in b_raw else "web"))
        return IntentPlan(
            intent="open_in_browser",
            target=m_br.group("target").strip(),
            browser=b_norm,
            reason="explicit browser target",
        )

    # 4. Open <app> [and] write/type <generative or literal>
    m_ow = _OPEN_WRITE_RE.match(raw)
    if m_ow:
        from tools import is_generative_type_request, normalize_app_name
        app_norm = normalize_app_name(m_ow.group("app").strip())
        payload = m_ow.group("payload").strip()
        if is_generative_type_request(payload):
            return IntentPlan(
                intent="generate_and_open",
                app=app_norm,
                payload=payload,
                needs_llm=True,
                reason="generative writing request into app",
            )
        return IntentPlan(
            intent="type_literal",
            app=app_norm,
            payload=payload.strip('"').strip("'"),
            reason="literal text typing into app",
        )

    # 5. Literal copy vs reference copy
    m_copy = re.match(r"^(?:please\s+)?copy\s+(?:to\s+clipboard\s+)?(.+)$", raw, re.IGNORECASE)
    if m_copy and not low.startswith("copy file"):
        from tools import is_reference_copy_request
        arg = m_copy.group(1).strip()
        if is_reference_copy_request(arg):
            return IntentPlan(
                intent="read_screen_or_ref",
                target=arg,
                needs_llm=True,
                reason="copy refers to external message/content, not literal string",
            )
        return IntentPlan(
            intent="copy_literal",
            payload=arg.strip('"').strip("'"),
            reason="literal clipboard copy",
        )

    # 6. Simple open app/site
    m_open = re.match(r"^(?:please\s+)?(?:open|launch|start|run)\s+([a-zA-Z0-9_\-\s\.]+)$", raw, re.IGNORECASE)
    if m_open:
        from tools import normalize_app_name
        return IntentPlan(
            intent="launch_app",
            app=normalize_app_name(m_open.group(1).strip()),
            reason="simple app/site launch",
        )

    return IntentPlan(intent="direct_answer", payload=raw, needs_llm=True, reason="conversational or complex query")
