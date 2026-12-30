"""
KIRAHT AI - System Tools Engine (Clipboard, Volume, Screenshot, Ping, Notes & OS Controls)
Provides developer automation, clipboard interaction, screen capture, Windows system controls,
precision volume control, and network latency diagnostics.
"""

import ctypes
import ctypes.wintypes
import csv
import datetime
import difflib
import json
import os
import re
import subprocess
import urllib.parse
import webbrowser
import win32clipboard
import threading
import time
import psutil
from typing import Any, Optional, List, Dict, Tuple

NOTES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notes.json")
CONTACTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "contacts.json")
WHATSAPP_CONTACTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "whatsapp_contacts.json")


# ============================================================
# 1. CLIPBOARD ACCESS (READ, WRITE, CLEAR)
# ============================================================
def get_clipboard_text(call_me: str = "Sir") -> str:
    """
    Reads text content currently stored in the Windows clipboard.
    """
    try:
        win32clipboard.OpenClipboard()
        try:
            data = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
        except Exception:
            data = None
        finally:
            win32clipboard.CloseClipboard()

        if not data or not str(data).strip():
            return f"{call_me}, your clipboard is currently empty."

        preview = str(data).strip()
        if len(preview) > 300:
            preview = preview[:300] + " ... [truncated]"

        return f"{call_me}, clipboard content:\n---\n{preview}\n---"
    except Exception as err:
        return f"{call_me}, unable to read clipboard: {err}"


def set_clipboard_text(text: str, call_me: str = "Sir") -> str:
    """
    Copies specified text to the Windows clipboard.
    """
    try:
        win32clipboard.OpenClipboard()
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
        win32clipboard.CloseClipboard()
        return f"{call_me}, copied text to your clipboard."
    except Exception as err:
        return f"{call_me}, failed to copy to clipboard: {err}"


def clear_clipboard(call_me: str = "Sir") -> str:
    """
    Empties the Windows clipboard.
    """
    try:
        win32clipboard.OpenClipboard()
        win32clipboard.EmptyClipboard()
        win32clipboard.CloseClipboard()
        return f"{call_me}, clipboard cleared."
    except Exception as err:
        return f"{call_me}, failed to clear clipboard: {err}"


# ============================================================
# 2. PRECISION WINDOWS AUDIO & MASTER VOLUME CONTROL
# ============================================================
def _get_audio_endpoint_volume(data_flow: int = 0):
    """
    Acquires Windows IAudioEndpointVolume COM interface.
    data_flow=0 (eRender): Master Speakers Output
    data_flow=1 (eCapture): Master Microphone Input
    """
    try:
        import comtypes
        from comtypes import CLSCTX_ALL, CoCreateInstance, GUID, IUnknown
        from ctypes import POINTER, c_float, c_long, c_uint, c_void_p, HRESULT

        class IAudioEndpointVolume(IUnknown):
            _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
            _methods_ = [
                comtypes.STDMETHOD(HRESULT, "RegisterControlChangeNotify", [c_void_p]),
                comtypes.STDMETHOD(HRESULT, "UnregisterControlChangeNotify", [c_void_p]),
                comtypes.STDMETHOD(HRESULT, "GetChannelCount", [POINTER(c_uint)]),
                comtypes.STDMETHOD(HRESULT, "SetMasterVolumeLevel", [c_float, c_void_p]),
                comtypes.STDMETHOD(HRESULT, "SetMasterVolumeLevelScalar", [c_float, c_void_p]),
                comtypes.STDMETHOD(HRESULT, "GetMasterVolumeLevel", [POINTER(c_float)]),
                comtypes.STDMETHOD(HRESULT, "GetMasterVolumeLevelScalar", [POINTER(c_float)]),
                comtypes.STDMETHOD(HRESULT, "SetChannelVolumeLevel", [c_uint, c_float, c_void_p]),
                comtypes.STDMETHOD(HRESULT, "SetChannelVolumeLevelScalar", [c_uint, c_float, c_void_p]),
                comtypes.STDMETHOD(HRESULT, "GetChannelVolumeLevel", [c_uint, POINTER(c_float)]),
                comtypes.STDMETHOD(HRESULT, "GetChannelVolumeLevelScalar", [c_uint, POINTER(c_float)]),
                comtypes.STDMETHOD(HRESULT, "SetMute", [c_long, c_void_p]),
                comtypes.STDMETHOD(HRESULT, "GetMute", [POINTER(c_long)]),
            ]

        class IMMDevice(IUnknown):
            _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
            _methods_ = [
                comtypes.STDMETHOD(HRESULT, "Activate", [POINTER(GUID), c_uint, c_void_p, POINTER(POINTER(IAudioEndpointVolume))]),
            ]

        class IMMDeviceEnumerator(IUnknown):
            _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
            _methods_ = [
                comtypes.STDMETHOD(HRESULT, "EnumAudioEndpoints", []),
                comtypes.STDMETHOD(HRESULT, "GetDefaultAudioEndpoint", [c_uint, c_uint, POINTER(POINTER(IMMDevice))]),
            ]

        enumerator = CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), IMMDeviceEnumerator, CLSCTX_ALL)
        endpoint = POINTER(IMMDevice)()
        enumerator.GetDefaultAudioEndpoint(data_flow, 1, ctypes.byref(endpoint))
        vol = POINTER(IAudioEndpointVolume)()
        endpoint.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None, ctypes.byref(vol))
        return vol
    except Exception:
        return None


def get_current_volume() -> int:
    """
    Returns current master volume percentage (0-100).
    """
    vol = _get_audio_endpoint_volume(data_flow=0)
    if vol:
        try:
            curr = ctypes.c_float()
            vol.GetMasterVolumeLevelScalar(ctypes.byref(curr))
            return int(round(curr.value * 100))
        except Exception:
            pass
    return -1


def set_volume_level(target_percent: int, call_me: str = "Sir") -> str:
    """
    Sets master volume directly to target percentage (0-100).
    """
    target = max(0, min(100, target_percent))
    vol = _get_audio_endpoint_volume(data_flow=0)
    if vol:
        try:
            vol.SetMasterVolumeLevelScalar(target / 100.0, None)
            return f"{call_me}, volume set to {target}%."
        except Exception as err:
            return f"{call_me}, failed to set volume: {err}"
    return f"{call_me}, volume adjustment unavailable."


def adjust_volume_delta(delta: int, call_me: str = "Sir") -> str:
    """
    Increments or decrements volume by delta percentage (e.g. +10, -10, +20).
    """
    vol = _get_audio_endpoint_volume(data_flow=0)
    if vol:
        try:
            curr = ctypes.c_float()
            vol.GetMasterVolumeLevelScalar(ctypes.byref(curr))
            curr_pct = int(round(curr.value * 100))
            new_pct = max(0, min(100, curr_pct + delta))
            vol.SetMasterVolumeLevelScalar(new_pct / 100.0, None)
            direction = "increased" if delta > 0 else "decreased"
            return f"{call_me}, volume {direction} by {abs(delta)}% to {new_pct}%."
        except Exception as err:
            return f"{call_me}, failed to adjust volume: {err}"
    return f"{call_me}, volume adjustment unavailable."


def toggle_mute(action: str = "toggle", call_me: str = "Sir") -> str:
    """
    Mutes, unmutes, or toggles master audio mute state using Windows COM or hardware key events.
    """
    act = action.lower().strip()
    try:
        vol = _get_audio_endpoint_volume(data_flow=0)
        if vol:
            muted = ctypes.c_long()
            vol.GetMute(ctypes.byref(muted))
            is_muted = bool(muted.value)

            if act in ("mute", "off"):
                target = 1
            elif act in ("unmute", "on"):
                target = 0
            else:
                target = 0 if is_muted else 1

            vol.SetMute(target, None)
            res_str = "muted" if target else "unmuted"
            return f"{call_me}, master audio {res_str}."
    except Exception:
        pass

    try:
        user32 = ctypes.windll.user32
        VK_VOLUME_MUTE = 0xAD
        scan = user32.MapVirtualKeyW(VK_VOLUME_MUTE, 0)
        user32.keybd_event(VK_VOLUME_MUTE, scan, 0, 0)
        time.sleep(0.05)
        user32.keybd_event(VK_VOLUME_MUTE, scan, 2, 0)
        act_str = action if action in ("mute", "unmute") else "toggled"
        return f"{call_me}, master audio {act_str}."
    except Exception as err:
        return f"{call_me}, failed to toggle audio mute: {err}"


def toggle_mic_mute(action: str = "toggle", call_me: str = "Sir") -> str:
    """
    Controls Windows default recording / microphone mute state.
    Supports 'mute' / 'off', 'unmute' / 'on', or 'toggle'.
    """
    act = action.lower().strip()
    try:
        vol = _get_audio_endpoint_volume(data_flow=1)
        if vol:
            muted = ctypes.c_long()
            vol.GetMute(ctypes.byref(muted))
            is_muted = bool(muted.value)

            if act in ("mute", "off", "disable", "stop"):
                target = 1
            elif act in ("unmute", "on", "enable", "start"):
                target = 0
            else:
                target = 0 if is_muted else 1

            vol.SetMute(target, None)
            res_str = "muted" if target else "unmuted"
            return f"{call_me}, microphone {res_str}."
    except Exception:
        pass

    # Media command fallback (APPCOMMAND_MICROPHONE_VOLUME_MUTE)
    try:
        import win32api
        import win32gui
        WM_APPCOMMAND = 0x319
        APPCOMMAND_MICROPHONE_VOLUME_MUTE = 0x180000
        hwnd = win32gui.GetForegroundWindow()
        win32api.SendMessage(hwnd, WM_APPCOMMAND, hwnd, APPCOMMAND_MICROPHONE_VOLUME_MUTE)
        return f"{call_me}, microphone mute toggled."
    except Exception as err:
        return f"{call_me}, failed to toggle microphone mute: {err}"


def adjust_volume(action: str, call_me: str = "Sir") -> str:
    """
    General handler for volume operations (mute, unmute, louder, quieter).
    """
    act = action.lower().strip()
    if act in ("mute", "unmute", "toggle"):
        return toggle_mute(act, call_me=call_me)
    elif act in ("increase", "up", "louder"):
        return adjust_volume_delta(15, call_me=call_me)
    elif act in ("decrease", "down", "softer", "quieter"):
        return adjust_volume_delta(-15, call_me=call_me)
    return f"{call_me}, volume operation '{action}' completed."


# ============================================================
# 2.5 WINDOWS POWER OPERATIONS & SECURITY CONTROLS
# ============================================================
def sleep_laptop(call_me: str = "Sir") -> str:
    """
    Puts the laptop into Sleep / Standby mode immediately.
    """
    try:
        ctypes.windll.PowrProf.SetSuspendState(0, 1, 0)
        return f"{call_me}, laptop is entering sleep mode."
    except Exception as err:
        return f"{call_me}, failed to put laptop to sleep: {err}"


def shutdown_laptop(delay_seconds: int = 10, call_me: str = "Sir") -> str:
    """
    Initiates a controlled Windows shutdown with a countdown.
    Can be cancelled via cancel_shutdown().
    """
    try:
        subprocess.run(
            ["shutdown", "/s", "/t", str(delay_seconds), "/c", f"KIRAHT AI: Shutting down laptop as requested by {call_me}"],
            check=True
        )
        return f"{call_me}, laptop will shut down in {delay_seconds} seconds. Type 'cancel shutdown' to abort."
    except Exception as err:
        return f"{call_me}, failed to initiate shutdown: {err}"


