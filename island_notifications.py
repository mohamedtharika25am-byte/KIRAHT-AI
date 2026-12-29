"""
KIRAHT AI — Dynamic Island Notifications, Health Alerts & Reminders Engine

Provides:
- Selective Windows 11 toast notification polling (WhatsApp, Instagram, Telegram, etc.)
  using built-in WinRT UserNotificationListener (zero extra pip packages, windowless).
- Live laptop health snapshot (RAM %, CPU %, optional thermal °C) with cooldown alerts.
- Lightweight reminders.json due-item check (prayers, alarms, custom reminders).
- Inline quick-reply helper (direct WhatsApp reply via system_tools, fallback copy/open).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Set, Tuple

import psutil

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REMINDERS_FILE = os.path.join(BASE_DIR, "reminders.json")
ISLAND_CONFIG_FILE = os.path.join(BASE_DIR, "island_config.json")

# Phone-style allowlist: only show important messaging/social notifications on the Island
DEFAULT_ALLOWED_APPS: Tuple[str, ...] = (
    "whatsapp",
    "instagram",
    "telegram",
    "discord",
    "outlook",
    "gmail",
    "mail",
    "messages",
    "phone link",
    "teams",
    "slack",
)


def load_allowed_apps(config_path: str = ISLAND_CONFIG_FILE) -> List[str]:
    """Loads user-selected Dynamic Island notification apps from island_config.json."""
    if not os.path.exists(config_path):
        return list(DEFAULT_ALLOWED_APPS)
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        apps = data.get("allowed_apps")
        if isinstance(apps, list) and all(isinstance(a, str) for a in apps):
            return [a.strip().lower() for a in apps if a.strip()]
    except Exception:
        pass
    return list(DEFAULT_ALLOWED_APPS)


def save_allowed_apps(apps: List[str], config_path: str = ISLAND_CONFIG_FILE) -> List[str]:
    """Persists selected notification apps cleanly to island_config.json (preserving scale)."""
    cleaned = []
    for a in apps:
        low = str(a).strip().lower()
        if low and low not in cleaned:
            cleaned.append(low)
    existing: Dict[str, Any] = {}
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
                if isinstance(raw, dict):
                    existing = raw
        except Exception:
            existing = {}
    existing["allowed_apps"] = cleaned
    tmp = f"{config_path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(existing, f, indent=2)
    os.replace(tmp, config_path)
    return cleaned


def load_island_scale(config_path: str = ISLAND_CONFIG_FILE) -> float:
    """Loads saved Dynamic Island size multiplier (default 1.0, clamped 0.8..1.4)."""
    if not os.path.exists(config_path):
        return 1.0
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        val = float(data.get("scale", 1.0))
        return max(0.8, min(1.4, round(val, 2)))
    except Exception:
        return 1.0


def save_island_scale(scale: float, config_path: str = ISLAND_CONFIG_FILE) -> float:
    """Saves Dynamic Island size multiplier to island_config.json (preserving allowed_apps)."""
    clamped = max(0.8, min(1.4, round(float(scale), 2)))
    existing: Dict[str, Any] = {}
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
                if isinstance(raw, dict):
                    existing = raw
        except Exception:
            existing = {}
    existing["scale"] = clamped
    tmp = f"{config_path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(existing, f, indent=2)
    os.replace(tmp, config_path)
    return clamped


_SHORTENERS = ("bit.ly", "tinyurl.com", "is.gd", "rb.gy", "cutt.ly", "shorturl.at", "t.co", "ow.ly")
_RISKY_TLDS = (".xyz", ".top", ".click", ".zip", ".tk", ".ml", ".ga", ".cf")
_SCAM_WORDS = ("verify-account", "login-secure", "free-gift", "claim-prize", "kyc-update", "win-cash", "password-reset")


def check_url_safety(text: str) -> Optional[Dict[str, str]]:
    """
    Lightweight Active Link Safety Guard (ColorOS 17 AI Guard style).
    Scans text for URLs and flags shortened links, raw IP hosts, punycode, or phishing patterns.
    """
    import re
    raw = (text or "").strip()
    if not raw:
        return None
    urls = re.findall(r"https?://[^\s<>\"')]+", raw, re.IGNORECASE)
    for url in urls:
        low = url.lower()
        try:
            import urllib.parse
            host = (urllib.parse.urlparse(low).hostname or "").strip()
        except Exception:
            host = ""
        reasons = []
        if host and re.match(r"^\d{1,3}(?:\.\d{1,3}){3}$", host):
            reasons.append("raw IP address link")
        if host.startswith("xn--") or ".xn--" in host:
            reasons.append("punycode lookalike domain")
        if any(host == s or host.endswith(f".{s}") for s in _SHORTENERS):
            reasons.append("shortened redirect URL")
        if any(host.endswith(tld) for tld in _RISKY_TLDS):
            reasons.append("high-risk domain extension")
        if any(w in low for w in _SCAM_WORDS):
            reasons.append("suspicious phishing keyword")
        if reasons:
            return {
                "url": url,
                "reason": ", ".join(reasons),
                "warning": f"⚠️ Caution: {reasons[0]} ({host or url[:36]})",
            }
    return None

APP_BADGE_MAP: Dict[str, Tuple[str, str]] = {
    "whatsapp": ("💬", "#22c55e"),
    "instagram": ("📸", "#e879f9"),
    "telegram": ("✈️", "#38bdf8"),
    "discord": ("🎮", "#818cf8"),
    "gmail": ("✉️", "#f87171"),
    "outlook": ("✉️", "#38bdf8"),
    "mail": ("✉️", "#38bdf8"),
    "messages": ("💭", "#34d399"),
    "teams": ("👥", "#818cf8"),
    "slack": ("#️⃣", "#fbbf24"),
    "ram": ("🧠", "#f43f5e"),
    "cpu": ("⚡", "#f59e0b"),
    "temp": ("🌡️", "#ef4444"),
    "reminder": ("⏰", "#22d3ee"),
}

_PS_TOAST_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Windows.UI.Notifications.Management.UserNotificationListener, Windows.UI.Notifications.Management, ContentType=WindowsRuntime] | Out-Null
[Windows.UI.Notifications.NotificationKinds, Windows.UI.Notifications, ContentType=WindowsRuntime] | Out-Null
$listener = [Windows.UI.Notifications.Management.UserNotificationListener]::Current
if ($listener.GetAccessStatus() -ne 'Allowed') {
    Write-Output '[]'
    exit 0
}
$op = $listener.GetNotificationsAsync([Windows.UI.Notifications.NotificationKinds]::Toast)
$deadline = [DateTime]::UtcNow.AddSeconds(3)
while ($op.Status -eq 'Started' -and [DateTime]::UtcNow -lt $deadline) {
    Start-Sleep -Milliseconds 40
}
if ($op.Status -ne 'Completed') {
    Write-Output '[]'
    exit 0
}
$items = @()
foreach ($n in $op.GetResults()) {
    try {
        $appName = [string]$n.AppInfo.DisplayInfo.DisplayName
        $texts = @()
        $binding = $n.Notification.Visual.GetBinding('ToastGeneric')
        if ($binding) {
            foreach ($el in $binding.GetTextElements()) {
                $t = ([string]$el.Text).Trim()
                if ($t) { $texts += $t }
            }
        }
        if ($texts.Count -gt 0) {
            $sender = $texts[0]
            $body = if ($texts.Count -gt 1) { ($texts[1..($texts.Count - 1)] -join ' • ') } else { '' }
            $items += [PSCustomObject]@{
                id = [uint32]$n.Id
                app = $appName
                sender = $sender
                message = $body
                ts = [DateTimeOffset]$n.CreationTime | ForEach-Object { $_.ToUnixTimeSeconds() }
            }
        }
    } catch {}
}
$items | ConvertTo-Json -Compress -Depth 3
"""


