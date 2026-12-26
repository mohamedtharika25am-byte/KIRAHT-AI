"""
KIRAHT AI — Keo Library MCP Client & Curated Agent Skills (keolibrary.store)

Connects KIRAHT cleanly to Keo Library's read-only MCP endpoint
(https://keolibrary.store/api/mcp) to search AI skills, prompts, Rust CLI apps,
MCP servers, and workflows, plus curated systematic-debugging guidance.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

KEO_MCP_URL = "https://keolibrary.store/api/mcp"
KEO_TIMEOUT_S = 8.0

# Compact coding & debugging methodology inspired by Keo's MIT/CC0 systematic-debugging skills
SYSTEMATIC_DEBUG_SKILL = (
    "Root-cause debugging discipline: (1) reproduce and read the exact error/stack/code first, "
    "(2) isolate the boundary where reality diverges from expectation, "
    "(3) form a minimal hypothesis and apply a clean targeted fix, "
    "(4) re-run verification checks after the final edit."
)

SHELF_ALIASES = {
    "skill": "ai-skills",
    "skills": "ai-skills",
    "ai-skills": "ai-skills",
    "prompt": "ai-prompts",
    "prompts": "ai-prompts",
    "ai-prompts": "ai-prompts",
    "app": "applications",
    "apps": "applications",
    "applications": "applications",
    "rust": "rust-apps",
    "rust-apps": "rust-apps",
    "workflow": "workflows",
    "workflows": "workflows",
    "file": "digital-files",
    "files": "digital-files",
    "digital-files": "digital-files",
    "dev": "developer-resources",
    "developer": "developer-resources",
    "developer-resources": "developer-resources",
    "mcp": "mcp-servers",
    "mcp-servers": "mcp-servers",
    "model": "models-agents",
    "models": "models-agents",
    "models-agents": "models-agents",
    "infra": "infrastructure",
    "infrastructure": "infrastructure",
}


def _keo_mcp_rpc(method: str, params: Optional[Dict[str, Any]] = None, req_id: int = 1) -> Tuple[bool, Any]:
    """Executes a JSON-RPC 2.0 request against Keo Library's MCP endpoint."""
    payload = json.dumps({
        "jsonrpc": "2.0",
        "id": req_id,
        "method": method,
        "params": params or {},
    }).encode("utf-8")
    req = urllib.request.Request(
        KEO_MCP_URL,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "KIRAHT-AI/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=KEO_TIMEOUT_S) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
        if "error" in body:
            return False, str(body["error"].get("message") or body["error"])
        return True, body.get("result")
    except Exception as err:
        return False, str(err)


def _extract_mcp_json_text(result: Any) -> Any:
    """Extracts structured JSON from an MCP tool result's content[0].text block."""
    if isinstance(result, dict):
        content = result.get("content")
        if isinstance(content, list) and content:
            txt = str(content[0].get("text") or "").strip()
            if txt:
                try:
                    return json.loads(txt)
                except json.JSONDecodeError:
                    return txt
    return result


def search_keo_library(query: str, shelf: str = "", limit: int = 5) -> Tuple[bool, Dict[str, Any]]:
    """Searches Keo Library via MCP tools/call -> search_resources."""
    args: Dict[str, Any] = {
        "query": (query or "").strip(),
        "limit": max(1, min(int(limit), 10)),
    }
    norm_shelf = SHELF_ALIASES.get((shelf or "").strip().lower(), "")
    if norm_shelf:
        args["shelf"] = norm_shelf

    ok, res = _keo_mcp_rpc("tools/call", {"name": "search_resources", "arguments": args}, req_id=1)
    if not ok:
        return False, {"error": str(res)}
    parsed = _extract_mcp_json_text(res)
    if isinstance(parsed, dict):
        return True, parsed
    return True, {"results": [], "raw": str(parsed)}


def get_keo_resource(resource_id: str) -> Tuple[bool, Any]:
    """Fetches full details/content of a Keo Library resource by ID."""
    rid = (resource_id or "").strip()
    if not rid:
        return False, "Missing resource id."
    ok, res = _keo_mcp_rpc("tools/call", {"name": "get_resource", "arguments": {"id": rid}}, req_id=2)
    if not ok:
        return False, str(res)
    return True, _extract_mcp_json_text(res)


def list_keo_shelves() -> Tuple[bool, Any]:
    """Lists all 10 Keo Library shelves via MCP."""
    ok, res = _keo_mcp_rpc("tools/call", {"name": "list_shelves", "arguments": {}}, req_id=3)
    if not ok:
        return False, str(res)
    return True, _extract_mcp_json_text(res)


def format_keo_search_results(query: str, data: Dict[str, Any], call_me: str = "Sir") -> str:
    results = data.get("results") or []
    if not results:
        return f"{call_me}, no Keo Library entries matched '{query}'."
    lines = [f"{call_me}, top Keo Library results for **{query}** (`keolibrary.store`):"]
    for idx, item in enumerate(results[:5], start=1):
        rid = item.get("id", "")
        title = item.get("title") or rid
        shelf = item.get("shelf") or ""
        desc = str(item.get("description") or "").strip()[:120]
        creator = item.get("creator") or "Community"
        page = item.get("page") or f"https://keolibrary.store/library/{rid}"
        lines.append(f"{idx}. **{title}** (`{shelf}` • by {creator}) — {desc}\n   ID: `{rid}` | {page}")
    lines.append("Say `/keo get <id>` to inspect any entry's full skill/prompt.")
    return "\n".join(lines)


def handle_keo_intent(cleaned: str, call_me: str = "Sir") -> Tuple[bool, str, str, str]:
    """Routes /keo and natural Keo Library queries."""
    raw = (cleaned or "").strip()
    low = raw.lower()

    if low in ("/keo", "/keo shelves", "keo shelves", "list keo shelves"):
        ok, res = list_keo_shelves()
        if not ok:
            return True, "keo_mcp", "list_keo_shelves", f"{call_me}, couldn't reach Keo MCP right now: {res}"
        if isinstance(res, dict) and isinstance(res.get("shelves"), list):
            lines = [f"{call_me}, Keo Library shelves (`https://keolibrary.store/api/mcp`):"]
            for s in res["shelves"]:
                lines.append(f"• **{s.get('name', s.get('slug', ''))}** (`{s.get('slug', '')}`): {s.get('count', '?')} entries")
            return True, "keo_mcp", "list_keo_shelves", "\n".join(lines)
        return True, "keo_mcp", "list_keo_shelves", f"{call_me}, Keo shelves:\n{json.dumps(res, indent=2)[:700]}"

    m_get = re.match(r"^(?:/keo\s+get|keo\s+get|get\s+keo)\s+([A-Za-z0-9_\-\.]+)$", low)
    if m_get:
        rid = m_get.group(1).strip()
        ok, res = get_keo_resource(rid)
        if not ok:
            return True, "keo_mcp", "get_keo_resource", f"{call_me}, failed to fetch '{rid}' from Keo: {res}"
        if isinstance(res, dict):
            title = res.get("title") or rid
            desc = res.get("description") or ""
            body = res.get("prompt") or res.get("content") or res.get("source") or res.get("url") or ""
            return True, "keo_mcp", "get_keo_resource", f"{call_me}, **{title}** (`{rid}`):\n{desc}\n{str(body)[:900]}".strip()
        return True, "keo_mcp", "get_keo_resource", f"{call_me}, {str(res)[:900]}"

    m_search = re.match(
        r"^(?:/keo|keo\s+(?:search|find|mcp|skill|skills|rust|prompt|app|workflow)|search\s+keo(?:\s+for)?)\s+(.+)$",
        raw,
        re.IGNORECASE,
    )
    if m_search:
        q = m_search.group(1).strip()
        shelf = ""
        for alias, target in SHELF_ALIASES.items():
            if low.startswith(f"keo {alias} "):
                shelf = target
                break
        ok, data = search_keo_library(q, shelf=shelf, limit=5)
        if not ok:
            return True, "keo_mcp", "search_keo_library", f"{call_me}, Keo search error: {data.get('error')}"
        return True, "keo_mcp", "search_keo_library", format_keo_search_results(q, data, call_me=call_me)

    return False, "", "", ""