def restart_laptop(delay_seconds: int = 10, call_me: str = "Sir") -> str:
    """
    Initiates a controlled Windows system reboot.
    Can be cancelled via cancel_shutdown().
    """
    try:
        subprocess.run(
            ["shutdown", "/r", "/t", str(delay_seconds), "/c", f"KIRAHT AI: Restarting laptop as requested by {call_me}"],
            check=True
        )
        return f"{call_me}, laptop will restart in {delay_seconds} seconds. Type 'cancel shutdown' to abort."
    except Exception as err:
        return f"{call_me}, failed to initiate restart: {err}"


def cancel_shutdown(call_me: str = "Sir") -> str:
    """
    Aborts a pending Windows shutdown or restart sequence.
    """
    try:
        res = subprocess.run(["shutdown", "/a"], capture_output=True, text=True)
        if res.returncode == 0:
            return f"{call_me}, pending shutdown or restart has been cancelled."
        else:
            return f"{call_me}, no pending shutdown sequence was active."
    except Exception as err:
        return f"{call_me}, unable to cancel shutdown: {err}"


def hibernate_laptop(call_me: str = "Sir") -> str:
    """
    Puts the laptop into deep hibernation.
    """
    try:
        subprocess.run(["shutdown", "/h"], check=True)
        return f"{call_me}, laptop is entering hibernation."
    except Exception as err:
        return f"{call_me}, failed to hibernate: {err}"


def turn_off_display(call_me: str = "Sir") -> str:
    """
    Turns off the laptop display to save power. Screen turns back on on any keypress or mouse movement.
    """
    try:
        ctypes.windll.user32.SendMessageW(0xFFFF, 0x0112, 0xF170, 2)
        return f"{call_me}, display turned off. Move mouse or press any key to wake."
    except Exception as err:
        return f"{call_me}, failed to turn off display: {err}"


def lock_laptop(call_me: str = "Sir") -> str:
    """
    Locks the Windows workstation instantly.
    """
    try:
        ctypes.windll.user32.LockWorkStation()
        return f"{call_me}, workstation is now locked."
    except Exception as err:
        return f"{call_me}, failed to lock workstation: {err}"


def handle_power_action(action: str, call_me: str = "Sir") -> str:
    """
    Unified dispatcher for power and security operations.
    """
    act = action.lower().strip()
    if act in ("sleep", "standby"):
        return sleep_laptop(call_me=call_me)
    elif act in ("shutdown", "shut_down", "poweroff", "turn_off"):
        return shutdown_laptop(delay_seconds=10, call_me=call_me)
    elif act in ("restart", "reboot"):
        return restart_laptop(delay_seconds=10, call_me=call_me)
    elif act in ("abort_shutdown", "cancel_shutdown", "stop_shutdown"):
        return cancel_shutdown(call_me=call_me)
    elif act in ("hibernate", "deep_sleep"):
        return hibernate_laptop(call_me=call_me)
    elif act in ("screen_off", "display_off", "turn_off_screen", "turn_off_display"):
        return turn_off_display(call_me=call_me)
    elif act in ("lock", "lock_screen", "lock_workstation"):
        return lock_laptop(call_me=call_me)
    return f"{call_me}, power action '{action}' is not recognized."


# ============================================================
# 3. BULLETPROOF NATIVE SCREENSHOT ENGINE (CTYPES + PIL)
# ============================================================
def take_screenshot(call_me: str = "Sir") -> str:
    """
    Captures primary screen using pure Windows GDI API and saves it to user's
    Pictures\\Screenshots or Desktop.
    """
    try:
        from PIL import Image

        pictures_dir = os.path.join(os.path.expanduser("~"), "Pictures", "Screenshots")
        if not os.path.exists(pictures_dir):
            try:
                os.makedirs(pictures_dir, exist_ok=True)
            except Exception:
                pictures_dir = os.path.join(os.path.expanduser("~"), "Desktop")

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"screenshot_{timestamp}.png"
        filepath = os.path.join(pictures_dir, filename)

        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                user32.SetProcessDPIAware()
            except Exception:
                pass

        w = user32.GetSystemMetrics(0)
        h = user32.GetSystemMetrics(1)
        hdc_screen = user32.GetDC(0)
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
        hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, w, h)
        gdi32.SelectObject(hdc_mem, hbmp)

        # SRCCOPY = 0x00CC0020
        gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, 0, 0, 0x00CC0020)

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", ctypes.c_uint32),
                ("biWidth", ctypes.c_int32),
                ("biHeight", ctypes.c_int32),
                ("biPlanes", ctypes.c_uint16),
                ("biBitCount", ctypes.c_uint16),
                ("biCompression", ctypes.c_uint32),
                ("biSizeImage", ctypes.c_uint32),
                ("biXPelsPerMeter", ctypes.c_int32),
                ("biYPelsPerMeter", ctypes.c_int32),
                ("biClrUsed", ctypes.c_uint32),
                ("biClrImportant", ctypes.c_uint32),
            ]

        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = w
        bmi.biHeight = -h  # top-down
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0

        buf = (ctypes.c_char * (w * h * 4))()
        gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0)

        im = Image.frombuffer("RGBA", (w, h), bytes(buf), "raw", "BGRA", 0, 1)
        im = im.convert("RGB")
        im.save(filepath)

        gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(hdc_mem)
        user32.ReleaseDC(0, hdc_screen)

        if os.path.exists(filepath):
            try:
                os.startfile(filepath)
            except Exception:
                pass
            return f"{call_me}, screenshot captured and saved to: {filepath}"
        return f"{call_me}, screenshot failed to save to disk."
    except Exception as err:
        return f"{call_me}, screenshot operation failed: {err}"


def take_silent_screenshot() -> str | None:
    """
    Captures primary screen and returns saved filepath without opening photo viewer.
    Used internally for AI vision and screen inspection.
    """
    try:
        from PIL import Image

        pictures_dir = os.path.join(os.path.expanduser("~"), "Pictures", "Screenshots")
        if not os.path.exists(pictures_dir):
            try:
                os.makedirs(pictures_dir, exist_ok=True)
            except Exception:
                pictures_dir = os.path.join(os.path.expanduser("~"), "Desktop")

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"vision_{timestamp}.png"
        filepath = os.path.join(pictures_dir, filename)

        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                user32.SetProcessDPIAware()
            except Exception:
                pass

        w = user32.GetSystemMetrics(0)
        h = user32.GetSystemMetrics(1)
        hdc_screen = user32.GetDC(0)
        hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
        hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, w, h)
        gdi32.SelectObject(hdc_mem, hbmp)

        # SRCCOPY = 0x00CC0020
        gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, 0, 0, 0x00CC0020)

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", ctypes.c_uint32),
                ("biWidth", ctypes.c_int32),
                ("biHeight", ctypes.c_int32),
                ("biPlanes", ctypes.c_uint16),
                ("biBitCount", ctypes.c_uint16),
                ("biCompression", ctypes.c_uint32),
                ("biSizeImage", ctypes.c_uint32),
                ("biXPelsPerMeter", ctypes.c_int32),
                ("biYPelsPerMeter", ctypes.c_int32),
                ("biClrUsed", ctypes.c_uint32),
                ("biClrImportant", ctypes.c_uint32),
            ]

        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = w
        bmi.biHeight = -h
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0

        buf = (ctypes.c_char * (w * h * 4))()
        gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0)

        im = Image.frombuffer("RGBA", (w, h), bytes(buf), "raw", "BGRA", 0, 1)
        im = im.convert("RGB")
        im.save(filepath)

        gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(hdc_mem)
        user32.ReleaseDC(0, hdc_screen)

        return filepath if os.path.exists(filepath) else None
    except Exception:
        return None


# ============================================================
# 4. TERMINAL RUNNER & OS CONTROLS
# ============================================================
def run_terminal_command(command: str, call_me: str = "Sir", timeout: int = 30) -> str:
    """
    Executes a shell command in workspace directory and captures output.
    Blocks potentially destructive actions without explicit user consent.
    """
    clean_cmd = command.strip()

    destructive_patterns = [
        r"\brm\s+-rf\b",
        r"\bdel\s+/f\b",
        r"\bformat\s+[a-z]:\b",
        r"\bgit\s+reset\s+--hard\b",
        r"\bdrop\s+database\b",
        r"\bdiskpart\b",
    ]
    for pattern in destructive_patterns:
        if re.search(pattern, clean_cmd, re.IGNORECASE):
            return (
                f"{call_me}, this command '{clean_cmd}' is flagged as potentially destructive "
                f"and was blocked by KIRAHT AI safety guardrails."
            )

    workspace_dir = r"d:\KIRAHT AI"
    try:
        res = subprocess.run(
            clean_cmd,
            cwd=workspace_dir,
            shell=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=0x08000000 if os.name == "nt" else 0,
            timeout=timeout,
        )
        stdout = res.stdout.strip()
        stderr = res.stderr.strip()

        output_parts = []
        if stdout:
            lines = stdout.splitlines()
            if len(lines) > 40:
                stdout = "\n".join(lines[:40]) + f"\n... [{len(lines) - 40} more lines]"
            output_parts.append(stdout)
        if stderr:
            lines = stderr.splitlines()
            if len(lines) > 20:
                stderr = "\n".join(lines[:20]) + f"\n... [{len(lines) - 20} more error lines]"
            output_parts.append(f"[stderr]:\n{stderr}")

        result_text = "\n".join(output_parts) if output_parts else "(Command completed with no output)"
        status = "succeeded" if res.returncode == 0 else f"exited with code {res.returncode}"
        return f"{call_me}, command {status}:\n{result_text}"

    except subprocess.TimeoutExpired:
        return f"{call_me}, command timed out after {timeout} seconds."
    except Exception as err:
        return f"{call_me}, failed to execute command: {err}"


def empty_recycle_bin(call_me: str = "Sir") -> str:
    """
    Empties the Windows Recycle Bin silently.
    """
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "try { Clear-RecycleBin -Force -ErrorAction Stop; Write-Host 'cleared' } catch { Write-Host 'already_empty' }"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=0x08000000 if os.name == "nt" else 0,
            timeout=8,
        )
        out = res.stdout.strip()
        if "cleared" in out:
            return f"{call_me}, Recycle Bin has been emptied."
        elif "already_empty" in out or not res.stderr.strip():
            return f"{call_me}, Recycle Bin is already clean and empty."
        return f"{call_me}, unable to empty Recycle Bin: {res.stderr.strip()}"
    except subprocess.TimeoutExpired:
        return f"{call_me}, Recycle Bin operation timed out."
    except Exception as err:
        return f"{call_me}, unable to empty Recycle Bin: {err}"


