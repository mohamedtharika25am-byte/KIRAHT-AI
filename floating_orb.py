"""
KIRAHT AI — Laptop Dynamic Island & Floating Screen Assistant (US-013 / US-014)

Features:
- Top-center Apple Dynamic Island-style morphing pill (pywebview + Win32 CreateRoundRectRgn).
- WDA_EXCLUDEFROMCAPTURE (0x00000011): visible to you at all times, invisible to screenshots
  (never flickers or disappears when clicking buttons).
- Spacious mistouch-free controls (288x46 idle -> 640x380 expanded notch drawer).
- Freefall Screen Brain integration: Prev Screen vs Current Screen frame selector & UIA vision.
- Hardware Mic auto-selection for PyAudio (skips AudioRelay Virtual Mic / Stereo Mix).
- Global Alt+Space hotkey + localhost IPC control port (127.0.0.1:48912).
"""

from __future__ import annotations

import asyncio
import base64
import ctypes
from ctypes import wintypes
import io
import json
import math
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
import wave
import webbrowser
from collections import deque
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGO_PATH = os.path.join(BASE_DIR, "static", "img", "kiraht_ai_logo.png")
ORB_STATE_FILE = os.path.join(BASE_DIR, "orb_state.json")
ORB_IPC_PORT = 48912
SERVER_URL = os.getenv("KIRAHT_HUD_URL", "http://127.0.0.1:8000").rstrip("/")
WEBVIEW_STORAGE_DIR = os.path.join(tempfile.gettempdir(), "kiraht_dynamic_island_wv2")

MOD_ALT = 0x0001
MOD_NOREPEAT = 0x4000
VK_SPACE = 0x20
VK_MENU = 0x12
WM_HOTKEY = 0x0312
HK_ALT_SPACE = 9101
WDA_EXCLUDEFROMCAPTURE = 0x00000011

_user32 = ctypes.windll.user32 if sys.platform == "win32" else None
_gdi32 = ctypes.windll.gdi32 if sys.platform == "win32" else None
_kernel32 = ctypes.windll.kernel32 if sys.platform == "win32" else None

_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def clamp_orb_position(
    x: int,
    y: int,
    screen_w: int,
    screen_h: int,
    width: int = 288,
    height: int = 46,
) -> Tuple[int, int]:
    """Clamps Dynamic Island coordinates within visible desktop work area."""
    max_x = max(0, screen_w - width)
    max_y = max(0, screen_h - height)
    return max(0, min(int(x), max_x)), max(0, min(int(y), max_y))


