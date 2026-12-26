"""
KIRAHT AI — Laptop Dynamic Island & Floating Screen Assistant (US-013 / US-014)

Features:
- Per-monitor DPI-aware Windows top-center Dynamic Island (zero gray space, exact rounded bounds).
- Crisp anti-aliased stadium pill + KIRAHT reactor emblem via Pillow + Win32 CreateRoundRectRgn.
- Visible in user screenshots & Alt+Tab (only temporarily excluded during AI screen_brain grabs).
- Spacious mistouch-free Expanded Notch Drawer (Prev Screen vs Current Screen, Vision, Voice, Text).
- Hardware Mic auto-selection for PyAudio (skips Virtual Mic / AudioRelay / Stereo Mix).
- Global Alt+Space hotkey + localhost IPC control port (127.0.0.1:48912).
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
ORB_STATE_FILE = os.path.join(BASE_DIR, "orb_state.json")
ORB_IPC_PORT = 48912
SERVER_URL = os.getenv("KIRAHT_HUD_URL", "http://127.0.0.1:8000").rstrip("/")

BG_DARK = "#050d1f"
BG_CARD = "#0b1c3d"
BG_REPLY = "#030916"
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
_gdi32 = ctypes.windll.gdi32 if sys.platform == "win32" else None
_kernel32 = ctypes.windll.kernel32 if sys.platform == "win32" else None

_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ensure_dpi_aware() -> None:
    """Enables per-monitor DPI awareness before Tk window creation so sizes match physical pixels."""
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
    width: int = 380,
    height: int = 58,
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


def _apply_exact_round_rgn(hwnd: int, fallback_w: int, fallback_h: int, radius: int) -> None:
    """Applies rounded stadium silhouette matching actual physical window rect (zero clipping)."""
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
    """Renders a 1.6s Win32 WS_EX_TRANSPARENT click-through reticle around (x, y)."""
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
    Top-center DPI-aware Laptop Dynamic Island rendered cleanly with Pillow + Tkinter.
    Compact pill (390x58 physical px) morphs seamlessly into an expanded notch drawer (740x430).
    """

    IDLE_WIDTH = 390
    IDLE_HEIGHT = 58
    EXPANDED_WIDTH = 740
    EXPANDED_HEIGHT = 430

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
        self.is_busy = False
        self.is_recording = False
        self.state_mode = "idle"
        self.selected_slot = "auto"
        self.current_engine = "auto"
        self.current_model = "gemini-3.1-flash-lite"
        self.last_reply = ""
        self.pulse_phase = 0
        self._voice_stop_event = threading.Event()
        self._stop_all = threading.Event()
        self._drag_start: Optional[Tuple[int, int]] = None
        self._win_origin: Optional[Tuple[int, int]] = None
        self._was_dragged = False
        self.custom_x: Optional[int] = None
        self.custom_y: int = 8

        self._build_idle_pill()
        self._build_expanded_drawer()
        self._build_context_menu()

        self._place_window(self.IDLE_WIDTH, self.IDLE_HEIGHT, 58)
        self._start_ipc_server()
        self._start_hotkey_listener()
        self._sync_model_status_async()
        self._animate_loop()
        self._context_poll_loop()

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
            circle = Image.new("RGBA", (target_size, target_size), (5, 13, 31, 255))
            circle.paste(img, (0, 0), mask)
            return ImageTk.PhotoImage(circle)
        except Exception:
            return None

    def _render_pill_bg(self, w: int, h: int, color: str) -> ImageTk.PhotoImage:
        """2x supersampled crisp anti-aliased glowing stadium pill background."""
        sw, sh = w * 2, h * 2
        im = Image.new("RGB", (sw, sh), (5, 13, 31))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((2, 2, sw - 3, sh - 3), radius=sh - 6, fill=(7, 17, 40), outline=color, width=4)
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

        self.pill_bg_photo = self._render_pill_bg(self.IDLE_WIDTH, self.IDLE_HEIGHT, STATE_COLORS["idle"])
        self.pill_bg_id = self.idle_canvas.create_image(0, 0, image=self.pill_bg_photo, anchor="nw")

        # Glowing ring + KIRAHT circular logo on left
        self.ring_oval = self.idle_canvas.create_oval(
            10, 9, 50, 49, outline=STATE_COLORS["idle"], width=2, fill="#040b1c"
        )
        self.ring_arc = self.idle_canvas.create_arc(
            8, 7, 52, 51, start=0, extent=115, style="arc", outline="#ffffff", width=2
        )
        self.logo_photo = self._load_circular_logo(34)
        if self.logo_photo:
            self.idle_canvas.create_image(30, 29, image=self.logo_photo)
        else:
            self.idle_canvas.create_text(30, 29, text="K", fill="#00f3ff", font=("Segoe UI", 14, "bold"))

        # Brand title + live context subtitle
        self.idle_title_id = self.idle_canvas.create_text(
            62, 19, text="KIRAHT ISLAND", fill="#ffffff", anchor="w", font=("Segoe UI", 10, "bold")
        )
        self.idle_sub_id = self.idle_canvas.create_text(
            62, 39, text="READY • Alt+Space", fill="#00f3ff", anchor="w", font=("Consolas", 9, "bold")
        )

        # Right side pill chip ("OPEN ▾")
        self.idle_canvas.create_rectangle(
            292, 14, 374, 44, fill="#0c234d", outline="#00f3ff", width=1
        )
        self.idle_chip_text = self.idle_canvas.create_text(
            333, 29, text="OPEN ▾", fill="#93c5fd", font=("Consolas", 9, "bold")
        )

        self.idle_canvas.bind("<ButtonPress-1>", self._on_press)
        self.idle_canvas.bind("<B1-Motion>", self._on_drag)
        self.idle_canvas.bind("<ButtonRelease-1>", self._on_release)
        self.idle_canvas.bind("<Double-Button-1>", lambda _e: self._open_full_hud())
        self.idle_canvas.bind("<Button-3>", self._on_right_click)

    def _build_expanded_drawer(self) -> None:
        self.drawer_outer = tk.Frame(self.root, bg=BORDER_CYAN, bd=0)
        self.drawer_frame = tk.Frame(self.drawer_outer, bg=BG_DARK, bd=0, padx=14, pady=12)
        self.drawer_frame.pack(fill="both", expand=True, padx=2, pady=2)

        # Top header bar (draggable)
        top_bar = tk.Frame(self.drawer_frame, bg=BG_DARK, cursor="fleur")
        top_bar.pack(fill="x", pady=(0, 8))

        self.exp_logo_lbl = tk.Label(top_bar, bg=BG_DARK, text="⚡", fg=BORDER_CYAN, font=("Segoe UI", 12, "bold"))
        if self.logo_photo:
            self.exp_logo_lbl.config(image=self.logo_photo, text="")
        self.exp_logo_lbl.pack(side="left", padx=(0, 8))

        title_lbl = tk.Label(
            top_bar, text="KIRAHT DYNAMIC ISLAND", bg=BG_DARK, fg="#ffffff", font=("Consolas", 11, "bold")
        )
        title_lbl.pack(side="left")

        for w in (top_bar, self.exp_logo_lbl, title_lbl):
            w.bind("<ButtonPress-1>", self._on_press)
            w.bind("<B1-Motion>", self._on_drag)
            w.bind("<ButtonRelease-1>", self._on_drawer_header_release)

        tk.Button(
            top_bar, text="✕", bg="#14223d", fg="#cbd5e1",
            activebackground="#4c0f24", activeforeground="#ff5e7e",
            relief="flat", bd=0, font=("Segoe UI", 10, "bold"),
            width=3, pady=3, cursor="hand2", command=lambda: self.set_expanded(False)
        ).pack(side="right", padx=(6, 0))

        tk.Button(
            top_bar, text="HUD ↗", bg=BG_CARD, fg=BORDER_CYAN,
            activebackground="#123066", activeforeground="#ffffff",
            relief="flat", bd=0, font=("Consolas", 9, "bold"),
            padx=9, pady=4, cursor="hand2", command=self._open_full_hud
        ).pack(side="right", padx=(6, 0))

        self.engine_btn = tk.Button(
            top_bar, text="AUTO", bg=BG_CARD, fg="#8ff8ff",
            activebackground="#123066", activeforeground="#ffffff",
            relief="flat", bd=0, font=("Consolas", 9, "bold"),
            padx=9, pady=4, cursor="hand2", command=self._cycle_engine
        )
        self.engine_btn.pack(side="right")

        # Frame Context Selector Row (Prev Screen vs Current Screen vs Auto)
        ctx_row = tk.Frame(self.drawer_frame, bg=BG_DARK)
        ctx_row.pack(fill="x", pady=(0, 8))

        self.slot_buttons: Dict[str, tk.Button] = {}
        for slot_key, label in (("auto", "✨ Smart Auto"), ("prev", "⏮️ Prev Screen"), ("now", "🖥️ Current")):
            btn = tk.Button(
                ctx_row, text=label, bg=BG_CARD, fg="#cbd5e1",
                activebackground="#0d3b5c", activeforeground="#00f3ff",
                relief="flat", bd=0, font=("Segoe UI", 9, "bold"),
                padx=10, pady=5, cursor="hand2",
                command=lambda k=slot_key: self._select_slot(k)
            )
            btn.pack(side="left", padx=(0, 8))
            self.slot_buttons[slot_key] = btn
        self._select_slot("auto")

        # Spacious Mistouch-Free Input Bar
        inp_row = tk.Frame(self.drawer_frame, bg=BG_DARK)
        inp_row.pack(fill="x", pady=(0, 10))

        self.prompt_var = tk.StringVar()
        self.entry = tk.Entry(
            inp_row, textvariable=self.prompt_var,
            bg=BG_CARD, fg="#ffffff", insertbackground=BORDER_CYAN,
            relief="flat", bd=8, font=("Segoe UI", 11)
        )
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", lambda _e: self._submit_prompt_async(self.prompt_var.get(), self.selected_slot, from_voice=False))
        self.entry.bind("<Escape>", lambda _e: self.set_expanded(False))

        self.vision_btn = tk.Button(
            inp_row, text="👁️ See", bg="#1f1447", fg="#e9d5ff",
            activebackground="#342270", activeforeground="#ffffff",
            relief="flat", bd=0, font=("Segoe UI", 10, "bold"),
            padx=12, pady=7, cursor="hand2",
            command=lambda: self._trigger_screen_vision_async(self.prompt_var.get(), self.selected_slot)
        )
        self.vision_btn.pack(side="left", padx=(8, 6))

        self.mic_btn = tk.Button(
            inp_row, text="🎙️", bg="#0f2854", fg="#ffffff",
            activebackground="#7a1639", activeforeground="#ffffff",
            relief="flat", bd=0, font=("Segoe UI", 11),
            width=4, pady=6, cursor="hand2",
            command=lambda: self._toggle_voice_capture(self.selected_slot)
        )
        self.mic_btn.pack(side="left", padx=(0, 6))

        self.send_btn = tk.Button(
            inp_row, text="➔", bg=BORDER_CYAN, fg="#040814",
            activebackground="#67faff", activeforeground="#040814",
            relief="flat", bd=0, font=("Segoe UI", 11, "bold"),
            width=4, pady=6, cursor="hand2",
            command=lambda: self._submit_prompt_async(self.prompt_var.get(), self.selected_slot, from_voice=False)
        )
        self.send_btn.pack(side="left")

        # Rich Reply Drawer
        reply_box = tk.Frame(self.drawer_frame, bg=BG_REPLY, padx=12, pady=8)
        reply_box.pack(fill="both", expand=True)

        r_head = tk.Frame(reply_box, bg=BG_REPLY)
        r_head.pack(fill="x", pady=(0, 5))

        self.reply_meta_lbl = tk.Label(
            r_head, text="READY • ROLLING SCREEN MEMORY ARMED",
            bg=BG_REPLY, fg="#34d399", font=("Consolas", 9, "bold")
        )
        self.reply_meta_lbl.pack(side="left")

        tk.Button(
            r_head, text="📋 Copy", bg="#0e1b33", fg="#cbd5e1",
            activebackground="#17305c", activeforeground=BORDER_CYAN,
            relief="flat", bd=0, font=("Segoe UI", 8, "bold"),
            padx=7, pady=2, cursor="hand2", command=self._copy_last_reply
        ).pack(side="right", padx=(6, 0))

        tk.Button(
            r_head, text="🔊 Speak", bg="#0e1b33", fg="#cbd5e1",
            activebackground="#17305c", activeforeground=BORDER_CYAN,
            relief="flat", bd=0, font=("Segoe UI", 8, "bold"),
            padx=7, pady=2, cursor="hand2",
            command=lambda: threading.Thread(target=self._speak_reply, args=(self.last_reply,), daemon=True).start()
        ).pack(side="right")

        self.reply_text_widget = tk.Text(
            reply_box, bg=BG_REPLY, fg=TEXT_PRIMARY, wrap="word",
            relief="flat", bd=0, font=("Segoe UI", 10), height=9
        )
        self.reply_text_widget.pack(fill="both", expand=True)
        self._set_reply_text(
            "Press Alt+Space anytime.\nChoose '⏮️ Prev Screen' to inspect the app you were just looking at, or '👁️ See' for live screen vision."
        )

    def _build_context_menu(self) -> None:
        self.menu = tk.Menu(
            self.root, tearoff=0, bg=BG_DARK, fg=TEXT_PRIMARY,
            activebackground="#123066", activeforeground=BORDER_CYAN
        )
        self.menu.add_command(label="⚡ Expand / Collapse (Alt+Space)", command=lambda: self.set_expanded(not self.is_expanded))
        self.menu.add_command(label="👁️ See Screen (Freefall Vision)", command=lambda: self._trigger_screen_vision_async("", "auto"))
        self.menu.add_command(label="⏮️ Explain Previous Screen", command=lambda: self._trigger_screen_vision_async("Explain what was on my previous screen.", "prev"))
        self.menu.add_command(label="🎙️ Voice Command", command=self._start_voice_from_menu)
        self.menu.add_command(label="🌐 Open Full Web HUD", command=self._open_full_hud)
        self.menu.add_separator()
        self.menu.add_command(label="🔄 Reset Top-Center Position", command=self._reset_center_pos)
        self.menu.add_command(label="✖ Quit Dynamic Island", command=self.shutdown)

    def _select_slot(self, slot_key: str) -> None:
        self.selected_slot = slot_key
        for k, b in self.slot_buttons.items():
            if k == slot_key:
                b.config(bg="#0d3b5c", fg="#00f3ff")
            else:
                b.config(bg=BG_CARD, fg="#cbd5e1")

    def _set_reply_text(self, text: str) -> None:
        self.reply_text_widget.config(state="normal")
        self.reply_text_widget.delete("1.0", "end")
        self.reply_text_widget.insert("1.0", text)
        self.reply_text_widget.config(state="disabled")

    def _place_window(self, w: int, h: int, radius: int) -> None:
        if self.custom_x is not None:
            x, y = clamp_orb_position(self.custom_x, self.custom_y, self.screen_w, self.screen_h, w, h)
        else:
            x = max(12, (self.screen_w - w) // 2)
            y = 8
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.root.update_idletasks()
        hwnd = self.root.winfo_id()
        _apply_exact_round_rgn(hwnd, w, h, radius)
        self.root.lift()

    def _reset_center_pos(self) -> None:
        self.custom_x = None
        self.custom_y = 8
        if self.is_expanded:
            self._place_window(self.EXPANDED_WIDTH, self.EXPANDED_HEIGHT, 32)
        else:
            self._place_window(self.IDLE_WIDTH, self.IDLE_HEIGHT, 58)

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
        w = self.EXPANDED_WIDTH if self.is_expanded else self.IDLE_WIDTH
        h = self.EXPANDED_HEIGHT if self.is_expanded else self.IDLE_HEIGHT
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

    def set_expanded(self, show: bool) -> None:
        self.root.deiconify()
        self.is_expanded = bool(show)
        if self.is_expanded:
            self.idle_frame.pack_forget()
            self.drawer_outer.pack(fill="both", expand=True)
            self._place_window(self.EXPANDED_WIDTH, self.EXPANDED_HEIGHT, 34)
            _force_window_foreground(self.root.winfo_id())
            self.entry.focus_force()
            self.entry.icursor("end")
            self._refresh_context_pills_async()
            self._sync_model_status_async()
        else:
            self.drawer_outer.pack_forget()
            self.idle_frame.pack(fill="both", expand=True)
            self._place_window(self.IDLE_WIDTH, self.IDLE_HEIGHT, 58)

    def set_state(self, mode: str, sub: str = "") -> None:
        if mode in STATE_COLORS:
            self.state_mode = mode
        if sub:
            try:
                self.idle_canvas.itemconfig(self.idle_sub_id, text=sub[:26])
            except Exception:
                pass

    def _animate_loop(self) -> None:
        if self._stop_all.is_set():
            return
        self.pulse_phase = (self.pulse_phase + (16 if self.state_mode in ("listening", "thinking", "vision") else 6)) % 360
        col = STATE_COLORS.get(self.state_mode, "#00f3ff")
        try:
            self.idle_canvas.itemconfig(self.ring_oval, outline=col)
            self.idle_canvas.itemconfig(self.ring_arc, start=self.pulse_phase, outline="#ffffff" if self.state_mode != "idle" else col)
        except Exception:
            pass
        self.root.after(45, self._animate_loop)

    def _context_poll_loop(self) -> None:
        if self._stop_all.is_set():
            return
        self._refresh_context_pills_async()
        self.root.after(2500, self._context_poll_loop)

    def _refresh_context_pills_async(self) -> None:
        def _worker():
            frames = []
            try:
                from screen_brain import get_screen_watcher
                frames = get_screen_watcher().get_frames_summary()
            except Exception:
                frames = []
            if not frames:
                ok, data = _http_json("GET", "/api/vision/context", timeout=1.5)
                if ok and isinstance(data.get("frames"), list):
                    frames = data["frames"]

            def _apply():
                prev_f = next((f for f in frames if f.get("slot") == "prev"), None)
                now_f = next((f for f in frames if f.get("slot") == "now"), None)
                if "prev" in self.slot_buttons:
                    self.slot_buttons["prev"].config(
                        text=f"⏮️ Prev: {prev_f['title'][:18]}" if prev_f else "⏮️ Prev Screen"
                    )
                if "now" in self.slot_buttons:
                    self.slot_buttons["now"].config(
                        text=f"🖥️ Now: {now_f['title'][:18]}" if now_f else "🖥️ Current"
                    )
                if self.state_mode == "idle" and now_f and not self.is_expanded:
                    self.idle_canvas.itemconfig(self.idle_sub_id, text=f"{now_f['title'][:22]}")

            if not self._stop_all.is_set():
                try:
                    self.root.after(0, _apply)
                except RuntimeError:
                    pass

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
                self.root.after(0, lambda: self.engine_btn.config(text=tag))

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
            self.root.after(0, lambda: self.engine_btn.config(text=tag))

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
            self.reply_meta_lbl.config(text="✓ COPIED TO CLIPBOARD", fg="#00f3ff")
            self.root.after(1400, lambda: self.reply_meta_lbl.config(text="KIRAHT AI", fg="#34d399"))
        except Exception:
            pass

    def _trigger_screen_vision_async(self, prompt: str = "", slot: str = "auto") -> None:
        if self.is_busy:
            return
        q = (prompt or "").strip() or "Diagnose what is visible on this screen: explain key context, any errors, and exact next actions."
        if prompt:
            self.prompt_var.set("")
        self.is_busy = True
        self.set_expanded(True)
        self.set_state("vision", "ANALYZING SCREEN...")
        self.reply_meta_lbl.config(text=f"👁️ ANALYZING {slot.upper()} SCREEN...", fg="#d8b4fe")
        self._set_reply_text("Reading active window UIA controls & screen frame...")

        def _worker():
            # NOTE: Does NOT hide or withdraw the Island! screen_brain uses brief 80ms capture affinity only during grab.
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
            coords = res.get("coords")

            def _finish():
                self.is_busy = False
                self.last_reply = reply
                self.set_state("done", "VISION READY")
                self.reply_meta_lbl.config(text=meta, fg="#d8b4fe")
                self._set_reply_text(reply)
                if isinstance(coords, list) and len(coords) == 2:
                    _spawn_click_through_highlight(coords[0], coords[1], "VISION TARGET")
                self.root.after(2000, lambda: self.set_state("idle", "READY • Alt+Space"))

            self.root.after(0, _finish)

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
        self.prompt_var.set("")
        self.set_state("thinking", "THINKING...")
        self.send_btn.config(state="disabled")
        self.reply_meta_lbl.config(text="THINKING...", fg="#fbbf24")
        self._set_reply_text("Processing directive...")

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
                self.reply_meta_lbl.config(text="KIRAHT AI", fg="#34d399")
                self._set_reply_text(reply_text)
                self.root.after(1800, lambda: self.set_state("idle", "READY • Alt+Space"))

            self.root.after(0, _finish)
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

    def _start_voice_from_menu(self) -> None:
        self.set_expanded(True)
        if not self.is_recording:
            self.root.after(120, lambda: self._toggle_voice_capture(self.selected_slot))

    def _toggle_voice_capture(self, slot: str = "auto") -> None:
        if self.is_recording:
            self._voice_stop_event.set()
            return
        if self.is_busy:
            return
        self.is_recording = True
        self._voice_stop_event.clear()
        self.set_state("listening", "LISTENING...")
        self.mic_btn.config(bg="#e11d48", text="⏹️")
        self.reply_meta_lbl.config(text="🎙️ LISTENING (HARDWARE MIC)...", fg="#ff5e8a")
        self._set_reply_text("Speak clearly into your microphone (click ⏹️ to stop early)...")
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
        self.root.after(0, lambda: self.mic_btn.config(bg="#0f2854", text="🎙️"))

        if not wav_bytes:
            self.root.after(0, lambda: (
                self.set_state("idle", "READY • Alt+Space"),
                self.reply_meta_lbl.config(text="NO AUDIO", fg=TEXT_MUTED),
                self._set_reply_text(err_msg or "No microphone signal detected. Try speaking closer."),
            ))
            return

        self.root.after(0, lambda: (
            self.set_state("thinking", "TRANSCRIBING..."),
            self.reply_meta_lbl.config(text="TRANSCRIBING...", fg="#fbbf24"),
            self._set_reply_text("Recognizing English / Tamil speech..."),
        ))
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
            def _dispatch():
                self.prompt_var.set(text)
                self._submit_prompt_async(text, slot=slot, from_voice=True)
            self.root.after(0, _dispatch)
        else:
            self.root.after(0, lambda: (
                self.set_state("idle", "READY • Alt+Space"),
                self.reply_meta_lbl.config(text="DID NOT CATCH THAT", fg=TEXT_MUTED),
                self._set_reply_text("No clear speech transcribed — please try again."),
            ))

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
                            self.root.after(0, lambda: self.set_expanded(not self.is_expanded))
                        elif cmd_raw in ("SHOW", "FOCUS"):
                            self.root.after(0, lambda: self.set_expanded(True))
                        elif cmd_raw == "HIDE":
                            self.root.after(0, lambda: self.set_expanded(False))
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
        try:
            self.root.quit()
            self.root.destroy()
        except Exception:
            pass

    def run(self) -> None:
        try:
            from screen_brain import start_screen_watcher
            start_screen_watcher()
        except Exception:
            pass
        try:
            self.root.mainloop()
        except KeyboardInterrupt:
            self.shutdown()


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