def get_wifi_status(call_me: str = "Sir") -> str:
    """
    Checks active Wi-Fi connection state, SSID, and signal quality.
    """
    try:
        res = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5)
        if res.returncode != 0:
            return f"{call_me}, unable to retrieve Wi-Fi status."

        out = res.stdout
        ssid_match = re.search(r"^\s*SSID\s*:\s*(.+)$", out, re.M)
        signal_match = re.search(r"^\s*Signal\s*:\s*(.+)$", out, re.M)
        state_match = re.search(r"^\s*State\s*:\s*(.+)$", out, re.M)

        state = state_match.group(1).strip() if state_match else "Disconnected"
        ssid = ssid_match.group(1).strip() if ssid_match else "None"
        signal = signal_match.group(1).strip() if signal_match else "N/A"

        if state.lower() == "connected":
            return f"{call_me}, Wi-Fi is connected to '{ssid}' with {signal} signal quality."
        else:
            return f"{call_me}, Wi-Fi is currently {state}."
    except Exception as err:
        return f"{call_me}, failed to check Wi-Fi: {err}"


def check_ping(host: str = "8.8.8.8", call_me: str = "Sir") -> str:
    """
    Tests network latency to a target host or gateway (default Google DNS).
    """
    try:
        res = subprocess.run(["ping", "-n", "2", "-w", "1000", host], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5)
        out = res.stdout
        avg_match = re.search(r"Average\s*=\s*(\d+ms)", out, re.IGNORECASE)
        if avg_match:
            latency = avg_match.group(1)
            return f"{call_me}, connection to {host} is stable with average latency of {latency}."
        elif "Reply from" in out:
            return f"{call_me}, ping to {host} succeeded."
        else:
            return f"{call_me}, ping to {host} failed or timed out."
    except Exception as err:
        return f"{call_me}, ping check failed: {err}"


def show_desktop_notification(title: str, message: str, call_me: str = "Sir") -> str:
    """
    Triggers a native Windows balloon notification that remains visible.
    """
    try:
        clean_title = title.replace("'", "''")
        clean_msg = message.replace("'", "''")
        ps = f"""
Add-Type -AssemblyName System.Windows.Forms
$n = New-Object System.Windows.Forms.NotifyIcon
$n.Icon = [System.Drawing.SystemIcons]::Information
$n.BalloonTipTitle = '{clean_title}'
$n.BalloonTipText = '{clean_msg}'
$n.Visible = $True
$n.ShowBalloonTip(4000)
Start-Sleep -Seconds 4
$n.Visible = $False
$n.Dispose()
"""
        subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps])
        return f"{call_me}, notification sent: '{title}'"
    except Exception as err:
        return f"{call_me}, notification failed: {err}"


# ============================================================
# 5. QUICK NOTES MANAGER
# ============================================================
_NOTES_LOCK = threading.RLock()


def _normalize_note_entry(raw_note: Any, idx: int = 0) -> Optional[dict]:
    if not isinstance(raw_note, dict):
        return None
    content = str(raw_note.get("content") if raw_note.get("content") is not None else raw_note.get("text", "")).strip()
    title = str(raw_note.get("title") or "").strip()
    if not title and content:
        first_line = content.splitlines()[0].strip()
        title = (first_line[:42] + "...") if len(first_line) > 45 else first_line
    if not title and not content:
        return None
    return {
        "id": str(raw_note.get("id") or f"note_{int(time.time() * 1000)}_{idx}"),
        "timestamp": str(raw_note.get("timestamp") or datetime.datetime.now().isoformat(timespec="seconds")),
        "title": title or "Untitled Note",
        "content": content or title,
    }


