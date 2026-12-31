"""
KIRAHT AI — Slim VoiceOS-Style Top Floating Pill (US-013 / US-014)

Features:
- Compact top-center stadium pill (280x46 px idle -> 540x58 px single-row command bar).
- Never blocks half the screen: single slim row by default, expanding down only when replying.
- Current Screen on-demand Vision (👁️), hardware mic auto-selection (🎙️), & global Alt+Space.
"""

from __future__ import annotations

import asyncio
import ctypes
from ctypes import wintypes
import io
import json
import math
import os
import queue
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
import wave
import webbrowser
import tkinter as tk
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageTk

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGO_PATH = os.path.join(BASE_DIR, "static", "img", "kiraht_ai_logo.png")
ORB_IPC_PORT = 48912
SERVER_URL = os.getenv("KIRAHT_HUD_URL", "http://127.0.0.1:8000").rstrip("/")

BG_DARK = "#060a14"
BG_CARD = "#111927"
BG_REPLY = "#050911"
BORDER_CYAN = "#22d3ee"
TEXT_PRIMARY = "#f1f5f9"
TEXT_MUTED = "#94a3b8"

STATE_COLORS = {
    "idle": "#10b981",
    "listening": "#f43f5e",
    "thinking": "#f59e0b",
    "vision": "#a855f7",
    "done": "#22d3ee",
    "error": "#ef4444",
}

MOD_ALT = 0x0001
MOD_NOREPEAT = 0x4000
VK_SPACE = 0x20
VK_V = 0x56
VK_F6 = 0x75
VK_MENU = 0x12
WM_HOTKEY = 0x0312
HK_ALT_SPACE = 9101
HK_ALT_V = 9102
HK_F6_TOGGLE = 9103

_user32 = ctypes.windll.user32 if sys.platform == "win32" else None
_gdi32 = ctypes.windll.gdi32 if sys.platform == "win32" else None
_kernel32 = ctypes.windll.kernel32 if sys.platform == "win32" else None

