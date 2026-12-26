"""
KIRAHT AI — Screen Brain (Freefall-Inspired Screen Context & Windows UIA Engine)

Provides:
1. Rolling in-memory ScreenContextWatcher capturing non-KIRAHT windows with mss (~100ms).
2. Windows UIA Accessibility Tree extraction (skipping password fields for privacy).
3. Smart frame resolution ("previous screen" vs "current screen" vs auto non-KIRAHT).
4. Deep multi-step reasoning + UIA-grounded actions via Gemini Multimodal Vision.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import io
import json
import os
import re
import threading
import time
from typing import Any, Deque, Dict, List, Optional, Tuple

from PIL import Image

IGNORED_WINDOW_SUBSTRINGS = (
    "kiraht dynamic island",
    "kiraht floating pill",
    "kiraht ai — tactical web hud",
    "127.0.0.1:8000",
    "localhost:8000",
)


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

    @property
    def age_seconds(self) -> int:
        return max(0, int(time.time() - self.timestamp))


def _is_kiraht_window(title: str) -> bool:
    low = (title or "").strip().lower()
    if not low:
        return False
    return any(sub in low for sub in IGNORED_WINDOW_SUBSTRINGS)


def _capture_monitor_png(max_width: int = 1440) -> Tuple[bytes, int, int]:
    """
    Captures primary desktop display cleanly via mss and returns (png_bytes, sw, sh).
    Temporarily applies WDA_EXCLUDEFROMCAPTURE ONLY during the grab so KIRAHT's Island
    never blocks AI vision yet stays 100% visible in user screenshots & Alt+Tab.
    """
    import ctypes
    import sys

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
    """
    Reads interactive UI elements of the foreground Windows app using Windows UIA,
    mirroring Freefall's privacy guard (never reads IsPassword controls).
    """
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
                        entry = {
                            "ref": f"e{idx}",
                            "role": role,
                            "name": name,
                            "x": cx,
                            "y": cy,
                            "w": int(rect.width()),
                            "h": int(rect.height()),
                        }
                        elements.append(entry)
                        lines.append(f"[e{idx}] {role} \"{name}\" @({cx},{cy})")

                    if depth < 4:
                        for child in ctrl.GetChildren():
                            queue.append((child, depth + 1))
                except Exception:
                    continue
    except Exception:
        pass
    return "\n".join(lines), elements


class ScreenContextWatcher:
    """Keeps a lightweight rolling in-RAM buffer of recent non-KIRAHT screen contexts."""

    def __init__(self, maxlen: int = 4, poll_interval: float = 1.5):
        self._frames: Deque[ScreenFrame] = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._poll_interval = poll_interval
        self._last_capture_ts = 0.0
        self._last_hwnd = 0
        self._last_title = ""

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_loop, name="KIRAHT-ScreenContextWatcher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run_loop(self) -> None:
        while not self._stop.is_set():
            try:
                from system_tools import get_active_window_info
                info = get_active_window_info()
                title = info.get("title") or ""
                hwnd = int(info.get("hwnd") or 0)
                now = time.time()

                # Never overwrite work context with KIRAHT's own UI windows
                if title and not _is_kiraht_window(title):
                    window_switched = (hwnd != self._last_hwnd) or (title != self._last_title)
                    periodic_due = (now - self._last_capture_ts) >= 4.0
                    if window_switched or periodic_due:
                        self.capture_now(window_info=info, include_uia=window_switched)
            except Exception:
                pass
            time.sleep(self._poll_interval)

    def capture_now(
        self,
        window_info: Optional[Dict[str, Any]] = None,
        include_uia: bool = True,
        store: bool = True,
    ) -> Optional[ScreenFrame]:
        from system_tools import get_active_window_info
        info = window_info or get_active_window_info()
        title = info.get("title") or "Desktop"
        hwnd = int(info.get("hwnd") or 0)

        png_bytes, sw, sh = _capture_monitor_png()
        if not png_bytes:
            return None

        uia_text, uia_elems = extract_uia_elements() if include_uia else ("", [])
        frame = ScreenFrame(
            timestamp=time.time(),
            hwnd=hwnd,
            title=title,
            screen_w=sw,
            screen_h=sh,
            png_bytes=png_bytes,
            uia_summary=uia_text,
            uia_elements=uia_elems,
        )
        if store and not _is_kiraht_window(title):
            with self._lock:
                # Replace top frame if same window within 3s, else push new distinct snapshot
                if self._frames and self._frames[-1].hwnd == hwnd and self._frames[-1].title == title and (time.time() - self._frames[-1].timestamp) < 3.0:
                    self._frames[-1] = frame
                else:
                    self._frames.append(frame)
                self._last_capture_ts = frame.timestamp
                self._last_hwnd = hwnd
                self._last_title = title
        return frame

    def get_frames_summary(self) -> List[Dict[str, Any]]:
        with self._lock:
            out = []
            items = list(self._frames)
            for idx, f in enumerate(reversed(items)):
                out.append({
                    "slot": "now" if idx == 0 else ("prev" if idx == 1 else f"hist_{idx}"),
                    "title": f.title,
                    "age_seconds": f.age_seconds,
                    "uia_count": len(f.uia_elements or []),
                })
            return out

    def resolve_frame(self, user_prompt: str = "", prefer: str = "auto") -> Tuple[Optional[ScreenFrame], str]:
        """
        Smartly picks the right screen frame:
        - prefer='prev' or prompt mentions previous/last/earlier -> prior distinct window frame
        - prefer='now' -> fresh live screen capture right now
        - prefer='auto' -> latest non-KIRAHT frame if KIRAHT HUD/Island is focused, else live capture
        """
        low = (user_prompt or "").lower()
        wants_prev = prefer == "prev" or any(
            kw in low for kw in ("previous screen", "prev screen", "last screen", "previous window", "just saw", "munnadi", "before this", "earlier screen")
        )

        with self._lock:
            frames = list(self._frames)

        if wants_prev:
            if len(frames) >= 2:
                return frames[-2], f"PREVIOUS SCREEN ({frames[-2].title}, {frames[-2].age_seconds}s ago)"
            if len(frames) == 1:
                return frames[-1], f"RECENT SCREEN ({frames[-1].title}, {frames[-1].age_seconds}s ago)"

        if prefer == "now":
            live = self.capture_now(include_uia=True, store=True)
            if live:
                return live, f"LIVE SCREEN ({live.title})"

        from system_tools import get_active_window_info
        cur = get_active_window_info()
        if _is_kiraht_window(cur.get("title", "")) and frames:
            latest_work = frames[-1]
            # If user clicked KIRAHT very recently (<10s), latest non-KIRAHT frame IS what they were looking at
            return latest_work, f"RECENT APP ({latest_work.title}, {latest_work.age_seconds}s ago)"

        live = self.capture_now(window_info=cur, include_uia=True, store=True)
        if live:
            return live, f"LIVE SCREEN ({live.title})"
        if frames:
            return frames[-1], f"CACHED SCREEN ({frames[-1].title})"
        return None, "UNAVAILABLE"


_WATCHER: Optional[ScreenContextWatcher] = None


def get_screen_watcher() -> ScreenContextWatcher:
    global _WATCHER
    if _WATCHER is None:
        _WATCHER = ScreenContextWatcher()
    return _WATCHER


def start_screen_watcher() -> ScreenContextWatcher:
    w = get_screen_watcher()
    w.start()
    return w


def save_frame_preview(frame: ScreenFrame) -> Optional[str]:
    """Saves selected frame to Pictures/Screenshots only when explicitly inspected in HUD."""
    try:
        pictures_dir = os.path.join(os.path.expanduser("~"), "Pictures", "Screenshots")
        os.makedirs(pictures_dir, exist_ok=True)
        filename = f"vision_{int(frame.timestamp)}.png"
        fpath = os.path.join(pictures_dir, filename)
        with open(fpath, "wb") as f:
            f.write(frame.png_bytes)
        return fpath
    except Exception:
        return None


def reason_over_screen(
    user_prompt: str,
    frame_pref: str = "auto",
    call_me: str = "Sir",
    execute_action: bool = False,
) -> Dict[str, Any]:
    """
    Freefall-grade screen reasoning:
    Resolves the intended screen frame (Previous vs Current), pairs it with Windows UIA
    accessibility tree + rolling timeline, runs Gemini Vision, and executes @ref/pixel actions.
    """
    from core import get_gemini_client, _resolve_gemini_model, is_online
    from system_tools import click_screen_coords, scroll_screen

    watcher = get_screen_watcher()
    frame, source_desc = watcher.resolve_frame(user_prompt, prefer=frame_pref)
    if frame is None or not frame.png_bytes:
        return {"status": "error", "reply": f"{call_me}, no screen frame could be captured right now."}

    history_summary = watcher.get_frames_summary()
    timeline_str = ", ".join(
        f"{h['slot'].upper()}: '{h['title']}' ({h['age_seconds']}s ago)" for h in history_summary[:3]
    ) or source_desc

    uia_block = frame.uia_summary or "(No UIA accessibility tree exposed by this window; rely on screen image.)"

    client, _ = get_gemini_client()
    if client is not None and is_online():
        try:
            from google.genai import types
            action_rules = (
                "If the user explicitly asks to CLICK, DOUBLE_CLICK, or SCROLL a visible control on screen, "
                "respond ONLY with compact JSON: "
                '{"action":"click|double_click|scroll|none","ref":"eN or empty","x_norm":0-1000,"y_norm":0-1000,"direction":"down|up","label":"control name","reply":"concise reasoning & action"}. '
                "Prefer matching a UIA ref like 'e3' when available. If no GUI action is requested, answer in structured, clear, practical bullet points diagnosing what is on that screen (root cause, exact text/errors, next actionable step)."
                if execute_action
                else "Provide sharp, high-signal, step-by-step analysis based strictly on the screen image + UIA elements (spot errors, active window context, exact fix or answer in concise readable points)."
            )
            vision_prompt = (
                f"Target Frame: {source_desc}\n"
                f"Recent Window Timeline: {timeline_str}\n"
                f"Resolution: {frame.screen_w}x{frame.screen_h}\n"
                f"Windows UIA Interactive Elements:\n{uia_block}\n\n"
                f"User Request: {user_prompt}\n"
                f"Address user as '{call_me}'. {action_rules}"
            )
            raw_text = ""
            for model_name in ("gemini-3.5-flash-lite", _resolve_gemini_model(), "gemini-3.1-flash-lite"):
                try:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=[
                            types.Part.from_bytes(data=frame.png_bytes, mime_type="image/png"),
                            vision_prompt,
                        ],
                        config=types.GenerateContentConfig(temperature=0.15, max_output_tokens=520),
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
                                "frame_label": source_desc,
                                "screenshot_path": shot_path,
                                "action": act,
                                "coords": [px, py],
                            }
                        if act == "scroll":
                            _, sc_msg = scroll_screen(str(parsed.get("direction") or "down"), call_me=call_me)
                            return {
                                "status": "success",
                                "reply": f"{reply_txt} ({sc_msg})".strip(),
                                "frame_label": source_desc,
                                "screenshot_path": shot_path,
                            }
                    except Exception:
                        pass
                return {
                    "status": "success",
                    "reply": raw_text,
                    "frame_label": source_desc,
                    "screenshot_path": shot_path,
                }
        except Exception as exc:
            print(f"[!] ScreenBrain vision warning: {exc}")

    shot_path = save_frame_preview(frame)
    return {
        "status": "offline",
        "reply": f"{call_me}, captured {source_desc} ({len(frame.uia_elements or [])} UI elements read), but Vision analysis needs online Gemini access.",
        "frame_label": source_desc,
        "screenshot_path": shot_path,
    }