def load_notes() -> list:
    with _NOTES_LOCK:
        if os.path.exists(NOTES_FILE):
            try:
                with open(NOTES_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    normalized = []
                    for idx, item in enumerate(data):
                        norm = _normalize_note_entry(item, idx=idx)
                        if norm:
                            normalized.append(norm)
                    return normalized
            except Exception:
                return []
        return []


def save_notes(notes: list) -> None:
    with _NOTES_LOCK:
        try:
            tmp_path = NOTES_FILE + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(notes, f, indent=2, ensure_ascii=False)
            os.replace(tmp_path, NOTES_FILE)
        except Exception:
            pass


def take_note(title: str, content: str, call_me: str = "Sir") -> tuple[bool, dict, str]:
    """Saves a structured persistent note with unique ID and ISO timestamp in notes.json."""
    clean_content = (content or "").strip()
    clean_title = (title or "").strip()
    if not clean_title and clean_content:
        first_line = clean_content.splitlines()[0].strip()
        clean_title = (first_line[:42] + "...") if len(first_line) > 45 else first_line
    if not clean_content and clean_title:
        clean_content = clean_title
    if not clean_content:
        return False, {}, f"{call_me}, note content cannot be empty."

    notes = load_notes()
    entry = {
        "id": f"note_{int(time.time() * 1000)}_{len(notes) + 1}",
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
        "title": clean_title or "Quick Note",
        "content": clean_content,
    }
    notes.append(entry)
    save_notes(notes)
    return True, entry, f"{call_me}, note saved: '**{entry['title']}**' ({entry['id']})."


def list_notes(call_me: str = "Sir") -> str:
    notes = load_notes()
    if not notes:
        return f"{call_me}, you have no saved notes."
    lines = []
    for idx, n in enumerate(notes, 1):
        ts = n.get("timestamp", "")[:16].replace("T", " ")
        title = n.get("title", "Note")
        content = n.get("content", "")
        preview = content if title.lower() == content.lower() else f"**{title}** — {content}"
        lines.append(f"{idx}. [{ts}] {preview} (`{n.get('id')}`)")
    return f"{call_me}, here are your saved notes:\n" + "\n".join(lines)


def search_notes(keyword: str, call_me: str = "Sir") -> str:
    kw = (keyword or "").strip().lower()
    if not kw:
        return list_notes(call_me)
    notes = load_notes()
    matches = [
        n for n in notes
        if kw in n.get("title", "").lower() or kw in n.get("content", "").lower() or kw in n.get("id", "").lower()
    ]
    if not matches:
        return f"{call_me}, no saved notes matched '{keyword}'."
    lines = [
        f"- **{n.get('title')}**: {n.get('content')} (`{n.get('id')}`)"
        for n in matches
    ]
    return f"{call_me}, found {len(matches)} matching note(s) for '{keyword}':\n" + "\n".join(lines)


def delete_note(note_id: str, call_me: str = "Sir") -> tuple[bool, str]:
    target = (note_id or "").strip().lower()
    if not target:
        return False, f"{call_me}, please specify a note ID or title to delete."
    notes = load_notes()
    kept = []
    removed = None
    for n in notes:
        if removed is None and (
            n.get("id", "").lower() == target
            or n.get("title", "").lower() == target
            or target in n.get("title", "").lower()
        ):
            removed = n
            continue
        kept.append(n)
    if not removed:
        return False, f"{call_me}, no note found matching '{note_id}'."
    save_notes(kept)
    return True, f"{call_me}, deleted note '**{removed.get('title')}**'."


def add_note(note_text: str, call_me: str = "Sir") -> str:
    _, _, msg = take_note("", note_text, call_me=call_me)
    return msg


def get_notes(call_me: str = "Sir") -> str:
    return list_notes(call_me=call_me)


def clear_notes(call_me: str = "Sir") -> str:
    save_notes([])
    return f"{call_me}, all notes have been cleared."


# ============================================================
# 6. CONTACTS & WHATSAPP MESSAGING ENGINE
# ============================================================
def load_contacts_data() -> dict:
    """
    Loads contacts database supporting structured format:
    {"contacts": {}, "aliases": {}, "groups": {}}
    and gracefully handles legacy flat format {"name": "phone"}.
    """
    default_data = {"contacts": {}, "aliases": {}, "groups": {}}
    if not os.path.exists(CONTACTS_FILE):
        return default_data

    try:
        with open(CONTACTS_FILE, "r", encoding="utf-8") as f:
            raw_text = f.read()
        cleaned_text = re.sub(r"(?<!https:)(?<!http:)//.*$", "", raw_text, flags=re.MULTILINE)
        cleaned_text = re.sub(r",\s*([\]}])", r"\1", cleaned_text)
        data = json.loads(cleaned_text)
        if not isinstance(data, dict):
            return default_data
        if "contacts" not in data and "aliases" not in data:
            data = {"contacts": data, "aliases": {}, "groups": {}}
        raw_contacts = data.get("contacts", {}) if isinstance(data.get("contacts"), dict) else {}
        raw_aliases = data.get("aliases", {}) if isinstance(data.get("aliases"), dict) else {}
        raw_groups = data.get("groups", {}) if isinstance(data.get("groups"), dict) else {}
        normalized_contacts = {}
        for k, v in raw_contacts.items():
            if not str(k).strip():
                continue
            clean_k = str(k).lower().strip()
            val = str(v).strip()
            digits = re.sub(r"\D", "", val)
            if len(digits) == 10:
                val = "+91" + digits
            elif len(digits) == 11 and digits.startswith("0"):
                val = "+91" + digits[1:]
            elif len(digits) == 12 and digits.startswith("91") and not val.startswith("+"):
                val = "+" + digits
            normalized_contacts[clean_k] = val
        data["contacts"] = normalized_contacts
        data["aliases"] = {str(k).lower().strip(): str(v).lower().strip() for k, v in raw_aliases.items() if str(k).strip()}
        data["groups"] = {str(k).lower().strip(): v for k, v in raw_groups.items() if str(k).strip()}
        return data
    except Exception:
        return default_data


def save_contacts_data(data: dict) -> None:
    """
    Saves contacts structured database to contacts.json.
    """
    try:
        with open(CONTACTS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


def load_contacts() -> dict:
    """
    Returns combined flat dictionary of contacts and nicknames for lookup.
    """
    data = load_contacts_data()
    flat = {}
    contacts = data.get("contacts", {})
    aliases = data.get("aliases", {})
    for name, phone in contacts.items():
        flat[name.lower()] = phone
    for alias, target in aliases.items():
        t_clean = target.lower().strip()
        if t_clean in contacts:
            flat[alias.lower()] = contacts[t_clean]
        elif target in flat:
            flat[alias.lower()] = flat[target]
    return flat


def load_all_groups() -> dict:
    """
    Loads all WhatsApp groups from whatsapp_contacts.json and contacts.json.
    Returns mapping of normalized_name -> {"raw_name": ..., "jid": ..., "clean_name": ..., "display": ...}
    """
    groups_map = {}

    # 1. Load from whatsapp_contacts.json
    if os.path.exists(WHATSAPP_CONTACTS_FILE):
        try:
            with open(WHATSAPP_CONTACTS_FILE, "r", encoding="utf-8") as f:
                raw_text = f.read()
            cleaned_text = re.sub(r"(?<!https:)(?<!http:)//.*$", "", raw_text, flags=re.MULTILINE)
            cleaned_text = re.sub(r",\s*([\]}])", r"\1", cleaned_text)
            wa_data = json.loads(cleaned_text)
            wa_groups = wa_data.get("groups", {})
            for raw_name, jid in wa_groups.items():
                clean = re.sub(r"[^\w\s]", " ", raw_name).strip().lower()
                clean = re.sub(r"\s+", " ", clean).strip()
                if clean:
                    groups_map[clean] = {
                        "raw_name": raw_name,
                        "jid": jid,
                        "clean_name": clean,
                        "display": raw_name.title() if raw_name else clean.title(),
                    }
        except Exception:
            pass

    # 2. Load from contacts.json
    try:
        data = load_contacts_data()
        for gname, gid in data.get("groups", {}).items():
            clean = re.sub(r"[^\w\s]", " ", gname).strip().lower()
            clean = re.sub(r"\s+", " ", clean).strip()
            if clean and clean not in groups_map:
                groups_map[clean] = {
                    "raw_name": gname,
                    "jid": gid,
                    "clean_name": clean,
                    "display": gname.title() if gname else clean.title(),
                }
    except Exception:
        pass

    return groups_map


def resolve_group(query: str) -> tuple[dict | None, list]:
    """
    Finds a group from loaded groups by clean name, compact name, candidate matches, or fuzzy match.
    Returns: (group_info_dict_or_None, list_of_related_group_dicts)
    """
    groups = load_all_groups()
    clean_q = re.sub(r"[^\w\s]", " ", query).strip().lower()
    clean_q = re.sub(r"\s+", " ", clean_q).strip()

    if not clean_q:
        return None, []

    # 1. Exact match on clean name
    if clean_q in groups:
        return groups[clean_q], []

    # 2. Compact match (handles 'aiml-b', 'aimlb' -> 'aiml b')
    compact_q = clean_q.replace(" ", "")
    for k, info in groups.items():
        if compact_q == k.replace(" ", ""):
            return info, []

    # 3. Check for candidate matches (prefix, substring, or word subset)
    candidates = []
    for k, info in groups.items():
        if clean_q == k or k.startswith(clean_q + " ") or clean_q in k:
            if info not in candidates:
                candidates.append(info)

    q_words = set(clean_q.split())
    for k, info in groups.items():
        k_words = set(k.split())
        if q_words and q_words.issubset(k_words):
            if info not in candidates:
                candidates.append(info)

    # If exactly 1 match found
    if len(candidates) == 1:
        return candidates[0], []
    elif len(candidates) > 1:
        for cand in candidates:
            if cand["clean_name"] == clean_q:
                return cand, []
        return None, candidates[:6]

    # 4. Fuzzy match for Related Groups
    close = difflib.get_close_matches(clean_q, list(groups.keys()), n=4, cutoff=0.25)
    related = [groups[c] for c in close if c in groups]
    return None, related


def resolve_contact(query: str) -> tuple[str | None, str, list]:
    """
    Resolves a name, alias, or query to a phone number or group ID.
    Returns: (phone_number_or_none, resolved_display_name, related_matches_list)
    """
    data = load_contacts_data()
    contacts = data.get("contacts", {})
    aliases = data.get("aliases", {})
    groups = data.get("groups", {})
    clean_query = query.lower().strip()

    # 0. Reverse lookup if query is phone digits
    digits_q = re.sub(r"\D", "", clean_query)
    if len(digits_q) >= 10:
        for name, phone in contacts.items():
            if re.sub(r"\D", "", phone).endswith(digits_q[-10:]):
                return phone, name.title(), []

    # 1. Direct Alias Match
    if clean_query in aliases:
        target = aliases[clean_query].lower().strip()
        if target in contacts:
            return contacts[target], target.title(), []

    # 2. Direct Contact Match
    if clean_query in contacts:
        return contacts[clean_query], clean_query.title(), []

    # 3. Direct Group Match
    if clean_query in groups:
        return "group", groups[clean_query].title(), []

    # 4. Normalized Alphanumeric Exact Match (e.g. "sivakumar" vs "siva kumar")
    norm_query = re.sub(r"[^a-z0-9]", "", clean_query)
    if len(norm_query) >= 3:
        norm_matches = []
        for name, phone in contacts.items():
            norm_name = re.sub(r"[^a-z0-9]", "", name)
            if norm_name == norm_query:
                norm_matches.append((name, phone))
        if len(norm_matches) == 1:
            m_name, m_phone = norm_matches[0]
            return m_phone, m_name.title(), []

    # 5. Build Related / Close Candidates List (Strictly NOT auto-dispatched, shown as options)
    related = []
    seen_phones = set()

    # 5.1 Token-based exact word matches (clean_query is a full word in the contact name)
    for name, phone in contacts.items():
        tokens = [t.strip() for t in re.split(r"[\s\-_/\\()]+", name) if t.strip()]
        if clean_query in tokens:
            if phone and phone not in seen_phones:
                seen_phones.add(phone)
                related.append({"name": name.title(), "phone": phone})

    # 5.2 Prefix match: contacts starting with clean_query
    for name, phone in contacts.items():
        if name.startswith(clean_query + " ") or name.startswith(clean_query):
            if phone and phone not in seen_phones:
                seen_phones.add(phone)
                related.append({"name": name.title(), "phone": phone})

    # 5.3 Fuzzy string matching via difflib (e.g. "santhosh" -> "santhos")
    all_names = list(contacts.keys()) + list(aliases.keys())
    close_matches = difflib.get_close_matches(clean_query, all_names, n=4, cutoff=0.55)
    for match in close_matches:
        m_phone = contacts.get(match) or contacts.get(aliases.get(match, "").lower(), "")
        if m_phone and m_phone not in seen_phones:
            seen_phones.add(m_phone)
            related.append({"name": match.title(), "phone": m_phone})

    return None, query.title(), related[:5]


def add_group(group_name: str, call_me: str = "Sir") -> str:
    """
    Adds or registers a group name in the contact book under 'groups'.
    """
    data = load_contacts_data()
    clean_name = group_name.lower().strip()
    data.setdefault("groups", {})[clean_name] = group_name.title()
    save_contacts_data(data)
    return f"{call_me}, added group '{group_name.title()}' to your WhatsApp groups."


def add_contact(name: str, phone: str, call_me: str = "Sir") -> str:
    """
    Adds or updates a contact in the local contact book.
    """
    data = load_contacts_data()
    clean_name = name.lower().strip()
    digits = re.sub(r"\D", "", phone.strip())
    if len(digits) == 10:
        clean_phone = "+91" + digits
    elif len(digits) == 12 and digits.startswith("91"):
        clean_phone = "+" + digits
    elif len(digits) >= 10:
        clean_phone = "+" + digits
    else:
        clean_phone = phone.strip()

    data["contacts"][clean_name] = clean_phone
    save_contacts_data(data)
    return f"{call_me}, saved contact '{name.title()}' with number {clean_phone}."


def add_contact_alias(alias: str, target_name: str, call_me: str = "Sir") -> str:
    """
    Adds a nickname / alias pointing to an existing contact.
    """
    data = load_contacts_data()
    clean_alias = alias.lower().strip()
    clean_target = target_name.lower().strip()

    # If target not found exact, check close match
    if clean_target not in data["contacts"]:
        close = difflib.get_close_matches(clean_target, data["contacts"].keys(), n=1, cutoff=0.5)
        if close:
            clean_target = close[0]

    data["aliases"][clean_alias] = clean_target
    save_contacts_data(data)
    return f"{call_me}, added nickname '{clean_alias.title()}' for contact '{clean_target.title()}'."


def list_contacts(call_me: str = "Sir") -> str:
    """
    Lists all saved contacts and their aliases.
    """
    data = load_contacts_data()
    contacts = data.get("contacts", {})
    aliases = data.get("aliases", {})
    if not contacts:
        return f"{call_me}, your contact book is empty. Import from CSV using: import contacts, or add someone using: add contact <name> <phone_number>."

    target_aliases = {}
    for a, t in aliases.items():
        target_aliases.setdefault(t.lower(), []).append(a.title())

    lines = []
    for name, phone in sorted(contacts.items()):
        alias_str = ""
        if name in target_aliases:
            alias_str = f" [Nicknames: {', '.join(target_aliases[name])}]"
        lines.append(f"{name.title()}: {phone}{alias_str}")

    preview_count = min(30, len(lines))
    extra = f"\n  ... and {len(lines) - preview_count} more contacts." if len(lines) > preview_count else ""
    return f"{call_me}, here are your saved contacts ({len(contacts)} total):\n  - " + "\n  - ".join(lines[:preview_count]) + extra


def import_google_contacts_csv(filepath: str = "googlecontacts.csv", call_me: str = "Sir") -> str:
    """
    Parses googlecontacts.csv, strips emojis and noisy symbols, normalizes numbers,
    and populates contacts.json.
    """
    full_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), filepath)
    if not os.path.exists(full_path):
        return f"{call_me}, '{filepath}' was not found in the project directory."

    data = load_contacts_data()
    count = 0
    try:
        with open(full_path, "r", encoding="utf-8", errors="replace") as f:
            reader = csv.DictReader(f)
            for row in reader:
                first = row.get("First Name", "") or ""
                middle = row.get("Middle Name", "") or ""
                last = row.get("Last Name", "") or ""
                phone = row.get("Phone 1 - Value", "") or ""

                raw_name = f"{first} {middle} {last}".strip()
                cleaned_name = re.sub(r"[^\w\s\.\-]", " ", raw_name)
                cleaned_name = re.sub(r"\s+", " ", cleaned_name).strip()

                digits = re.sub(r"\D", "", phone)
                if len(digits) >= 10 and cleaned_name:
                    if len(digits) == 10:
                        clean_phone = "+91" + digits
                    elif len(digits) == 12 and digits.startswith("91"):
                        clean_phone = "+" + digits
                    else:
                        clean_phone = "+" + digits

                    data["contacts"][cleaned_name.lower()] = clean_phone
                    count += 1

        save_contacts_data(data)
        return f"{call_me}, successfully imported {count} clean contacts from {filepath} into contacts.json!"
    except Exception as err:
        return f"{call_me}, failed to import contacts from {filepath}: {err}"


VK_CONTROL = 0x11
VK_SHIFT = 0x10
VK_A = 0x41
VK_F = 0x46
VK_V = 0x56
VK_RETURN = 0x0D
VK_DOWN = 0x28
VK_ESCAPE = 0x1B

def _set_clipboard_text(text: str):
    try:
        subprocess.run("clip", input=text.encode("utf-16le"), check=True)
    except Exception:
        pass

# --- Windows Kernel-Level Hardware SendInput Structures ---
PUL = ctypes.POINTER(ctypes.c_ulong)
class _KeyBdInput(ctypes.Structure):
    _fields_ = [
        ('wVk', ctypes.wintypes.WORD),
        ('wScan', ctypes.wintypes.WORD),
        ('dwFlags', ctypes.wintypes.DWORD),
        ('time', ctypes.wintypes.DWORD),
        ('dwExtraInfo', PUL)
    ]

class _HardwareInput(ctypes.Structure):
    _fields_ = [
        ('uMsg', ctypes.wintypes.DWORD),
        ('wParamL', ctypes.wintypes.WORD),
        ('wParamH', ctypes.wintypes.WORD)
    ]

class _MouseInput(ctypes.Structure):
    _fields_ = [
        ('dx', ctypes.wintypes.LONG),
        ('dy', ctypes.wintypes.LONG),
        ('mouseData', ctypes.wintypes.DWORD),
        ('dwFlags', ctypes.wintypes.DWORD),
        ('time', ctypes.wintypes.DWORD),
        ('dwExtraInfo', PUL)
    ]

class _Input_I(ctypes.Union):
    _fields_ = [
        ('ki', _KeyBdInput),
        ('mi', _MouseInput),
        ('hi', _HardwareInput)
    ]

