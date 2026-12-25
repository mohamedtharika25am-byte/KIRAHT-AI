"""
KIRAHT AI — Floating Freefall/Skydive-Style Desktop Mini-Orb & Pill (US-013 / US-014)
Always-on-top draggable desktop capsule + expandable quick command bar + click-through
screen target highlight overlay, accessible anywhere on Windows via click or Alt+Space.
"""

from __future__ import annotations

import asyncio
import ctypes
from ctypes import wintypes
import io
import json
import math
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
import wave
import webbrowser
import tkinter as tk
from typing import Any, Dict, Optional, Tuple

from PIL import Image, ImageDraw, ImageTk

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGO_PATH = os.path.join(BASE_DIR, "static", "img", "kiraht_ai_logo.png")
ORB_STATE_FILE = os.path.join(BASE_DIR, "orb_state.json")
ORB_IPC_PORT = 48912
SERVER_URL = os.getenv("KIRAHT_HUD_URL", "http://127.0.0.1:8000").rstrip("/")

TRANSPARENT_KEY = "#010203"
BG_DARK = "#061024"
BG_CARD = "#0a1a38"
BORDER_CYAN = "#00f3ff"
TEXT_PRIMARY = "#ecf8ff"
TEXT_MUTED = "#8eb4d4"

STATE_COLORS = {
    "idle": "#00f3ff",
    "listening": "#ff3366",
    "thinking": "#fbbf24",
    "vision": "#a855f7",
    "done": "#10b981",
    "error": "#ff4b4b",
}

MOD_ALT = 0x0001
MOD_NOREPEAT = 0x4000
VK_SPACE = 0x20
VK_MENU = 0x12
WM_HOTKEY = 0x0312
HK_ALT_SPACE = 9101

_user32 = ctypes.windll.user32 if sys.platform == "win32" else None
_kernel32 = ctypes.windll.kernel32 if sys.platform == "win32" else None

# Direct localhost HTTP opener bypassing any OS proxy settings
_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def clamp_orb_position(
    x: int,
    y: int,
    screen_w: int,
    screen_h: int,
    width: int = 204,
    height: int = 54,
) -> Tuple[int, int]:
    """Clamps floating capsule coordinates within visible desktop work area."""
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
    """Computes clean screen-clamped position for the command bar beside or below the pill."""
    # Align right edge with pill if on right half, else left edge
    if orb_x + orb_w // 2 > screen_w // 2:
        px = orb_x + orb_w - popup_w
    else:
        px = orb_x
    px = max(10, min(px, screen_w - popup_w - 10))

    if orb_y + orb_h + 8 + popup_h <= screen_h - 48:
        py = orb_y + orb_h + 8
    else:
        py = max(10, orb_y - popup_h - 8)
    return int(px), int(py)


def load_orb_state() -> Dict[str, int]:
    """Loads saved desktop coordinates for the floating orb."""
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
    """Persists orb coordinates locally."""
    try:
        with open(ORB_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump({"x": int(x), "y": int(y)}, f)
    except Exception:
        pass


def send_orb_ipc_command(cmd: str = "TOGGLE", timeout: float = 0.35) -> bool:
    """Signals an already-running floating orb instance via localhost TCP."""
    try:
        with socket.create_connection(("127.0.0.1", ORB_IPC_PORT), timeout=timeout) as sock:
            sock.sendall((cmd.strip() + "\n").encode("utf-8"))
        return True
    except Exception:
        return False


def _force_window_foreground(hwnd: int) -> None:
    """Bypasses Windows focus lock so Alt+Space immediately focuses the orb command input."""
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


def _make_click_through(hwnd: int) -> None:
    """Applies WS_EX_LAYERED | WS_EX_TRANSPARENT so desktop hint rings never block clicks."""
    if sys.platform != "win32" or not _user32 or not hwnd:
        return
    try:
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        cur = _user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        _user32.SetWindowLongW(hwnd, GWL_EXSTYLE, cur | WS_EX_LAYERED | WS_EX_TRANSPARENT)
    except Exception:
        pass


def _http_json(method: str, path: str, payload: Optional[dict] = None, timeout: float = 25.0) -> Tuple[bool, Dict[str, Any]]:
    """Performs lightweight JSON HTTP call against running KIRAHT Web HUD server."""
    url = f"{SERVER_URL}{path}"
    data_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data_bytes, method=method.upper())
    if payload is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return True, json.loads(raw)
    except Exception as e:
        return False, {"status": "error", "message": str(e)}