def get_app_badge(app_name: str) -> Tuple[str, str]:
    """Returns (emoji_icon, accent_hex) for a notification app or alert type."""
    low = (app_name or "").strip().lower()
    for key, val in APP_BADGE_MAP.items():
        if key in low:
            return val
    return ("🔔", "#22d3ee")


def filter_allowed_notifications(
    items: List[Dict[str, Any]],
    allowed_apps: Tuple[str, ...] = DEFAULT_ALLOWED_APPS,
    seen_ids: Optional[Set[int]] = None,
) -> List[Dict[str, Any]]:
    """Filters toast items to allowed messaging/social apps and skips already-seen IDs."""
    fresh: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            nid = int(item.get("id", 0))
        except (TypeError, ValueError):
            nid = 0
        if seen_ids is not None and nid in seen_ids:
            continue

        app_name = str(item.get("app") or "").strip()
        app_low = app_name.lower()
        if not any(kw in app_low for kw in allowed_apps):
            continue

        sender = str(item.get("sender") or app_name).strip()
        message = str(item.get("message") or "").strip()
        icon, color = get_app_badge(app_name)
        link_warn = check_url_safety(message)
        if link_warn:
            message = f"{link_warn['warning']}\n{message}"
            color = "#f59e0b"
            icon = "🛡️"
        fresh.append({
            "id": nid,
            "kind": "notification",
            "app": app_name or "Notification",
            "sender": sender[:64],
            "message": message[:360] or "New notification",
            "icon": icon,
            "color": color,
            "can_reply": "whatsapp" in app_low,
            "link_warning": link_warn["warning"] if link_warn else "",
            "ts": item.get("ts") or time.time(),
        })
        if seen_ids is not None:
            seen_ids.add(nid)
    return fresh