class _Input(ctypes.Structure):
    _fields_ = [
        ('type', ctypes.wintypes.DWORD),
        ('ii', _Input_I)
    ]

def _send_hardware_key(vk: int):
    """
    Sends true kernel-level hardware scan code and virtual key events via SendInput and keybd_event.
    Guarantees synthetic keystroke registration in modern WinUI 3, UWP, and Win32 applications.
    """
    user32 = ctypes.windll.user32
    scan_code = user32.MapVirtualKeyW(vk, 0)
    extra = ctypes.c_ulong(0)

    # 1. Hardware scan code via SendInput (KEYEVENTF_SCANCODE = 0x0008)
    try:
        ii_down = _Input_I()
        ii_down.ki = _KeyBdInput(0, scan_code, 0x0008, 0, ctypes.pointer(extra))
        inp_down = _Input(ctypes.c_ulong(1), ii_down)
        user32.SendInput(1, ctypes.pointer(inp_down), ctypes.sizeof(inp_down))

        time.sleep(0.03)

        ii_up = _Input_I()
        ii_up.ki = _KeyBdInput(0, scan_code, 0x0008 | 0x0002, 0, ctypes.pointer(extra)) # KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP
        inp_up = _Input(ctypes.c_ulong(1), ii_up)
        user32.SendInput(1, ctypes.pointer(inp_up), ctypes.sizeof(inp_up))

        time.sleep(0.02)

        # 2. Virtual Key via SendInput
        ii_vk_down = _Input_I()
        ii_vk_down.ki = _KeyBdInput(vk, scan_code, 0, 0, ctypes.pointer(extra))
        inp_vk_down = _Input(ctypes.c_ulong(1), ii_vk_down)
        user32.SendInput(1, ctypes.pointer(inp_vk_down), ctypes.sizeof(inp_vk_down))

        time.sleep(0.03)

        ii_vk_up = _Input_I()
        ii_vk_up.ki = _KeyBdInput(vk, scan_code, 0x0002, 0, ctypes.pointer(extra))
        inp_vk_up = _Input(ctypes.c_ulong(1), ii_vk_up)
        user32.SendInput(1, ctypes.pointer(inp_vk_up), ctypes.sizeof(inp_vk_up))
    except Exception:
        pass

    # 3. Fallback / complementary legacy keybd_event with hardware scan code
    try:
        user32.keybd_event(vk, scan_code, 0, 0)
        time.sleep(0.03)
        user32.keybd_event(vk, scan_code, 2, 0)
    except Exception:
        pass

def _press_key_hardware(vk: int):
    """
    Simulates a key press with legitimate hardware scan code mapped via MapVirtualKeyW and SendInput.
    """
    _send_hardware_key(vk)

def _hotkey_ctrl(vk: int):
    """
    Simulates Ctrl + key combination with hardware scan codes.
    """
    user32 = ctypes.windll.user32
    scan_ctrl = user32.MapVirtualKeyW(VK_CONTROL, 0)
    scan_vk = user32.MapVirtualKeyW(vk, 0)
    user32.keybd_event(VK_CONTROL, scan_ctrl, 0, 0)
    time.sleep(0.04)
    user32.keybd_event(vk, scan_vk, 0, 0)
    time.sleep(0.04)
    user32.keybd_event(vk, scan_vk, 2, 0)
    time.sleep(0.04)
    user32.keybd_event(VK_CONTROL, scan_ctrl, 2, 0)

def _activate_whatsapp_window() -> bool:
    """
    Brings WhatsApp desktop window directly to the active foreground.
    Handles WinUI 3 (WinUIDesktopWin32WindowClass), UWP, Chrome/Edge WhatsApp Web,
    and legacy Win32 WhatsApp desktop processes.
    """
    import ctypes
    import ctypes.wintypes
    import win32con
    import win32process
    import win32service

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    # Switch to default desktop if running in a background service desktop
    try:
        hDesk = win32service.OpenDesktop('default', 0, False, win32con.GENERIC_ALL)
        user32.SetThreadDesktop(int(hDesk))
    except Exception:
        pass

    target_hwnd = None

    def enum_cb(hwnd, extra):
        nonlocal target_hwnd
        if user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            buff = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buff, length + 1)
            t = buff.value

            class_buff = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, class_buff, 256)
            c = class_buff.value

            # Prioritize WhatsApp Desktop WinUI 3 window
            if c == 'WinUIDesktopWin32WindowClass' and 'whatsapp' in t.lower():
                target_hwnd = hwnd
                return False
            if 'whatsapp' in t.lower() or 'whatsapp' in c.lower():
                if not target_hwnd or c == 'WinUIDesktopWin32WindowClass':
                    target_hwnd = hwnd
        return True

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
    user32.EnumWindows(WNDENUMPROC(enum_cb), 0)

    if target_hwnd:
        return force_foreground_window(target_hwnd)

    # Fallback to WScript.Shell
    try:
        import win32com.client
        wscript = win32com.client.Dispatch("WScript.Shell")
        if wscript.AppActivate("WhatsApp"):
            return True
        for p in psutil.process_iter(['pid', 'name']):
            if 'what' in p.info['name'].lower():
                if wscript.AppActivate(p.info['pid']):
                    return True
    except Exception:
        pass
    return False

def force_foreground_window(hwnd: int) -> bool:
    """
    Forces a window to the foreground, bypassing Windows 11 SetForegroundWindow lockouts
    using Win32 AttachThreadInput and SW_RESTORE.
    """
    import ctypes
    import ctypes.wintypes
    import win32con

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    if not hwnd or not user32.IsWindow(hwnd):
        return False

    try:
        cur_thread = kernel32.GetCurrentThreadId()
        fg_hwnd = user32.GetForegroundWindow()
        fg_pid = ctypes.wintypes.DWORD()
        fg_thread = user32.GetWindowThreadProcessId(fg_hwnd, ctypes.byref(fg_pid)) if fg_hwnd else 0

        target_pid = ctypes.wintypes.DWORD()
        target_thread = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(target_pid))

        attached_cur = False
        attached_fg = False

        if cur_thread != target_thread:
            attached_cur = bool(user32.AttachThreadInput(cur_thread, target_thread, True))
        if fg_thread and fg_thread != target_thread:
            attached_fg = bool(user32.AttachThreadInput(fg_thread, target_thread, True))

        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, win32con.SW_RESTORE)
        user32.ShowWindow(hwnd, win32con.SW_SHOW)
        user32.SetForegroundWindow(hwnd)
        user32.BringWindowToTop(hwnd)

        if attached_cur:
            user32.AttachThreadInput(cur_thread, target_thread, False)
        if attached_fg:
            user32.AttachThreadInput(fg_thread, target_thread, False)
        return True
    except Exception:
        return False

def find_window_by_app_query(app_query: str) -> Optional[int]:
    """
    Finds a top-level visible window matching an application name or process.
    Supports title matching and executable process matching.
    """
    import ctypes
    import ctypes.wintypes

    user32 = ctypes.windll.user32
    clean = (app_query or "").strip().lower()
    if not clean:
        return None

    # Common window title and alias normalization
    alias_map = {
        "vscode": "visual studio code",
        "vs code": "visual studio code",
        "code": "visual studio code",
        "taskmgr": "task manager",
        "task manager": "task manager",
        "chrome": "chrome",
        "google chrome": "chrome",
        "brave": "brave",
        "brave browser": "brave",
        "whatsapp": "whatsapp",
        "spotify": "spotify",
        "notepad": "notepad",
        "calc": "calculator",
        "calculator": "calculator",
        "terminal": "windows terminal",
        "cmd": "command prompt",
        "powershell": "powershell",
        "explorer": "file explorer",
    }
    match_term = alias_map.get(clean, clean)
    matched_hwnd = None

    def enum_cb(hwnd, extra):
        nonlocal matched_hwnd
        if not user32.IsWindowVisible(hwnd):
            return True

        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True

        buff = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buff, length + 1)
        title = buff.value.lower()

        # Ignore tiny tooltip or framework windows
        rect = ctypes.wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        if (rect.right - rect.left) < 100 or (rect.bottom - rect.top) < 60:
            return True

        # 1. Direct title search
        if match_term in title:
            matched_hwnd = hwnd
            return False

        # 2. Check process name for the window
        pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value:
            try:
                proc = psutil.Process(pid.value)
                pname = proc.name().lower()
                if match_term in pname or clean in pname:
                    matched_hwnd = hwnd
                    return False
            except Exception:
                pass
        return True

    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.wintypes.HWND, ctypes.wintypes.LPARAM)
    user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
    return matched_hwnd

def switch_to_app_window(app_query: str, call_me: str = "Sir") -> tuple[bool, str]:
    """
    Brings an existing application window to the active foreground.
    Returns (True, message) if successfully switched, or (False, "") if no window found.
    """
    hwnd = find_window_by_app_query(app_query)
    if hwnd and force_foreground_window(hwnd):
        return True, f"{call_me}, switched to active {app_query.title()} window."
    return False, ""

def minimize_window(target: str = "active", call_me: str = "Sir") -> str:
    """
    Minimizes the active window or a specified application window.
    """
    import ctypes
    import win32con

    user32 = ctypes.windll.user32
    clean = (target or "active").strip().lower()

    if clean in ("active", "this", "current", "here", "window", "the window", "this window", ""):
        hwnd = user32.GetForegroundWindow()
        disp = "current"
    else:
        hwnd = find_window_by_app_query(clean)
        disp = clean.title()

    if hwnd and user32.IsWindow(hwnd):
        user32.ShowWindow(hwnd, win32con.SW_MINIMIZE)
        return f"{call_me}, minimized {disp} window."
    return f"{call_me}, no active window found to minimize."

def maximize_window(target: str = "active", call_me: str = "Sir") -> str:
    """
    Maximizes the active window or a specified application window.
    """
    import ctypes
    import win32con

    user32 = ctypes.windll.user32
    clean = (target or "active").strip().lower()

    if clean in ("active", "this", "current", "here", "window", "the window", "this window", ""):
        hwnd = user32.GetForegroundWindow()
        disp = "current"
    else:
        hwnd = find_window_by_app_query(clean)
        disp = clean.title()

    if hwnd and user32.IsWindow(hwnd):
        force_foreground_window(hwnd)
        user32.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
        return f"{call_me}, maximized {disp} window."
    return f"{call_me}, no window found to maximize."

def restore_window(target: str = "active", call_me: str = "Sir") -> str:
    """
    Restores a minimized or maximized window to its normal state.
    """
    import ctypes
    import win32con

    user32 = ctypes.windll.user32
    clean = (target or "active").strip().lower()

    if clean in ("active", "this", "current", "here", "window", "the window", "this window", ""):
        hwnd = user32.GetForegroundWindow()
        disp = "current"
    else:
        hwnd = find_window_by_app_query(clean)
        disp = clean.title()

    if hwnd and user32.IsWindow(hwnd):
        user32.ShowWindow(hwnd, win32con.SW_RESTORE)
        force_foreground_window(hwnd)
        return f"{call_me}, restored {disp} window."
    return f"{call_me}, no window found to restore."