def compute_popup_position(
    orb_x: int,
    orb_y: int,
    orb_w: int,
    orb_h: int,
    popup_w: int,
    popup_h: int,
    screen_w: int,
    screen_h: int,
) -> Tuple[int, int]:
    """Computes top-centered clamped coordinates when expanding the Dynamic Island."""
    center_x = orb_x + orb_w // 2
    px = max(12, min(center_x - popup_w // 2, screen_w - popup_w - 12))
    py = max(8, min(orb_y, screen_h - popup_h - 48))
    return int(px), int(py)


def select_best_pyaudio_input_index(devices: List[Dict[str, Any]]) -> Optional[int]:
    """
    Picks the best real hardware microphone index from PyAudio device metadata,
    explicitly skipping virtual cables (AudioRelay/VB-Cable/Stereo Mix/Sound Mapper).
    """
    virtual_kw = ("virtual", "audiorelay", "vb-audio", "cable", "voicemeeter", "stereo mix", "pc speaker", "sound mapper", "primary sound")
    preferred_kw = ("microphone array", "realtek", "headset", "usb", "internal")

    real_candidates = []
    for d in devices:
        if int(d.get("maxInputChannels", 0) or 0) <= 0:
            continue
        name_low = str(d.get("name") or "").lower()
        idx = int(d.get("index", -1))
        if idx < 0:
            continue
        if any(vk in name_low for vk in virtual_kw):
            continue
        real_candidates.append((idx, name_low))

    if not real_candidates:
        return None
    for idx, nlow in real_candidates:
        if any(pk in nlow for pk in preferred_kw):
            return idx
    return real_candidates[0][0]


def load_orb_state() -> Dict[str, int]:
    """Loads saved desktop coordinates for the Dynamic Island."""
    if os.path.exists(ORB_STATE_FILE):
        try:
            with open(ORB_STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and "x" in data and "y" in data:
                return {"x": int(data["x"]), "y": int(data["y"])}
        except Exception:
            pass
    return {}


def save_orb_state(x: int, y: int) -> None:
    """Persists Dynamic Island coordinates locally."""
    try:
        with open(ORB_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump({"x": int(x), "y": int(y)}, f)
    except Exception:
        pass


def send_orb_ipc_command(cmd: str = "TOGGLE", timeout: float = 0.35) -> bool:
    """Signals an already-running Dynamic Island instance via localhost TCP."""
    try:
        with socket.create_connection(("127.0.0.1", ORB_IPC_PORT), timeout=timeout) as sock:
            sock.sendall((cmd.strip() + "\n").encode("utf-8"))
        return True
    except Exception:
        return False


def _force_window_foreground(hwnd: int) -> None:
    """Bypasses Windows focus lock so Alt+Space immediately focuses the Island input."""
    if not _user32 or not hwnd:
        return
    try:
        fore_hwnd = _user32.GetForegroundWindow()
        fore_thread = _user32.GetWindowThreadProcessId(fore_hwnd, None) if fore_hwnd else 0
        curr_thread = _kernel32.GetCurrentThreadId() if _kernel32 else 0
        if fore_thread and curr_thread and fore_thread != curr_thread:
            _user32.AttachThreadInput(curr_thread, fore_thread, True)
        _user32.ShowWindow(hwnd, 9)
        _user32.SetForegroundWindow(hwnd)
        _user32.BringWindowToTop(hwnd)
        if fore_thread and curr_thread and fore_thread != curr_thread:
            _user32.AttachThreadInput(curr_thread, fore_thread, False)
    except Exception:
        pass


def _apply_round_rgn_and_capture_excl(hwnd: int, width: int, height: int, radius: int) -> None:
    """Sets rounded window silhouette and excludes Dynamic Island from desktop screenshots."""
    if sys.platform != "win32" or not _user32 or not hwnd:
        return
    try:
        _user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
    except Exception:
        pass
    if _gdi32:
        try:
            hrgn = _gdi32.CreateRoundRectRgn(0, 0, int(width) + 1, int(height) + 1, int(radius), int(radius))
            if hrgn:
                _user32.SetWindowRgn(hwnd, hrgn, True)
        except Exception:
            pass


def _http_json(method: str, path: str, payload: Optional[dict] = None, timeout: float = 25.0) -> Tuple[bool, Dict[str, Any]]:
    url = f"{SERVER_URL}{path}"
    data_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data_bytes, method=method.upper())
    if payload is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
            return True, json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as e:
        return False, {"status": "error", "message": str(e)}


def _upload_wav_for_transcription(wav_bytes: bytes, lang: str = "auto") -> Tuple[bool, str]:
    boundary = f"----KirahtIslandBoundary{uuid.uuid4().hex}"
    parts = [
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="lang"\r\n\r\n{lang}\r\n'.encode("utf-8"),
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="audio"; filename="island_voice.wav"\r\n'
        f"Content-Type: audio/wav\r\n\r\n".encode("utf-8") + wav_bytes + b"\r\n",
        f"--{boundary}--\r\n".encode("utf-8"),
    ]
    body = b"".join(parts)
    req = urllib.request.Request(f"{SERVER_URL}/api/voice/transcribe", data=body, method="POST")
    req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    try:
        with _NO_PROXY_OPENER.open(req, timeout=15.0) as resp:
            res = json.loads(resp.read().decode("utf-8", errors="replace"))
            if res.get("status") == "success" and res.get("text"):
                return True, str(res["text"]).strip()
            return False, str(res.get("message") or "")
    except Exception:
        return False, ""


def _load_logo_data_uri() -> str:
    try:
        if os.path.exists(LOGO_PATH):
            with open(LOGO_PATH, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("ascii")
            return f"data:image/png;base64,{b64}"
    except Exception:
        pass
    return ""


def _build_island_html(logo_uri: str) -> str:
    logo_tag = f'<img src="{logo_uri}" class="orb-logo" alt="K" />' if logo_uri else '<span class="orb-letter">K</span>'
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<style>
  * {{ box-sizing: border-box; user-select: none; }}
  html, body {{
    margin: 0; padding: 0; width: 100%; height: 100%;
    overflow: hidden; background: #040914;
    font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
    color: #ecf8ff;
  }}
  .island-shell {{
    width: 100%; height: 100%;
    background: radial-gradient(circle at top center, #0c2147 0%, #050c1d 72%, #030712 100%);
    border: 1.5px solid rgba(0, 243, 255, 0.55);
    border-radius: 26px;
    display: flex; flex-direction: column;
    overflow: hidden;
  }}
  /* IDLE BAR */
  .idle-bar {{
    height: 46px; min-height: 46px;
    display: flex; align-items: center; justify-content: space-between;
    padding: 0 12px; gap: 10px; cursor: pointer;
    -webkit-app-region: drag;
  }}
  .brand-left {{
    display: flex; align-items: center; gap: 9px; min-width: 0;
  }}
  .orb-ring {{
    width: 30px; height: 30px; border-radius: 50%;
    padding: 2px; background: linear-gradient(135deg, #00f3ff, #a855f7);
    display: flex; align-items: center; justify-content: center;
    box-shadow: 0 0 12px rgba(0, 243, 255, 0.55);
    flex-shrink: 0;
  }}
  .orb-ring.listening {{
    background: linear-gradient(135deg, #ff3366, #ff85a2);
    box-shadow: 0 0 16px rgba(255, 51, 102, 0.85);
    animation: pulse 0.9s ease-in-out infinite alternate;
  }}
  .orb-ring.thinking, .orb-ring.vision {{
    background: linear-gradient(135deg, #fbbf24, #a855f7);
    box-shadow: 0 0 16px rgba(168, 85, 247, 0.8);
  }}
  @keyframes pulse {{ from {{ transform: scale(0.95); }} to {{ transform: scale(1.08); }} }}
  .orb-logo {{ width: 100%; height: 100%; border-radius: 50%; object-fit: cover; }}
  .orb-letter {{ font-weight: 900; color: #fff; font-size: 13px; }}
  .brand-text {{ display: flex; flex-direction: column; min-width: 0; }}
  .brand-title {{
    font-size: 11.5px; font-weight: 800; letter-spacing: 0.9px; color: #fff;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }}
  .brand-sub {{
    font-size: 9.5px; font-weight: 600; color: #00f3ff; font-family: Consolas, monospace;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 150px;
  }}
  .idle-right {{
    display: flex; align-items: center; gap: 6px; flex-shrink: 0;
    -webkit-app-region: no-drag;
  }}
  .hotkey-chip {{
    font-family: Consolas, monospace; font-size: 9.5px; font-weight: 700;
    color: #93c5fd; background: rgba(0, 243, 255, 0.12);
    border: 1px solid rgba(0, 243, 255, 0.3); border-radius: 999px;
    padding: 3px 8px; cursor: pointer;
  }}

  /* EXPANDED DRAWER */
  .drawer {{
    display: none; flex: 1; flex-direction: column;
    padding: 4px 14px 12px; gap: 9px; overflow: hidden;
  }}
  body.expanded .drawer {{ display: flex; }}
  .top-actions {{
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    -webkit-app-region: no-drag;
  }}
  .context-pills {{
    display: flex; align-items: center; gap: 6px; overflow: hidden; flex: 1;
  }}
  .ctx-pill {{
    background: rgba(12, 29, 62, 0.9); border: 1px solid rgba(148, 163, 184, 0.25);
    color: #cbd5e1; border-radius: 999px; padding: 5px 10px;
    font-size: 11px; font-weight: 600; cursor: pointer; white-space: nowrap;
    max-width: 195px; overflow: hidden; text-overflow: ellipsis;
    transition: all 0.15s ease;
  }}
  .ctx-pill.active {{
    background: rgba(0, 243, 255, 0.18); border-color: #00f3ff; color: #00f3ff;
  }}
  .top-btns {{ display: flex; align-items: center; gap: 6px; flex-shrink: 0; }}
  .mini-btn {{
    background: rgba(12, 29, 62, 0.92); border: 1px solid rgba(0, 243, 255, 0.32);
    color: #00f3ff; border-radius: 8px; padding: 5px 10px;
    font-size: 11px; font-weight: 700; cursor: pointer; font-family: Consolas, monospace;
  }}
  .mini-btn:hover {{ background: rgba(0, 243, 255, 0.2); }}
  .close-btn {{
    background: rgba(30, 41, 59, 0.8); border: 1px solid rgba(255, 255, 255, 0.14);
    color: #94a3b8; border-radius: 8px; width: 32px; height: 28px;
    font-weight: 700; cursor: pointer;
  }}
  .close-btn:hover {{ color: #ff5e7e; border-color: #ff5e7e; }}

  /* SPACIOUS INPUT BAR (NO MISTOUCH) */
  .input-row {{
    display: flex; align-items: center; gap: 8px; -webkit-app-region: no-drag;
  }}
  .prompt-input {{
    flex: 1; height: 42px; padding: 0 14px;
    background: rgba(8, 22, 48, 0.95); border: 1px solid rgba(0, 243, 255, 0.42);
    border-radius: 12px; color: #ffffff; font-size: 13.5px; outline: none;
  }}
  .prompt-input:focus {{ border-color: #00f3ff; box-shadow: 0 0 12px rgba(0, 243, 255, 0.28); }}
  .act-btn {{
    width: 48px; height: 42px; border-radius: 12px; border: 1px solid rgba(255, 255, 255, 0.15);
    font-size: 16px; cursor: pointer; display: flex; align-items: center; justify-content: center;
    transition: transform 0.12s ease, filter 0.12s ease; flex-shrink: 0;
  }}
  .act-btn:hover {{ transform: translateY(-1px); filter: brightness(1.18); }}
  .btn-vision {{ background: #1e1344; border-color: rgba(192, 132, 252, 0.5); color: #e9d5ff; }}
  .btn-mic {{ background: #0d254b; border-color: rgba(0, 243, 255, 0.45); color: #fff; }}
  .btn-mic.recording {{ background: #e11d48; border-color: #ff85a2; }}
  .btn-send {{ background: linear-gradient(135deg, #0077fe, #00f3ff); color: #040814; font-weight: 900; border: none; }}

  /* REPLY BOX */
  .reply-box {{
    flex: 1; min-height: 0; background: rgba(3, 9, 22, 0.88);
    border: 1px solid rgba(0, 243, 255, 0.2); border-radius: 14px;
    padding: 10px 12px; display: flex; flex-direction: column; gap: 6px;
    -webkit-app-region: no-drag;
  }}
  .reply-head {{
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    font-family: Consolas, monospace; font-size: 10.5px; color: #34d399; font-weight: 700;
  }}
  .reply-tools {{ display: flex; gap: 6px; }}
  .tiny-tool {{
    background: rgba(255, 255, 255, 0.06); border: 1px solid rgba(255, 255, 255, 0.12);
    color: #cbd5e1; border-radius: 6px; padding: 2px 7px; font-size: 10.5px; cursor: pointer;
  }}
  .reply-text {{
    flex: 1; overflow-y: auto; font-size: 12.5px; line-height: 1.48;
    color: #e6f4ff; white-space: pre-wrap; user-select: text;
  }}
</style>
</head>
<body>
<div class="island-shell">
  <div class="idle-bar" id="idleBar">
    <div class="brand-left">
      <div class="orb-ring" id="orbRing">{logo_tag}</div>
      <div class="brand-text">
        <span class="brand-title">KIRAHT ISLAND</span>
        <span class="brand-sub" id="statusSub">READY</span>
      </div>
    </div>
    <div class="idle-right">
      <button class="hotkey-chip" id="togglePillBtn" title="Toggle Dynamic Island (Alt+Space)">Alt+Space ▾</button>
    </div>
  </div>

  <div class="drawer">
    <div class="top-actions">
      <div class="context-pills">
        <button class="ctx-pill active" id="pillAuto" data-slot="auto">✨ Smart Auto</button>
        <button class="ctx-pill" id="pillPrev" data-slot="prev">⏮️ Prev Screen</button>
        <button class="ctx-pill" id="pillNow" data-slot="now">🖥️ Current</button>
      </div>
      <div class="top-btns">
        <button class="mini-btn" id="engineBtn" title="Cycle AI Engine">AUTO</button>
        <button class="mini-btn" id="hudBtn" title="Open Full Web HUD">HUD ↗</button>
        <button class="close-btn" id="collapseBtn" title="Collapse (Esc)">✕</button>
      </div>
    </div>

    <div class="input-row">
      <input type="text" class="prompt-input" id="promptInput" placeholder="Ask about previous/current screen, open files, or give command..." />
      <button class="act-btn btn-vision" id="visionBtn" title="See Screen (Freefall Vision + UIA)">👁️</button>
      <button class="act-btn btn-mic" id="micBtn" title="Speak Command (Hardware Mic)">🎙️</button>
      <button class="act-btn btn-send" id="sendBtn" title="Send Directive">➔</button>
    </div>

    <div class="reply-box">
      <div class="reply-head">
        <span id="replyMeta">READY • ROLLING SCREEN MEMORY ARMED</span>
        <div class="reply-tools">
          <button class="tiny-tool" id="speakReplyBtn" title="Speak aloud">🔊</button>
          <button class="tiny-tool" id="copyReplyBtn" title="Copy reply">📋</button>
        </div>
      </div>
      <div class="reply-text" id="replyText">Press Alt+Space anytime. Choose "Prev Screen" to inspect the app you were just looking at, or "Current" for live view.</div>
    </div>
  </div>
</div>

<script>
let selectedSlot = 'auto';
let lastReply = '';

function setExpandedUI(exp) {{
  document.body.classList.toggle('expanded', !!exp);
  document.getElementById('togglePillBtn').textContent = exp ? 'Collapse ▴' : 'Alt+Space ▾';
  if (exp) {{
    setTimeout(() => document.getElementById('promptInput').focus(), 80);
  }}
}}

function setStatusState(mode, subText) {{
  const ring = document.getElementById('orbRing');
  ring.className = 'orb-ring ' + (mode || '');
  if (subText) document.getElementById('statusSub').textContent = subText;
}}

function updateContextSummary(frames) {{
  if (!Array.isArray(frames)) return;
  const nowF = frames.find(f => f.slot === 'now');
  const prevF = frames.find(f => f.slot === 'prev');
  const prevBtn = document.getElementById('pillPrev');
  const nowBtn = document.getElementById('pillNow');
  if (prevF) {{
    prevBtn.textContent = '⏮️ Prev: ' + prevF.title.slice(0, 18);
    prevBtn.title = prevF.title + ' (' + prevF.age_seconds + 's ago)';
  }} else {{
    prevBtn.textContent = '⏮️ Prev Screen';
  }}
  if (nowF) {{
    nowBtn.textContent = '🖥️ Now: ' + nowF.title.slice(0, 18);
    nowBtn.title = nowF.title + ' (' + nowF.age_seconds + 's ago)';
    if (!document.body.classList.contains('expanded')) {{
      document.getElementById('statusSub').textContent = nowF.title.slice(0, 22);
    }}
  }}
}}

function showResult(meta, text) {{
  lastReply = text || '';
  document.getElementById('replyMeta').textContent = meta || 'KIRAHT AI';
  document.getElementById('replyText').textContent = text || 'Done.';
}}

document.getElementById('togglePillBtn').addEventListener('click', (e) => {{
  e.stopPropagation();
  window.pywebview.api.toggle_expand();
}});
(function () {{
  const bar = document.getElementById('idleBar');
  let downX = 0, downY = 0;
  bar.addEventListener('mousedown', (e) => {{ downX = e.screenX; downY = e.screenY; }});
  bar.addEventListener('mouseup', (e) => {{
    if (e.target && e.target.id === 'togglePillBtn') return;
    if (Math.abs(e.screenX - downX) <= 5 && Math.abs(e.screenY - downY) <= 5) {{
      window.pywebview.api.toggle_expand();
    }}
  }});
}})();
document.getElementById('idleBar').addEventListener('dblclick', () => window.pywebview.api.open_hud());
document.getElementById('collapseBtn').addEventListener('click', () => window.pywebview.api.set_expanded(false));
document.getElementById('hudBtn').addEventListener('click', () => window.pywebview.api.open_hud());
document.getElementById('engineBtn').addEventListener('click', () => window.pywebview.api.cycle_engine());

document.querySelectorAll('.ctx-pill').forEach(btn => {{
  btn.addEventListener('click', () => {{
    selectedSlot = btn.dataset.slot || 'auto';
    document.querySelectorAll('.ctx-pill').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
  }});
}});

function submitPrompt() {{
  const inp = document.getElementById('promptInput');
  const txt = inp.value.trim();
  if (!txt) return;
  inp.value = '';
  setStatusState('thinking', 'THINKING...');
  showResult('THINKING...', 'Processing directive...');
  window.pywebview.api.ask_prompt(txt, selectedSlot);
}}

document.getElementById('sendBtn').addEventListener('click', submitPrompt);
document.getElementById('promptInput').addEventListener('keydown', (e) => {{
  if (e.key === 'Enter') submitPrompt();
  if (e.key === 'Escape') window.pywebview.api.set_expanded(false);
}});
document.getElementById('visionBtn').addEventListener('click', () => {{
  const inp = document.getElementById('promptInput');
  const q = inp.value.trim();
  if (q) inp.value = '';
  setStatusState('vision', 'VISION...');
  showResult('👁️ ANALYZING ' + selectedSlot.toUpperCase() + ' SCREEN...', 'Reading active window UIA & pixels...');
  window.pywebview.api.see_screen(q, selectedSlot);
}});
document.getElementById('micBtn').addEventListener('click', () => {{
  window.pywebview.api.toggle_voice(selectedSlot);
}});
document.getElementById('copyReplyBtn').addEventListener('click', () => {{
  if (lastReply) window.pywebview.api.copy_text(lastReply);
}});
document.getElementById('speakReplyBtn').addEventListener('click', () => {{
  if (lastReply) window.pywebview.api.speak_text(lastReply);
}});

setInterval(async () => {{
  try {{
    if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.drain_events) return;
    const evs = await window.pywebview.api.drain_events();
    if (!Array.isArray(evs) || !evs.length) return;
    for (const ev of evs) {{
      if (ev.type === 'expand') {{
        setExpandedUI(!!ev.expanded);
        if (ev.resize && window.pywebview.api.apply_window_bounds) {{
          window.pywebview.api.apply_window_bounds(!!ev.expanded);
        }}
      }} else if (ev.type === 'status') {{
        setStatusState(ev.mode || '', ev.sub || '');
      }} else if (ev.type === 'context') {{
        updateContextSummary(ev.frames || []);
      }} else if (ev.type === 'result') {{
        showResult(ev.meta || 'KIRAHT AI', ev.text || '');
      }} else if (ev.type === 'engine') {{
        document.getElementById('engineBtn').textContent = ev.tag || 'AUTO';
      }} else if (ev.type === 'mic') {{
        document.getElementById('micBtn').classList.toggle('recording', !!ev.recording);
      }} else if (ev.type === 'prompt_fill') {{
        document.getElementById('promptInput').value = ev.text || '';
      }} else if (ev.type === 'copied') {{
        document.getElementById('replyMeta').textContent = '✓ COPIED TO CLIPBOARD';
      }}
    }}
  }} catch (e) {{}}
}}, 180);
</script>
</body>
</html>"""


class _IslandBridgeAPI:
    def __init__(self, app: "DynamicIslandApp"):
        # Leading underscore prevents pywebview js_api from introspecting window COM objects
        self._app = app

    def drain_events(self) -> List[Dict[str, Any]]:
        return self._app._drain_ui_events()

    def apply_window_bounds(self, show: bool) -> None:
        self._app.apply_window_bounds(bool(show))

    def toggle_expand(self) -> None:
        next_state = not self._app.is_expanded
        self._app.is_expanded = next_state
        self._app.apply_window_bounds(next_state)
        self._app._push_ui_event({"type": "expand", "expanded": next_state, "resize": False})

    def set_expanded(self, show: bool) -> None:
        next_state = bool(show)
        self._app.is_expanded = next_state
        self._app.apply_window_bounds(next_state)
        self._app._push_ui_event({"type": "expand", "expanded": next_state, "resize": False})

    def open_hud(self) -> None:
        self._app._open_full_hud()

    def cycle_engine(self) -> None:
        self._app._cycle_engine()

    def ask_prompt(self, prompt: str, slot: str = "auto") -> None:
        self._app._submit_prompt_async(prompt, slot=slot, from_voice=False)

    def see_screen(self, prompt: str = "", slot: str = "auto") -> None:
        self._app._trigger_screen_vision_async(prompt, slot=slot)

    def toggle_voice(self, slot: str = "auto") -> None:
        self._app._toggle_voice_capture(slot=slot)

    def copy_text(self, txt: str) -> None:
        try:
            import tkinter as tk
            r = tk.Tk()
            r.withdraw()
            r.clipboard_clear()
            r.clipboard_append(txt)
            r.update()
            r.destroy()
            self._app._push_ui_event({"type": "copied"})
        except Exception:
            pass

    def speak_text(self, txt: str) -> None:
        threading.Thread(target=self._app._speak_reply, args=(txt,), daemon=True).start()


def _spawn_click_through_highlight(x: int, y: int, label: str = "TARGET") -> None:
    """Renders a 1.6s Win32 WS_EX_TRANSPARENT click-through reticle around (x, y)."""
    def _worker():
        try:
            import tkinter as tk
            size = 96
            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            root.configure(bg="#010203")
            if sys.platform == "win32":
                root.attributes("-transparentcolor", "#010203")
            sw = root.winfo_screenwidth()
            sh = root.winfo_screenheight()
            rx = max(0, min(int(x) - size // 2, sw - size))
            ry = max(0, min(int(y) - size // 2, sh - size))
            root.geometry(f"{size}x{size}+{rx}+{ry}")
            root.update_idletasks()
            if sys.platform == "win32" and _user32:
                hwnd = root.winfo_id()
                cur = _user32.GetWindowLongW(hwnd, -20)
                _user32.SetWindowLongW(hwnd, -20, cur | 0x00080000 | 0x00000020)
            c = tk.Canvas(root, width=size, height=size, bg="#010203", highlightthickness=0, bd=0)
            c.pack(fill="both", expand=True)
            c.create_oval(10, 10, size - 10, size - 10, outline="#00f3ff", width=3)
            c.create_oval(24, 24, size - 24, size - 24, outline="#ff3366", width=2)
            c.create_text(size // 2, size - 8, text=label[:16], fill="#00f3ff", font=("Consolas", 8, "bold"))
            root.after(1600, root.destroy)
            root.mainloop()
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True).start()


class DynamicIslandApp:
    """Top-center morphing Laptop Dynamic Island powered by pywebview + Win32 capture exclusion."""

    IDLE_WIDTH = 288
    IDLE_HEIGHT = 46
    EXPANDED_WIDTH = 640
    EXPANDED_HEIGHT = 380

    def __init__(self, start_expanded: bool = False):
        self.start_expanded = start_expanded
        self.is_expanded = False
        self.is_busy = False
        self.is_recording = False
        self._voice_stop_event = threading.Event()
        self._stop_all = threading.Event()
        self.current_engine = "auto"
        self.current_model = "gemini-3.1-flash-lite"
        self.window = None
        self.hwnd: int = 0
        self._ui_events: deque = deque(maxlen=64)
        self._ui_lock = threading.Lock()

        if sys.platform == "win32" and _user32:
            self.screen_w = int(_user32.GetSystemMetrics(0) or 1920)
            self.screen_h = int(_user32.GetSystemMetrics(1) or 1200)
        else:
            self.screen_w, self.screen_h = 1920, 1080

        self.idle_x = max(12, (self.screen_w - self.IDLE_WIDTH) // 2)
        self.idle_y = 8

    def _push_ui_event(self, payload: Dict[str, Any]) -> None:
        with self._ui_lock:
            self._ui_events.append(payload)

    def _drain_ui_events(self) -> List[Dict[str, Any]]:
        with self._ui_lock:
            if not self._ui_events:
                return []
            items = list(self._ui_events)
            self._ui_events.clear()
            return items

    def _resolve_hwnd(self) -> int:
        if not self.hwnd and sys.platform == "win32" and _user32:
            self.hwnd = int(_user32.FindWindowW(None, "KIRAHT Dynamic Island") or 0)
        return self.hwnd

    def set_expanded(self, show: bool) -> None:
        """Thread-safe expand/collapse scheduler (marshals resize/DOM via JS UI loop)."""
        self.is_expanded = bool(show)
        self._push_ui_event({"type": "expand", "expanded": self.is_expanded, "resize": True})
        if self.is_expanded:
            self._refresh_context_pills_async()
            self._sync_model_status_async()

    def apply_window_bounds(self, show: bool) -> None:
        """Resizes, centers, rounds corners, and brings Dynamic Island to foreground."""
        if self.window is None:
            return
        w = self.EXPANDED_WIDTH if show else self.IDLE_WIDTH
        h = self.EXPANDED_HEIGHT if show else self.IDLE_HEIGHT
        r = 32 if show else 46
        x = max(12, (self.screen_w - w) // 2)
        y = 8
        try:
            self.window.show()
            self.window.resize(w, h)
            self.window.move(x, y)
            hwnd = self._resolve_hwnd()
            if hwnd:
                _apply_round_rgn_and_capture_excl(hwnd, w, h, r)
                if show:
                    _force_window_foreground(hwnd)
            if show:
                self._refresh_context_pills_async()
                self._sync_model_status_async()
        except Exception:
            pass

    def _refresh_context_pills_async(self) -> None:
        def _worker():
            frames = []
            ok, data = _http_json("GET", "/api/vision/context", timeout=1.8)
            if ok and isinstance(data.get("frames"), list):
                frames = data["frames"]
            else:
                try:
                    from screen_brain import get_screen_watcher
                    frames = get_screen_watcher().get_frames_summary()
                except Exception:
                    frames = []
            self._push_ui_event({"type": "context", "frames": frames})

        threading.Thread(target=_worker, daemon=True).start()

    def _sync_model_status_async(self) -> None:
        def _worker():
            ok, data = _http_json("GET", "/api/models", timeout=2.0)
            if not ok:
                try:
                    from core import list_available_models
                    data = list_available_models()
                    ok = True
                except Exception:
                    ok = False
            if ok and isinstance(data, dict):
                eng = str(data.get("engine") or "auto").lower()
                self.current_engine = eng
                self.current_model = str(data.get("active_model") or "qwen2.5:3b")
                tag = "LOCAL" if eng == "ollama" else ("CLOUD" if eng == "gemini" else "AUTO")
                self._push_ui_event({"type": "engine", "tag": tag})

        threading.Thread(target=_worker, daemon=True).start()

    def _cycle_engine(self) -> None:
        order = ["auto", "gemini", "ollama"]
        nxt = order[(order.index(self.current_engine) + 1) % len(order)] if self.current_engine in order else "auto"

        def _worker():
            ok, res = _http_json("POST", "/api/engine", {"engine": nxt, "model": ""}, timeout=4.0)
            if ok and isinstance(res.get("data"), dict):
                d = res["data"]
                self.current_engine = d.get("engine", nxt)
                self.current_model = d.get("active_model", self.current_model)
            else:
                try:
                    from core import set_ai_engine_config
                    _, info, _ = set_ai_engine_config(nxt, "")
                    self.current_engine = info.get("engine", nxt)
                    self.current_model = info.get("active_model", self.current_model)
                except Exception:
                    self.current_engine = nxt
            tag = "LOCAL" if self.current_engine == "ollama" else ("CLOUD" if self.current_engine == "gemini" else "AUTO")
            self._push_ui_event({"type": "engine", "tag": tag})

        threading.Thread(target=_worker, daemon=True).start()

    def _open_full_hud(self) -> None:
        try:
            from global_hotkeys import _bring_hud_to_front
            threading.Thread(target=_bring_hud_to_front, daemon=True).start()
        except Exception:
            webbrowser.open(SERVER_URL)

    def _trigger_screen_vision_async(self, prompt: str = "", slot: str = "auto") -> None:
        if self.is_busy:
            return
        self.is_busy = True
        q = (prompt or "").strip() or "Diagnose what is visible on this screen: explain key context, any errors, and exact next actions."

        def _worker():
            ok, res = _http_json(
                "POST",
                "/api/vision/screen",
                {"prompt": q, "frame_pref": slot, "execute_action": any(k in q.lower() for k in ("click", "tap", "scroll"))},
                timeout=35.0,
            )
            if not ok or not res.get("reply"):
                try:
                    from core import analyze_screen_with_vision
                    res = analyze_screen_with_vision(
                        q,
                        execute_action=any(k in q.lower() for k in ("click", "tap", "scroll")),
                        frame_pref=slot,
                    )
                except Exception as exc:
                    res = {"reply": f"Vision error: {exc}", "frame_label": slot.upper()}

            reply = str(res.get("reply") or "Screen analyzed, Sir.").strip()
            meta = f"👁️ {res.get('frame_label') or slot.upper()}"
            self.is_busy = False
            self._push_ui_event({"type": "status", "mode": "done", "sub": "VISION READY"})
            self._push_ui_event({"type": "result", "meta": meta, "text": reply})
            self._refresh_context_pills_async()
            threading.Timer(2.0, lambda: self._push_ui_event({"type": "status", "mode": "", "sub": "READY"})).start()

        threading.Thread(target=_worker, daemon=True).start()

    def _submit_prompt_async(self, prompt: str, slot: str = "auto", from_voice: bool = False) -> None:
        clean = (prompt or "").strip()
        if not clean or self.is_busy:
            return
        low = clean.lower()
        if slot in ("prev", "now") and any(w in low for w in ("screen", "window", "error", "this", "what", "explain", "enna")):
            self._trigger_screen_vision_async(clean, slot=slot)
            return

        self.is_busy = True

        def _worker():
            reply_text = ""
            ok, res = _http_json("POST", "/api/orb/ask", {"message": clean}, timeout=45.0)
            if ok and res.get("status") == "success":
                reply_text = str(res.get("reply") or "").strip()
            else:
                try:
                    from core import process_user_message_stream

                    async def _run_local():
                        txt = ""
                        async for ev in process_user_message_stream(clean):
                            if ev.get("type") == "chunk":
                                txt += str(ev.get("text") or "")
                            elif ev.get("type") == "done" and ev.get("full_text"):
                                txt = str(ev["full_text"])
                        return txt.strip()

                    reply_text = asyncio.run(_run_local())
                except Exception as exc:
                    reply_text = f"Error: {exc}"

            if not reply_text:
                reply_text = "Done, Sir."

            self.is_busy = False
            self._push_ui_event({"type": "status", "mode": "done", "sub": "READY"})
            self._push_ui_event({"type": "result", "meta": "KIRAHT AI", "text": reply_text})
            threading.Timer(1.8, lambda: self._push_ui_event({"type": "status", "mode": "", "sub": "READY"})).start()
            if from_voice:
                self._speak_reply(reply_text)

        threading.Thread(target=_worker, daemon=True).start()

    def _speak_reply(self, text: str) -> None:
        ok, _ = _http_json("POST", "/api/voice/speak", {"text": text[:400]}, timeout=4.0)
        if not ok:
            try:
                import pyttsx3
                import pythoncom
                pythoncom.CoInitialize()
                eng = pyttsx3.init()
                eng.say(text[:350])
                eng.runAndWait()
            except Exception:
                pass

    def _toggle_voice_capture(self, slot: str = "auto") -> None:
        if self.is_recording:
            self._voice_stop_event.set()
            return
        if self.is_busy:
            return
        self.is_recording = True
        self._voice_stop_event.clear()
        self._push_ui_event({"type": "mic", "recording": True})
        self._push_ui_event({"type": "status", "mode": "listening", "sub": "LISTENING..."})
        self._push_ui_event({"type": "result", "meta": "🎙️ LISTENING...", "text": "Speak clearly into your microphone (click 🎙️ again to stop early)..."})
        threading.Thread(target=self._record_and_transcribe_worker, args=(slot,), daemon=True).start()

    def _record_and_transcribe_worker(self, slot: str = "auto") -> None:
        wav_bytes = b""
        err_msg = ""
        try:
            import pyaudio
            rate = 16000
            chunk = 1024
            pa = pyaudio.PyAudio()
            devs = []
            for i in range(pa.get_device_count()):
                info = dict(pa.get_device_info_by_index(i))
                info["index"] = i
                devs.append(info)
            best_idx = select_best_pyaudio_input_index(devs)

            open_kwargs: Dict[str, Any] = {
                "format": pyaudio.paInt16,
                "channels": 1,
                "rate": rate,
                "input": True,
                "frames_per_buffer": chunk,
            }
            if best_idx is not None:
                open_kwargs["input_device_index"] = best_idx

            stream = pa.open(**open_kwargs)
            frames = []
            max_chunks = int(rate / chunk * 7.5)
            ambient_samples = []
            heard_voice = False
            silent_chunks = 0
            peak_rms = 0.0
            try:
                for idx in range(max_chunks):
                    if self._voice_stop_event.is_set() or self._stop_all.is_set():
                        break
                    data = stream.read(chunk, exception_on_overflow=False)
                    if idx < 2:
                        continue
                    frames.append(data)
                    samples = struct.unpack(f"<{len(data) // 2}h", data)
                    rms = math.sqrt(sum(s * s for s in samples) / max(1, len(samples)))
                    if rms > peak_rms:
                        peak_rms = rms
                    if idx < 6:
                        ambient_samples.append(rms)
                        continue
                    ambient = max(120.0, sum(ambient_samples) / max(1, len(ambient_samples)))
                    speech_thresh = max(240.0, ambient * 2.1)
                    if rms > speech_thresh:
                        heard_voice = True
                        silent_chunks = 0
                    elif heard_voice:
                        silent_chunks += 1
                        if silent_chunks > int(rate / chunk * 1.25):
                            break
            finally:
                stream.stop_stream()
                stream.close()
                pa.terminate()

            if frames and peak_rms > 60.0:
                buf = io.BytesIO()
                with wave.open(buf, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(rate)
                    wf.writeframes(b"".join(frames))
                wav_bytes = buf.getvalue()
        except Exception as exc:
            err_msg = str(exc)

        self.is_recording = False
        self._push_ui_event({"type": "mic", "recording": False})

        if not wav_bytes:
            self._push_ui_event({"type": "status", "mode": "", "sub": "READY"})
            self._push_ui_event({"type": "result", "meta": "NO AUDIO", "text": err_msg or "No microphone signal detected. Try speaking closer."})
            return

        self._push_ui_event({"type": "status", "mode": "thinking", "sub": "TRANSCRIBING..."})
        self._push_ui_event({"type": "result", "meta": "TRANSCRIBING...", "text": "Recognizing English / Tamil speech..."})
        ok, text = _upload_wav_for_transcription(wav_bytes, lang="auto")
        if not ok or not text:
            try:
                import speech_recognition as sr
                rec = sr.Recognizer()
                with sr.AudioFile(io.BytesIO(wav_bytes)) as src:
                    audio_data = rec.record(src)
                text = rec.recognize_google(audio_data, language="en-IN")
            except Exception:
                text = ""

        if text:
            self._push_ui_event({"type": "prompt_fill", "text": text})
            self._submit_prompt_async(text, slot=slot, from_voice=True)
        else:
            self._push_ui_event({"type": "status", "mode": "", "sub": "READY"})
            self._push_ui_event({"type": "result", "meta": "DID NOT CATCH THAT", "text": "No clear speech transcribed — please try again."})

    def _start_ipc_server(self) -> None:
        def _ipc_worker():
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                srv.bind(("127.0.0.1", ORB_IPC_PORT))
                srv.listen(5)
                srv.settimeout(0.5)
                while not self._stop_all.is_set():
                    try:
                        conn, _ = srv.accept()
                    except socket.timeout:
                        continue
                    with conn:
                        raw = conn.recv(256).decode("utf-8", errors="ignore").strip()
                        cmd_raw = raw.upper()
                        if cmd_raw == "TOGGLE":
                            self.set_expanded(not self.is_expanded)
                        elif cmd_raw in ("SHOW", "FOCUS"):
                            self.set_expanded(True)
                        elif cmd_raw == "HIDE":
                            self.set_expanded(False)
                        elif cmd_raw.startswith("HIGHLIGHT "):
                            parts = raw.split(None, 3)
                            if len(parts) >= 3:
                                try:
                                    _spawn_click_through_highlight(int(parts[1]), int(parts[2]), parts[3] if len(parts) > 3 else "TARGET")
                                except ValueError:
                                    pass
            except Exception:
                pass
            finally:
                try:
                    srv.close()
                except Exception:
                    pass

        threading.Thread(target=_ipc_worker, daemon=True).start()

    def _start_hotkey_listener(self) -> None:
        if sys.platform != "win32" or not _user32:
            return

        def _win32_hotkey_loop():
            registered = False
            try:
                registered = bool(_user32.RegisterHotKey(None, HK_ALT_SPACE, MOD_ALT | MOD_NOREPEAT, VK_SPACE))
                if registered:
                    msg = wintypes.MSG()
                    while not self._stop_all.is_set() and _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                        if msg.message == WM_HOTKEY and msg.wParam == HK_ALT_SPACE:
                            self.set_expanded(not self.is_expanded)
                        _user32.TranslateMessage(ctypes.byref(msg))
                        _user32.DispatchMessageW(ctypes.byref(msg))
            except Exception:
                pass
            finally:
                if registered:
                    try:
                        _user32.UnregisterHotKey(None, HK_ALT_SPACE)
                    except Exception:
                        pass

        def _fallback_poller():
            last_hit = 0.0
            while not self._stop_all.is_set():
                try:
                    alt_down = bool(_user32.GetAsyncKeyState(VK_MENU) & 0x8000)
                    space_down = bool(_user32.GetAsyncKeyState(VK_SPACE) & 0x8000)
                    if alt_down and space_down and (time.time() - last_hit > 0.45):
                        last_hit = time.time()
                        self.set_expanded(not self.is_expanded)
                        time.sleep(0.35)
                except Exception:
                    pass
                time.sleep(0.06)

        threading.Thread(target=_win32_hotkey_loop, daemon=True).start()
        threading.Thread(target=_fallback_poller, daemon=True).start()

    def _on_loaded(self, win) -> None:
        time.sleep(0.35)
        w = self.EXPANDED_WIDTH if self.start_expanded else self.IDLE_WIDTH
        h = self.EXPANDED_HEIGHT if self.start_expanded else self.IDLE_HEIGHT
        r = 32 if self.start_expanded else 46
        hwnd = self._resolve_hwnd()
        if hwnd:
            _apply_round_rgn_and_capture_excl(hwnd, w, h, r)
        if self.start_expanded:
            self.set_expanded(True)

        def _context_poller():
            while not self._stop_all.is_set():
                self._refresh_context_pills_async()
                time.sleep(2.5)

        threading.Thread(target=_context_poller, daemon=True).start()

    def shutdown(self) -> None:
        self._stop_all.set()
        if self.window is not None:
            try:
                self.window.destroy()
            except Exception:
                pass

    def run(self) -> None:
        import webview
        try:
            from screen_brain import start_screen_watcher
            start_screen_watcher()
        except Exception:
            pass

        os.makedirs(WEBVIEW_STORAGE_DIR, exist_ok=True)
        self._start_ipc_server()
        self._start_hotkey_listener()

        init_w = self.EXPANDED_WIDTH if self.start_expanded else self.IDLE_WIDTH
        init_h = self.EXPANDED_HEIGHT if self.start_expanded else self.IDLE_HEIGHT
        init_x = max(12, (self.screen_w - init_w) // 2)
        api = _IslandBridgeAPI(self)
        html = _build_island_html(_load_logo_data_uri())

        self.window = webview.create_window(
            "KIRAHT Dynamic Island",
            html=html,
            js_api=api,
            width=init_w,
            height=init_h,
            x=init_x,
            y=8,
            frameless=True,
            on_top=True,
            easy_drag=False,
            shadow=False,
            background_color="#040914",
        )
        webview.start(self._on_loaded, self.window, storage_path=WEBVIEW_STORAGE_DIR)


# Backward-compatible alias for callers & tests
FloatingOrbApp = DynamicIslandApp


def launch_orb_process(expanded: bool = False) -> None:
    """Focuses an existing Dynamic Island or starts a detached windowless instance."""
    if send_orb_ipc_command("SHOW" if expanded else "TOGGLE"):
        return
    args = [sys.executable, os.path.abspath(__file__)]
    if expanded:
        args.append("--expanded")
    flags = 0x08000000 if sys.platform == "win32" else 0
    try:
        subprocess.Popen(args, cwd=BASE_DIR, creationflags=flags)
    except Exception:
        pass


if __name__ == "__main__":
    start_exp = "--expanded" in sys.argv
    if send_orb_ipc_command("SHOW" if start_exp else "TOGGLE"):
        sys.exit(0)
    app = DynamicIslandApp(start_expanded=start_exp)
    app.run()
