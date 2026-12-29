"""
KIRAHT AI — AI Mind Space (ColorOS 17-inspired Continuous Memory Queue)

Persists user-taught personal facts and events inside memory.json without
overwriting existing profile/notes fields. Supports:
  - remember / note panniko / mind space add
  - what do you remember / show mind space
  - forget <keyword>
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, List, Tuple

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MEMORY_FILE = os.path.join(BASE_DIR, "memory.json")

_EVENT_KEYWORDS = re.compile(
    r"\b(?:exam|viva|birthday|bday|anniversary|meeting|deadline|interview|trip|flight|train|"
    r"appointment|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|"
    r"\d{1,2}[/\-]\d{1,2}(?:[/\-]\d{2,4})?|tomorrow|next week|on\s+\w+day)\b",
    re.IGNORECASE,
)


def _load_memory_safe(path: str = MEMORY_FILE) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_memory_safe(data: Dict[str, Any], path: str = MEMORY_FILE) -> None:
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def remember_item(text: str, path: str = MEMORY_FILE) -> Tuple[bool, str]:
    """Saves a fact or event into memory.json under learned_facts / personal_events."""
    clean = (text or "").strip().strip(".").strip()
    if not clean or len(clean) < 3:
        return False, "Tell me what you'd like me to remember."

    mem = _load_memory_safe(path)
    is_event = bool(_EVENT_KEYWORDS.search(clean))
    bucket_key = "personal_events" if is_event else "learned_facts"
    items: List[Dict[str, Any]] = list(mem.get(bucket_key) or [])

    # Avoid exact duplicates
    low = clean.lower()
    for existing in items:
        if isinstance(existing, dict) and str(existing.get("text") or "").strip().lower() == low:
            return True, f"Already saved in AI Mind Space: \"{clean}\""

    entry = {
        "id": f"{'evt' if is_event else 'fact'}_{int(time.time() * 1000)}",
        "text": clean,
        "kind": "event" if is_event else "fact",
        "saved_at": time.strftime("%Y-%m-%d %H:%M"),
    }
    items.append(entry)
    mem[bucket_key] = items[-80:]  # Keep latest 80 cleanly
    _save_memory_safe(mem, path)
    label = "Event" if is_event else "Fact"
    return True, f"Saved {label} to AI Mind Space: \"{clean}\""


def get_mind_space_items(path: str = MEMORY_FILE) -> Dict[str, List[Dict[str, Any]]]:
    """Returns raw learned_facts and personal_events lists for Web HUD / API."""
    mem = _load_memory_safe(path)
    return {
        "facts": list(mem.get("learned_facts") or []),
        "events": list(mem.get("personal_events") or []),
    }


def delete_item_by_id(item_id: str, path: str = MEMORY_FILE) -> Tuple[bool, str]:
    """Deletes a single AI Mind Space item by its exact id."""
    target_id = (item_id or "").strip()
    if not target_id:
        return False, "Missing item id."
    mem = _load_memory_safe(path)
    removed = False
    for key in ("learned_facts", "personal_events"):
        items = list(mem.get(key) or [])
        kept = [it for it in items if not (isinstance(it, dict) and str(it.get("id") or "") == target_id)]
        if len(kept) != len(items):
            removed = True
            mem[key] = kept
    if not removed:
        return False, f"Item '{target_id}' not found."
    _save_memory_safe(mem, path)
    return True, "Removed from AI Mind Space."


def list_mind_space(path: str = MEMORY_FILE, limit: int = 12) -> str:
    """Returns a concise summary of saved AI Mind Space facts and events."""
    mem = _load_memory_safe(path)
    facts = list(mem.get("learned_facts") or [])
    events = list(mem.get("personal_events") or [])
    if not facts and not events:
        return "AI Mind Space is empty. Say 'remember that ...' to save facts or events."

    lines: List[str] = []
    if events:
        lines.append("📅 Saved Events:")
        for e in events[-limit:]:
            lines.append(f"  • {e.get('text', '')}")
    if facts:
        lines.append("🧠 Saved Facts:")
        for f in facts[-limit:]:
            lines.append(f"  • {f.get('text', '')}")
    return "\n".join(lines)


def forget_item(query: str, path: str = MEMORY_FILE) -> Tuple[bool, str]:
    """Removes matching facts/events from AI Mind Space by keyword."""
    q = (query or "").strip().lower()
    if not q:
        return False, "Specify which saved fact or event to forget."

    mem = _load_memory_safe(path)
    removed: List[str] = []
    for key in ("learned_facts", "personal_events"):
        items = list(mem.get(key) or [])
        kept = []
        for item in items:
            txt = str(item.get("text") or "") if isinstance(item, dict) else str(item)
            if q in txt.lower():
                removed.append(txt)
            else:
                kept.append(item)
        mem[key] = kept

    if not removed:
        return False, f"Nothing matching '{query}' was found in AI Mind Space."

    _save_memory_safe(mem, path)
    return True, f"Removed {len(removed)} item(s) from AI Mind Space: \"{removed[0]}\""


def format_mind_space_for_prompt(memory: Dict[str, Any], limit: int = 10) -> str:
    """Formats AI Mind Space facts/events compactly for LLM system prompt injection."""
    if not isinstance(memory, dict):
        return ""
    facts = list(memory.get("learned_facts") or [])[-limit:]
    events = list(memory.get("personal_events") or [])[-limit:]
    if not facts and not events:
        return ""

    parts: List[str] = ["\nAI Mind Space (User-Taught Persistent Memory):"]
    for e in events:
        if isinstance(e, dict) and e.get("text"):
            parts.append(f"- [Event] {e['text']}")
    for f in facts:
        if isinstance(f, dict) and f.get("text"):
            parts.append(f"- [Fact] {f['text']}")
    return "\n".join(parts) + "\n"


def handle_mind_space_intent(
    cleaned: str,
    call_me: str = "Sir",
    path: str = MEMORY_FILE,
) -> Tuple[bool, str, str, str]:
    """Deterministic router for AI Mind Space remember / recall / forget commands."""
    raw = (cleaned or "").strip()
    low = raw.lower()
    if not raw:
        return False, "", "", ""

    # 1. List / Recall
    if re.search(
        r"^(?:/mindspace|show\s+mind\s+space|what\s+do\s+you\s+remember|my\s+saved\s+(?:facts|memories|events)|list\s+memory|mind\s+space\s+list)\b",
        low,
    ):
        return True, "mind_space", "list_mind_space", f"{call_me},\n{list_mind_space(path)}"

    # 2. Forget
    m_forget = re.match(r"^(?:/forget|forget(?:\s+(?:that|about))?)\s+(.+)$", raw, re.IGNORECASE)
    if m_forget:
        _, msg = forget_item(m_forget.group(1), path)
        return True, "mind_space", "forget_item", f"{call_me}, {msg}"

    # 3. Remember / Save
    m_rem = re.match(
        r"^(?:/remember|remember(?:\s+that)?|save\s+to\s+memory(?:\s*:)?|mind\s+space\s+(?:add|save)(?:\s*:)?|note\s+panniko(?:\s*:)?)\s+(.+)$",
        raw,
        re.IGNORECASE,
    )
    if m_rem:
        _, msg = remember_item(m_rem.group(1), path)
        return True, "mind_space", "remember_item", f"{call_me}, {msg}"

    return False, "", "", ""