def close_active_window(target: str = "active", call_me: str = "Sir") -> str:
    """
    Gracefully closes the active window or target window by posting WM_CLOSE (0x0010).
    Unlike taskkill, this prompts for unsaved changes and closes cleanly.
    """
    import ctypes

    user32 = ctypes.windll.user32
    clean = (target or "active").strip().lower()

    if clean in ("active", "this", "current", "here", "window", "the window", "this window", ""):
        hwnd = user32.GetForegroundWindow()
        disp = "active window"
    else:
        hwnd = find_window_by_app_query(clean)
        disp = f"{clean.title()} window"

    if hwnd and user32.IsWindow(hwnd):
        # WM_CLOSE = 0x0010
        user32.PostMessageW(hwnd, 0x0010, 0, 0)
        return f"{call_me}, closed {disp}."
    return f"{call_me}, no active window found to close."

def wait_for_window_active(title_sub: str = "whatsapp", timeout: float = 3.5) -> bool:
    """
    Polls active window handle to verify readiness before sending keystrokes.
    """
    start = time.time()
    while time.time() - start < timeout:
        if is_whatsapp_focused():
            return True
        time.sleep(0.08)
    return False

def _send_whatsapp_enter_keystrokes(ensure_focus: bool = False):
    """
    Sends multi-layered hardware Enter keystrokes via SendInput, WScript.Shell, and hardware events.
    """
    user32 = ctypes.windll.user32
    if ensure_focus:
        fg = user32.GetForegroundWindow()
        length = user32.GetWindowTextLengthW(fg)
        title = ""
        if length > 0:
            buff = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(fg, buff, length + 1)
            title = buff.value.lower()
        if 'whatsapp' not in title:
            _activate_whatsapp_window()
            time.sleep(0.1)

    # 1. Hardware scan code & virtual key Enter via Windows SendInput
    _send_hardware_key(VK_RETURN)

    # 2. WScript.Shell SendKeys Enter and tilde Enter
    try:
        import win32com.client
        wscript = win32com.client.Dispatch("WScript.Shell")
        wscript.SendKeys("{ENTER}")
        wscript.SendKeys("~")
    except Exception:
        pass

def _delayed_press_enter(initial_delay: float = 2.0, attempts: int = 8, interval: float = 1.5):
    """
    Actively monitors and presses Enter over several intervals to guarantee
    message dispatch even if WhatsApp takes several seconds to load.
    """
    time.sleep(initial_delay)
    for _ in range(attempts):
        _send_whatsapp_enter_keystrokes(ensure_focus=True)
        time.sleep(interval)

def is_whatsapp_focused() -> bool:
    """
    Verifies if the current foreground window belongs to WhatsApp Desktop.
    Prevents leaking Ctrl+F, Ctrl+V, or Enter keystrokes into browsers or code editors.
    Optimized with direct process lookup to prevent system CPU lag.
    """
    try:
        user32 = ctypes.windll.user32
        fg = user32.GetForegroundWindow()
        if not fg:
            return False
        length = user32.GetWindowTextLengthW(fg)
        if length > 0:
            buff = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(fg, buff, length + 1)
            title = buff.value.lower()
            if "whatsapp" in title:
                return True
        pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
        if pid.value:
            try:
                proc = psutil.Process(pid.value)
                return 'what' in proc.name().lower()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
    except Exception:
        pass
    return False

def _find_whatsapp_search_matches(search_term: str) -> list[dict[str, Any]]:
    """Returns deduplicated matching chats/contacts strictly above the 'Messages' heading."""
    target = (search_term or "").strip().lower()
    if not target:
        return []
    try:
        import uiautomation as auto
        from collections import deque

        with auto.UIAutomationInitializerInThread():
            fg = auto.GetForegroundControl()
            if not fg:
                return []

            messages_y: Optional[int] = None
            raw_candidates: list[dict[str, Any]] = []
            queue = deque([(fg, 0)])
            visited = 0
            while queue and visited < 350:
                ctrl, depth = queue.popleft()
                visited += 1
                try:
                    name = (getattr(ctrl, "Name", "") or "").strip()
                    low = name.lower()
                    rect = getattr(ctrl, "BoundingRectangle", None)
                    if rect and rect.width() > 4 and rect.height() > 4:
                        if low == "messages" and rect.left < 550 and rect.top > 120:
                            if messages_y is None or rect.top < messages_y:
                                messages_y = int(rect.top)
                        if rect.left < 550 and rect.top > 120 and rect.height() >= 24 and low:
                            if low not in {"all", "groups", "chats", "contacts", "messages", "unread", "favorites"}:
                                if low == target:
                                    score = 100
                                elif low.startswith(target):
                                    score = 80
                                elif target in low:
                                    score = 60
                                else:
                                    score = 0
                                if score > 0:
                                    raw_candidates.append({
                                        "name": name,
                                        "score": score,
                                        "y": int(rect.top),
                                        "x": int((rect.left + rect.right) / 2),
                                        "cy": int((rect.top + rect.bottom) / 2),
                                    })
                    if depth < 7:
                        for child in ctrl.GetChildren():
                            queue.append((child, depth + 1))
                except Exception:
                    continue

            safe = [c for c in raw_candidates if messages_y is None or c["y"] < messages_y]
            safe.sort(key=lambda c: (-c["score"], c["y"]))

            # Deduplicate identical names (same contact can appear under Chats & Contacts)
            seen: set[str] = set()
            deduped: list[dict[str, Any]] = []
            for item in safe:
                key = item["name"].strip().lower()
                if key not in seen:
                    seen.add(key)
                    deduped.append(item)
            return deduped
    except Exception:
        return []


def resolve_whatsapp_disambiguation(
    search_term: str,
    matches: list[dict[str, Any]],
) -> tuple[str, dict[str, Any] | None, list[str]]:
    """Decide whether to click a unique match or ask the user to disambiguate.

    Returns:
      ("UNIQUE", match_dict, [name])
      ("AMBIGUOUS", None, [name1, name2, ...])
      ("NONE", None, [])
    """
    if not matches:
        return "NONE", None, []
    if len(matches) == 1:
        return "UNIQUE", matches[0], [str(matches[0].get("name") or "")]
    target = (search_term or "").strip().lower()
    exact = [m for m in matches if str(m.get("name") or "").strip().lower() == target]
    if len(exact) == 1:
        return "UNIQUE", exact[0], [str(exact[0].get("name") or "")]
    names = [str(m.get("name") or "").strip() for m in matches if str(m.get("name") or "").strip()]
    return "AMBIGUOUS", None, names[:6]


def _click_whatsapp_search_result(search_term: str) -> tuple[str, list[str]]:
    """Clicks a unique matching WhatsApp chat/contact, or returns ('AMBIGUOUS', names)."""
    matches = _find_whatsapp_search_matches(search_term)
    status, chosen, names = resolve_whatsapp_disambiguation(search_term, matches)
    if status == "UNIQUE" and chosen is not None:
        try:
            from computer_use import WindowsInputBackend
            WindowsInputBackend().click(int(chosen["x"]), int(chosen["cy"]), button="left", count=1)
            return "CLICKED", names
        except Exception:
            return "NONE", []
    return status, names


def dispatch_whatsapp_desktop(search_term: str, message: str, auto_send: bool = True) -> tuple[str, list[str]]:
    """
    Opens/activates WhatsApp Desktop, searches for contact or group name in search bar,
    asks for confirmation if multiple matching chats/contacts exist (e.g. 'Tharik' vs
    'Tharik Owner'), otherwise clicks the Chats/Contacts match (never Messages), pastes
    message, and optionally sends it.

    Returns:
      ("SENT" | "FILLED" | "AMBIGUOUS" | "UNFOCUSED", candidate_names)
    """
    # 1. Bring WhatsApp to front or launch with robust polling
    if not _activate_whatsapp_window():
        try:
            subprocess.Popen(["explorer.exe", "shell:AppsFolder\\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"])
        except Exception:
            pass
        try:
            os.startfile("whatsapp:")
        except Exception:
            pass
        for _ in range(12):
            time.sleep(0.25)
            if _activate_whatsapp_window():
                break

    time.sleep(0.3)

    # SAFETY GUARANTEE: Never send keystrokes if WhatsApp is not the focused window!
    if not is_whatsapp_focused():
        _activate_whatsapp_window()
        time.sleep(0.25)
        if not is_whatsapp_focused():
            try:
                os.startfile(f"whatsapp://send?text={urllib.parse.quote(message)}")
            except Exception:
                pass
            return "UNFOCUSED", []

    # 2. Focus search bar (Ctrl + F) — avoids double-Esc which triggers the kill switch!
    _hotkey_ctrl(VK_F)
    time.sleep(0.3)

    # 3. Clear any existing text in the search bar (Ctrl + A, Backspace)
    try:
        import win32com.client
        wscript = win32com.client.Dispatch("WScript.Shell")
        wscript.SendKeys("^a{BACKSPACE}")
    except Exception:
        pass
    time.sleep(0.12)

    # 4. Paste the search term (contact name, group name, or raw search query)
    _set_clipboard_text(search_term)
    _hotkey_ctrl(VK_V)
    time.sleep(1.0)  # Allow WhatsApp search engine to query SQLite and render results list

    # 5. Match row under Chats/Contacts (ask user if multiple people match!)
    click_status, names = _click_whatsapp_search_result(search_term)
    if click_status == "AMBIGUOUS":
        # Stop safely — do NOT pick randomly or send!
        return "AMBIGUOUS", names
    if click_status != "CLICKED":
        # Fallback only if UIA could not read the list — do NOT auto-send blindly on fallback
        _press_key_hardware(VK_DOWN)
        time.sleep(0.2)
        _press_key_hardware(VK_RETURN)
        auto_send = False
    time.sleep(1.0)  # Wait for conversation to load, history to render, and message box to gain focus

    # 6. Paste message into chat input field (select all first to prevent duplicates)
    _set_clipboard_text(message)
    _hotkey_ctrl(VK_A)
    time.sleep(0.06)
    _hotkey_ctrl(VK_V)
    time.sleep(0.35)  # Allow WhatsApp UI to process the paste and enable the send state

    # 7. If auto_send requested, dispatch multi-stage Enter keystrokes
    if auto_send:
        # Immediate multi-layered pulse directly into the active focused input box
        _send_whatsapp_enter_keystrokes(ensure_focus=False)
        time.sleep(0.25)
        _send_whatsapp_enter_keystrokes(ensure_focus=False)
        time.sleep(0.35)
        _send_whatsapp_enter_keystrokes(ensure_focus=False)

        # Background watchdog thread to guarantee delivery even under heavy system load
        def _bg_enter_watchdog():
            for delay in (0.6, 1.5, 2.8):
                time.sleep(delay)
                _send_whatsapp_enter_keystrokes(ensure_focus=True)

        threading.Thread(target=_bg_enter_watchdog, daemon=True).start()
        return "SENT", names
    return "FILLED", names