def fetch_windows_toast_notifications() -> List[Dict[str, Any]]:
    """Polls Windows 11 Notification Center silently via built-in WinRT (no console flash)."""
    if sys.platform != "win32":
        return []
    flags = 0x08000000  # CREATE_NO_WINDOW
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", _PS_TOAST_SCRIPT],
            capture_output=True,
            text=True,
            timeout=5.0,
            creationflags=flags,
        )
        raw = (res.stdout or "").strip()
        if not raw or raw == "[]":
            return []
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return [parsed]
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


def _read_optional_temp_c() -> Optional[float]:
    """Reads CPU/thermal zone temperature if exposed by OS/sensors without admin elevation."""
    try:
        temps_fn = getattr(psutil, "sensors_temperatures", None)
        if temps_fn:
            data = temps_fn() or {}
            for entries in data.values():
                for e in entries:
                    cur = getattr(e, "current", None)
                    if isinstance(cur, (int, float)) and 15.0 <= cur <= 120.0:
                        return round(float(cur), 1)
    except Exception:
        pass
    return None


def get_system_health_snapshot() -> Dict[str, Any]:
    """Returns compact laptop telemetry snapshot for the Dynamic Island."""
    ram_pct = round(float(psutil.virtual_memory().percent), 1)
    cpu_pct = round(float(psutil.cpu_percent(interval=None)), 1)
    temp_c = _read_optional_temp_c()
    return {"ram_pct": ram_pct, "cpu_pct": cpu_pct, "temp_c": temp_c}


class IslandAlertTracker:
    """Tracks RAM / CPU / Temp alert cooldowns so the Island alerts cleanly without nagging."""

    def __init__(self, cooldown_sec: float = 180.0):
        self.cooldown_sec = cooldown_sec
        self._last_sent: Dict[str, float] = {}

    def evaluate(self, snapshot: Dict[str, Any], now_ts: Optional[float] = None) -> Optional[Dict[str, Any]]:
        ts = time.time() if now_ts is None else now_ts
        ram = float(snapshot.get("ram_pct", 0.0) or 0.0)
        cpu = float(snapshot.get("cpu_pct", 0.0) or 0.0)
        temp_c = snapshot.get("temp_c")

        if isinstance(temp_c, (int, float)) and temp_c >= 82.0:
            if (ts - self._last_sent.get("temp", 0.0)) >= self.cooldown_sec:
                self._last_sent["temp"] = ts
                return {
                    "id": int(ts),
                    "kind": "alert",
                    "app": "Thermal",
                    "sender": f"Laptop Temp High ({temp_c:.0f}°C)",
                    "message": f"CPU {cpu:.0f}% • RAM {ram:.0f}%. Consider closing heavy apps or cooling down.",
                    "icon": "🌡️",
                    "color": "#ef4444",
                    "can_reply": False,
                    "ts": ts,
                }

        if ram >= 90.0:
            if (ts - self._last_sent.get("ram", 0.0)) >= self.cooldown_sec:
                self._last_sent["ram"] = ts
                return {
                    "id": int(ts),
                    "kind": "alert",
                    "app": "Memory",
                    "sender": f"High RAM Usage ({ram:.0f}%)",
                    "message": f"RAM is at {ram:.0f}% • CPU {cpu:.0f}%. Close unused tabs or background apps.",
                    "icon": "🧠",
                    "color": "#f43f5e",
                    "can_reply": False,
                    "ts": ts,
                }

        if cpu >= 92.0:
            if (ts - self._last_sent.get("cpu", 0.0)) >= self.cooldown_sec:
                self._last_sent["cpu"] = ts
                return {
                    "id": int(ts),
                    "kind": "alert",
                    "app": "CPU",
                    "sender": f"High CPU Load ({cpu:.0f}%)",
                    "message": f"CPU is at {cpu:.0f}% • RAM {ram:.0f}%.",
                    "icon": "⚡",
                    "color": "#f59e0b",
                    "can_reply": False,
                    "ts": ts,
                }

        return None