_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ensure_dpi_aware() -> None:
    """Enables per-monitor DPI awareness so Tk sizes match physical pixels."""
    if sys.platform != "win32" or not _user32:
        return
    try:
        fn = getattr(_user32, "SetProcessDpiAwarenessContext", None)
        if fn and fn(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            _user32.SetProcessDPIAware()
        except Exception:
            pass


def clamp_orb_position(
    x: int,
    y: int,
    screen_w: int,
    screen_h: int,
    width: int = 280,
    height: int = 46,
) -> Tuple[int, int]:
    """Clamps pill coordinates within visible desktop work area."""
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
    """Computes top-centered clamped coordinates when expanding the pill."""
    center_x = orb_x + orb_w // 2
    px = max(12, min(center_x - popup_w // 2, screen_w - popup_w - 12))
    py = max(8, min(orb_y, screen_h - popup_h - 48))
    return int(px), int(py)


def select_best_pyaudio_input_index(devices: List[Dict[str, Any]]) -> Optional[int]:
    """Picks real hardware mic, skipping Virtual Mic / AudioRelay / Stereo Mix / Sound Mapper."""
    virtual_kw = ("virtual", "audiorelay", "vb-audio", "cable", "voicemeeter", "stereo mix", "pc speaker", "sound mapper", "primary sound")
    preferred_kw = ("microphone array", "realtek", "headset", "usb", "internal")

    real_candidates = []
    for d in devices:
        if int(d.get("maxInputChannels", 0) or 0) <= 0:
            continue
        name_low = str(d.get("name") or "").lower()
        idx = int(d.get("index", -1))
        if idx < 0 or any(vk in name_low for vk in virtual_kw):
            continue
        real_candidates.append((idx, name_low))

    if not real_candidates:
        return None
    for idx, nlow in real_candidates:
        if any(pk in nlow for pk in preferred_kw):
            return idx
    return real_candidates[0][0]


def send_orb_ipc_command(cmd: str = "TOGGLE", timeout: float = 0.35) -> bool:
    """Signals running pill instance via localhost TCP."""
    try:
        with socket.create_connection(("127.0.0.1", ORB_IPC_PORT), timeout=timeout) as sock:
            sock.sendall((cmd.strip() + "\n").encode("utf-8"))
        return True
    except Exception:
        return False


def _force_window_foreground(hwnd: int) -> None:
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


def _apply_exact_round_rgn(hwnd: int, fallback_w: int, fallback_h: int, radius: int) -> None:
    if sys.platform != "win32" or not _user32 or not _gdi32 or not hwnd:
        return
    try:
        rect = wintypes.RECT()
        if _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            pw = max(10, int(rect.right - rect.left))
            ph = max(10, int(rect.bottom - rect.top))
        else:
            pw, ph = int(fallback_w), int(fallback_h)
        hrgn = _gdi32.CreateRoundRectRgn(0, 0, pw + 1, ph + 1, int(radius), int(radius))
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


def _spawn_click_through_highlight(x: int, y: int, label: str = "TARGET") -> None:
    def _worker():
        try:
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
    """
    Obsidian-Glass Dynamic Island ('KIRAHT AI'):
    - Idle capsule: 152x40 physical px (logo + KIRAHT AI + live status dot)
    - Command bar: 520x58 physical px (single sleek rounded row, zero overflow)
    - With reply card: 520x204 physical px (uniform luminous hairline rim)
    """

    IDLE_WIDTH = 160
    IDLE_HEIGHT = 42
    FLUID_WIDTH = 316
    FLUID_HEIGHT = 46
    PEEK_WIDTH = 372
    PEEK_HEIGHT = 54
    CONTEXT_WIDTH = 440
    CONTEXT_HEIGHT = 194
    BAR_WIDTH = 540
    BAR_HEIGHT = 60
    REPLY_HEIGHT = 212

    def __init__(self, start_expanded: bool = False):
        ensure_dpi_aware()
        self.root = tk.Tk()
        self.root.title("KIRAHT Dynamic Island")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg=BG_DARK)

        self.screen_w = int(self.root.winfo_screenwidth() or 1920)
        self.screen_h = int(self.root.winfo_screenheight() or 1200)

        self.is_expanded = False
        self.has_reply = False
        self.island_mode = "idle"  # idle | fluid | peek | context | bar
        self.active_event: Optional[Dict[str, Any]] = None
        self._timer_end_ts: Optional[float] = None
        self._timer_label: str = "Timer"
        self._peek_dismiss_after_id: Optional[str] = None
        self._seen_toast_ids: set = set()
        self._seen_reminder_keys: set = set()
        self.is_busy = False
        self.is_recording = False
        self.state_mode = "idle"
        self.last_reply = ""
        self.last_prompt = ""
        self.idle_sub_id = None
        self.pulse_phase = 0
        self._voice_stop_event = threading.Event()
        self._stop_all = threading.Event()
        self._ui_queue: "queue.Queue[Any]" = queue.Queue()
        self._cur_geom: Tuple[int, int, int] = (self.IDLE_WIDTH, self.IDLE_HEIGHT, self.IDLE_HEIGHT)
        self._morph_after_id: Optional[str] = None
        self._drag_start: Optional[Tuple[int, int]] = None
        self._win_origin: Optional[Tuple[int, int]] = None
        self._was_dragged = False
        self._toggle_lock = threading.Lock()
        self._last_toggle_ts = 0.0
        self.custom_x: Optional[int] = None
        self.custom_y: int = 8
        try:
            from island_notifications import load_island_scale
            self.ui_scale = load_island_scale()
        except Exception:
            self.ui_scale = 1.0
        self._apply_scale_dimensions(self.ui_scale)

        self._build_idle_pill()
        self._build_fluid_cloud()
        self._build_notification_peek()
        self._build_notification_context()
        self._build_command_bar()
        self._build_context_menu()

        self._place_window(self.IDLE_WIDTH, self.IDLE_HEIGHT, self.IDLE_HEIGHT)
        self.root.bind("<Control-k>", self._on_ctrl_k)
        self.root.bind("<Control-K>", self._on_ctrl_k)
        self._start_ipc_server()
        self._start_hotkey_listener()
        self._start_killswitch_monitor()
        self._start_island_monitor()
        self._animate_loop()

        if start_expanded:
            self.root.after(120, lambda: self.set_expanded(True))

    def _load_circular_logo(self, target_size: int) -> Optional[ImageTk.PhotoImage]:
        try:
            if not os.path.exists(LOGO_PATH):
                return None
            img = Image.open(LOGO_PATH).convert("RGBA")
            img = img.resize((target_size, target_size), Image.Resampling.LANCZOS)
            mask = Image.new("L", (target_size, target_size), 0)
            draw = ImageDraw.Draw(mask)
            draw.ellipse((0, 0, target_size - 1, target_size - 1), fill=255)
            circle = Image.new("RGBA", (target_size, target_size), (0, 0, 0, 0))
            circle.paste(img, (0, 0), mask)
            return ImageTk.PhotoImage(circle)
        except Exception:
            return None

    def _render_pill_bg(self, w: int, h: int, color: str, radius: Optional[int] = None) -> ImageTk.PhotoImage:
        """Renders a 3x-supersampled obsidian glass pill/card with a uniform unclipped rim."""
        scale = 3
        sw, sh = w * scale, h * scale
        eff_r = int(radius if radius is not None else h)
        r_px = min((eff_r * scale) // 2, sh // 2 - 4) if eff_r < h else sh // 2 - 4
        im = Image.new("RGB", (sw, sh), (6, 10, 20))
        d = ImageDraw.Draw(im)
        # Inset by 2px*scale so Win32 CreateRoundRectRgn never slices off the bright cyan rim
        pad = 2
        d.rounded_rectangle(
            (pad, pad, sw - pad - 1, sh - pad - 1),
            radius=max(4, r_px - pad),
            fill=(10, 15, 28),
            outline=color,
            width=4,
        )
        d.rounded_rectangle(
            (pad + 5, pad + 5, sw - pad - 6, sh - pad - 6),
            radius=max(4, r_px - pad - 5),
            fill=(9, 14, 26),
            outline=(24, 38, 60),
            width=2,
        )
        im = im.resize((w, h), Image.Resampling.LANCZOS)
        return ImageTk.PhotoImage(im)

    def _build_idle_pill(self) -> None:
        self.idle_frame = tk.Frame(self.root, bg=BG_DARK, bd=0)
        self.idle_frame.pack(fill="both", expand=True)

        self.idle_canvas = tk.Canvas(
            self.idle_frame,
            width=self.IDLE_WIDTH,
            height=self.IDLE_HEIGHT,
            bg=BG_DARK,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.idle_canvas.pack(fill="both", expand=True)

        self.pill_bg_photo = self._render_pill_bg(
            self.IDLE_WIDTH, self.IDLE_HEIGHT, "#22d3ee", radius=self.IDLE_HEIGHT
        )
        self.idle_bg_id = self.idle_canvas.create_image(0, 0, image=self.pill_bg_photo, anchor="nw")

        self.ring_oval = self.idle_canvas.create_oval(
            8, 6, 36, 34, outline="#1e3a5f", width=2, fill="#050911"
        )
        self.ring_arc = self.idle_canvas.create_arc(
            7, 5, 37, 35, start=0, extent=110, style="arc", outline="#22d3ee", width=2
        )
        self.logo_photo = self._load_circular_logo(22)
        if self.logo_photo:
            self.idle_canvas.create_image(22, 20, image=self.logo_photo)
        else:
            self.idle_canvas.create_text(22, 20, text="K", fill="#22d3ee", font=("Segoe UI", -13, "bold"))

        self.idle_canvas.create_text(
            46, self.IDLE_HEIGHT // 2, text="KIRAHT AI", fill="#f8fafc", anchor="w", font=("Segoe UI", -13, "bold")
        )
        # Live pulsing status indicator dot on right end (zero text clutter)
        self.status_dot = self.idle_canvas.create_oval(
            self.IDLE_WIDTH - 24, self.IDLE_HEIGHT // 2 - 4,
            self.IDLE_WIDTH - 16, self.IDLE_HEIGHT // 2 + 4,
            fill=STATE_COLORS["idle"], outline=""
        )

        self.idle_canvas.bind("<ButtonPress-1>", self._on_press)
        self.idle_canvas.bind("<B1-Motion>", self._on_drag)
        self.idle_canvas.bind("<ButtonRelease-1>", self._on_release)
        self.idle_canvas.bind("<Double-Button-1>", self._on_idle_double_click)
        self.idle_canvas.bind("<Button-3>", self._on_right_click)

    def _on_idle_double_click(self, event) -> None:
        """Double-clicking the green status dot closes the Island; elsewhere opens Web HUD."""
        try:
            hit_zone = int(getattr(self, "IDLE_WIDTH", 160)) - 36
            if int(getattr(event, "x", 0)) >= hit_zone:
                self.shutdown()
                return
        except Exception:
            pass
        self._open_full_hud()

    def _build_fluid_cloud(self) -> None:
        """ColorOS 17-inspired Fluid Cloud capsule: live timer or mini media controls + '>' swipe to normal."""
        self.fluid_canvas = tk.Canvas(
            self.root,
            width=self.FLUID_WIDTH,
            height=self.FLUID_HEIGHT,
            bg=BG_DARK,
            highlightthickness=0,
            bd=0,
        )
        self.fluid_bg_photo = self._render_pill_bg(
            self.FLUID_WIDTH, self.FLUID_HEIGHT, "#22d3ee", radius=self.FLUID_HEIGHT
        )
        self.fluid_bg_id = self.fluid_canvas.create_image(0, 0, image=self.fluid_bg_photo, anchor="nw")
        self.fluid_inner = tk.Frame(self.fluid_canvas, bg="#090e1a", bd=0)
        self.fluid_canvas.create_window(
            18, 6, window=self.fluid_inner, anchor="nw",
            width=self.FLUID_WIDTH - 36, height=self.FLUID_HEIGHT - 12
        )

        self.fluid_icon_lbl = tk.Label(
            self.fluid_inner, text="🎵", bg="#090e1a", fg="#22d3ee", font=("Segoe UI", 11)
        )
        self.fluid_icon_lbl.pack(side="left", padx=(2, 4))

        self.fluid_text_lbl = tk.Label(
            self.fluid_inner, text="Media", bg="#090e1a", fg="#f8fafc",
            font=("Segoe UI", 9, "bold"), anchor="w"
        )
        self.fluid_text_lbl.pack(side="left", fill="x", expand=True)

        # Compact media control strip (shown when no timer or alongside timer stop)
        self.fluid_media_frame = tk.Frame(self.fluid_inner, bg="#090e1a")
        self.fluid_media_frame.pack(side="left", padx=(2, 2))
        for sym, vk in (("⏮", 0xB1), ("⏯", 0xB3), ("⏭", 0xB0)):
            tk.Button(
                self.fluid_media_frame, text=sym, bg="#131e33", fg="#e2e8f0",
                activebackground="#22d3ee", activeforeground="#041016",
                relief="flat", bd=0, font=("Segoe UI", 9),
                width=2, pady=1, cursor="hand2",
                command=lambda code=vk: self._send_media_key(code)
            ).pack(side="left", padx=1)

        self.fluid_stop_timer_btn = tk.Button(
            self.fluid_inner, text="■", bg="#4c0f24", fg="#fb7185",
            activebackground="#be123c", activeforeground="#ffffff",
            relief="flat", bd=0, font=("Segoe UI", 9, "bold"),
            width=2, pady=1, cursor="hand2", command=self.stop_fluid_timer
        )

        # Right-edge '>' swipe button -> collapses cleanly back to Normal KIRAHT AI pill
        tk.Button(
            self.fluid_inner, text="›", bg="#111927", fg="#22d3ee",
            activebackground="#1e293b", activeforeground="#ffffff",
            relief="flat", bd=0, font=("Segoe UI", 12, "bold"),
            width=2, pady=0, cursor="hand2", command=self.collapse_to_idle
        ).pack(side="right", padx=(4, 0))

        self.fluid_canvas.bind("<Button-3>", self._on_right_click)

    def _build_notification_peek(self) -> None:
        self.peek_canvas = tk.Canvas(
            self.root,
            width=self.PEEK_WIDTH,
            height=self.PEEK_HEIGHT,
            bg=BG_DARK,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.peek_bg_photo = self._render_pill_bg(
            self.PEEK_WIDTH, self.PEEK_HEIGHT, "#22d3ee", radius=self.PEEK_HEIGHT
        )
        self.peek_bg_id = self.peek_canvas.create_image(0, 0, image=self.peek_bg_photo, anchor="nw")
        self.peek_icon_id = self.peek_canvas.create_text(
            26, self.PEEK_HEIGHT // 2, text="💬", fill="#ffffff", font=("Segoe UI", -16)
        )
        self.peek_title_id = self.peek_canvas.create_text(
            48, 19, text="", fill="#f8fafc", anchor="w", font=("Segoe UI", -12, "bold")
        )
        self.peek_msg_id = self.peek_canvas.create_text(
            48, 36, text="", fill="#94a3b8", anchor="w", font=("Segoe UI", -11)
        )
        # Right-edge '>' swipe button positioned cleanly inside the curved pill rim
        peek_swipe_btn = tk.Button(
            self.peek_canvas, text="›", bg="#111927", fg="#22d3ee",
            activebackground="#1e293b", activeforeground="#ffffff",
            relief="flat", bd=0, font=("Segoe UI", -15, "bold"),
            width=2, pady=1, cursor="hand2", command=self.dismiss_island_event
        )
        self.peek_canvas.create_window(
            self.PEEK_WIDTH - 20, self.PEEK_HEIGHT // 2, window=peek_swipe_btn, anchor="e"
        )
        self.peek_canvas.bind("<Button-1>", lambda _e: self._expand_active_event_context())
        self.peek_canvas.bind("<Button-3>", self._on_right_click)

    def _build_notification_context(self) -> None:
        self.ctx_canvas = tk.Canvas(
            self.root,
            width=self.CONTEXT_WIDTH,
            height=self.CONTEXT_HEIGHT,
            bg=BG_DARK,
            highlightthickness=0,
            bd=0,
        )
        self.ctx_bg_photo = self._render_pill_bg(
            self.CONTEXT_WIDTH, self.CONTEXT_HEIGHT, "#22d3ee", radius=28
        )
        self.ctx_bg_id = self.ctx_canvas.create_image(0, 0, image=self.ctx_bg_photo, anchor="nw")
        self.ctx_inner = tk.Frame(self.ctx_canvas, bg="#090e1a", bd=0)
        self.ctx_canvas.create_window(
            20, 12, window=self.ctx_inner, anchor="nw",
            width=self.CONTEXT_WIDTH - 40, height=self.CONTEXT_HEIGHT - 24
        )

        hdr = tk.Frame(self.ctx_inner, bg="#090e1a")
        hdr.pack(side="top", fill="x")
        self.ctx_header_lbl = tk.Label(
            hdr, text="💬 WhatsApp • Sender", bg="#090e1a", fg="#22d3ee",
            font=("Segoe UI", 10, "bold"), anchor="w"
        )
        self.ctx_header_lbl.pack(side="left", fill="x", expand=True)
        tk.Button(
            hdr, text="✕", bg="#131c2e", fg="#94a3b8",
            activebackground="#4c0f24", activeforeground="#fb7185",
            relief="flat", bd=0, font=("Segoe UI", 9, "bold"),
            width=3, pady=2, cursor="hand2", command=self.dismiss_island_event
        ).pack(side="right")

        # Pack bottom action/reply rows FIRST so they are NEVER pushed off-screen
        self.ctx_reply_row = tk.Frame(self.ctx_inner, bg="#090e1a")
        self.ctx_reply_var = tk.StringVar()
        reply_wrap = tk.Frame(self.ctx_reply_row, bg="#1e293b", padx=1, pady=1)
        reply_wrap.pack(side="left", fill="x", expand=True)
        self.ctx_reply_entry = tk.Entry(
            reply_wrap, textvariable=self.ctx_reply_var,
            bg=BG_CARD, fg="#f8fafc", insertbackground=BORDER_CYAN,
            relief="flat", bd=5, font=("Segoe UI", 9)
        )
        self.ctx_reply_entry.pack(fill="x", expand=True)
        self.ctx_reply_entry.bind("<Return>", lambda _e: self._send_island_reply_async())
        self.ctx_reply_entry.bind("<Escape>", lambda _e: self.dismiss_island_event())
        tk.Button(
            self.ctx_reply_row, text="Send ➔", bg="#06b6d4", fg="#041016",
            activebackground="#67e8f9", relief="flat", bd=0,
            font=("Segoe UI", 9, "bold"), padx=12, pady=5, cursor="hand2",
            command=self._send_island_reply_async
        ).pack(side="left", padx=(6, 0))

        self.ctx_actions_row = tk.Frame(self.ctx_inner, bg="#090e1a")
        self.ctx_taskmgr_btn = tk.Button(
            self.ctx_actions_row, text="🛠️ Task Manager", bg="#3b2608", fg="#fde68a",
            activebackground="#593a0c", activeforeground="#ffffff",
            relief="flat", bd=0, font=("Segoe UI", 9, "bold"),
            padx=10, pady=4, cursor="hand2", command=self._open_task_manager
        )
        self.ctx_hud_btn = tk.Button(
            self.ctx_actions_row, text="🌐 Open Web HUD", bg="#131e33", fg="#38bdf8",
            relief="flat", bd=0, font=("Segoe UI", 9, "bold"),
            padx=10, pady=4, cursor="hand2", command=self._open_full_hud
        )
        self.ctx_hud_btn.pack(side="left", padx=(0, 6))
        tk.Button(
            self.ctx_actions_row, text="Dismiss", bg="#131c2e", fg="#94a3b8",
            relief="flat", bd=0, font=("Segoe UI", 9, "bold"),
            padx=10, pady=4, cursor="hand2", command=self.dismiss_island_event
        ).pack(side="right")

        msg_wrap = tk.Frame(self.ctx_inner, bg="#1e293b", padx=1, pady=1)
        msg_wrap.pack(side="top", fill="both", expand=True, pady=(8, 8))
        self.ctx_msg_text = tk.Text(
            msg_wrap, bg=BG_REPLY, fg=TEXT_PRIMARY, wrap="word",
            relief="flat", bd=6, font=("Segoe UI", 9), height=3
        )
        self.ctx_msg_text.pack(fill="both", expand=True)

    def _build_command_bar(self) -> None:
        self.drawer_outer = tk.Canvas(
            self.root,
            width=self.BAR_WIDTH,
            height=self.BAR_HEIGHT,
            bg=BG_DARK,
            highlightthickness=0,
            bd=0,
        )
        self.bar_bg_photo = self._render_pill_bg(
            self.BAR_WIDTH, self.BAR_HEIGHT, BORDER_CYAN, radius=self.BAR_HEIGHT
        )
        self.reply_bg_photo = self._render_pill_bg(
            self.BAR_WIDTH, self.REPLY_HEIGHT, BORDER_CYAN, radius=28
        )
        self.drawer_bg_id = self.drawer_outer.create_image(0, 0, image=self.bar_bg_photo, anchor="nw")

        # Inner content sits comfortably inside the antialiased obsidian pill rim
        self.drawer_frame = tk.Frame(self.drawer_outer, bg="#090e1a", bd=0)
        self.drawer_win_id = self.drawer_outer.create_window(
            24, 9, window=self.drawer_frame, anchor="nw", width=self.BAR_WIDTH - 48, height=self.BAR_HEIGHT - 18
        )

        # Single sleek Raycast / Dynamic Island command row
        inp_row = tk.Frame(self.drawer_frame, bg="#090e1a")
        inp_row.pack(fill="both", expand=True)

        self.drawer_logo_photo = self._load_circular_logo(28)
        logo_img = self.drawer_logo_photo or self.logo_photo
        if logo_img:
            self.drawer_logo_lbl = tk.Label(inp_row, image=logo_img, bg="#090e1a", cursor="hand2")
        else:
            self.drawer_logo_lbl = tk.Label(
                inp_row, text="K", bg="#090e1a", fg=BORDER_CYAN, font=("Segoe UI", 11, "bold"), cursor="hand2"
            )
        self.drawer_logo_lbl.pack(side="left", padx=(2, 10))
        self.drawer_logo_lbl.bind("<ButtonPress-1>", self._on_press)
        self.drawer_logo_lbl.bind("<B1-Motion>", self._on_drag)
        self.drawer_logo_lbl.bind("<ButtonRelease-1>", self._on_drawer_header_release)
        self.drawer_logo_lbl.bind("<Double-Button-1>", lambda _e: self._open_full_hud())
        self.drawer_logo_lbl.bind("<Button-3>", self._on_right_click)

        entry_wrap = tk.Frame(inp_row, bg="#1e293b", padx=1, pady=1)
        entry_wrap.pack(side="left", fill="x", expand=True)
        self.prompt_var = tk.StringVar()
        self.entry = tk.Entry(
            entry_wrap, textvariable=self.prompt_var,
            bg=BG_CARD, fg="#f8fafc", insertbackground=BORDER_CYAN,
            relief="flat", bd=5, font=("Segoe UI", 10)
        )
        self.entry.pack(fill="x", expand=True)
        self.entry.bind("<Return>", lambda _e: self._submit_prompt_async(self.prompt_var.get(), from_voice=False))
        self.entry.bind("<Escape>", lambda _e: self.set_expanded(False))

        self.vision_btn = tk.Button(
            inp_row, text="🎯", bg="#17142e", fg="#22d3ee",
            activebackground="#272052", activeforeground="#ffffff",
            relief="flat", bd=0, font=("Segoe UI Emoji", -15),
            width=3, pady=3, cursor="hand2",
            command=self._launch_circle_search
        )
        self.vision_btn.pack(side="left", padx=(8, 4))

        self.mic_btn = tk.Button(
            inp_row, text="🎙", bg="#131e33", fg="#e2e8f0",
            activebackground="#be123c", activeforeground="#ffffff",
            relief="flat", bd=0, font=("Segoe UI Emoji", -15),
            width=3, pady=3, cursor="hand2",
            command=self._toggle_voice_capture
        )
        self.mic_btn.pack(side="left", padx=(0, 4))

        self.send_btn = tk.Button(
            inp_row, text="➔", bg="#06b6d4", fg="#041016",
            activebackground="#67e8f9", activeforeground="#041016",
            relief="flat", bd=0, font=("Segoe UI", -15, "bold"),
            width=3, pady=3, cursor="hand2",
            command=lambda: self._submit_prompt_async(self.prompt_var.get(), from_voice=False)
        )
        self.send_btn.pack(side="left", padx=(0, 4))

        tk.Button(
            inp_row, text="✕", bg="#131c2e", fg="#64748b",
            activebackground="#4c0f24", activeforeground="#fb7185",
            relief="flat", bd=0, font=("Segoe UI", -14, "bold"),
            width=3, pady=4, cursor="hand2", command=lambda: self.set_expanded(False)
        ).pack(side="left")

        # Recessed modern scrollable reply well (hidden until a reply arrives)
        self.reply_box = tk.Frame(self.drawer_frame, bg="#1e293b", padx=1, pady=1)
        reply_scroll = tk.Scrollbar(self.reply_box, orient="vertical", bg=BG_CARD, troughcolor=BG_REPLY, relief="flat")
        self.reply_text_widget = tk.Text(
            self.reply_box, bg=BG_REPLY, fg=TEXT_PRIMARY, wrap="word",
            relief="flat", bd=6, font=("Segoe UI", 9), height=6,
            yscrollcommand=reply_scroll.set
        )
        reply_scroll.config(command=self.reply_text_widget.yview)
        self.reply_text_widget.tag_configure("q_tag", foreground="#38bdf8", font=("Segoe UI", 9, "bold"))
        self.reply_text_widget.tag_configure("a_tag", foreground=TEXT_PRIMARY, font=("Segoe UI", 9))
        self.reply_text_widget.pack(side="left", fill="both", expand=True)
        reply_scroll.pack(side="right", fill="y")

    def _build_context_menu(self) -> None:
        self.menu = tk.Menu(
            self.root, tearoff=0, bg=BG_DARK, fg=TEXT_PRIMARY,
            activebackground="#123066", activeforeground=BORDER_CYAN
        )
        self.menu.add_command(label="⚡ Command Bar (Alt+Space)", command=lambda: self.set_expanded(not self.is_expanded))
        self.menu.add_command(label="🎯 Circle / Screen Search (Ctrl+Shift+C)", command=self._launch_circle_search)
        self.menu.add_command(label="🎙️ Voice Command (Alt+V)", command=self._start_voice_from_menu)
        self.menu.add_command(label="🎵 Fluid Cloud (Media / Timer)", command=self.show_fluid_cloud)
        self.menu.add_command(label="🧠 AI Mind Space (Memory)", command=self._peek_mind_space)
        self.menu.add_command(label="📊 Live RAM / CPU Peek", command=self._peek_system_health)
        self.menu.add_command(label="🛡️ Check Clipboard Link", command=self._peek_clipboard_link_safety)
        self.menu.add_command(label="🔔 Test Notification Peek", command=self._peek_demo_notification)
        self.menu.add_command(label="🌐 Open Full Web HUD", command=self._open_full_hud)
        self.size_menu = tk.Menu(
            self.menu, tearoff=0, bg=BG_DARK, fg=TEXT_PRIMARY,
            activebackground="#123066", activeforeground=BORDER_CYAN
        )
        for lbl, mult in (("Compact (0.85×)", 0.85), ("Normal (1.0×)", 1.0), ("Large (1.2×)", 1.2), ("Extra Large (1.35×)", 1.35)):
            self.size_menu.add_command(label=lbl, command=lambda m=mult: self.set_island_scale(m))
        self.menu.add_cascade(label="📐 Resize Island", menu=self.size_menu)
        self.menu.add_separator()
        self.menu.add_command(label="🔄 Reset Top-Center Position", command=self._reset_center_pos)
        self.menu.add_command(label="✖ Quit Floating Pill", command=self.shutdown)

    def _show_reply_tray(self, text: str, query: Optional[str] = None) -> None:
        self.has_reply = True
        if query is not None:
            self.last_prompt = query.strip()
        self.reply_text_widget.config(state="normal")
        self.reply_text_widget.delete("1.0", "end")
        if self.last_prompt:
            self.reply_text_widget.insert("end", f"You: {self.last_prompt}\n", ("q_tag",))
        self.reply_text_widget.insert("end", text, ("a_tag",))
        self.reply_text_widget.config(state="disabled")
        self.reply_box.pack(fill="both", expand=True, pady=(6, 0))
        if self.is_expanded:
            self.drawer_outer.config(width=self.BAR_WIDTH, height=self.REPLY_HEIGHT)
            self.drawer_outer.itemconfig(self.drawer_bg_id, image=self.reply_bg_photo)
            self.drawer_outer.coords(self.drawer_win_id, 20, 12)
            self.drawer_outer.itemconfig(self.drawer_win_id, width=self.BAR_WIDTH - 40, height=self.REPLY_HEIGHT - 24)
            self._place_window(self.BAR_WIDTH, self.REPLY_HEIGHT, 28)

    def _hide_reply_tray(self) -> None:
        self.has_reply = False
        self.reply_box.pack_forget()
        self.drawer_outer.config(width=self.BAR_WIDTH, height=self.BAR_HEIGHT)
        self.drawer_outer.itemconfig(self.drawer_bg_id, image=self.bar_bg_photo)
        self.drawer_outer.coords(self.drawer_win_id, 24, 9)
        self.drawer_outer.itemconfig(self.drawer_win_id, width=self.BAR_WIDTH - 48, height=self.BAR_HEIGHT - 18)

    def _apply_scale_dimensions(self, scale: float) -> None:
        s = max(0.8, min(1.4, float(scale)))
        self.ui_scale = s
        self.IDLE_WIDTH = int(round(160 * s))
        self.IDLE_HEIGHT = int(round(42 * s))
        self.FLUID_WIDTH = int(round(316 * s))
        self.FLUID_HEIGHT = int(round(46 * s))
        self.PEEK_WIDTH = int(round(372 * s))
        self.PEEK_HEIGHT = int(round(54 * s))
        self.CONTEXT_WIDTH = int(round(440 * s))
        self.CONTEXT_HEIGHT = int(round(194 * s))
        self.BAR_WIDTH = int(round(540 * s))
        self.BAR_HEIGHT = int(round(60 * s))
        self.REPLY_HEIGHT = int(round(212 * s))

    def set_island_scale(self, scale: float) -> None:
        """Resizes the Dynamic Island across all modes & persists choice to island_config.json."""
        try:
            from island_notifications import save_island_scale
            saved = save_island_scale(scale)
        except Exception:
            saved = max(0.8, min(1.4, float(scale)))
        self._apply_scale_dimensions(saved)

        # Re-render pill backgrounds at new exact dimensions
        try:
            self.pill_bg_photo = self._render_pill_bg(self.IDLE_WIDTH, self.IDLE_HEIGHT, "#22d3ee", radius=self.IDLE_HEIGHT)
            self.idle_canvas.config(width=self.IDLE_WIDTH, height=self.IDLE_HEIGHT)
            self.idle_canvas.itemconfig(self.idle_bg_id, image=self.pill_bg_photo)
            self.idle_canvas.coords(self.status_dot, self.IDLE_WIDTH - 22, self.IDLE_HEIGHT // 2 - 4, self.IDLE_WIDTH - 14, self.IDLE_HEIGHT // 2 + 4)

            self.fluid_bg_photo = self._render_pill_bg(self.FLUID_WIDTH, self.FLUID_HEIGHT, "#22d3ee", radius=self.FLUID_HEIGHT)
            self.fluid_canvas.config(width=self.FLUID_WIDTH, height=self.FLUID_HEIGHT)
            self.fluid_canvas.itemconfig(self.fluid_bg_id, image=self.fluid_bg_photo)

            self.bar_bg_photo = self._render_pill_bg(self.BAR_WIDTH, self.BAR_HEIGHT, BORDER_CYAN, radius=self.BAR_HEIGHT)
            self.reply_bg_photo = self._render_pill_bg(self.BAR_WIDTH, self.REPLY_HEIGHT, BORDER_CYAN, radius=28)
            self.drawer_outer.config(width=self.BAR_WIDTH, height=self.REPLY_HEIGHT if self.has_reply else self.BAR_HEIGHT)
            self.drawer_outer.itemconfig(self.drawer_bg_id, image=self.reply_bg_photo if self.has_reply else self.bar_bg_photo)
            self.drawer_outer.itemconfig(
                self.drawer_win_id,
                width=self.BAR_WIDTH - (32 if self.has_reply else 40),
                height=(self.REPLY_HEIGHT - 20) if self.has_reply else (self.BAR_HEIGHT - 16),
            )
        except Exception:
            pass

        # Apply immediately to whichever view is active
        if self.is_expanded:
            self._place_window(
                self.BAR_WIDTH,
                self.REPLY_HEIGHT if self.has_reply else self.BAR_HEIGHT,
                28 if self.has_reply else self.BAR_HEIGHT,
                animate=True,
            )
        elif self.island_mode == "fluid":
            self._place_window(self.FLUID_WIDTH, self.FLUID_HEIGHT, self.FLUID_HEIGHT, animate=True)
        else:
            self._place_window(self.IDLE_WIDTH, self.IDLE_HEIGHT, self.IDLE_HEIGHT, animate=True)

    def _apply_geom_now(self, w: int, h: int, radius: int) -> None:
        if self.custom_x is not None:
            x, y = clamp_orb_position(self.custom_x, self.custom_y, self.screen_w, self.screen_h, w, h)
        else:
            x = max(12, (self.screen_w - w) // 2)
            y = 8
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.root.update_idletasks()
        _apply_exact_round_rgn(self.root.winfo_id(), w, h, radius)
        self._cur_geom = (w, h, radius)

    def _place_window(self, w: int, h: int, radius: int, animate: bool = False) -> None:
        if self._morph_after_id:
            try:
                self.root.after_cancel(self._morph_after_id)
            except Exception:
                pass
            self._morph_after_id = None

        sw, sh, sr = self._cur_geom
        if not animate or (sw == w and sh == h and sr == radius):
            self._apply_geom_now(w, h, radius)
            self.root.attributes("-topmost", True)
            self.root.lift()
            return

        steps = 4
        def _step(idx: int) -> None:
            if self._stop_all.is_set():
                return
            t = idx / float(steps)
            ease = 1.0 - (1.0 - t) ** 2
            cw = int(round(sw + (w - sw) * ease))
            ch = int(round(sh + (h - sh) * ease))
            cr = int(round(sr + (radius - sr) * ease))
            self._apply_geom_now(cw, ch, cr)
            if idx < steps:
                self._morph_after_id = self.root.after(16, lambda: _step(idx + 1))
            else:
                self._morph_after_id = None
                self.root.attributes("-topmost", True)
                self.root.lift()

        _step(1)

    def _reset_center_pos(self) -> None:
        self.custom_x = None
        self.custom_y = 8
        if self.is_expanded:
            self._place_window(
                self.BAR_WIDTH,
                self.REPLY_HEIGHT if self.has_reply else self.BAR_HEIGHT,
                28 if self.has_reply else self.BAR_HEIGHT,
            )
        else:
            self._place_window(self.IDLE_WIDTH, self.IDLE_HEIGHT, self.IDLE_HEIGHT)

    def _on_press(self, event) -> None:
        self._drag_start = (event.x_root, event.y_root)
        self._win_origin = (self.root.winfo_x(), self.root.winfo_y())
        self._was_dragged = False

    def _on_drag(self, event) -> None:
        if not self._drag_start or not self._win_origin:
            return
        dx = event.x_root - self._drag_start[0]
        dy = event.y_root - self._drag_start[1]
        if abs(dx) > 6 or abs(dy) > 6:
            self._was_dragged = True
        w = self.BAR_WIDTH if self.is_expanded else self.IDLE_WIDTH
        h = (self.REPLY_HEIGHT if self.has_reply else self.BAR_HEIGHT) if self.is_expanded else self.IDLE_HEIGHT
        nx, ny = clamp_orb_position(self._win_origin[0] + dx, self._win_origin[1] + dy, self.screen_w, self.screen_h, w, h)
        self.custom_x, self.custom_y = nx, ny
        self.root.geometry(f"{w}x{h}+{nx}+{ny}")

    def _on_release(self, _event) -> None:
        if not self._was_dragged:
            self.set_expanded(not self.is_expanded)
        self._drag_start = None
        self._win_origin = None

    def _on_drawer_header_release(self, _event) -> None:
        self._drag_start = None
        self._win_origin = None

    def _on_right_click(self, event) -> None:
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def _on_ctrl_k(self, _event=None) -> str:
        if not self.is_expanded:
            self.set_expanded(True)
        else:
            self.entry.focus_force()
        self.entry.selection_range(0, "end")
        self.entry.icursor("end")
        return "break"

    def request_toggle(self) -> bool:
        """Debounced single-toggle gate preventing multi-listener open/close flicker."""
        now = time.monotonic()
        with self._toggle_lock:
            if (now - self._last_toggle_ts) < 0.22:
                return False
            self._last_toggle_ts = now
        self.set_expanded(not self.is_expanded)
        return True

    def _cancel_peek_timer(self) -> None:
        if self._peek_dismiss_after_id:
            try:
                self.root.after_cancel(self._peek_dismiss_after_id)
            except Exception:
                pass
            self._peek_dismiss_after_id = None

    def _hide_all_island_views(self) -> None:
        self.idle_frame.pack_forget()
        self.fluid_canvas.pack_forget()
        self.peek_canvas.pack_forget()
        self.ctx_canvas.pack_forget()
        self.drawer_outer.pack_forget()

    def _send_media_key(self, vk: int) -> None:
        if sys.platform != "win32" or not _user32:
            return
        try:
            _user32.keybd_event(vk, 0, 0, 0)
            time.sleep(0.03)
            _user32.keybd_event(vk, 0, 2, 0)
        except Exception:
            pass

    def start_fluid_timer(self, seconds: int, label: str = "Timer") -> None:
        secs = max(1, int(seconds))
        self._timer_end_ts = time.time() + secs
        self._timer_label = (label or "Timer")[:14]
        self.show_fluid_cloud()

    def stop_fluid_timer(self) -> None:
        self._timer_end_ts = None
        self.collapse_to_idle()

    def show_fluid_cloud(self) -> None:
        """Switches Island into Fluid Cloud mode (live timer countdown or mini media bar) with '>' swipe back."""
        self._cancel_peek_timer()
        self.is_expanded = False
        self.island_mode = "fluid"
        self.fluid_media_frame.pack_forget()
        self.fluid_stop_timer_btn.pack_forget()
        if self._timer_end_ts and self._timer_end_ts > time.time():
            rem = int(self._timer_end_ts - time.time())
            mm, ss = divmod(rem, 60)
            self.fluid_icon_lbl.config(text="⏱", fg="#fbbf24")
            self.fluid_text_lbl.config(text=f"{mm:02d}:{ss:02d} {self._timer_label[:8]}")
            self.fluid_stop_timer_btn.pack(side="left", padx=(2, 2))
        else:
            self.fluid_icon_lbl.config(text="🎵", fg="#22d3ee")
            self.fluid_text_lbl.config(text="Media")
            self.fluid_media_frame.pack(side="left", padx=(2, 2))
            self._refresh_fluid_media_title_async()

        self._hide_all_island_views()
        self.fluid_canvas.pack(fill="both", expand=True)
        self._place_window(self.FLUID_WIDTH, self.FLUID_HEIGHT, self.FLUID_HEIGHT)

    def _refresh_fluid_media_title_async(self) -> None:
        """Fetches live playing media title via WinRT without blocking the Tk UI loop."""
        def _worker():
            try:
                from island_notifications import fetch_now_playing_media
                info = fetch_now_playing_media()
                if not info or not info.get("title"):
                    return
                label = info["title"]
                if info.get("artist"):
                    label = f"{label} — {info['artist']}"
                short = (label[:18] + "…") if len(label) > 19 else label

                def _apply():
                    if self.island_mode == "fluid" and not (self._timer_end_ts and self._timer_end_ts > time.time()):
                        self.fluid_text_lbl.config(text=short)

                if not self._stop_all.is_set():
                    try:
                        self.root.after(0, _apply)
                    except RuntimeError:
                        pass
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def collapse_to_idle(self) -> None:
        """Swipes cleanly back to the normal compact KIRAHT AI pill."""
        self._cancel_peek_timer()
        self.is_expanded = False
        self.active_event = None
        self.island_mode = "idle"
        self._hide_all_island_views()
        self.idle_frame.pack(fill="both", expand=True)
        self._place_window(self.IDLE_WIDTH, self.IDLE_HEIGHT, self.IDLE_HEIGHT)

    def _peek_mind_space(self) -> None:
        try:
            from mind_space import list_mind_space
            summary = list_mind_space(limit=6)
        except Exception as exc:
            summary = f"Mind Space unavailable: {exc}"
        ev = {
            "id": int(time.time()),
            "kind": "mind_space",
            "app": "AI Mind Space",
            "sender": "Continuous Memory",
            "message": f"{summary}\n\nTip: Type 'remember ...' in the command bar to save facts/events.",
            "icon": "🧠",
            "color": "#a855f7",
            "can_reply": False,
        }
        if self.is_expanded:
            self.set_expanded(False)
        self.show_island_event(ev, auto_expand_context=True)

    def show_island_event(self, event: Dict[str, Any], auto_expand_context: bool = False) -> None:
        """Displays a phone-style Dynamic Island notification/alert/reminder peek."""
        if self.is_expanded:
            # Never steal focus while user is actively typing/recording in command bar
            return
        self._cancel_peek_timer()
        self.active_event = dict(event)
        icon = str(event.get("icon") or "🔔")
        sender = str(event.get("sender") or event.get("app") or "Alert")
        msg = str(event.get("message") or "").replace("\n", " ")
        color = str(event.get("color") or "#22d3ee")

        self.peek_bg_photo = self._render_pill_bg(
            self.PEEK_WIDTH, self.PEEK_HEIGHT, color, radius=self.PEEK_HEIGHT
        )
        self.peek_canvas.itemconfig(self.peek_bg_id, image=self.peek_bg_photo)
        self.peek_canvas.itemconfig(self.peek_icon_id, text=icon)
        self.peek_canvas.itemconfig(self.peek_title_id, text=sender[:34])
        self.peek_canvas.itemconfig(self.peek_msg_id, text=msg[:44])

        if auto_expand_context:
            self._expand_active_event_context()
            return

        self.island_mode = "peek"
        self._hide_all_island_views()
        self.peek_canvas.pack(fill="both", expand=True)
        self._place_window(self.PEEK_WIDTH, self.PEEK_HEIGHT, self.PEEK_HEIGHT)
        self._peek_dismiss_after_id = self.root.after(8000, self.dismiss_island_event)

    def _expand_active_event_context(self) -> None:
        ev = self.active_event
        if not ev:
            return
        self._cancel_peek_timer()
        self.island_mode = "context"
        icon = str(ev.get("icon") or "🔔")
        app_name = str(ev.get("app") or "Notification")
        sender = str(ev.get("sender") or app_name)
        msg = str(ev.get("message") or "")
        color = str(ev.get("color") or "#22d3ee")

        self.ctx_bg_photo = self._render_pill_bg(
            self.CONTEXT_WIDTH, self.CONTEXT_HEIGHT, color, radius=28
        )
        self.ctx_canvas.itemconfig(self.ctx_bg_id, image=self.ctx_bg_photo)
        self.ctx_header_lbl.config(text=f"{icon} {app_name} • {sender[:26]}", fg=color)
        self.ctx_msg_text.config(state="normal")
        self.ctx_msg_text.delete("1.0", "end")
        self.ctx_msg_text.insert("1.0", msg)
        self.ctx_msg_text.config(state="disabled")

        self.ctx_reply_row.pack_forget()
        self.ctx_actions_row.pack_forget()
        self.ctx_taskmgr_btn.pack_forget()
        if ev.get("can_reply"):
            self.ctx_reply_var.set("")
            self.ctx_reply_row.pack(side="bottom", fill="x", pady=(0, 2))
            self.root.after(40, self.ctx_reply_entry.focus_force)
        else:
            if ev.get("kind") == "alert":
                self.ctx_taskmgr_btn.pack(side="left", padx=(0, 6), before=self.ctx_hud_btn)
            self.ctx_actions_row.pack(side="bottom", fill="x", pady=(0, 2))

        self._hide_all_island_views()
        self.ctx_canvas.pack(fill="both", expand=True)
        self._place_window(self.CONTEXT_WIDTH, self.CONTEXT_HEIGHT, 28)

    def dismiss_island_event(self) -> None:
        self._cancel_peek_timer()
        self.active_event = None
        if not self.is_expanded:
            self.island_mode = "idle"
            self._hide_all_island_views()
            self.idle_frame.pack(fill="both", expand=True)
            self._place_window(self.IDLE_WIDTH, self.IDLE_HEIGHT, self.IDLE_HEIGHT)

    def _send_island_reply_async(self) -> None:
        ev = self.active_event
        txt = self.ctx_reply_var.get().strip()
        if not ev or not txt:
            return
        app_name = str(ev.get("app") or "WhatsApp")
        sender = str(ev.get("sender") or "")
        self.ctx_reply_var.set("")
        self.ctx_msg_text.config(state="normal")
        self.ctx_msg_text.insert("end", f"\n\nYou: {txt} (sending...)")
        self.ctx_msg_text.config(state="disabled")

        def _worker():
            try:
                from island_notifications import dispatch_inline_reply
                ok, status_msg = dispatch_inline_reply(app_name, sender, txt)
            except Exception as exc:
                ok, status_msg = False, str(exc)

            def _done():
                self.ctx_msg_text.config(state="normal")
                self.ctx_msg_text.delete("1.0", "end")
                self.ctx_msg_text.insert("1.0", f"{'✅' if ok else '⚠️'} {status_msg}")
                self.ctx_msg_text.config(state="disabled")
                self._peek_dismiss_after_id = self.root.after(2600, self.dismiss_island_event)

            if not self._stop_all.is_set():
                try:
                    self.root.after(0, _done)
                except RuntimeError:
                    pass

        threading.Thread(target=_worker, daemon=True).start()

    def _peek_system_health(self) -> None:
        try:
            from island_notifications import get_system_health_snapshot
            snap = get_system_health_snapshot()
            temp_txt = f" • Temp {snap['temp_c']:.0f}°C" if snap.get("temp_c") is not None else ""
            ram = snap["ram_pct"]
            color = "#f43f5e" if ram >= 90 else ("#f59e0b" if ram >= 80 else "#10b981")
            ev = {
                "id": int(time.time()),
                "kind": "alert",
                "app": "System Health",
                "sender": f"RAM {ram:.0f}% • CPU {snap['cpu_pct']:.0f}%",
                "message": f"Live laptop metrics:\n• RAM Usage: {ram:.1f}%\n• CPU Load: {snap['cpu_pct']:.1f}%{temp_txt}",
                "icon": "📊",
                "color": color,
                "can_reply": False,
            }
            if self.is_expanded:
                self.set_expanded(False)
            self.show_island_event(ev, auto_expand_context=True)
        except Exception:
            pass

    def _peek_demo_notification(self) -> None:
        ev = {
            "id": int(time.time()),
            "kind": "notification",
            "app": "WhatsApp",
            "sender": "Demo Contact",
            "message": "Dynamic Island preview! Tap Reply below to test inline messaging without opening WhatsApp.",
            "icon": "💬",
            "color": "#22c55e",
            "can_reply": True,
        }
        if self.is_expanded:
            self.set_expanded(False)
        self.show_island_event(ev, auto_expand_context=False)

    def _peek_clipboard_link_safety(self) -> None:
        try:
            from island_notifications import check_url_safety
            clip_txt = ""
            try:
                clip_txt = str(self.root.clipboard_get() or "")
            except Exception:
                clip_txt = ""
            res = check_url_safety(clip_txt)
            if res:
                ev = {
                    "id": int(time.time()),
                    "kind": "alert",
                    "app": "AI Security Guard",
                    "sender": "Suspicious Link Detected",
                    "message": f"{res['warning']}\nReason: {res['reason']}\nURL: {res['url'][:120]}",
                    "icon": "🛡️",
                    "color": "#f59e0b",
                    "can_reply": False,
                }
            else:
                ev = {
                    "id": int(time.time()),
                    "kind": "notification",
                    "app": "AI Security Guard",
                    "sender": "Clipboard Link Check",
                    "message": "No suspicious links detected in your clipboard.",
                    "icon": "✅",
                    "color": "#10b981",
                    "can_reply": False,
                }
            if self.is_expanded:
                self.set_expanded(False)
            self.show_island_event(ev, auto_expand_context=True)
        except Exception:
            pass

    def _start_island_monitor(self) -> None:
        """Background watcher for WhatsApp/Instagram toasts, high RAM/CPU/Temp, and reminders."""
        def _worker():
            try:
                from island_notifications import (
                    fetch_windows_toast_notifications,
                    filter_allowed_notifications,
                    load_allowed_apps,
                    get_system_health_snapshot,
                    check_due_island_reminder,
                    IslandAlertTracker,
                )
            except Exception:
                return

            tracker = IslandAlertTracker(cooldown_sec=180.0)
            # Seed existing toast IDs so old history doesn't burst on startup
            try:
                filter_allowed_notifications(
                    fetch_windows_toast_notifications(),
                    allowed_apps=tuple(load_allowed_apps()),
                    seen_ids=self._seen_toast_ids,
                )
            except Exception:
                pass

            while not self._stop_all.is_set():
                time.sleep(5.0)
                if self._stop_all.is_set():
                    break
                # 1. Check new WhatsApp / Instagram / messaging notifications (dynamic allowlist)
                try:
                    allowed = tuple(load_allowed_apps())
                    raw_toasts = fetch_windows_toast_notifications()
                    fresh = filter_allowed_notifications(raw_toasts, allowed_apps=allowed, seen_ids=self._seen_toast_ids)
                    if fresh:
                        latest = fresh[-1]
                        self._ui_queue.put(lambda e=latest: self.show_island_event(e, False))
                        continue
                except Exception:
                    pass

                # 2. Check due reminders / alarms / prayers
                try:
                    due = check_due_island_reminder(self._seen_reminder_keys)
                    if due:
                        self._ui_queue.put(lambda e=due: self.show_island_event(e, False))
                        continue
                except Exception:
                    pass

                # 3. Check RAM / CPU / Temp threshold alerts
                try:
                    snap = get_system_health_snapshot()
                    alert = tracker.evaluate(snap)
                    if alert:
                        self._ui_queue.put(lambda e=alert: self.show_island_event(e, False))
                    elif not self.is_expanded and self.island_mode == "idle":
                        # Subtle idle status dot shifts color for live RAM pressure
                        col = "#f43f5e" if snap["ram_pct"] >= 90 else ("#f59e0b" if snap["ram_pct"] >= 82 else "#10b981")
                        self._ui_queue.put(lambda c=col: self.idle_canvas.itemconfig(self.status_dot, fill=c))
                except Exception:
                    pass

        threading.Thread(target=_worker, daemon=True).start()

    def set_expanded(self, show: bool) -> None:
        self._cancel_peek_timer()
        self.root.deiconify()
        self.is_expanded = bool(show)
        self._hide_all_island_views()
        if self.is_expanded:
            self.island_mode = "bar"
            self._hide_reply_tray()
            self.drawer_outer.pack(fill="both", expand=True)
            self._place_window(self.BAR_WIDTH, self.BAR_HEIGHT, self.BAR_HEIGHT)
            _force_window_foreground(self.root.winfo_id())
            self.root.after(25, self.entry.focus_force)
            self.entry.icursor("end")
        else:
            self.island_mode = "idle"
            self.idle_frame.pack(fill="both", expand=True)
            self._place_window(self.IDLE_WIDTH, self.IDLE_HEIGHT, self.IDLE_HEIGHT)

    def set_state(self, mode: str, sub: str = "") -> None:
        if mode in STATE_COLORS:
            self.state_mode = mode
        if sub and self.idle_sub_id:
            try:
                self.idle_canvas.itemconfig(self.idle_sub_id, text=f"• {sub[:12]}")
            except Exception:
                pass

    def _animate_loop(self) -> None:
        if self._stop_all.is_set():
            return
        # Drain thread-safe UI actions posted by hotkey/IPC/monitor threads (instant single-press Alt+Space!)
        for _ in range(16):
            try:
                fn = self._ui_queue.get_nowait()
                fn()
            except queue.Empty:
                break
            except Exception:
                pass
        self.pulse_phase = (self.pulse_phase + (16 if self.state_mode in ("listening", "thinking", "vision") else 6)) % 360
        col = STATE_COLORS.get(self.state_mode, "#10b981")
        try:
            self.idle_canvas.itemconfig(self.ring_arc, start=self.pulse_phase, outline="#22d3ee" if self.state_mode == "idle" else col)
            if getattr(self, "status_dot", None):
                self.idle_canvas.itemconfig(self.status_dot, fill=col)
            # Live Fluid Cloud countdown tick
            if self._timer_end_ts is not None:
                rem = int(self._timer_end_ts - time.time())
                if rem <= 0:
                    label = self._timer_label
                    self._timer_end_ts = None
                    self.show_island_event({
                        "id": int(time.time()),
                        "kind": "reminder",
                        "app": "Timer",
                        "sender": f"{label} Done!",
                        "message": "Your countdown timer has finished.",
                        "icon": "⏰",
                        "color": "#fbbf24",
                        "can_reply": False,
                    }, False)
                elif self.island_mode == "fluid":
                    mm, ss = divmod(rem, 60)
                    self.fluid_text_lbl.config(text=f"{mm:02d}:{ss:02d} {self._timer_label[:8]}")
        except Exception:
            pass
        self.root.after(45, self._animate_loop)

    def _open_task_manager(self) -> None:
        try:
            subprocess.Popen(["taskmgr.exe"])
        except Exception:
            pass
        self.dismiss_island_event()

    def _open_full_hud(self) -> None:
        try:
            from global_hotkeys import _bring_hud_to_front
            threading.Thread(target=_bring_hud_to_front, daemon=True).start()
        except Exception:
            webbrowser.open(SERVER_URL)

    def _launch_circle_search(self) -> None:
        try:
            from circle_search import CircleSearchOverlay
            if self.is_expanded:
                self.set_expanded(False)
            CircleSearchOverlay(master=self.root)
        except Exception:
            try:
                from circle_search import launch_circle_search_process
                launch_circle_search_process()
            except Exception:
                pass

    def _trigger_screen_vision_async(self, prompt: str = "") -> None:
        if self.is_busy:
            return
        q = (prompt or "").strip() or "Describe what is visible on my current screen and flag any errors or next steps."
        if prompt:
            self.prompt_var.set("")
        self.is_busy = True
        if not self.is_expanded:
            self.set_expanded(True)
        self.set_state("vision", "VISION")
        self._show_reply_tray("👁️ Checking current screen...")

        def _worker():
            ok, res = _http_json(
                "POST",
                "/api/vision/screen",
                {"prompt": q, "execute_action": any(k in q.lower() for k in ("click", "tap", "scroll"))},
                timeout=35.0,
            )
            if not ok or not res.get("reply"):
                try:
                    from core import analyze_screen_with_vision
                    res = analyze_screen_with_vision(
                        q, execute_action=any(k in q.lower() for k in ("click", "tap", "scroll"))
                    )
                except Exception as exc:
                    res = {"reply": f"Vision error: {exc}"}

            reply = str(res.get("reply") or "Screen analyzed, Sir.").strip()
            coords = res.get("coords")

            def _finish():
                self.is_busy = False
                self.last_reply = reply
                self.set_state("done", "DONE")
                self._show_reply_tray(reply)
                if isinstance(coords, list) and len(coords) == 2:
                    _spawn_click_through_highlight(coords[0], coords[1], "TARGET")
                self.root.after(1800, lambda: self.set_state("idle", "READY"))

            if not self._stop_all.is_set():
                try:
                    self.root.after(0, _finish)
                except RuntimeError:
                    pass

        threading.Thread(target=_worker, daemon=True).start()

    def _submit_prompt_async(self, prompt: str, from_voice: bool = False) -> None:
        clean = (prompt or "").strip()
        if not clean or self.is_busy:
            return
        self.is_busy = True
        self.last_prompt = clean
        self.prompt_var.set("")
        self.set_state("thinking", "THINKING")
        self.send_btn.config(state="disabled")
        self._show_reply_tray("Thinking...", query=clean)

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

            def _finish():
                self.is_busy = False
                self.last_reply = reply_text
                self.send_btn.config(state="normal")
                self.set_state("done", "READY")
                self._show_reply_tray(reply_text, query=clean)
                self.root.after(1800, lambda: self.set_state("idle", "READY"))

            if not self._stop_all.is_set():
                try:
                    self.root.after(0, _finish)
                except RuntimeError:
                    pass
            if from_voice:
                threading.Thread(target=self._speak_reply, args=(reply_text,), daemon=True).start()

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

    def _watch_alt_v_release(self) -> None:
        """Hold-to-talk watcher: stops voice capture when Alt or V is released."""
        if sys.platform != "win32" or not _user32:
            return
        # Brief grace window so initial tap doesn't immediately stop capture
        time.sleep(0.18)
        while not self._stop_all.is_set() and self.is_recording and not self._voice_stop_event.is_set():
            try:
                alt_down = bool(_user32.GetAsyncKeyState(VK_MENU) & 0x8000)
                v_down = bool(_user32.GetAsyncKeyState(VK_V) & 0x8000)
                if not (alt_down and v_down):
                    self._voice_stop_event.set()
                    break
            except Exception:
                break
            time.sleep(0.025)

    def _start_killswitch_monitor(self) -> None:
        """Starts global double-Esc KillSwitch (Option A: Esc twice within 1.0s)."""
        try:
            from computer_use import AssistantState, KillSwitch, UserInputMonitor, state_bus
            self._killswitch = KillSwitch(window_s=1.0)
            self._input_monitor = UserInputMonitor(killswitch=self._killswitch)
            self._input_monitor.start()

            def _watch_ks() -> None:
                while not self._stop_all.is_set():
                    if self._killswitch.stopped:
                        reason = self._killswitch.reason or "Esc pressed twice"
                        self._killswitch.reset()
                        state_bus.set(AssistantState.FAILED, detail=f"Stopped: {reason}", action="killswitch")
                        self._ui_queue.put(lambda r=reason: self._on_killswitch_triggered(r))
                    time.sleep(0.08)

            threading.Thread(target=_watch_ks, name="kiraht-killswitch-watch", daemon=True).start()
        except Exception:
            pass

    def _on_killswitch_triggered(self, reason: str) -> None:
        """Stops active voice capture and displays stop feedback on the Dynamic Island."""
        self._voice_stop_event.set()
        self.is_recording = False
        self.is_busy = False
        try:
            self.mic_btn.config(bg="#132238", text="🎙️")
        except Exception:
            pass
        self.set_state("idle", "READY")
        self._show_reply_tray(f"🛑 Stopped ({reason})")

    def _toggle_voice_hotkey(self) -> None:
        """Global Alt+V hold-to-talk + barge-in handler."""
        if self.is_recording:
            self._voice_stop_event.set()
            return
        # Allow barge-in: if busy/speaking, clear busy flag so user can immediately speak
        if self.is_busy:
            self.is_busy = False
        if not self.is_expanded:
            self.set_expanded(True)
            self.root.after(90, self._start_hold_voice_capture)
        else:
            self._start_hold_voice_capture()

    def _start_hold_voice_capture(self) -> None:
        """Starts voice capture and stops automatically when Alt+V is released."""
        if self.is_recording:
            return
        self._toggle_voice_capture()
        if self.is_recording:
            threading.Thread(target=self._watch_alt_v_release, name="kiraht-altv-hold", daemon=True).start()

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
        self.set_state("listening", "LISTENING")
        self.mic_btn.config(bg="#e11d48", text="⏹️")
        self._show_reply_tray("🎙️ Listening (Hardware Mic)...")
        threading.Thread(target=self._record_and_transcribe_worker, daemon=True).start()

    def _record_and_transcribe_worker(self) -> None:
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
        if not self._stop_all.is_set():
            try:
                self.root.after(0, lambda: self.mic_btn.config(bg="#0f2854", text="🎙️"))
            except RuntimeError:
                pass

        if not wav_bytes:
            if not self._stop_all.is_set():
                try:
                    self.root.after(0, lambda: (self.set_state("idle", "READY"), self._show_reply_tray(err_msg or "No mic signal heard.")))
                except RuntimeError:
                    pass
            return

        if not self._stop_all.is_set():
            try:
                self.root.after(0, lambda: (self.set_state("thinking", "TRANSCRIBING"), self._show_reply_tray("Transcribing speech...")))
            except RuntimeError:
                pass

        ok, text = _upload_wav_for_transcription(wav_bytes, lang="auto")
        if not ok or not text:
            try:
                from core import is_online, transcribe_wav_offline
                if is_online():
                    import speech_recognition as sr
                    rec = sr.Recognizer()
                    with sr.AudioFile(io.BytesIO(wav_bytes)) as src:
                        audio_data = rec.record(src)
                    text = rec.recognize_google(audio_data, language="en-IN")
                if not text:
                    _, text = transcribe_wav_offline(wav_bytes, lang="auto")
            except Exception:
                try:
                    from core import transcribe_wav_offline
                    _, text = transcribe_wav_offline(wav_bytes, lang="auto")
                except Exception:
                    text = ""

        if text:
            def _dispatch():
                self.prompt_var.set(text)
                self._submit_prompt_async(text, from_voice=True)
            if not self._stop_all.is_set():
                try:
                    self.root.after(0, _dispatch)
                except RuntimeError:
                    pass
        elif not self._stop_all.is_set():
            try:
                self.root.after(0, lambda: (self.set_state("idle", "READY"), self._show_reply_tray("No clear speech detected.")))
            except RuntimeError:
                pass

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
                        if cmd_raw == "PING":
                            conn.sendall(b"PONG\n")
                        elif cmd_raw == "TOGGLE":
                            self._ui_queue.put(self.request_toggle)
                        elif cmd_raw in ("SHOW", "FOCUS"):
                            self._ui_queue.put(lambda: self.set_expanded(True))
                        elif cmd_raw == "HIDE":
                            self._ui_queue.put(lambda: self.set_expanded(False))
                        elif cmd_raw == "CIRCLE":
                            self._ui_queue.put(self._launch_circle_search)
                        elif cmd_raw == "VOICE":
                            self._ui_queue.put(self._toggle_voice_hotkey)
                        elif cmd_raw == "FLUID":
                            self._ui_queue.put(self.show_fluid_cloud)
                        elif cmd_raw.startswith("SCALE "):
                            parts = raw.split(None, 1)
                            if len(parts) == 2:
                                try:
                                    sv = float(parts[1])
                                    self._ui_queue.put(lambda v=sv: self.set_island_scale(v))
                                except ValueError:
                                    pass
                        elif cmd_raw.startswith("TIMER "):
                            parts = raw.split(None, 2)
                            if len(parts) >= 2 and parts[1].isdigit():
                                secs = int(parts[1])
                                lbl = parts[2] if len(parts) > 2 else "Timer"
                                self._ui_queue.put(lambda s=secs, l=lbl: self.start_fluid_timer(s, l))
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

        def _fallback_poller(poll_space: bool = True, poll_v: bool = True, poll_f6: bool = True):
            was_space = False
            was_v = False
            was_f6 = False
            while not self._stop_all.is_set():
                try:
                    alt_down = bool(_user32.GetAsyncKeyState(VK_MENU) & 0x8000)
                    space_down = poll_space and bool(_user32.GetAsyncKeyState(VK_SPACE) & 0x8000)
                    v_down = poll_v and bool(_user32.GetAsyncKeyState(VK_V) & 0x8000)
                    f6_down = poll_f6 and bool(_user32.GetAsyncKeyState(VK_F6) & 0x8000)
                    if alt_down and space_down and not was_space:
                        self._ui_queue.put(self.request_toggle)
                    if f6_down and not was_f6 and not alt_down:
                        self._ui_queue.put(self.request_toggle)
                    if alt_down and v_down and not was_v:
                        self._ui_queue.put(self._toggle_voice_hotkey)
                    was_space = bool(alt_down and space_down)
                    was_v = bool(alt_down and v_down)
                    was_f6 = bool(f6_down and not alt_down)
                except Exception:
                    pass
                time.sleep(0.025)

        def _win32_hotkey_loop():
            reg_space = False
            reg_v = False
            reg_f6 = False
            try:
                reg_space = bool(_user32.RegisterHotKey(None, HK_ALT_SPACE, MOD_ALT | MOD_NOREPEAT, VK_SPACE))
                reg_v = bool(_user32.RegisterHotKey(None, HK_ALT_V, MOD_ALT | MOD_NOREPEAT, VK_V))
                reg_f6 = bool(_user32.RegisterHotKey(None, HK_F6_TOGGLE, MOD_NOREPEAT, VK_F6))
                # Always start fast edge-triggered poller for whichever hotkey OS refused to register!
                if not reg_space or not reg_v or not reg_f6:
                    threading.Thread(
                        target=_fallback_poller,
                        args=(not reg_space, not reg_v, not reg_f6),
                        daemon=True,
                    ).start()
                if reg_space or reg_v or reg_f6:
                    msg = wintypes.MSG()
                    while not self._stop_all.is_set() and _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                        if msg.message == WM_HOTKEY:
                            if msg.wParam in (HK_ALT_SPACE, HK_F6_TOGGLE):
                                self._ui_queue.put(self.request_toggle)
                            elif msg.wParam == HK_ALT_V:
                                self._ui_queue.put(self._toggle_voice_hotkey)
                        _user32.TranslateMessage(ctypes.byref(msg))
                        _user32.DispatchMessageW(ctypes.byref(msg))
            except Exception:
                threading.Thread(target=_fallback_poller, args=(True, True, True), daemon=True).start()
            finally:
                if reg_space:
                    try:
                        _user32.UnregisterHotKey(None, HK_ALT_SPACE)
                    except Exception:
                        pass
                if reg_f6:
                    try:
                        _user32.UnregisterHotKey(None, HK_F6_TOGGLE)
                    except Exception:
                        pass
                if reg_v:
                    try:
                        _user32.UnregisterHotKey(None, HK_ALT_V)
                    except Exception:
                        pass

        threading.Thread(target=_win32_hotkey_loop, daemon=True).start()

    def shutdown(self) -> None:
        self._stop_all.set()
        self._cancel_peek_timer()
        if self._morph_after_id:
            try:
                self.root.after_cancel(self._morph_after_id)
            except Exception:
                pass
            self._morph_after_id = None
        try:
            for attr in (
                "prompt_var", "ctx_reply_var",
                "pill_bg_photo", "logo_photo", "drawer_logo_photo",
                "fluid_bg_photo", "peek_bg_photo", "ctx_bg_photo",
                "bar_bg_photo", "reply_bg_photo",
            ):
                if hasattr(self, attr):
                    setattr(self, attr, None)
        except Exception:
            pass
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


# Backward-compatible alias for callers & tests
FloatingOrbApp = DynamicIslandApp


def launch_orb_process(expanded: bool = False) -> None:
    """Focuses an existing Floating Pill or starts a detached windowless instance."""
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


_SINGLE_INSTANCE_MUTEX = None


def _acquire_single_instance_mutex() -> bool:
    """Guarantees strictly one KIRAHT Dynamic Island process runs at a time."""
    global _SINGLE_INSTANCE_MUTEX
    if sys.platform != "win32" or not _kernel32:
        return True
    try:
        mutex = _kernel32.CreateMutexW(None, False, "Local\\KIRAHT_DynamicIsland_SingleInstance")
        if mutex:
            _SINGLE_INSTANCE_MUTEX = mutex
            if _kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
                return False
    except Exception:
        pass
    return True


if __name__ == "__main__":
    start_exp = "--expanded" in sys.argv
    if not _acquire_single_instance_mutex():
        send_orb_ipc_command("SHOW" if start_exp else "TOGGLE")
        sys.exit(0)
    if send_orb_ipc_command("SHOW" if start_exp else "TOGGLE"):
        sys.exit(0)
    app = DynamicIslandApp(start_expanded=start_exp)
    app.run()