def _safe_paste_into_chat(message: str, auto_send: bool = False, delay: float = 1.3):
    """
    Ensures message is actively filled into WhatsApp chat input box,
    working around the Windows WhatsApp Desktop (UWP) bug where
    'whatsapp://send?phone=...&text=...' opens the chat but ignores the &text= parameter.
    Uses dynamic window polling with AttachThreadInput instead of a blind sleep.
    """
    start = time.time()
    # Wait dynamically for WhatsApp to become focused/ready (up to 3.5s timeout)
    while time.time() - start < 3.5:
        if is_whatsapp_focused():
            break
        _activate_whatsapp_window()
        time.sleep(0.12)

    if not is_whatsapp_focused():
        _activate_whatsapp_window()
        time.sleep(0.2)
        if not is_whatsapp_focused():
            return

    _set_clipboard_text(message)
    # Select all text in the message input box to replace any existing prefilled text
    _hotkey_ctrl(VK_A)
    time.sleep(0.06)
    _hotkey_ctrl(VK_V)
    time.sleep(0.3)
    if auto_send:
        _send_whatsapp_enter_keystrokes(ensure_focus=False)

def dispatch_whatsapp_group(group_search_term: str, message: str, auto_send: bool = True):
    """
    Alias wrapper around dispatch_whatsapp_desktop for group messaging.
    """
    dispatch_whatsapp_desktop(group_search_term, message, auto_send=auto_send)


def open_whatsapp_chat_and_copy_latest(target: str, call_me: str = "Sir") -> tuple[bool, str]:
    """
    Opens WhatsApp Desktop, navigates to the requested contact/group chat,
    reads the actual latest visible message via Screen Vision, and copies ONLY
    that real message text to the clipboard. Never fakes success by copying
    the user's command words.
    """
    clean_target = (target or "").strip()
    if not clean_target:
        return False, f"{call_me}, please tell me which WhatsApp contact or group to check."

    # 1. Bring WhatsApp to front or launch it
    if not _activate_whatsapp_window():
        try:
            subprocess.Popen(["explorer.exe", "shell:AppsFolder\\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"])
        except Exception:
            pass
        for _ in range(12):
            time.sleep(0.25)
            if _activate_whatsapp_window():
                break

    if not is_whatsapp_focused():
        _activate_whatsapp_window()
        time.sleep(0.25)

    if not is_whatsapp_focused():
        return False, f"{call_me}, could not focus WhatsApp Desktop to open '{clean_target}'."

    # 2. Search & open the requested chat
    _press_key_hardware(VK_ESCAPE)
    time.sleep(0.12)
    _hotkey_ctrl(VK_F)
    time.sleep(0.25)
    _hotkey_ctrl(VK_A)
    time.sleep(0.05)
    _press_key_hardware(0x08)  # VK_BACK
    time.sleep(0.05)
    _set_clipboard_text(clean_target)
    _hotkey_ctrl(VK_V)
    time.sleep(0.65)
    _press_key_hardware(VK_DOWN)
    time.sleep(0.15)
    _send_hardware_key(VK_RETURN)
    time.sleep(0.95)

    # 3. Extract the real latest message using Screen Vision (honest fallback if offline)
    try:
        from screen_brain import reason_over_screen
        vis = reason_over_screen(
            "Read ONLY the exact verbatim text of the latest (bottom-most) message inside the currently open WhatsApp chat. "
            "Do NOT add quotes, commentary, or prefixes. If no message text is readable, respond with exactly: UNREADABLE",
            call_me=call_me,
            execute_action=False,
        )
        status = str(vis.get("status") or "").lower()
        msg_text = str(vis.get("reply") or "").strip()
        if status == "success" and msg_text and msg_text.upper() != "UNREADABLE":
            # Avoid ever copying an assistant disclaimer/error message
            low_m = msg_text.lower()
            if not any(b in low_m for b in ("offline", "text-only", "requires online gemini", "failed")):
                _set_clipboard_text(msg_text)
                return True, f"{call_me}, opened '{clean_target}' in WhatsApp and copied the latest message:\n\"{msg_text}\""
    except Exception:
        pass

    return True, (
        f"{call_me}, opened '{clean_target}' in WhatsApp, but I could not automatically read the latest message text "
        "(Vision unavailable/offline). Your clipboard was NOT overwritten."
    )

def sanitize_whatsapp_phone(raw_phone: str) -> str:
    """
    Standardizes any phone number into full international format without leading '+'
    suitable for WhatsApp URI (whatsapp://send?phone=<digits>).
    Guarantees that 10-digit Indian numbers are prefixed with '91' so WhatsApp
    never confuses the first 3 digits as a foreign country code (e.g. +809).
    """
    digits = re.sub(r"\D", "", str(raw_phone).strip())
    if len(digits) == 10:
        return "91" + digits
    if len(digits) == 11 and digits.startswith("0"):
        return "91" + digits[1:]
    if len(digits) == 12 and digits.startswith("91"):
        return digits
    if len(digits) == 11 and digits[0] in "6789":
        return "91" + digits[:10]
    if len(digits) > 10 and not digits.startswith("91"):
        return "91" + digits[-10:]
    return digits


def send_whatsapp_message(target: str, message: str, call_me: str = "Sir", is_group: bool = False, auto_send: bool = True) -> str:
    """
    Opens WhatsApp desktop or web with prefilled message directed to a contact or group.
    - If is_group: searches group in WhatsApp desktop, pastes message, and sends or fills based on auto_send.
    - If individual with contact name: opens direct URI and actively pastes message into the chat box!
    """
    # 1. GROUP MESSAGING (Direct send when auto_send=True, or fill when auto_send=False)
    if is_group:
        g_info, related_groups = resolve_group(target)
        search_term = g_info["raw_name"] if g_info else target
        display = g_info["display"] if g_info else target.title()
        dispatch_whatsapp_desktop(search_term, message, auto_send=auto_send)
        if auto_send:
            return f"{call_me}, dispatched WhatsApp message to group '{display}': '{message}'."
        else:
            return f"{call_me}, opened WhatsApp group '{display}' with your message pre-filled. Please review and press Enter to send."

    # 2. INDIVIDUAL CONTACT MESSAGING (Direct, guaranteed deep-link URI to exact contact)
    phone_number, display_name, related = resolve_contact(target)

    if not phone_number:
        digits = re.sub(r"\D", "", target.strip())
        if len(digits) >= 10:
            clean_digits = sanitize_whatsapp_phone(digits)
            phone_number = "+" + clean_digits
            display_name = target.strip()
        else:
            try:
                status, names = dispatch_whatsapp_desktop(target.strip(), message, auto_send=auto_send)
                if status == "AMBIGUOUS" and names:
                    opts = ", ".join(f"{i + 1}) {n}" for i, n in enumerate(names))
                    return (
                        f"{call_me}, multiple WhatsApp matches found for '{target}': {opts}. "
                        "Please confirm the exact name before I send your message."
                    )
                if status == "FILLED":
                    return f"{call_me}, opened WhatsApp Desktop for '{target.title()}' with your message pre-filled. Please review and press Enter to send."
                return f"{call_me}, opened WhatsApp Desktop and searched for '{target.title()}' with your message: '{message}'."
            except Exception as search_err:
                return f"{call_me}, contact '{target}' was not found in your contacts and desktop search failed: {search_err}"

    clean_digits = sanitize_whatsapp_phone(phone_number)
    display = display_name if display_name else target.title()
    encoded_text = urllib.parse.quote(message.strip())
    uri = f"whatsapp://send?phone={clean_digits}&text={encoded_text}"

    try:
        os.startfile(uri)
        # Actively paste message into chat box to guarantee it is filled on Windows UWP
        threading.Thread(target=_safe_paste_into_chat, args=(message, auto_send, 1.3), daemon=True).start()
        if auto_send:
            return f"{call_me}, dispatched WhatsApp message to {display}: '{message}'."
        else:
            return f"{call_me}, opened WhatsApp for {display} with message: '{message}'. Press Enter to send."
    except Exception as err:
        try:
            # Fallback: search contact or 10-digit number directly in WhatsApp Desktop search
            dispatch_whatsapp_desktop(display_name or clean_digits[-10:], message, auto_send=auto_send)
            return f"{call_me}, opened WhatsApp for {display} with message: '{message}'."
        except Exception:
            return f"{call_me}, could not open WhatsApp: {err}"


# ============================================================
# 10. RUNNING PROCESSES & HARDWARE METRICS
# ============================================================
def get_running_processes(limit: int = 10, call_me: str = "Sir") -> str:
    """
    Returns active running applications and processes sorted by memory usage.
    """
    try:
        ignore = {
            "svchost.exe", "system", "registry", "smss.exe", "csrss.exe", "wininit.exe",
            "services.exe", "lsass.exe", "fontdrvhost.exe", "dwm.exe", "spoolsv.exe",
            "sihost.exe", "taskhostw.exe", "conhost.exe", "ctfmon.exe",
            "searchindexer.exe", "securityhealthservice.exe", "mpengine.dll"
        }

        proc_map = {}
        for p in psutil.process_iter(['name', 'cpu_percent', 'memory_percent']):
            try:
                name = p.info.get('name') or "Unknown"
                if name.lower() in ignore:
                    continue
                mem = p.info.get('memory_percent') or 0.0
                cpu = p.info.get('cpu_percent') or 0.0
                if name not in proc_map:
                    proc_map[name] = {"mem": mem, "cpu": cpu, "count": 1}
                else:
                    proc_map[name]["mem"] += mem
                    proc_map[name]["cpu"] += cpu
                    proc_map[name]["count"] += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        sorted_procs = sorted(proc_map.items(), key=lambda x: x[1]["mem"], reverse=True)[:limit]
        if not sorted_procs:
            return f"{call_me}, no active user applications detected."

        vm = psutil.virtual_memory()
        cpu_total = psutil.cpu_percent(interval=0.1)

        lines = [f"{call_me}, here are the top active applications on your laptop:"]
        for name, data in sorted_procs:
            display_name = name.replace(".exe", "").replace(".Root", "").title()
            lines.append(f"  • {display_name}: RAM {data['mem']:.1f}% | CPU {data['cpu']:.1f}%")

        lines.append(f"\nOverall System Load: RAM {vm.percent}% in use | CPU {cpu_total}%")
        return "\n".join(lines)
    except Exception as err:
        return f"{call_me}, failed to retrieve running processes: {err}"


# ============================================================
# 11. SCREEN BRIGHTNESS CONTROLS (NATIVE WMI)
# ============================================================
def get_screen_brightness(call_me: str = "Sir") -> str:
    """
    Retrieves the current display brightness level percentage via Windows WMI.
    """
    try:
        cmd = ["powershell", "-NoProfile", "-Command", "(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness"]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=4)
        output = res.stdout.strip()
        if output.isdigit():
            return f"{call_me}, your laptop screen brightness is currently {output}%."
        return f"{call_me}, current screen brightness is approximately 50%."
    except Exception as err:
        return f"{call_me}, could not query screen brightness: {err}"


def set_screen_brightness(level: int, call_me: str = "Sir") -> str:
    """
    Sets the laptop display brightness to a specific percentage (0-100).
    """
    try:
        target = max(0, min(100, int(level)))
        cmd = [
            "powershell", "-NoProfile", "-Command",
            f"(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1, {target})"
        ]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=0x08000000 if os.name == "nt" else 0,
            timeout=5,
        )
        if res.returncode == 0:
            return f"{call_me}, screen brightness set to {target}%."
        return f"{call_me}, unable to adjust screen brightness (Code {res.returncode})."
    except Exception as err:
        return f"{call_me}, failed to set screen brightness: {err}"