def _upload_wav_for_transcription(wav_bytes: bytes, lang: str = "auto") -> Tuple[bool, str]:
    """Uploads WAV bytes to /api/voice/transcribe using multipart/form-data."""
    boundary = f"----KirahtOrbBoundary{uuid.uuid4().hex}"
    parts = [
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="lang"\r\n\r\n{lang}\r\n'.encode("utf-8"),
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="audio"; filename="orb_voice.wav"\r\n'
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


class FloatingOrbApp:
    """Freefall-inspired always-visible floating KIRAHT Pill + Alt+Space Command Bar."""

    PILL_WIDTH = 204
    PILL_HEIGHT = 54
    POPUP_WIDTH = 460
    POPUP_BASE_HEIGHT = 128

    def __init__(self, start_expanded: bool = False):
        self.root = tk.Tk()
        self.root.title("KIRAHT Floating Pill")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg=BORDER_CYAN)

        self.screen_w = self.root.winfo_screenwidth()
        self.screen_h = self.root.winfo_screenheight()

        saved = load_orb_state()
        init_x = saved.get("x", self.screen_w - self.PILL_WIDTH - 24)
        init_y = saved.get("y", 92)
        self.orb_x, self.orb_y = clamp_orb_position(
            init_x, init_y, self.screen_w, self.screen_h, self.PILL_WIDTH, self.PILL_HEIGHT
        )
        self.root.geometry(f"{self.PILL_WIDTH}x{self.PILL_HEIGHT}+{self.orb_x}+{self.orb_y}")

        self.state_mode = "idle"
        self.pulse_phase = 0.0
        self.is_expanded = False
        self.is_busy = False
        self.is_recording = False
        self._voice_stop_event = threading.Event()
        self._drag_start: Optional[Tuple[int, int]] = None
        self._orb_origin: Optional[Tuple[int, int]] = None
        self._was_dragged = False
        self.current_engine = "auto"
        self.current_model = "gemini-3.1-flash-lite"
        self.last_reply = ""
        self._stop_all = threading.Event()

        self._build_floating_pill()
        self._build_command_popup()
        self._build_context_menu()

        self._start_ipc_server()
        self._start_hotkey_listener()
        self._sync_model_status_async()
        self._animate_ring()
        self._keep_above_taskbar()

        if start_expanded:
            self.root.after(150, lambda: self.set_expanded(True))

    def _build_floating_pill(self) -> None:
        self.pill_frame = tk.Frame(self.root, bg=BG_DARK, bd=0, padx=6, pady=4)
        self.pill_frame.pack(fill="both", expand=True, padx=1.5, pady=1.5)

        # Left glowing KIRAHT Logo Orb inside pill
        self.canvas = tk.Canvas(
            self.pill_frame,
            width=42,
            height=42,
            bg=BG_DARK,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.canvas.pack(side="left", padx=(0, 6))

        self.halo_outer = self.canvas.create_oval(
            2, 2, 40, 40, outline=STATE_COLORS["idle"], width=2, fill="#040b1c"
        )
        self.halo_arc = self.canvas.create_arc(
            1, 1, 41, 41, start=0, extent=115, style="arc", outline="#ffffff", width=1.8
        )
        self.logo_photo = self._load_circular_logo(32)
        if self.logo_photo is not None:
            self.canvas.create_image(21, 21, image=self.logo_photo)
        else:
            self.canvas.create_text(21, 21, text="K", fill="#00f3ff", font=("Segoe UI", 13, "bold"))

        # Center Brand + Live State tag (also draggable)
        info_col = tk.Frame(self.pill_frame, bg=BG_DARK, cursor="fleur")
        info_col.pack(side="left", fill="y")
        self.pill_title_lbl = tk.Label(
            info_col, text="KIRAHT", bg=BG_DARK, fg=TEXT_PRIMARY, font=("Consolas", 9, "bold")
        )
        self.pill_title_lbl.pack(anchor="w", pady=(3, 0))
        self.pill_state_lbl = tk.Label(
            info_col, text="READY", bg=BG_DARK, fg=BORDER_CYAN, font=("Consolas", 7.5, "bold")
        )
        self.pill_state_lbl.pack(anchor="w")

        # Right Quick Action Mini-Buttons (Freefall Vision, Mic, Expand)
        btns_wrap = tk.Frame(self.pill_frame, bg=BG_DARK)
        btns_wrap.pack(side="right", padx=(4, 0))

        self.pill_vision_btn = tk.Button(
            btns_wrap, text="👁️", bg=BG_CARD, fg="#d8b4fe",
            activebackground="#231245", activeforeground="#ffffff",
            relief="flat", bd=0, font=("Segoe UI", 9), width=2, pady=2,
            cursor="hand2", command=self._trigger_screen_vision_click
        )
        self.pill_vision_btn.pack(side="left", padx=1.5)

        self.pill_mic_btn = tk.Button(
            btns_wrap, text="🎙️", bg=BG_CARD, fg="#00f3ff",
            activebackground="#2d0f28", activeforeground="#ff5e8a",
            relief="flat", bd=0, font=("Segoe UI", 9), width=2, pady=2,
            cursor="hand2", command=self._start_voice_from_menu
        )
        self.pill_mic_btn.pack(side="left", padx=1.5)

        self.pill_expand_btn = tk.Button(
            btns_wrap, text="⌘", bg=BG_CARD, fg=TEXT_PRIMARY,
            activebackground="#0e2954", activeforeground="#00f3ff",
            relief="flat", bd=0, font=("Consolas", 9, "bold"), width=2, pady=2,
            cursor="hand2", command=lambda: self.set_expanded(not self.is_expanded)
        )
        self.pill_expand_btn.pack(side="left", padx=1.5)

        for widget in (self.canvas, self.pill_frame, info_col, self.pill_title_lbl, self.pill_state_lbl):
            widget.bind("<ButtonPress-1>", self._on_press)
            widget.bind("<B1-Motion>", self._on_drag)
            widget.bind("<ButtonRelease-1>", self._on_release)
            widget.bind("<Double-Button-1>", self._on_double_click)
            widget.bind("<Button-3>", self._on_right_click)

    def _load_circular_logo(self, target_size: int) -> Optional[ImageTk.PhotoImage]:
        try:
            if not os.path.exists(LOGO_PATH):
                return None
            img = Image.open(LOGO_PATH).convert("RGBA")
            img = img.resize((target_size, target_size), Image.Resampling.LANCZOS)
            mask = Image.new("L", (target_size, target_size), 0)
            draw = ImageDraw.Draw(mask)
            draw.ellipse((0, 0, target_size - 1, target_size - 1), fill=255)
            circle = Image.new("RGBA", (target_size, target_size), (4, 10, 24, 255))
            circle.paste(img, (0, 0), mask)
            return ImageTk.PhotoImage(circle)
        except Exception:
            return None

    def _build_command_popup(self) -> None:
        self.popup = tk.Toplevel(self.root)
        self.popup.withdraw()
        self.popup.overrideredirect(True)
        self.popup.attributes("-topmost", True)
        self.popup.configure(bg=BORDER_CYAN)

        inner = tk.Frame(self.popup, bg=BG_DARK, bd=0, padx=10, pady=8)
        inner.pack(fill="both", expand=True, padx=1, pady=1)

        # Header row
        header = tk.Frame(inner, bg=BG_DARK)
        header.pack(fill="x", pady=(0, 6))

        tk.Label(
            header, text="⚡ KIRAHT FLOATING COMMAND",
            bg=BG_DARK, fg=BORDER_CYAN, font=("Consolas", 9.5, "bold")
        ).pack(side="left")

        self.engine_btn = tk.Button(
            header, text="AUTO • gemini-3.1-flash-lite",
            bg=BG_CARD, fg="#8ff8ff", activebackground="#0e2954",
            activeforeground="#ffffff", relief="flat", bd=0,
            font=("Consolas", 8, "bold"), padx=6, pady=2, cursor="hand2",
            command=self._cycle_engine
        )
        self.engine_btn.pack(side="left", padx=(6, 4))

        tk.Button(
            header, text="✕", bg=BG_DARK, fg=TEXT_MUTED,
            activebackground="#3b0d1e", activeforeground="#ff5e7e",
            relief="flat", bd=0, font=("Segoe UI", 9, "bold"),
            cursor="hand2", command=lambda: self.set_expanded(False)
        ).pack(side="right")

        tk.Button(
            header, text="HUD ↗", bg=BG_CARD, fg=BORDER_CYAN,
            activebackground="#0e2954", activeforeground="#ffffff",
            relief="flat", bd=0, font=("Consolas", 8, "bold"),
            padx=6, pady=2, cursor="hand2", command=self._open_full_hud
        ).pack(side="right", padx=(0, 4))

        # Input row
        input_row = tk.Frame(inner, bg=BG_DARK)
        input_row.pack(fill="x")

        self.prompt_var = tk.StringVar()
        self.entry = tk.Entry(
            input_row, textvariable=self.prompt_var,
            bg=BG_CARD, fg=TEXT_PRIMARY, insertbackground=BORDER_CYAN,
            relief="flat", bd=6, font=("Segoe UI", 10)
        )
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", lambda _e: self._submit_prompt())
        self.entry.bind("<Escape>", lambda _e: self.set_expanded(False))

        self.vision_btn = tk.Button(
            input_row, text="👁️", bg="#1a1236", fg="#d8b4fe",
            activebackground="#2f1f5e", activeforeground="#ffffff",
            relief="flat", bd=0, font=("Segoe UI", 11),
            width=3, padx=3, pady=4, cursor="hand2",
            command=self._trigger_screen_vision_click
        )
        self.vision_btn.pack(side="left", padx=(5, 3))

        self.mic_btn = tk.Button(
            input_row, text="🎙️", bg="#0d2244", fg="#ffffff",
            activebackground="#2d0f28", activeforeground="#ff5e8a",
            relief="flat", bd=0, font=("Segoe UI", 11),
            width=3, padx=3, pady=4, cursor="hand2",
            command=self._toggle_voice_capture
        )
        self.mic_btn.pack(side="left", padx=(0, 3))

        self.send_btn = tk.Button(
            input_row, text="➔", bg=BORDER_CYAN, fg="#040814",
            activebackground="#5ef9ff", activeforeground="#040814",
            relief="flat", bd=0, font=("Segoe UI", 11, "bold"),
            width=3, padx=3, pady=4, cursor="hand2",
            command=self._submit_prompt
        )
        self.send_btn.pack(side="left")

        # Reply container
        self.reply_frame = tk.Frame(inner, bg="#040b18", pady=6, padx=8)
        self.reply_header = tk.Frame(self.reply_frame, bg="#040b18")
        self.reply_header.pack(fill="x", pady=(0, 3))
        self.reply_meta_lbl = tk.Label(
            self.reply_header, text="KIRAHT AI", bg="#040b18",
            fg="#34d399", font=("Consolas", 8, "bold")
        )
        self.reply_meta_lbl.pack(side="left")

        tk.Button(
            self.reply_header, text="📋", bg="#040b18", fg=TEXT_MUTED,
            activebackground=BG_CARD, activeforeground=BORDER_CYAN,
            relief="flat", bd=0, font=("Segoe UI", 8), cursor="hand2",
            command=self._copy_last_reply
        ).pack(side="right")

        self.reply_lbl = tk.Label(
            self.reply_frame, text="", bg="#040b18", fg=TEXT_PRIMARY,
            font=("Segoe UI", 9), justify="left", anchor="w", wraplength=420
        )
        self.reply_lbl.pack(fill="x")

        tk.Label(
            inner, text="Alt+Space: Toggle  •  👁️: See Screen (Freefall Vision)  •  Drag Pill: Move",
            bg=BG_DARK, fg=TEXT_MUTED, font=("Consolas", 7.5)
        ).pack(fill="x", pady=(5, 0))

    def _build_context_menu(self) -> None:
        self.menu = tk.Menu(
            self.root, tearoff=0, bg=BG_DARK, fg=TEXT_PRIMARY,
            activebackground="#0e2a54", activeforeground=BORDER_CYAN
        )
        self.menu.add_command(label="⚡ Command Bar (Alt+Space)", command=lambda: self.set_expanded(not self.is_expanded))
        self.menu.add_command(label="👁️ See Screen (Freefall Vision)", command=self._trigger_screen_vision_click)
        self.menu.add_command(label="🎙️ Voice Command", command=self._start_voice_from_menu)
        self.menu.add_command(label="🌐 Open Full Web HUD", command=self._open_full_hud)
        self.menu.add_separator()
        self.menu.add_command(label="🔄 Cycle AI Engine", command=self._cycle_engine)
        self.menu.add_command(label="👁️ Hide Pill (Alt+Space restores)", command=self._hide_orb_temporarily)
        self.menu.add_separator()
        self.menu.add_command(label="✖ Quit Floating Pill", command=self.shutdown)

    def _keep_above_taskbar(self) -> None:
        if self._stop_all.is_set():
            return
        try:
            self.root.lift()
            if self.is_expanded:
                self.popup.lift()
        except Exception:
            pass
        self.root.after(2500, self._keep_above_taskbar)

    def _on_press(self, event) -> None:
        self._drag_start = (event.x_root, event.y_root)
        self._orb_origin = (self.orb_x, self.orb_y)
        self._was_dragged = False

    def _on_drag(self, event) -> None:
        if not self._drag_start or not self._orb_origin:
            return
        dx = event.x_root - self._drag_start[0]
        dy = event.y_root - self._drag_start[1]
        if abs(dx) > 5 or abs(dy) > 5:
            self._was_dragged = True
        nx, ny = clamp_orb_position(
            self._orb_origin[0] + dx, self._orb_origin[1] + dy,
            self.screen_w, self.screen_h, self.PILL_WIDTH, self.PILL_HEIGHT
        )
        self.orb_x, self.orb_y = nx, ny
        self.root.geometry(f"{self.PILL_WIDTH}x{self.PILL_HEIGHT}+{nx}+{ny}")
        if self.is_expanded:
            self._reposition_popup()

    def _on_release(self, _event) -> None:
        if self._was_dragged:
            save_orb_state(self.orb_x, self.orb_y)
        else:
            self.set_expanded(not self.is_expanded)
        self._drag_start = None
        self._orb_origin = None

    def _on_double_click(self, _event) -> None:
        self._open_full_hud()

    def _on_right_click(self, event) -> None:
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def _hide_orb_temporarily(self) -> None:
        self.set_expanded(False)
        self.root.withdraw()

    def _reposition_popup(self) -> None:
        self.popup.update_idletasks()
        cur_h = max(self.POPUP_BASE_HEIGHT, self.popup.winfo_reqheight())
        px, py = compute_popup_position(
            self.orb_x, self.orb_y, self.PILL_WIDTH, self.PILL_HEIGHT,
            self.POPUP_WIDTH, cur_h, self.screen_w, self.screen_h
        )
        self.popup.geometry(f"{self.POPUP_WIDTH}x{cur_h}+{px}+{py}")

    def set_expanded(self, show: bool) -> None:
        self.root.deiconify()
        self.is_expanded = bool(show)
        if self.is_expanded:
            self._sync_model_status_async()
            self._reposition_popup()
            self.popup.deiconify()
            self.popup.lift()
            try:
                _force_window_foreground(self.popup.winfo_id())
            except Exception:
                pass
            self.entry.focus_force()
            self.entry.icursor("end")
        else:
            self.popup.withdraw()

    def set_state(self, mode: str) -> None:
        if mode in STATE_COLORS:
            self.state_mode = mode
            labels = {
                "idle": "READY",
                "listening": "LISTENING",
                "thinking": "THINKING",
                "vision": "VISION",
                "done": "DONE",
                "error": "ERROR",
            }
            try:
                self.pill_state_lbl.config(text=labels.get(mode, "READY"), fg=STATE_COLORS[mode])
            except Exception:
                pass

    def _animate_ring(self) -> None:
        if self._stop_all.is_set():
            return
        self.pulse_phase = (self.pulse_phase + (16 if self.state_mode in ("listening", "thinking", "vision") else 6)) % 360
        color = STATE_COLORS.get(self.state_mode, "#00f3ff")
        self.canvas.itemconfig(self.halo_outer, outline=color)
        self.canvas.itemconfig(self.halo_arc, start=self.pulse_phase, outline="#ffffff" if self.state_mode != "idle" else color)
        self.root.after(45, self._animate_ring)

    def show_target_highlight(self, x: int, y: int, label: str = "TARGET") -> None:
        """Displays a brief Freefall-style click-through target ring on desktop coordinates."""
        try:
            size = 96
            ring = tk.Toplevel(self.root)
            ring.overrideredirect(True)
            ring.attributes("-topmost", True)
            ring.configure(bg=TRANSPARENT_KEY)
            if sys.platform == "win32":
                ring.attributes("-transparentcolor", TRANSPARENT_KEY)
            rx = max(0, min(int(x) - size // 2, self.screen_w - size))
            ry = max(0, min(int(y) - size // 2, self.screen_h - size))
            ring.geometry(f"{size}x{size}+{rx}+{ry}")
            ring.update_idletasks()
            _make_click_through(ring.winfo_id())

            c = tk.Canvas(ring, width=size, height=size, bg=TRANSPARENT_KEY, highlightthickness=0, bd=0)
            c.pack(fill="both", expand=True)
            c.create_oval(10, 10, size - 10, size - 10, outline="#00f3ff", width=3)
            c.create_oval(24, 24, size - 24, size - 24, outline="#ff3366", width=2)
            c.create_line(size // 2, 2, size // 2, 20, fill="#00f3ff", width=2)
            c.create_line(size // 2, size - 20, size // 2, size - 2, fill="#00f3ff", width=2)
            c.create_text(size // 2, size - 8, text=label[:16], fill="#00f3ff", font=("Consolas", 8, "bold"))
            ring.after(1600, ring.destroy)
        except Exception:
            pass

    def _trigger_screen_vision_click(self) -> None:
        if self.is_busy:
            return
        user_q = self.prompt_var.get().strip() if hasattr(self, "prompt_var") else ""
        prompt = user_q or "Describe what is currently visible on my screen and highlight any errors or next steps."
        if user_q:
            self.prompt_var.set("")
        self.is_busy = True
        self.set_state("vision")
        self.set_expanded(True)
        self.reply_meta_lbl.config(text="👁️ ANALYZING SCREEN...", fg="#d8b4fe")
        self.reply_lbl.config(text="Capturing active screen & running vision...")
        self.reply_frame.pack(fill="x", pady=(7, 0))
        self._reposition_popup()

        # Briefly hide popup during screenshot so KIRAHT sees the user's app underneath cleanly
        self.popup.withdraw()
        self.root.withdraw()

        def _worker():
            time.sleep(0.18)
            ok, res = _http_json(
                "POST",
                "/api/vision/screen",
                {"prompt": prompt, "execute_action": any(k in prompt.lower() for k in ("click", "tap", "scroll"))},
                timeout=35.0,
            )
            if not ok or not res.get("reply"):
                try:
                    from core import analyze_screen_with_vision
                    res = analyze_screen_with_vision(prompt, execute_action=any(k in prompt.lower() for k in ("click", "tap", "scroll")))
                except Exception as exc:
                    res = {"reply": f"Vision error: {exc}"}

            reply_text = str(res.get("reply") or "Screen checked, Sir.").strip()
            coords = res.get("coords")

            def _restore():
                self.is_busy = False
                self.last_reply = reply_text
                self.root.deiconify()
                self.set_state("done")
                self.reply_meta_lbl.config(text="👁️ FREEFALL VISION", fg="#d8b4fe")
                self.reply_lbl.config(text=reply_text[:520] + ("..." if len(reply_text) > 520 else ""))
                self.reply_frame.pack(fill="x", pady=(7, 0))
                self.set_expanded(True)
                if isinstance(coords, list) and len(coords) == 2:
                    self.show_target_highlight(coords[0], coords[1], "VISION TARGET")
                self.root.after(2000, lambda: self.set_state("idle"))

            self.root.after(0, _restore)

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
                mdl = str(data.get("active_model") or "qwen2.5:3b")
                self.current_engine = eng
                self.current_model = mdl
                tag = "LOCAL" if eng == "ollama" else ("CLOUD" if eng == "gemini" else "AUTO")
                self.root.after(0, lambda: self.engine_btn.config(text=f"{tag} • {mdl}"))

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
            self.root.after(0, lambda: self.engine_btn.config(text=f"{tag} • {self.current_model}"))

        threading.Thread(target=_worker, daemon=True).start()

    def _open_full_hud(self) -> None:
        try:
            from global_hotkeys import _bring_hud_to_front
            threading.Thread(target=_bring_hud_to_front, daemon=True).start()
        except Exception:
            webbrowser.open(SERVER_URL)

    def _copy_last_reply(self) -> None:
        if not self.last_reply:
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.last_reply)
            self.reply_meta_lbl.config(text="✓ COPIED TO CLIPBOARD")
            self.root.after(1400, lambda: self.reply_meta_lbl.config(text="KIRAHT AI"))
        except Exception:
            pass

    def _submit_prompt(self, from_voice: bool = False) -> None:
        prompt = self.prompt_var.get().strip()
        if not prompt or self.is_busy:
            return
        self.is_busy = True
        self.prompt_var.set("")
        self.set_state("thinking")
        self.send_btn.config(state="disabled")
        self.reply_meta_lbl.config(text="THINKING...", fg="#fbbf24")
        self.reply_lbl.config(text="Processing directive...")
        self.reply_frame.pack(fill="x", pady=(7, 0))
        self._reposition_popup()

        def _worker():
            reply_text = ""
            ok, res = _http_json("POST", "/api/orb/ask", {"message": prompt}, timeout=45.0)
            if ok and res.get("status") == "success":
                reply_text = str(res.get("reply") or "").strip()
            else:
                try:
                    from core import process_user_message_stream

                    async def _run_local():
                        txt = ""
                        async for ev in process_user_message_stream(prompt):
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

            def _finish():
                self.is_busy = False
                self.last_reply = reply_text
                self.send_btn.config(state="normal")
                self.set_state("done")
                self.reply_meta_lbl.config(text="KIRAHT AI", fg="#34d399")
                self.reply_lbl.config(text=reply_text[:520] + ("..." if len(reply_text) > 520 else ""))
                self.reply_frame.pack(fill="x", pady=(7, 0))
                self._reposition_popup()
                self.root.after(1800, lambda: self.set_state("idle"))

            self.root.after(0, _finish)
            if from_voice:
                self._speak_reply_async(reply_text)

        threading.Thread(target=_worker, daemon=True).start()

    def _speak_reply_async(self, text: str) -> None:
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

    def _start_voice_from_menu(self) -> None:
        self.set_expanded(True)
        if not self.is_recording:
            self.root.after(120, self._toggle_voice_capture)

    def _toggle_voice_capture(self) -> None:
        if self.is_recording:
            self._voice_stop_event.set()
            return
        if self.is_busy:
            return
        self.is_recording = True
        self._voice_stop_event.clear()
        self.set_state("listening")
        self.mic_btn.config(bg="#ff3366", text="⏹️")
        self.reply_meta_lbl.config(text="LISTENING (SPEAK NOW)...", fg="#ff5e8a")
        self.reply_lbl.config(text="Click ⏹️ or pause speaking to transcribe...")
        self.reply_frame.pack(fill="x", pady=(7, 0))
        self._reposition_popup()

        threading.Thread(target=self._record_and_transcribe_worker, daemon=True).start()

    def _record_and_transcribe_worker(self) -> None:
        wav_bytes = b""
        try:
            import pyaudio
            import struct
            rate = 16000
            chunk = 1024
            pa = pyaudio.PyAudio()
            stream = pa.open(format=pyaudio.paInt16, channels=1, rate=rate, input=True, frames_per_buffer=chunk)
            frames = []
            max_chunks = int(rate / chunk * 7)
            heard_voice = False
            silent_chunks = 0
            try:
                for _ in range(max_chunks):
                    if self._voice_stop_event.is_set() or self._stop_all.is_set():
                        break
                    data = stream.read(chunk, exception_on_overflow=False)
                    frames.append(data)
                    samples = struct.unpack(f"<{len(data) // 2}h", data)
                    rms = math.sqrt(sum(s * s for s in samples) / max(1, len(samples)))
                    if rms > 420:
                        heard_voice = True
                        silent_chunks = 0
                    elif heard_voice:
                        silent_chunks += 1
                        if silent_chunks > int(rate / chunk * 1.15):
                            break
            finally:
                stream.stop_stream()
                stream.close()
                pa.terminate()

            if frames:
                buf = io.BytesIO()
                with wave.open(buf, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(rate)
                    wf.writeframes(b"".join(frames))
                wav_bytes = buf.getvalue()
        except Exception as err:
            self.root.after(0, lambda e=err: self.reply_lbl.config(text=f"Mic error: {e}"))

        self.root.after(0, lambda: self.mic_btn.config(bg="#0d2244", text="🎙️"))
        self.is_recording = False

        if not wav_bytes:
            self.root.after(0, lambda: self.set_state("idle"))
            return

        self.root.after(0, lambda: self.set_state("thinking"))
        self.root.after(0, lambda: self.reply_meta_lbl.config(text="TRANSCRIBING...", fg="#fbbf24"))

        ok, text = _upload_wav_for_transcription(wav_bytes, lang="auto")
        if not ok or not text:
            try:
                import speech_recognition as sr
                rec = sr.Recognizer()
                with sr.AudioFile(io.BytesIO(wav_bytes)) as src:
                    audio_data = rec.record(src)
                text = rec.recognize_google(audio_data, language="en-IN")
                ok = bool(text)
            except Exception:
                text = ""

        if text:
            def _dispatch():
                self.prompt_var.set(text)
                self._submit_prompt(from_voice=True)
            self.root.after(0, _dispatch)
        else:
            def _no_speech():
                self.set_state("idle")
                self.reply_meta_lbl.config(text="NO SPEECH DETECTED", fg=TEXT_MUTED)
                self.reply_lbl.config(text="Try speaking closer to the mic or type your directive.")
            self.root.after(0, _no_speech)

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
                        cmd_raw = conn.recv(256).decode("utf-8", errors="ignore").strip()
                        cmd_upper = cmd_raw.upper()
                        if cmd_upper == "TOGGLE":
                            self.root.after(0, lambda: self.set_expanded(not self.is_expanded))
                        elif cmd_upper in ("SHOW", "FOCUS"):
                            self.root.after(0, lambda: self.set_expanded(True))
                        elif cmd_upper == "HIDE":
                            self.root.after(0, lambda: self.set_expanded(False))
                        elif cmd_upper.startswith("HIGHLIGHT "):
                            parts = cmd_raw.split(None, 3)
                            if len(parts) >= 3:
                                try:
                                    hx, hy = int(parts[1]), int(parts[2])
                                    lbl = parts[3] if len(parts) > 3 else "TARGET"
                                    self.root.after(0, lambda x=hx, y=hy, lb=lbl: self.show_target_highlight(x, y, lb))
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
                            self.root.after(0, lambda: self.set_expanded(not self.is_expanded))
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
                        self.root.after(0, lambda: self.set_expanded(not self.is_expanded))
                        time.sleep(0.35)
                except Exception:
                    pass
                time.sleep(0.06)

        threading.Thread(target=_win32_hotkey_loop, daemon=True).start()
        threading.Thread(target=_fallback_poller, daemon=True).start()

    def shutdown(self) -> None:
        self._stop_all.set()
        save_orb_state(self.orb_x, self.orb_y)
        try:
            self.root.quit()
            self.root.destroy()
        except Exception:
            pass

    def run(self) -> None:
        try:
            self.root.mainloop()
        except KeyboardInterrupt:
            self.shutdown()


def launch_orb_process(expanded: bool = False) -> None:
    """Focuses an existing Floating Pill/Orb or starts a detached windowless instance."""
    if send_orb_ipc_command("SHOW" if expanded else "SHOW"):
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
    app = FloatingOrbApp(start_expanded=start_exp)
    app.run()
