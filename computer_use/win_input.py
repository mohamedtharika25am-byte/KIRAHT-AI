"""Tagged Windows SendInput backend (pure ctypes, no extra dependencies).

Every injected input carries OUR_TAG in dwExtraInfo so the listen-only
low-level input hook can distinguish agent input from real user input.

Adapted from Freefall v0.4.0 (src/freefall/_win32.py & src/freefall/act/windows.py)
Copyright (c) 2026 Freefall contributors — MIT License.
"""

from __future__ import annotations

import ctypes
import sys
import time
from ctypes import wintypes

# Shared tag marking KIRAHT's own injected events in dwExtraInfo.
OUR_TAG = 0x05C7D1FE

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

WHEEL_DELTA = 120
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

# 15 ms gap between individual SendInput unicode calls (prevents dropped/repeated
# characters in Windows 11 Notepad & modern Electron apps).
TYPE_GAP_S = 0.015
MAX_TYPE_CHARS = 1_000

ULONG_PTR = ctypes.c_size_t

_DPI_ATTEMPTED = False


def ensure_dpi_aware() -> None:
    """Best-effort per-monitor DPI awareness (safe if Tkinter/WebView set it already)."""
    global _DPI_ATTEMPTED
    if _DPI_ATTEMPTED or sys.platform != "win32":
        return
    _DPI_ATTEMPTED = True
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        set_ctx = getattr(user32, "SetProcessDpiAwarenessContext", None)
        if set_ctx and set_ctx(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        shcore = ctypes.WinDLL("shcore", use_last_error=True)
        shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


def _mouse_input(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> INPUT:
    inp = INPUT()
    inp.type = INPUT_MOUSE
    inp.mi = MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, OUR_TAG)
    return inp


def _key_input(vk: int = 0, scan: int = 0, flags: int = 0) -> INPUT:
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.ki = KEYBDINPUT(vk, scan, flags, 0, OUR_TAG)
    return inp


def normalize_absolute(x: float, y: float, left: int, top: int, width: int, height: int) -> tuple[int, int]:
    """Convert virtual-screen pixel coordinates into SendInput ABSOLUTE 0..65535 range."""

    def _axis(value: float, origin: int, span: int) -> int:
        if span <= 1:
            return 0
        scaled = round((value - origin) * 65535 / (span - 1))
        return max(0, min(65535, int(scaled)))

    return _axis(x, left, width), _axis(y, top, height)


VK_NAMES: dict[str, int] = {ch: ord(ch.upper()) for ch in "abcdefghijklmnopqrstuvwxyz"}
VK_NAMES.update({ch: ord(ch) for ch in "0123456789"})
VK_NAMES.update(
    {
        "=": 0xBB, "+": 0xBB, "-": 0xBD, "[": 0xDB, "]": 0xDD, "'": 0xDE,
        ";": 0xBA, "\\": 0xDC, ",": 0xBC, "/": 0xBF, ".": 0xBE, "`": 0xC0,
        "return": 0x0D, "enter": 0x0D, "tab": 0x09, "space": 0x20,
        "backspace": 0x08, "delete": 0x2E, "escape": 0x1B, "esc": 0x1B,
        "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
        "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
        "capslock": 0x14,
        "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73,
        "f5": 0x74, "f6": 0x75, "f7": 0x76, "f8": 0x77,
        "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
        "win": 0x5B, "cmd": 0x5B, "meta": 0x5B,
        "shift": 0xA0, "alt": 0xA4, "option": 0xA4, "ctrl": 0xA2, "control": 0xA2,
    }
)

EXTENDED_VKS = frozenset({
    0x2D, 0x2E, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28,
    0x90, 0x2C, 0x91, 0x5B, 0x5C, 0xA3, 0xA5,
})

BUTTON_FLAGS = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


def virtual_key(key: str) -> int:
    vk = VK_NAMES.get((key or "").strip().lower())
    if vk is None:
        raise ValueError(f"Unsupported key on Windows: {key!r}")
    return vk


class WindowsInputBackend:
    """Pure-ctypes tagged SendInput backend for mouse and keyboard control."""

    name = "sendinput"
    max_type_chars = MAX_TYPE_CHARS

    def __init__(self) -> None:
        if sys.platform != "win32":
            raise RuntimeError("WindowsInputBackend requires Windows.")
        ensure_dpi_aware()
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
        self._user32.SendInput.restype = wintypes.UINT

    def _dispatch(self, inputs: list[INPUT]) -> None:
        if not inputs:
            return
        array = (INPUT * len(inputs))(*inputs)
        sent = self._user32.SendInput(len(inputs), array, ctypes.sizeof(INPUT))
        if sent != len(inputs):
            err = ctypes.get_last_error()
            raise OSError(
                err or 1,
                f"SendInput failed ({sent}/{len(inputs)}); target window may be elevated (UIPI).",
            )

    def _virtual_screen(self) -> tuple[int, int, int, int]:
        m = self._user32.GetSystemMetrics
        return m(SM_XVIRTUALSCREEN), m(SM_YVIRTUALSCREEN), m(SM_CXVIRTUALSCREEN), m(SM_CYVIRTUALSCREEN)

    def _move_inputs(self, x: float, y: float) -> list[INPUT]:
        left, top, width, height = self._virtual_screen()
        nx, ny = normalize_absolute(x, y, left, top, width, height)
        return [_mouse_input(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, nx, ny)]

    def _vk_input(self, vk: int, up: bool) -> INPUT:
        scan = int(self._user32.MapVirtualKeyW(vk, 0)) & 0xFF
        flags = KEYEVENTF_KEYUP if up else 0
        if vk in EXTENDED_VKS:
            flags |= KEYEVENTF_EXTENDEDKEY
        return _key_input(vk=vk, scan=scan, flags=flags)

    def move(self, x: float, y: float) -> None:
        self._dispatch(self._move_inputs(x, y))

    def click(self, x: float | None = None, y: float | None = None, button: str = "left", count: int = 1) -> None:
        down_flag, up_flag = BUTTON_FLAGS.get(button, BUTTON_FLAGS["left"])
        if x is not None and y is not None:
            self.move(x, y)
            time.sleep(0.01)
        for i in range(max(1, count)):
            if i:
                time.sleep(0.05)
            self._dispatch([_mouse_input(down_flag), _mouse_input(up_flag)])

    def scroll(self, dy: int = 0, dx: int = 0, x: float | None = None, y: float | None = None) -> None:
        inputs: list[INPUT] = []
        if x is not None and y is not None:
            inputs.extend(self._move_inputs(x, y))
        if dy:
            inputs.append(_mouse_input(MOUSEEVENTF_WHEEL, data=dy * WHEEL_DELTA))
        if dx:
            inputs.append(_mouse_input(MOUSEEVENTF_HWHEEL, data=-dx * WHEEL_DELTA))
        self._dispatch(inputs)

    def press(self, keys: list[str]) -> None:
        """Press a key or chord (e.g. ['ctrl', 'l'] or ['enter'])."""
        vks = [virtual_key(k) for k in keys if k]
        if not vks:
            return
        inputs = [self._vk_input(vk, up=False) for vk in vks]
        inputs.extend(self._vk_input(vk, up=True) for vk in reversed(vks))
        self._dispatch(inputs)

    def type_text(self, text: str) -> None:
        """Type Unicode text character-by-character with TYPE_GAP_S spacing."""
        if len(text) > self.max_type_chars:
            raise ValueError(f"Text length {len(text)} exceeds max_type_chars ({self.max_type_chars}).")
        normalized = text.replace("\r\n", "\n")
        for idx, ch in enumerate(normalized):
            if idx:
                time.sleep(TYPE_GAP_S)
            if ch in ("\n", "\r"):
                vk = VK_NAMES["return"]
                self._dispatch([self._vk_input(vk, up=False), self._vk_input(vk, up=True)])
            elif ch == "\t":
                vk = VK_NAMES["tab"]
                self._dispatch([self._vk_input(vk, up=False), self._vk_input(vk, up=True)])
            else:
                units = ch.encode("utf-16-le")
                inputs: list[INPUT] = []
                for i in range(0, len(units), 2):
                    code_unit = units[i] | (units[i + 1] << 8)
                    inputs.append(_key_input(scan=code_unit, flags=KEYEVENTF_UNICODE))
                    inputs.append(_key_input(scan=code_unit, flags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))
                self._dispatch(inputs)
        if normalized:
            time.sleep(0.005)