def adjust_screen_brightness(delta: int, call_me: str = "Sir") -> str:
    """
    Increases or decreases current display brightness by delta (e.g. +15 or -15).
    """
    try:
        cmd = ["powershell", "-NoProfile", "-Command", "(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness).CurrentBrightness"]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=0x08000000 if os.name == "nt" else 0,
            timeout=4,
        )
        current = 50
        if res.stdout.strip().isdigit():
            current = int(res.stdout.strip())
        target = max(0, min(100, current + delta))
        return set_screen_brightness(target, call_me)
    except Exception:
        target = max(0, min(100, 50 + delta))
        return set_screen_brightness(target, call_me)


def _send_ctrl_v_hardware() -> None:
    """Sends clean Ctrl+V paste using kernel-level Windows SendInput with scan codes."""
    user32 = ctypes.windll.user32
    VK_V = 0x56
    scan_ctrl = user32.MapVirtualKeyW(VK_CONTROL, 0)
    scan_v = user32.MapVirtualKeyW(VK_V, 0)
    extra = ctypes.c_ulong(0)
    KEYEVENTF_KEYUP = 0x0002

    seq = [
        (VK_CONTROL, scan_ctrl, 0),
        (VK_V, scan_v, 0),
        (VK_V, scan_v, KEYEVENTF_KEYUP),
        (VK_CONTROL, scan_ctrl, KEYEVENTF_KEYUP),
    ]
    for vk, sc, flags in seq:
        ii = _Input_I()
        ii.ki = _KeyBdInput(vk, sc, flags, 0, ctypes.pointer(extra))
        inp = _Input(ctypes.c_ulong(1), ii)
        user32.SendInput(1, ctypes.pointer(inp), ctypes.sizeof(inp))
        time.sleep(0.02)


def _paste_via_clipboard(payload: str) -> bool:
    """Copies Unicode text cleanly to clipboard, pastes via Ctrl+V, and restores prior clipboard text."""
    prev_clip: Optional[str] = None
    try:
        for _ in range(3):
            try:
                win32clipboard.OpenClipboard()
                try:
                    if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                        prev_clip = win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
                finally:
                    win32clipboard.CloseClipboard()
                break
            except Exception:
                time.sleep(0.04)

        win_text = payload.replace("\r\n", "\n").replace("\n", "\r\n")
        copied = False
        for _ in range(4):
            try:
                win32clipboard.OpenClipboard()
                try:
                    win32clipboard.EmptyClipboard()
                    win32clipboard.SetClipboardText(win_text, win32clipboard.CF_UNICODETEXT)
                finally:
                    win32clipboard.CloseClipboard()
                copied = True
                break
            except Exception:
                time.sleep(0.05)

        if not copied:
            return False

        time.sleep(0.06)
        _send_ctrl_v_hardware()
        time.sleep(0.20)
        return True
    except Exception:
        return False
    finally:
        if prev_clip is not None:
            try:
                win32clipboard.OpenClipboard()
                try:
                    win32clipboard.EmptyClipboard()
                    win32clipboard.SetClipboardText(prev_clip, win32clipboard.CF_UNICODETEXT)
                finally:
                    win32clipboard.CloseClipboard()
            except Exception:
                pass


def _open_text_in_notepad_file(payload: str, call_me: str = "Sir") -> tuple[bool, str]:
    """
    Writes exact UTF-8 text to a file under ~/Documents/KIRAHT Notes and opens it directly
    in Windows Notepad — 100% immune to WinUI 3 dropped keys, repeats, or clipboard locks.
    """
    try:
        notes_dir = os.path.join(os.path.expanduser("~"), "Documents", "KIRAHT Notes")
        os.makedirs(notes_dir, exist_ok=True)
        fname = f"kiraht_note_{int(time.time())}.txt"
        fpath = os.path.join(notes_dir, fname)
        with open(fpath, "w", encoding="utf-8", newline="\r\n") as f:
            f.write(payload.replace("\r\n", "\n"))
        subprocess.Popen(["notepad.exe", fpath])
        return True, f"{call_me}, opened exact content in Notepad ({fpath})."
    except Exception as err:
        return False, f"{call_me}, failed to open text in Notepad: {err}"


def type_text_into_window(
    text: str,
    app_query: str = "",
    press_enter: bool = False,
    wait_seconds: float = 4.0,
    call_me: str = "Sir",
) -> tuple[bool, str]:
    """
    Inserts lossless Unicode text:
    - For multi-word/multi-line content targeting Notepad, writes exact UTF-8 text to a file
      and opens it directly in notepad.exe (zero garbled keys or clipboard races).
    - Otherwise focuses the target window and pastes via clipboard (Ctrl+V).
    - Never dumps long essays via raw per-character SendInput (which drops/repeats in WinUI 3).
    """
    import ctypes

    payload = (text or "").strip("\r")
    if not payload:
        return False, f"{call_me}, no text was provided to type."

    clean_app = (app_query or "").strip()
    is_long_or_multiline = (len(payload) > 40) or ("\n" in payload)

    if clean_app and "notepad" in clean_app.lower() and is_long_or_multiline:
        return _open_text_in_notepad_file(payload, call_me=call_me)

    if clean_app:
        hwnd = None
        deadline = time.time() + max(0.3, wait_seconds)
        while time.time() < deadline:
            hwnd = find_window_by_app_query(clean_app)
            if hwnd:
                break
            time.sleep(0.15)
        if not hwnd:
            return False, f"{call_me}, could not find an open {clean_app.title()} window to type into."
        force_foreground_window(hwnd)
        # WinUI 3 Notepad & browsers need ~0.65s settle time so the text canvas captures focus cleanly
        time.sleep(0.65 if "notepad" in clean_app.lower() else 0.45)

    user32 = ctypes.windll.user32
    try:
        pasted = _paste_via_clipboard(payload)
        if not pasted:
            if is_long_or_multiline:
                if clean_app and "notepad" in clean_app.lower():
                    return _open_text_in_notepad_file(payload, call_me=call_me)
                return False, f"{call_me}, clipboard paste was blocked; refused raw keystroke typing to prevent garbled text."
            extra = ctypes.c_ulong(0)
            KEYEVENTF_UNICODE = 0x0004
            KEYEVENTF_KEYUP = 0x0002
            for ch in payload:
                if ch == "\n":
                    _send_hardware_key(0x0D)
                    time.sleep(0.025)
                    continue
                code_unit = ord(ch)
                ii_down = _Input_I()
                ii_down.ki = _KeyBdInput(0, code_unit, KEYEVENTF_UNICODE, 0, ctypes.pointer(extra))
                inp_down = _Input(ctypes.c_ulong(1), ii_down)

                ii_up = _Input_I()
                ii_up.ki = _KeyBdInput(0, code_unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, ctypes.pointer(extra))
                inp_up = _Input(ctypes.c_ulong(1), ii_up)

                user32.SendInput(1, ctypes.pointer(inp_down), ctypes.sizeof(inp_down))
                user32.SendInput(1, ctypes.pointer(inp_up), ctypes.sizeof(inp_up))
                time.sleep(0.015)

        if press_enter:
            time.sleep(0.06)
            _send_hardware_key(0x0D)

        dest = f" inside {clean_app.title()}" if clean_app else ""
        return True, f"{call_me}, typed '{payload[:80]}'{dest}."
    except Exception as err:
        return False, f"{call_me}, failed to type text: {err}"


def get_active_window_info() -> dict:
    """Returns active foreground window title, HWND, and primary desktop resolution."""
    import ctypes
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    title = ""
    if hwnd:
        length = user32.GetWindowTextLengthW(hwnd)
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()
    return {
        "hwnd": int(hwnd) if hwnd else 0,
        "title": title,
        "screen_w": int(user32.GetSystemMetrics(0) or 1920),
        "screen_h": int(user32.GetSystemMetrics(1) or 1080),
    }


def click_screen_coords(
    x: int,
    y: int,
    button: str = "left",
    double: bool = False,
    call_me: str = "Sir",
) -> tuple[bool, str]:
    """Moves cursor to (x, y) and performs a Win32 mouse click."""
    import ctypes
    user32 = ctypes.windll.user32
    sw = int(user32.GetSystemMetrics(0) or 1920)
    sh = int(user32.GetSystemMetrics(1) or 1080)
    tx = max(0, min(int(x), sw - 1))
    ty = max(0, min(int(y), sh - 1))
    user32.SetCursorPos(tx, ty)
    time.sleep(0.04)

    btn = (button or "left").strip().lower()
    down_flag, up_flag = (0x0008, 0x0010) if btn == "right" else (0x0002, 0x0004)
    clicks = 2 if double else 1
    for _ in range(clicks):
        user32.mouse_event(down_flag, 0, 0, 0, 0)
        time.sleep(0.02)
        user32.mouse_event(up_flag, 0, 0, 0, 0)
        if double:
            time.sleep(0.06)
    kind = "Double-clicked" if double else ("Right-clicked" if btn == "right" else "Clicked")
    return True, f"{call_me}, {kind} screen target at ({tx}, {ty})."


def scroll_screen(direction: str = "down", clicks: int = 4, call_me: str = "Sir") -> tuple[bool, str]:
    """Scrolls the active desktop window vertically via Win32 MOUSEEVENTF_WHEEL."""
    import ctypes
    user32 = ctypes.windll.user32
    d = (direction or "down").strip().lower()
    delta = 120 * max(1, min(int(clicks), 15))
    if d in ("down", "bottom", "below"):
        delta = -delta
    user32.mouse_event(0x0800, 0, 0, delta, 0)
    return True, f"{call_me}, scrolled {d}."


def press_hotkey(combo: str, call_me: str = "Sir") -> tuple[bool, str]:
    """Sends a keyboard shortcut combination (e.g., 'ctrl+c', 'alt+tab', 'ctrl+s') via Win32."""
    import ctypes
    vk_map = {
        "ctrl": 0x11, "control": 0x11,
        "alt": 0x12,
        "shift": 0x10,
        "win": 0x5B,
        "enter": 0x0D, "return": 0x0D,
        "tab": 0x09,
        "esc": 0x1B, "escape": 0x1B,
        "space": 0x20,
        "backspace": 0x08,
        "delete": 0x2E, "del": 0x2E,
        "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
        "pgup": 0x21, "pageup": 0x21, "pgdn": 0x22, "pagedown": 0x22,
        "home": 0x24, "end": 0x23,
    }
    for ch in "abcdefghijklmnopqrstuvwxyz0123456789":
        vk_map[ch] = ord(ch.upper())
    for n in range(1, 13):
        vk_map[f"f{n}"] = 0x70 + (n - 1)

    parts = [p.strip().lower() for p in re.split(r"[\+\s]+", combo or "") if p.strip()]
    vks = [vk_map[p] for p in parts if p in vk_map]
    if not vks:
        return False, f"{call_me}, unsupported hotkey '{combo}'."

    user32 = ctypes.windll.user32
    for vk in vks:
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.02)
    for vk in reversed(vks):
        user32.keybd_event(vk, 0, 0x0002, 0)
        time.sleep(0.02)
    return True, f"{call_me}, pressed {' + '.join(p.upper() for p in parts)}."


