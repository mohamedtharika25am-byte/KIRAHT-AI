"""Listen-only Windows low-level input hooks (WH_KEYBOARD_LL + WH_MOUSE_LL).

Never modifies or blocks events (always calls CallNextHookEx).
Ignores KIRAHT's own injected events (dwExtraInfo == OUR_TAG), counts real
user input so automation yields immediately, and feeds double-Esc to KillSwitch.

Adapted from Freefall v0.4.0 (src/freefall/act/interrupt_win.py)
Copyright (c) 2026 Freefall contributors — MIT License.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from ctypes import wintypes

from .killswitch import KillSwitch
from .win_input import OUR_TAG

WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
WM_QUIT = 0x0012
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
VK_ESCAPE = 0x1B

WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_RBUTTONDOWN = 0x0204
WM_MBUTTONDOWN = 0x0207
WM_MOUSEWHEEL = 0x020A
WM_XBUTTONDOWN = 0x020B
WM_MOUSEHWHEEL = 0x020E

LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t

MOUSE_KINDS = {
    WM_MOUSEMOVE: "mouse_move",
    WM_LBUTTONDOWN: "mouse_down",
    WM_RBUTTONDOWN: "mouse_down",
    WM_MBUTTONDOWN: "mouse_down",
    WM_XBUTTONDOWN: "mouse_down",
    WM_MOUSEWHEEL: "scroll",
    WM_MOUSEHWHEEL: "scroll",
}


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class UserInputMonitor:
    """Tracks real user keyboard/mouse events and double-Esc kill switch."""

    def __init__(self, killswitch: KillSwitch | None = None) -> None:
        self.killswitch = killswitch or KillSwitch()
        self.user_events = 0
        self.last_user_event_t: float | None = None
        self.error: str | None = None
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None
        self._hook_thread_id: int | None = None

    def handle(self, kind: str, keycode: int | None, tagged: bool) -> None:
        """Process a hook event. Tagged events (OUR_TAG) are KIRAHT's own input."""
        if tagged:
            return
        now = time.monotonic()
        if kind == "key_down" and keycode == VK_ESCAPE:
            self.killswitch.on_escape(now)
        self.user_events += 1
        self.last_user_event_t = now

    def start(self, timeout: float = 2.0) -> bool:
        """Start the hook thread (Windows only). Returns True if hooks are active."""
        if sys.platform != "win32":
            return False
        if self._thread is not None and self._thread.is_alive():
            return True
        self._ready.clear()
        self.error = None
        self._thread = threading.Thread(target=self._run_loop, name="kiraht-input-monitor", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=timeout)
        return self.error is None and self._hook_thread_id is not None

    def stop(self) -> None:
        tid = self._hook_thread_id
        if not tid or sys.platform != "win32":
            return
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.PostThreadMessageW(int(tid), WM_QUIT, 0, 0)
        if self._thread and self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(timeout=2.0)
        self._hook_thread_id = None

    def _run_loop(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
        user32.SetWindowsHookExW.restype = wintypes.HANDLE
        user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
        user32.UnhookWindowsHookEx.restype = wintypes.BOOL
        user32.CallNextHookEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user32.CallNextHookEx.restype = LRESULT
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.restype = ctypes.c_int
        user32.PeekMessageW.argtypes = [
            ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT,
        ]
        user32.PeekMessageW.restype = wintypes.BOOL
        kernel32.GetCurrentThreadId.restype = wintypes.DWORD
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HANDLE

        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)

        def kb_proc(n_code, wparam, lparam):
            if n_code >= 0 and int(wparam) in (WM_KEYDOWN, WM_SYSKEYDOWN):
                try:
                    info = KBDLLHOOKSTRUCT.from_address(int(lparam))
                    self.handle("key_down", int(info.vkCode), int(info.dwExtraInfo) == OUR_TAG)
                except Exception:
                    pass
            return user32.CallNextHookEx(None, n_code, wparam, lparam)

        def mouse_proc(n_code, wparam, lparam):
            if n_code >= 0:
                kind = MOUSE_KINDS.get(int(wparam))
                if kind is not None:
                    try:
                        info = MSLLHOOKSTRUCT.from_address(int(lparam))
                        self.handle(kind, None, int(info.dwExtraInfo) == OUR_TAG)
                    except Exception:
                        pass
            return user32.CallNextHookEx(None, n_code, wparam, lparam)

        kb_ref = HOOKPROC(kb_proc)
        mouse_ref = HOOKPROC(mouse_proc)
        hmod = kernel32.GetModuleHandleW(None)
        h_kb = user32.SetWindowsHookExW(WH_KEYBOARD_LL, kb_ref, hmod, 0)
        if not h_kb:
            self.error = f"Could not install keyboard hook (error {ctypes.get_last_error()})"
            self._ready.set()
            return
        h_mouse = user32.SetWindowsHookExW(WH_MOUSE_LL, mouse_ref, hmod, 0)
        if not h_mouse:
            err = ctypes.get_last_error()
            user32.UnhookWindowsHookEx(h_kb)
            self.error = f"Could not install mouse hook (error {err})"
            self._ready.set()
            return

        self._hook_thread_id = int(kernel32.GetCurrentThreadId())
        self._ready.set()
        try:
            while not self.error:
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
        finally:
            user32.UnhookWindowsHookEx(h_kb)
            user32.UnhookWindowsHookEx(h_mouse)
            self._hook_thread_id = None
