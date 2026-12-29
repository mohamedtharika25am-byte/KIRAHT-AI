"""
KIRAHT AI — Lean Screen Brain (On-Demand Current Screen Vision + Windows UIA)

Captures the live current desktop screen on demand via mss (momentarily applying
WDA_EXCLUDEFROMCAPTURE only during the ~80ms grab), pairs it with Windows UIA
accessibility controls (skipping password fields), and reasons via Gemini Vision.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import io
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image


@dataclass
class ScreenFrame:
    timestamp: float
    hwnd: int
    title: str
    screen_w: int
    screen_h: int
    png_bytes: bytes
    uia_summary: str = ""
    uia_elements: Optional[List[Dict[str, Any]]] = None


def _capture_monitor_png(max_width: int = 1440) -> Tuple[bytes, int, int]:
    """
    Captures the current primary desktop display via mss.
    Temporarily enables WDA_EXCLUDEFROMCAPTURE ONLY during the grab so KIRAHT's
    pill stays visible to the user & Alt+Tab while excluded from AI screenshots.
    """
    import ctypes

    island_hwnd = 0
    user32 = ctypes.windll.user32 if sys.platform == "win32" else None
    if user32:
        try:
            island_hwnd = int(user32.FindWindowW(None, "KIRAHT Dynamic Island") or 0)
            if island_hwnd:
                user32.SetWindowDisplayAffinity(island_hwnd, 0x00000011)
        except Exception:
            island_hwnd = 0

    try:
        import mss
        with mss.MSS() as sct:
            mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            raw = sct.grab(mon)
            sw, sh = int(raw.width), int(raw.height)
            img = Image.frombytes("RGB", raw.size, raw.rgb)
            if sw > max_width:
                nh = max(1, int(sh * (max_width / float(sw))))
                img = img.resize((max_width, nh), Image.Resampling.BILINEAR)
            buf = io.BytesIO()
            img.save(buf, format="PNG", optimize=True)
            return buf.getvalue(), sw, sh
    except Exception:
        from system_tools import take_silent_screenshot, get_active_window_info
        info = get_active_window_info()
        path = take_silent_screenshot()
        if path and os.path.exists(path):
            with open(path, "rb") as f:
                return f.read(), int(info.get("screen_w", 1920)), int(info.get("screen_h", 1080))
        return b"", int(info.get("screen_w", 1920)), int(info.get("screen_h", 1080))
    finally:
        if user32 and island_hwnd:
            try:
                user32.SetWindowDisplayAffinity(island_hwnd, 0x00000000)
            except Exception:
                pass


def extract_uia_elements(max_items: int = 35) -> Tuple[str, List[Dict[str, Any]]]:
    """Reads interactive UI elements of the foreground Windows app (never IsPassword fields)."""
    elements: List[Dict[str, Any]] = []
    lines: List[str] = []
    try:
        import uiautomation as auto

        with auto.UIAutomationInitializerInThread():
            fg = auto.GetForegroundControl()
            if not fg:
                return "", []

            role_map = {
                "ButtonControl": "button",
                "SplitButtonControl": "button",
                "EditControl": "field",
                "DocumentControl": "document",
                "HyperlinkControl": "link",
                "TabItemControl": "tab",
                "MenuItemControl": "menuitem",
                "ListItemControl": "row",
                "CheckBoxControl": "checkbox",
                "ComboBoxControl": "combobox",
                "TextControl": "text",
            }
            queue = deque([(fg, 0)])
            visited = 0
            while queue and len(elements) < max_items and visited < 180:
                ctrl, depth = queue.popleft()
                visited += 1
                try:
                    is_pw = False
                    try:
                        is_pw = bool(ctrl.IsPassword)
                    except Exception:
                        pass
                    if is_pw:
                        continue

                    ctype = getattr(ctrl, "ControlTypeName", "") or ""
                    role = role_map.get(ctype)
                    name = (getattr(ctrl, "Name", "") or "").replace("\n", " ").strip()[:64]
                    rect = getattr(ctrl, "BoundingRectangle", None)
                    if role and name and rect and rect.width() > 4 and rect.height() > 4:
                        cx = int((rect.left + rect.right) / 2)
                        cy = int((rect.top + rect.bottom) / 2)
                        idx = len(elements) + 1
                        elements.append({
                            "ref": f"e{idx}",
                            "role": role,
                            "name": name,
                            "x": cx,
                            "y": cy,
                            "w": int(rect.width()),
                            "h": int(rect.height()),
                        })
                        lines.append(f"[e{idx}] {role} \"{name}\" @({cx},{cy})")

                    if depth < 4:
                        for child in ctrl.GetChildren():
                            queue.append((child, depth + 1))
                except Exception:
                    continue
    except Exception:
        pass
    return "\n".join(lines), elements


def capture_current_frame() -> Optional[ScreenFrame]:
    """Captures the current active desktop screen + UIA element tree on demand."""
    from system_tools import get_active_window_info
    info = get_active_window_info()
    png_bytes, sw, sh = _capture_monitor_png()
    if not png_bytes:
        return None
    uia_text, uia_elems = extract_uia_elements()
    return ScreenFrame(
        timestamp=time.time(),
        hwnd=int(info.get("hwnd") or 0),
        title=info.get("title") or "Desktop",
        screen_w=sw,
        screen_h=sh,
        png_bytes=png_bytes,
        uia_summary=uia_text,
        uia_elements=uia_elems,
    )


def save_frame_preview(frame: ScreenFrame) -> Optional[str]:
    """Saves captured PNG preview for HUD display."""
    try:
        pictures_dir = os.path.join(os.path.expanduser("~"), "Pictures", "Screenshots")
        os.makedirs(pictures_dir, exist_ok=True)
        fpath = os.path.join(pictures_dir, f"vision_{int(frame.timestamp)}.png")
        with open(fpath, "wb") as f:
            f.write(frame.png_bytes)
        return fpath
    except Exception:
        return None


def _try_ollama_vision(
    prompt: str,
    images_png: List[bytes],
    call_me: str = "Sir",
) -> Tuple[Optional[str], List[str]]:
    """
    Attempts offline multimodal analysis via any installed Ollama vision model
    (e.g. qwen2.5vl, llava, moondream, minicpm-v, llama3.2-vision).
    Returns (reply_or_none, installed_model_names).
    """
    vision_markers = ("vl", "vision", "llava", "moondream", "minicpm", "bakllava", "gemma3")
    installed: List[str] = []
    try:
        import ollama
        from core import is_ollama_connected
        if not is_ollama_connected():
            return None, installed
        host = os.getenv("OLLAMA_HOST", "http://localhost:11434").strip().rstrip("/") or "http://localhost:11434"
        if not host.startswith(("http://", "https://")):
            host = f"http://{host}"
        client = ollama.Client(host=host)
        listing = client.list()
        raw_models = getattr(listing, "models", None) or (listing.get("models", []) if isinstance(listing, dict) else [])
        for item in raw_models:
            name = str(getattr(item, "model", None) or (item.get("model") or item.get("name") if isinstance(item, dict) else "") or "").strip()
            if name:
                installed.append(name)

        vision_models = [m for m in installed if any(k in m.lower() for k in vision_markers)]
        if not vision_models:
            return None, installed

        resp = client.chat(
            model=vision_models[0],
            messages=[{
                "role": "user",
                "content": f"Address user as '{call_me}'. {prompt}",
                "images": images_png,
            }],
        )
        msg = getattr(resp, "message", None)
        content = getattr(msg, "content", None) if msg is not None else (resp.get("message", {}).get("content") if isinstance(resp, dict) else "")
        txt = str(content or "").strip()
        return (txt or None), installed
    except Exception:
        return None, installed


def reason_over_screen(
    user_prompt: str,
    call_me: str = "Sir",
    execute_action: bool = False,
) -> Dict[str, Any]:
    """Analyzes the live current screen + Windows UIA tree via Gemini Multimodal Vision or local Ollama Vision."""
    from core import get_gemini_client, _resolve_gemini_model, is_online
    from system_tools import click_screen_coords, scroll_screen

    frame = capture_current_frame()
    if frame is None or not frame.png_bytes:
        return {"status": "error", "reply": f"{call_me}, could not capture the current screen."}

    uia_block = frame.uia_summary or "(No UIA accessibility tree exposed; rely on screen image.)"
    client, _ = get_gemini_client()
    online = is_online()

    if client is not None and online:
        try:
            from google.genai import types
            action_rules = (
                "If the user explicitly asks to CLICK, DOUBLE_CLICK, or SCROLL a visible control on screen, "
                "respond ONLY with compact JSON: "
                '{"action":"click|double_click|scroll|none","ref":"eN or empty","x_norm":0-1000,"y_norm":0-1000,"direction":"down|up","label":"control name","reply":"concise action summary"}. '
                "Prefer matching a UIA ref like 'e3' when available."
                if execute_action
                else "Answer concisely in clear, practical points describing what is on screen right now (key content, errors, next step)."
            )
            vision_prompt = (
                f"Active Window: {frame.title} | Resolution: {frame.screen_w}x{frame.screen_h}\n"
                f"Windows UIA Interactive Elements:\n{uia_block}\n\n"
                f"User Request: {user_prompt}\n"
                f"Address user as '{call_me}'. {action_rules}"
            )
            raw_text = ""
            for model_name in (_resolve_gemini_model(), "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash"):
                try:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=[
                            types.Part.from_bytes(data=frame.png_bytes, mime_type="image/png"),
                            vision_prompt,
                        ],
                        config=types.GenerateContentConfig(temperature=0.15, max_output_tokens=480),
                    )
                    raw_text = (getattr(resp, "text", None) or "").strip()
                    if raw_text:
                        break
                except Exception:
                    continue

            if raw_text:
                shot_path = save_frame_preview(frame)
                if execute_action and "{" in raw_text and "}" in raw_text:
                    try:
                        blob = raw_text[raw_text.find("{"):raw_text.rfind("}") + 1]
                        parsed = json.loads(blob)
                        act = str(parsed.get("action") or "none").lower()
                        label = str(parsed.get("label") or "Target")
                        reply_txt = str(parsed.get("reply") or "").strip()
                        ref_id = str(parsed.get("ref") or "").strip().lower()

                        px = py = None
                        if ref_id and frame.uia_elements:
                            for el in frame.uia_elements:
                                if el.get("ref", "").lower() == ref_id:
                                    px, py = int(el["x"]), int(el["y"])
                                    break
                        if px is None and "x_norm" in parsed and "y_norm" in parsed:
                            xn = max(0, min(1000, int(parsed["x_norm"])))
                            yn = max(0, min(1000, int(parsed["y_norm"])))
                            px = int(xn * frame.screen_w / 1000)
                            py = int(yn * frame.screen_h / 1000)

                        if act in ("click", "double_click") and px is not None and py is not None:
                            try:
                                from floating_orb import send_orb_ipc_command
                                send_orb_ipc_command(f"HIGHLIGHT {px} {py} {label[:28]}")
                            except Exception:
                                pass
                            _, click_msg = click_screen_coords(px, py, double=(act == "double_click"), call_me=call_me)
                            return {
                                "status": "success",
                                "reply": f"{reply_txt} ({click_msg})".strip(),
                                "screenshot_path": shot_path,
                                "action": act,
                                "coords": [px, py],
                            }
                        if act == "scroll":
                            _, sc_msg = scroll_screen(str(parsed.get("direction") or "down"), call_me=call_me)
                            return {"status": "success", "reply": f"{reply_txt} ({sc_msg})".strip(), "screenshot_path": shot_path}
                    except Exception:
                        pass
                return {"status": "success", "reply": raw_text, "screenshot_path": shot_path}
        except Exception as exc:
            print(f"[!] ScreenBrain vision warning: {exc}")

    shot_path = save_frame_preview(frame)
    local_ans, installed_models = _try_ollama_vision(user_prompt, [frame.png_bytes], call_me=call_me)
    if local_ans:
        return {"status": "success", "reply": local_ans, "screenshot_path": shot_path}

    model_note = (
        f"Local Ollama ({', '.join(installed_models)}) is text-only; run 'ollama pull qwen2.5vl:3b' for offline image vision."
        if installed_models
        else "Vision analysis needs online Gemini access or a local Ollama vision model."
    )
    return {
        "status": "offline",
        "reply": f"{call_me}, captured screen '{frame.title}' ({len(frame.uia_elements or [])} UI elements), {model_note}",
        "screenshot_path": shot_path,
    }


def should_send_full_context(user_prompt: str) -> bool:
    """
    Google Circle-to-Search behavior:
    - Code / text / OCR / error / math / explain queries analyze ONLY the exact cropped
      region (Image 1) so text outside the selection NEVER leaks in as hallucination.
    - Identity/photo/product queries may include Image 2 as secondary disambiguation.
    """
    low = (user_prompt or "").strip().lower()
    if not low:
        return True
    strict_crop_markers = (
        "explain the code", "explain this code", "explain code", "debug", "fix this",
        "read this", "read text", "ocr", "copy text", "extract text", "transcribe",
        "translate", "what does this say", "solve", "calculate", "equation", "formula",
        "syntax", "error", "meaning", "define", "summarize", "explain this", "what is this code",
    )
    if any(m in low for m in strict_crop_markers):
        return False
    return True


def reason_over_screen_region(
    crop_png_bytes: bytes,
    context_png_bytes: bytes = b"",
    user_prompt: str = "",
    call_me: str = "Sir",
) -> Dict[str, Any]:
    """
    Circle-to-Search Multimodal Vision:
    Analyzes the exact cropped region circled by the user. Includes surrounding
    full-screen context ONLY for identity/product disambiguation (never leaking
    adjacent code lines or unrelated text when the user asks to explain a crop).
    """
    from core import get_gemini_client, _resolve_gemini_model, is_online

    if not crop_png_bytes:
        return {"status": "error", "reply": f"{call_me}, no circled image region provided."}

    prompt = (user_prompt or "").strip() or (
        "Identify who or what is inside the circled region (Image 1)."
    )
    use_context = bool(context_png_bytes) and should_send_full_context(prompt)

    client, _ = get_gemini_client()
    online = is_online()
    last_err = ""
    if client is not None and online:
        try:
            from google.genai import types
            parts = [types.Part.from_bytes(data=crop_png_bytes, mime_type="image/png")]
            if use_context:
                parts.append(types.Part.from_bytes(data=context_png_bytes, mime_type="image/png"))

            if use_context:
                full_prompt = (
                    f"Address the user as '{call_me}'.\n"
                    "Image 1 is the EXACT closeup region the user circled.\n"
                    "Image 2 is surrounding screen context ONLY for disambiguating names/titles.\n"
                    "STRICT RULE: Describe and answer ONLY about what is actually visible inside Image 1. "
                    "Do NOT claim lines, words, or objects from Image 2 are inside Image 1.\n"
                    f"User Question: {prompt}\n"
                    "Give a sharp, accurate answer in 1-4 concise plain-text lines (no markdown backticks)."
                )
            else:
                full_prompt = (
                    f"Address the user as '{call_me}'.\n"
                    "Look ONLY at what is strictly visible inside this cropped image.\n"
                    "STRICT RULE: Do NOT guess or invent lines, variables, or features that are cut off or not shown.\n"
                    "If part of a line is cut off on the edge, describe only the visible portion factually.\n"
                    f"User Question: {prompt}\n"
                    "Give a clear, accurate plain-text explanation in 2-5 short sentences or bullet points (no markdown backticks)."
                )
            parts.append(full_prompt)

            for model_name in (_resolve_gemini_model(), "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash"):
                try:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=parts,
                        config=types.GenerateContentConfig(temperature=0.15, max_output_tokens=420),
                    )
                    txt = (getattr(resp, "text", None) or "").strip()
                    if txt:
                        return {"status": "success", "reply": txt}
                except Exception as me:
                    last_err = str(me)
                    continue
        except Exception as exc:
            last_err = str(exc)
            print(f"[!] Circle Vision error: {exc}")

    imgs = [crop_png_bytes] + ([context_png_bytes] if context_png_bytes else [])
    local_ans, installed_models = _try_ollama_vision(prompt, imgs, call_me=call_me)
    if local_ans:
        return {"status": "success", "reply": local_ans}

    if not online:
        hint = (
            f" Local model '{installed_models[0]}' is text-only (no offline image support). Connect online or install 'ollama pull qwen2.5vl:3b'."
            if installed_models
            else " Connect online for Gemini Vision, or save the crop with 💾 Save."
        )
        return {"status": "offline", "reply": f"{call_me}, offline mode active —{hint}"}

    if client is None:
        return {"status": "offline", "reply": f"{call_me}, Gemini API key missing or invalid in .env."}

    return {
        "status": "error",
        "reply": f"{call_me}, Gemini Vision request failed ({last_err[:110] or 'quota/network error'}). You can use 🌐 Web Search with keywords or 💾 Save.",
    }