def check_due_island_reminder(seen_keys: Set[str], path: str = REMINDERS_FILE) -> Optional[Dict[str, Any]]:
    """Checks reminders.json for any prayer time, alarm, or custom reminder matching current HH:MM."""
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None

    now_hhmm = time.strftime("%H:%M")
    today_tag = time.strftime("%Y-%m-%d")

    # 1. Prayer times
    for key, info in (data.get("prayer_times") or {}).items():
        if isinstance(info, dict) and info.get("enabled") and str(info.get("time") or "").strip() == now_hhmm:
            dedup = f"prayer:{key}:{today_tag}:{now_hhmm}"
            if dedup not in seen_keys:
                seen_keys.add(dedup)
                return {
                    "id": hash(dedup) & 0xFFFFFF,
                    "kind": "reminder",
                    "app": "Reminder",
                    "sender": str(info.get("name") or key.title()),
                    "message": f"Scheduled reminder at {now_hhmm}.",
                    "icon": "🕌",
                    "color": "#22d3ee",
                    "can_reply": False,
                    "ts": time.time(),
                }

    # 2. Custom reminders
    for item in (data.get("custom_reminders") or []):
        if isinstance(item, dict) and item.get("enabled") and str(item.get("time") or "").strip() == now_hhmm:
            rid = str(item.get("id") or item.get("title") or "rem")
            dedup = f"rem:{rid}:{today_tag}:{now_hhmm}"
            if dedup not in seen_keys:
                seen_keys.add(dedup)
                return {
                    "id": hash(dedup) & 0xFFFFFF,
                    "kind": "reminder",
                    "app": "Reminder",
                    "sender": str(item.get("title") or "Reminder"),
                    "message": str(item.get("message") or f"Scheduled for {now_hhmm}"),
                    "icon": "⏰",
                    "color": "#22d3ee",
                    "can_reply": False,
                    "ts": time.time(),
                }

    # 3. Alarms
    for al in (data.get("alarms") or []):
        if isinstance(al, dict) and al.get("enabled") and str(al.get("time") or "").strip() == now_hhmm:
            aid = str(al.get("id") or al.get("label") or "alarm")
            dedup = f"alarm:{aid}:{today_tag}:{now_hhmm}"
            if dedup not in seen_keys:
                seen_keys.add(dedup)
                return {
                    "id": hash(dedup) & 0xFFFFFF,
                    "kind": "reminder",
                    "app": "Alarm",
                    "sender": str(al.get("label") or "Alarm"),
                    "message": f"Alarm ringing • {now_hhmm}",
                    "icon": "🔔",
                    "color": "#fbbf24",
                    "can_reply": False,
                    "ts": time.time(),
                }

    return None


def dispatch_inline_reply(app_name: str, sender: str, reply_text: str) -> Tuple[bool, str]:
    """Sends inline reply from Dynamic Island (direct WhatsApp send, copy fallback otherwise)."""
    msg = (reply_text or "").strip()
    if not msg:
        return False, "Reply text is empty."

    if "whatsapp" in (app_name or "").lower():
        try:
            from system_tools import send_whatsapp_message
            res = send_whatsapp_message(sender, msg, call_me="Sir", auto_send=True)
            return True, str(res)
        except Exception as exc:
            return False, f"WhatsApp reply failed: {exc}"

    try:
        import win32clipboard
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(msg, win32clipboard.CF_UNICODETEXT)
        finally:
            win32clipboard.CloseClipboard()
    except Exception:
        pass
    return True, f"Reply copied — open {app_name} to send."


_PS_MEDIA_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType=WindowsRuntime] | Out-Null
$op = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()
$deadline = [DateTime]::UtcNow.AddSeconds(2)
while ($op.Status -eq 'Started' -and [DateTime]::UtcNow -lt $deadline) { Start-Sleep -Milliseconds 30 }
if ($op.Status -ne 'Completed') { Write-Output ''; exit 0 }
$mgr = $op.GetResults()
$sess = $mgr.GetCurrentSession()
if (-not $sess) { Write-Output ''; exit 0 }
$pb = $sess.GetPlaybackInfo()
$propOp = $sess.TryGetMediaPropertiesAsync()
$dl2 = [DateTime]::UtcNow.AddSeconds(2)
while ($propOp.Status -eq 'Started' -and [DateTime]::UtcNow -lt $dl2) { Start-Sleep -Milliseconds 30 }
if ($propOp.Status -ne 'Completed') { Write-Output ''; exit 0 }
$props = $propOp.GetResults()
[PSCustomObject]@{
    title = [string]$props.Title
    artist = [string]$props.Artist
    status = [string]$pb.PlaybackStatus
} | ConvertTo-Json -Compress
"""


def fetch_now_playing_media() -> Optional[Dict[str, str]]:
    """Reads currently playing media title/artist via Windows 11 native WinRT SMTC."""
    if sys.platform != "win32":
        return None
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", _PS_MEDIA_SCRIPT],
            capture_output=True,
            text=True,
            timeout=4.0,
            creationflags=0x08000000,
        )
        raw = (res.stdout or "").strip()
        if not raw:
            return None
        info = json.loads(raw)
        title = str(info.get("title") or "").strip()
        if not title:
            return None
        return {
            "title": title,
            "artist": str(info.get("artist") or "").strip(),
            "status": str(info.get("status") or "").strip(),
        }
    except Exception:
        return None
