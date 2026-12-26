"""
KIRAHT AI — Circle to Search Overlay (Draw / Circle Anything on Screen & Ask)

Captures a frozen desktop frame, dims the backdrop slightly, lets the user draw
a freehand circle or box around any photo, error, product, or text, and sends
both the high-resolution crop and full-screen context to Gemini Vision.
"""

from __future__ import annotations

import base64
import ctypes
import io
import json
import math
import os
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import uuid
import wave
import webbrowser
import tkinter as tk
from typing import Any, Callable, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageEnhance, ImageTk

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_URL = os.getenv("KIRAHT_HUD_URL", "http://127.0.0.1:8000").rstrip("/")

BG_DARK = "#050d1f"
BG_CARD = "#0b1c3d"
BG_REPLY = "#030916"
BORDER_CYAN = "#00f3ff"
ACCENT_PURPLE = "#c084fc"
TEXT_PRIMARY = "#ecf8ff"
TEXT_MUTED = "#8eb4d4"

_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def compute_circle_crop_box(
    points: List[Tuple[int, int]],
    screen_w: int,
    screen_h: int,
    pad: int = 20,
    min_size: int = 28,
) -> Tuple[int, int, int, int]:
    """Computes clamped (x1, y1, x2, y2) crop bounding box from freehand circle points."""
    if not points:
        cx, cy = screen_w // 2, screen_h // 2
        return (
            max(0, cx - 120),
            max(0, cy - 120),
            min(screen_w, cx + 120),
            min(screen_h, cy + 120),
        )
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    x1 = max(0, min(xs) - pad)
    y1 = max(0, min(ys) - pad)
    x2 = min(screen_w, max(xs) + pad)
    y2 = min(screen_h, max(ys) + pad)

    if (x2 - x1) < min_size:
        cx = (x1 + x2) // 2
        x1 = max(0, cx - min_size // 2)
        x2 = min(screen_w, x1 + min_size)
    if (y2 - y1) < min_size:
        cy = (y1 + y2) // 2
        y1 = max(0, cy - min_size // 2)
        y2 = min(screen_h, y1 + min_size)
    return int(x1), int(y1), int(x2), int(y2)


def _grab_desktop_pil_image() -> Image.Image:
    """Grabs crisp full desktop PIL RGB image (temporarily hiding KIRAHT pill from capture)."""
    user32 = ctypes.windll.user32 if sys.platform == "win32" else None
    island_hwnd = 0
    if user32:
        try:
            fn = getattr(user32, "SetProcessDpiAwarenessContext", None)
            if fn:
                fn(ctypes.c_void_p(-4))
        except Exception:
            pass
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
            return Image.frombytes("RGB", raw.size, raw.rgb)
    finally:
        if user32 and island_hwnd:
            try:
                user32.SetWindowDisplayAffinity(island_hwnd, 0x00000000)
            except Exception:
                pass


def _image_to_png_bytes(img: Image.Image, max_width: int = 0) -> bytes:
    target = img
    if max_width > 0 and img.width > max_width:
        nh = max(1, int(img.height * (max_width / float(img.width))))
        target = img.resize((max_width, nh), Image.Resampling.BILINEAR)
    buf = io.BytesIO()
    target.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _ask_circle_vision(crop_png: bytes, full_png: bytes, prompt: str) -> str:
    """Queries running Web HUD /api/vision/circle or falls back directly to screen_brain."""
    payload = json.dumps({
        "crop_b64": base64.b64encode(crop_png).decode("ascii"),
        "context_b64": base64.b64encode(full_png).decode("ascii"),
        "prompt": prompt,
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{SERVER_URL}/api/vision/circle",
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with _NO_PROXY_OPENER.open(req, timeout=28.0) as resp:
            res = json.loads(resp.read().decode("utf-8", errors="replace"))
            if res.get("reply"):
                return str(res["reply"]).strip()
    except Exception:
        pass

    try:
        from screen_brain import reason_over_screen_region
        res = reason_over_screen_region(crop_png, full_png, user_prompt=prompt)
        return str(res.get("reply") or "Could not identify region.").strip()
    except Exception as exc:
        return f"Circle Vision error: {exc}"


class CircleSearchOverlay:
    """Fullscreen freeze-frame overlay where the user circles anything to search/ask."""

    def __init__(self, master: Optional[tk.Misc] = None):
        self._owns_root = master is None
        self.full_img = _grab_desktop_pil_image()
        self.dim_img = ImageEnhance.Brightness(self.full_img).enhance(0.55)
        self.sw, self.sh = self.full_img.size

        self.win = tk.Tk() if self._owns_root else tk.Toplevel(master)
        self.win.title("KIRAHT Circle to Search")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.geometry(f"{self.sw}x{self.sh}+0+0")

        self.canvas = tk.Canvas(
            self.win, width=self.sw, height=self.sh,
            highlightthickness=0, bd=0, cursor="crosshair"
        )
        self.canvas.pack(fill="both", expand=True)

        self.dim_photo = ImageTk.PhotoImage(self.dim_img, master=self.win)
        self.canvas.create_image(0, 0, image=self.dim_photo, anchor="nw")

        # Top hint badge
        self.canvas.create_rectangle(
            self.sw // 2 - 275, 14, self.sw // 2 + 275, 52,
            fill="#061229", outline=BORDER_CYAN, width=2
        )
        self.canvas.create_text(
            self.sw // 2, 33,
            text="🎯 Circle anything on screen to identify or ask  •  Esc to cancel",
            fill="#ecf8ff", font=("Segoe UI", -14, "bold")
        )

        self.points: List[Tuple[int, int]] = []
        self.stroke_ids: List[int] = []
        self.highlight_items: List[int] = []
        self.crop_photo: Optional[ImageTk.PhotoImage] = None
        self.last_crop_png: bytes = b""
        self.last_full_png: bytes = _image_to_png_bytes(self.full_img, max_width=1280)
        self.last_reply: str = ""
        self.is_busy = False
        self.is_recording = False
        self._voice_stop = threading.Event()
        self.popup_win: Optional[tk.Frame] = None
        self.popup_canvas_id: Optional[int] = None

        self.canvas.bind("<ButtonPress-1>", self._on_mouse_down)
        self.canvas.bind("<B1-Motion>", self._on_mouse_move)
        self.canvas.bind("<ButtonRelease-1>", self._on_mouse_up)
        self.win.bind("<Escape>", lambda _e: self.close())
        self.win.focus_force()

    def _clear_selection_visuals(self) -> None:
        for sid in self.stroke_ids:
            self.canvas.delete(sid)
        for hid in self.highlight_items:
            self.canvas.delete(hid)
        self.stroke_ids.clear()
        self.highlight_items.clear()
        if self.popup_canvas_id is not None:
            self.canvas.delete(self.popup_canvas_id)
            self.popup_canvas_id = None
        if self.popup_win is not None:
            try:
                self.popup_win.destroy()
            except Exception:
                pass
            self.popup_win = None

    def _on_mouse_down(self, event) -> None:
        self._clear_selection_visuals()
        self.points = [(event.x, event.y)]

    def _on_mouse_move(self, event) -> None:
        if not self.points:
            return
        px, py = self.points[-1]
        self.points.append((event.x, event.y))
        lid = self.canvas.create_line(
            px, py, event.x, event.y,
            fill=BORDER_CYAN, width=4, capstyle="round", joinstyle="round"
        )
        self.stroke_ids.append(lid)

    def _on_mouse_up(self, event) -> None:
        if not self.points:
            return
        self.points.append((event.x, event.y))
        x1, y1, x2, y2 = compute_circle_crop_box(self.points, self.sw, self.sh)

        crop_img = self.full_img.crop((x1, y1, x2, y2))
        self.last_crop_png = _image_to_png_bytes(crop_img, max_width=1024)
        self.crop_photo = ImageTk.PhotoImage(crop_img, master=self.win)

        # Pop selected region at 100% brightness over dimmed background
        img_id = self.canvas.create_image(x1, y1, image=self.crop_photo, anchor="nw")
        rect_id = self.canvas.create_rectangle(x1, y1, x2, y2, outline=ACCENT_PURPLE, width=3)
        self.highlight_items.extend([img_id, rect_id])

        self._show_question_bubble(x1, y1, x2, y2)

    def _show_question_bubble(self, x1: int, y1: int, x2: int, y2: int) -> None:
        bw = 460
        bx = max(16, min((x1 + x2) // 2 - bw // 2, self.sw - bw - 16))
        by = y2 + 14 if (y2 + 200) < self.sh else max(62, y1 - 190)

        frame = tk.Frame(self.canvas, bg=BORDER_CYAN, bd=0)
        inner = tk.Frame(frame, bg=BG_DARK, padx=10, pady=8)
        inner.pack(fill="both", expand=True, padx=2, pady=2)
        self.popup_win = frame

        row = tk.Frame(inner, bg=BG_DARK)
        row.pack(fill="x")

        self.q_var = tk.StringVar()
        self.q_entry = tk.Entry(
            row, textvariable=self.q_var, width=32,
            bg=BG_CARD, fg="#ffffff", insertbackground=BORDER_CYAN,
            relief="flat", bd=6, font=("Segoe UI", -13)
        )
        self.q_entry.pack(side="left", fill="x", expand=True)
        self.q_entry.bind("<Return>", lambda _e: self._run_query())

        tk.Button(
            row, text="✨ Identify", bg="#1f1447", fg="#e9d5ff",
            activebackground="#342270", activeforeground="#ffffff",
            relief="flat", bd=0, font=("Segoe UI", -12, "bold"),
            padx=10, pady=6, cursor="hand2",
            command=lambda: self._run_query("Identify who or what is inside the circled region using surrounding context.")
        ).pack(side="left", padx=(6, 4))

        self.mic_btn = tk.Button(
            row, text="🎙️", bg="#0f2854", fg="#ffffff",
            activebackground="#7a1639", relief="flat", bd=0,
            font=("Segoe UI", -13), width=3, pady=5, cursor="hand2",
            command=self._toggle_voice
        )
        self.mic_btn.pack(side="left", padx=(0, 4))

        tk.Button(
            row, text="➔", bg=BORDER_CYAN, fg="#040814",
            relief="flat", bd=0, font=("Segoe UI", -13, "bold"),
            width=3, pady=5, cursor="hand2", command=self._run_query
        ).pack(side="left", padx=(0, 4))

        tk.Button(
            row, text="✕", bg="#14223d", fg="#94a3b8",
            relief="flat", bd=0, font=("Segoe UI", -12, "bold"),
            width=3, pady=6, cursor="hand2", command=self.close
        ).pack(side="left")

        # Reply section
        self.reply_wrap = tk.Frame(inner, bg=BG_REPLY, padx=8, pady=6)
        self.reply_text = tk.Text(
            self.reply_wrap, bg=BG_REPLY, fg=TEXT_PRIMARY, wrap="word",
            relief="flat", bd=0, font=("Segoe UI", -13), width=52, height=5
        )
        self.reply_text.pack(fill="both", expand=True)

        tools_row = tk.Frame(self.reply_wrap, bg=BG_REPLY)
        tools_row.pack(fill="x", pady=(4, 0))
        tk.Button(
            tools_row, text="🌐 Web Search", bg=BG_CARD, fg=BORDER_CYAN,
            relief="flat", bd=0, font=("Segoe UI", -11, "bold"),
            padx=8, pady=3, cursor="hand2", command=self._open_web_search
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            tools_row, text="📋 Copy", bg=BG_CARD, fg="#cbd5e1",
            relief="flat", bd=0, font=("Segoe UI", -11, "bold"),
            padx=8, pady=3, cursor="hand2", command=self._copy_reply
        ).pack(side="left", padx=(0, 6))
        tk.Button(
            tools_row, text="🎯 New Circle", bg=BG_CARD, fg="#e9d5ff",
            relief="flat", bd=0, font=("Segoe UI", -11, "bold"),
            padx=8, pady=3, cursor="hand2", command=self._clear_selection_visuals
        ).pack(side="right")

        self.popup_canvas_id = self.canvas.create_window(bx, by, window=frame, anchor="nw", width=bw)
        self.win.after(30, self.q_entry.focus_force)

    def _set_reply(self, text: str) -> None:
        self.reply_wrap.pack(fill="both", expand=True, pady=(6, 0))
        self.reply_text.config(state="normal")
        self.reply_text.delete("1.0", "end")
        self.reply_text.insert("1.0", text)
        self.reply_text.config(state="disabled")

    def _run_query(self, override_prompt: Optional[str] = None) -> None:
        if self.is_busy or not self.last_crop_png:
            return
        q = (override_prompt or self.q_var.get()).strip()
        if not q:
            q = "Identify who or what is inside the circled region and explain briefly using surrounding screen context."
        self.is_busy = True
        self._set_reply("🔍 Analyzing circled region with screen context...")

        def _worker():
            ans = _ask_circle_vision(self.last_crop_png, self.last_full_png, q)

            def _done():
                self.is_busy = False
                self.last_reply = ans
                self._set_reply(ans)

            try:
                self.win.after(0, _done)
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _toggle_voice(self) -> None:
        if self.is_recording:
            self._voice_stop.set()
            return
        if self.is_busy:
            return
        self.is_recording = True
        self._voice_stop.clear()
        self.mic_btn.config(bg="#e11d48", text="⏹️")
        self._set_reply("🎙️ Listening... Ask your question about the circled area.")

        def _rec_worker():
            wav_bytes = b""
            try:
                import pyaudio
                from floating_orb import select_best_pyaudio_input_index, _upload_wav_for_transcription
                pa = pyaudio.PyAudio()
                devs = [dict(pa.get_device_info_by_index(i), index=i) for i in range(pa.get_device_count())]
                best_idx = select_best_pyaudio_input_index(devs)
                kw: Dict[str, Any] = {"format": pyaudio.paInt16, "channels": 1, "rate": 16000, "input": True, "frames_per_buffer": 1024}
                if best_idx is not None:
                    kw["input_device_index"] = best_idx
                stream = pa.open(**kw)
                frames = []
                heard = False
                silent = 0
                ambient = []
                try:
                    for idx in range(int(16000 / 1024 * 6.5)):
                        if self._voice_stop.is_set():
                            break
                        data = stream.read(1024, exception_on_overflow=False)
                        if idx < 2:
                            continue
                        frames.append(data)
                        samples = struct.unpack(f"<{len(data)//2}h", data)
                        rms = math.sqrt(sum(s * s for s in samples) / max(1, len(samples)))
                        if idx < 6:
                            ambient.append(rms)
                            continue
                        thresh = max(240.0, (sum(ambient) / max(1, len(ambient))) * 2.1)
                        if rms > thresh:
                            heard = True
                            silent = 0
                        elif heard:
                            silent += 1
                            if silent > 18:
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
                        wf.setframerate(16000)
                        wf.writeframes(b"".join(frames))
                    wav_bytes = buf.getvalue()
            except Exception:
                pass

            text = ""
            if wav_bytes:
                try:
                    from floating_orb import _upload_wav_for_transcription
                    ok, txt = _upload_wav_for_transcription(wav_bytes, lang="auto")
                    if ok:
                        text = txt
                except Exception:
                    pass

            def _after_rec():
                self.is_recording = False
                self.mic_btn.config(bg="#0f2854", text="🎙️")
                if text:
                    self.q_var.set(text)
                    self._run_query(text)
                else:
                    self._set_reply("No speech detected — type your question or click ✨ Identify.")

            try:
                self.win.after(0, _after_rec)
            except Exception:
                pass

        threading.Thread(target=_rec_worker, daemon=True).start()

    def _copy_reply(self) -> None:
        if not self.last_reply:
            return
        self.win.clipboard_clear()
        self.win.clipboard_append(self.last_reply)

    def _open_web_search(self) -> None:
        q = (self.last_reply or self.q_var.get() or "").strip()
        if not q:
            return
        first_line = q.splitlines()[0][:120]
        webbrowser.open(f"https://www.google.com/search?q={urllib.parse.quote_plus(first_line)}")

    def close(self) -> None:
        self._voice_stop.set()
        try:
            if self._owns_root:
                self.win.quit()
            self.win.destroy()
        except Exception:
            pass

    def run(self) -> None:
        if self._owns_root:
            self.win.mainloop()


def launch_circle_search_process() -> None:
    """Starts Circle to Search overlay as a detached process."""
    flags = 0x08000000 if sys.platform == "win32" else 0
    try:
        subprocess.Popen([sys.executable, os.path.abspath(__file__)], cwd=BASE_DIR, creationflags=flags)
    except Exception:
        pass


if __name__ == "__main__":
    CircleSearchOverlay().run()
