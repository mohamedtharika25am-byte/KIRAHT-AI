import os
import re
import json
import time
import datetime
import urllib.parse
import urllib.request
from typing import Dict, Any, List, Tuple, Optional

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REMINDERS_FILE = os.path.join(BASE_DIR, "reminders.json")

DEFAULT_REMINDERS_DATA = {
    "prayer_times": {
        "fajr": {"name": "Fajr (சுபஹ்)", "time": "05:35", "enabled": True, "last_triggered": ""},
        "dhuhr": {"name": "Dhuhr (ளுஹர்)", "time": "13:00", "enabled": True, "last_triggered": ""},
        "asr": {"name": "Asr (அஸர்)", "time": "15:15", "enabled": True, "last_triggered": ""},
        "maghrib": {"name": "Maghrib (மஃரிப்)", "time": "18:30", "enabled": True, "last_triggered": ""},
        "isha": {"name": "Isha (இஷா)", "time": "20:15", "enabled": True, "last_triggered": ""},
    },
    "alarms": [],
    "memorable_dates": [],
    "custom_reminders": [
        {
            "id": "rem_hydrate",
            "title": "Drink Water & Hydrate (தண்ணீர் அருந்தவும்)",
            "time": "11:00",
            "enabled": True,
            "days": ["daily"],
            "last_triggered": "",
        }
    ],
    "settings": {
        "voice_announce": True,
        "desktop_notification": True,
        "snooze_minutes": 10,
        "pre_prayer_minutes": 0,
        "city": "Coimbatore",
        "country": "India",
    },
    "last_triggered_id": "",
    "history": [],
}


def load_reminders() -> Dict[str, Any]:
    """Loads alarms, prayer times, and custom reminders from reminders.json with defaults."""
    if not os.path.exists(REMINDERS_FILE):
        save_reminders(DEFAULT_REMINDERS_DATA)
        return json.loads(json.dumps(DEFAULT_REMINDERS_DATA))
    try:
        with open(REMINDERS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if not isinstance(data, dict):
                return json.loads(json.dumps(DEFAULT_REMINDERS_DATA))
            if "prayer_times" not in data:
                data["prayer_times"] = json.loads(json.dumps(DEFAULT_REMINDERS_DATA["prayer_times"]))
            if "alarms" not in data:
                data["alarms"] = []
            if "memorable_dates" not in data:
                data["memorable_dates"] = []
            if "custom_reminders" not in data:
                data["custom_reminders"] = json.loads(json.dumps(DEFAULT_REMINDERS_DATA["custom_reminders"]))
            if "settings" not in data:
                data["settings"] = json.loads(json.dumps(DEFAULT_REMINDERS_DATA["settings"]))
            else:
                for sk, sv in DEFAULT_REMINDERS_DATA["settings"].items():
                    data["settings"].setdefault(sk, sv)
            data.setdefault("last_triggered_id", "")
            return data
    except Exception as e:
        print(f"[!] Error loading reminders.json: {e}")
        return json.loads(json.dumps(DEFAULT_REMINDERS_DATA))


def save_reminders(data: Dict[str, Any]) -> bool:
    """Persists reminders/alarms data to reminders.json atomically."""
    try:
        temp_file = REMINDERS_FILE + ".tmp"
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(temp_file, REMINDERS_FILE)
        return True
    except Exception as e:
        print(f"[!] Error saving reminders.json: {e}")
        return False


def _hhmm_to_minutes(hhmm: str) -> Optional[int]:
    try:
        parts = hhmm.strip().split(":")
        h, m = int(parts[0]), int(parts[1])
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    except Exception:
        pass
    return None


def _matches_repeat_day(repeat_val: Any, now: datetime.datetime) -> bool:
    """Checks whether an alarm/reminder repeat rule matches today's weekday."""
    day_abbr = now.strftime("%a").lower()[:3]  # mon..sun
    wd = now.weekday()  # 0=Mon .. 6=Sun

    if isinstance(repeat_val, str):
        r = repeat_val.strip().lower()
        if r in ("", "once", "daily", "everyday"):
            return True
        if r in ("weekdays", "weekday", "mon-fri"):
            return wd < 5
        if r in ("weekends", "weekend", "sat-sun"):
            return wd >= 5
        return day_abbr in r
    if isinstance(repeat_val, list):
        if not repeat_val:
            return True
        norm = [str(x).strip().lower() for x in repeat_val]
        if any(x in ("daily", "everyday", "once") for x in norm):
            return True
        if "weekdays" in norm and wd < 5:
            return True
        if "weekends" in norm and wd >= 5:
            return True
        return any(day_abbr == x[:3] for x in norm if len(x) >= 3)
    return True


def update_prayer_time(prayer_key: str, new_time: str, enabled: Optional[bool] = None) -> Tuple[bool, str]:
    """Updates the scheduled time for one of the 5 prayers."""
    key = prayer_key.lower().strip()
    data = load_reminders()
    prayers = data.get("prayer_times", {})

    if key not in prayers:
        return False, f"Unknown prayer name: '{prayer_key}'. Supported: fajr, dhuhr, asr, maghrib, isha."

    norm_time = normalize_time_str(new_time)
    if not norm_time:
        return False, f"Invalid time format: '{new_time}'. Use HH:MM format like '05:15' or '05:15 AM'."

    prayers[key]["time"] = norm_time
    if enabled is not None:
        prayers[key]["enabled"] = enabled

    save_reminders(data)
    name = prayers[key].get("name", key.capitalize())
    return True, f"Prayer time for {name} updated to {format_12hr(norm_time)}."


def sync_prayer_times_for_city(city: str = "Coimbatore", country: str = "India") -> Tuple[bool, Dict[str, Any], str]:
    """Fetches daily prayer timings from Aladhan API and updates prayer_times."""
    try:
        url = (
            f"https://api.aladhan.com/v1/timingsByCity"
            f"?city={urllib.parse.quote(city)}&country={urllib.parse.quote(country)}&method=1"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "KIRAHT-AI/1.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        timings = payload.get("data", {}).get("timings", {})
        if not timings:
            return False, {}, "Unable to parse timings from prayer API."

        data = load_reminders()
        prayers = data.get("prayer_times", {})
        mapping = {"fajr": "Fajr", "dhuhr": "Dhuhr", "asr": "Asr", "maghrib": "Maghrib", "isha": "Isha"}
        for k, api_k in mapping.items():
            raw_t = str(timings.get(api_k, "")).split(" ")[0].strip()
            norm = normalize_time_str(raw_t)
            if norm and k in prayers:
                prayers[k]["time"] = norm
        data.setdefault("settings", {})["city"] = city
        data["settings"]["country"] = country
        save_reminders(data)
        return True, data, f"Synced 5 prayer times for {city}, {country}."
    except Exception as err:
        return False, {}, f"Prayer sync failed: {err}"


def add_alarm(title: str, time_str: str, repeat: str = "daily") -> Tuple[bool, Dict[str, Any], str]:
    """Adds a new alarm entry."""
    norm_time = normalize_time_str(time_str)
    if not norm_time:
        return False, {}, f"Invalid alarm time format: '{time_str}'."

    data = load_reminders()
    alm_id = f"alm_{int(time.time() * 1000)}"
    new_alarm = {
        "id": alm_id,
        "title": (title or "Alarm").strip(),
        "time": norm_time,
        "enabled": True,
        "repeat": (repeat or "daily").lower().strip(),
        "sound": True,
        "last_triggered": "",
        "snooze_until": "",
        "snooze_date": "",
    }
    data.setdefault("alarms", []).append(new_alarm)
    save_reminders(data)
    return True, new_alarm, f"Alarm '{new_alarm['title']}' set for {format_12hr(norm_time)} ({new_alarm['repeat']})."


def delete_alarm(alarm_id: str) -> Tuple[bool, str]:
    """Deletes an alarm by ID."""
    data = load_reminders()
    alarms = data.get("alarms", [])
    before = len(alarms)
    data["alarms"] = [a for a in alarms if a.get("id") != alarm_id]
    if len(data["alarms"]) < before:
        save_reminders(data)
        return True, "Alarm deleted."
    return False, "Alarm not found."


def add_custom_reminder(title: str, time_str: str, days: Optional[List[str]] = None) -> Tuple[bool, Dict[str, Any], str]:
    """Adds a new custom event reminder."""
    norm_time = normalize_time_str(time_str)
    if not norm_time:
        return False, {}, f"Invalid time format: '{time_str}'."

    data = load_reminders()
    rem_id = f"rem_{int(time.time() * 1000)}"
    new_rem = {
        "id": rem_id,
        "title": title.strip(),
        "time": norm_time,
        "enabled": True,
        "days": days or ["daily"],
        "last_triggered": "",
    }
    data.setdefault("custom_reminders", []).append(new_rem)
    save_reminders(data)
    return True, new_rem, f"Reminder set: '{title}' at {format_12hr(norm_time)}."


def delete_custom_reminder(reminder_id: str) -> Tuple[bool, str]:
    """Deletes a custom reminder by ID."""
    data = load_reminders()
    customs = data.get("custom_reminders", [])
    before_count = len(customs)
    data["custom_reminders"] = [r for r in customs if r.get("id") != reminder_id]
    if len(data["custom_reminders"]) < before_count:
        save_reminders(data)
        return True, "Reminder successfully removed."
    return False, "Reminder not found."


def _resolve_latest_id(data: Dict[str, Any]) -> str:
    """Finds the most recently triggered alarm, prayer, or custom reminder ID."""
    last_id = data.get("last_triggered_id", "")
    if last_id:
        return last_id
    today_date = datetime.datetime.now().strftime("%Y-%m-%d")
    for a in data.get("alarms", []):
        if a.get("last_triggered") == today_date or a.get("snooze_until"):
            return a.get("id", "")
    for k, p in data.get("prayer_times", {}).items():
        if p.get("last_triggered") == today_date or p.get("snooze_until"):
            return f"prayer_{k}"
    for r in data.get("custom_reminders", []):
        if r.get("last_triggered") == today_date or r.get("snooze_until"):
            return r.get("id", "")
    return ""


def record_reminder_response(reminder_id: str, action: str, snooze_minutes: Optional[int] = None) -> Tuple[bool, str]:
    """
    Handles Accept/Dismiss or Deny/Snooze action for a triggered alarm, prayer, or reminder.
    Supports reminder_id='latest' for voice/chat follow-up.
    """
    data = load_reminders()
    action = action.lower().strip()
    if reminder_id == "latest":
        resolved = _resolve_latest_id(data)
        if not resolved:
            return False, "No recently triggered alarm or reminder found to update."
        reminder_id = resolved

    snooze_min = snooze_minutes or int(data.get("settings", {}).get("snooze_minutes", 10) or 10)
    snooze_dt = datetime.datetime.now() + datetime.timedelta(minutes=snooze_min)
    snooze_time_str = snooze_dt.strftime("%H:%M")
    snooze_date_str = snooze_dt.strftime("%Y-%m-%d")

    # 1. Check alarms
    for alm in data.get("alarms", []):
        if alm.get("id") == reminder_id:
            if action in ("accept", "stop", "dismiss"):
                alm["status"] = "accepted"
                alm["snooze_until"] = ""
                alm["snooze_date"] = ""
                save_reminders(data)
                return True, f"✅ Alarm '{alm.get('title', 'Alarm')}' dismissed."
            elif action in ("deny", "snooze"):
                alm["snooze_until"] = snooze_time_str
                alm["snooze_date"] = snooze_date_str
                save_reminders(data)
                return True, f"⏰ Alarm '{alm.get('title', 'Alarm')}' snoozed for {snooze_min} minutes ({format_12hr(snooze_time_str)})."

    # 2. Check prayer times
    for key, p in data.get("prayer_times", {}).items():
        if key == reminder_id or f"prayer_{key}" == reminder_id:
            if action in ("accept", "stop", "dismiss"):
                p["status"] = "accepted"
                p["snooze_until"] = ""
                p["snooze_date"] = ""
                save_reminders(data)
                return True, f"✅ Prayer '{p['name']}' acknowledged as completed."
            elif action in ("deny", "snooze"):
                p["snooze_until"] = snooze_time_str
                p["snooze_date"] = snooze_date_str
                save_reminders(data)
                return True, f"⏰ Prayer reminder snoozed for {snooze_min} minutes ({format_12hr(snooze_time_str)})."

    # 3. Check custom reminders
    for rem in data.get("custom_reminders", []):
        if rem.get("id") == reminder_id:
            if action in ("accept", "stop", "dismiss"):
                rem["status"] = "accepted"
                rem["snooze_until"] = ""
                rem["snooze_date"] = ""
                save_reminders(data)
                return True, f"✅ Reminder '{rem['title']}' completed."
            elif action in ("deny", "snooze"):
                rem["snooze_until"] = snooze_time_str
                rem["snooze_date"] = snooze_date_str
                save_reminders(data)
                return True, f"⏰ Reminder snoozed for {snooze_min} minutes ({format_12hr(snooze_time_str)})."

    return False, f"Reminder '{reminder_id}' not found."


def _is_entry_due(entry: Dict[str, Any], now: datetime.datetime, cur_min: int, today_date: str, repeat_key: str = "days") -> Tuple[bool, bool]:
    """
    Evaluates whether a scheduled item or its snooze is due right now (with a 2-minute grace window)
    and clears stale snoozes from past dates. Returns (is_due, changed_flag).
    """
    changed = False
    snooze_until = entry.get("snooze_until", "")
    snooze_date = entry.get("snooze_date", "")

    if snooze_until:
        if snooze_date and snooze_date < today_date:
            entry["snooze_until"] = ""
            entry["snooze_date"] = ""
            changed = True
        elif not snooze_date and entry.get("last_triggered", "") and entry.get("last_triggered", "") < today_date:
            # Clear legacy snooze_until stuck from a previous date
            entry["snooze_until"] = ""
            changed = True
        else:
            sn_min = _hhmm_to_minutes(snooze_until)
            if sn_min is not None and (not snooze_date or snooze_date == today_date):
                diff = cur_min - sn_min
                if 0 <= diff <= 2:
                    entry["snooze_until"] = ""
                    entry["snooze_date"] = ""
                    return True, True
                elif diff > 2:
                    # Expired snooze window
                    entry["snooze_until"] = ""
                    entry["snooze_date"] = ""
                    changed = True

    if not entry.get("enabled", True):
        return False, changed

    if not _matches_repeat_day(entry.get(repeat_key, "daily"), now):
        return False, changed

    target_min = _hhmm_to_minutes(entry.get("time", ""))
    if target_min is not None and entry.get("last_triggered", "") != today_date:
        diff = cur_min - target_min
        if 0 <= diff <= 2:
            entry["last_triggered"] = today_date
            return True, True

    return False, changed


def check_due_reminders() -> List[Dict[str, Any]]:
    """
    Checks all alarms, prayer times, and custom reminders against current local time.
    Returns list of due alert dictionaries.
    """
    now = datetime.datetime.now()
    cur_min = now.hour * 60 + now.minute
    today_date = now.strftime("%Y-%m-%d")

    data = load_reminders()
    due_list: List[Dict[str, Any]] = []
    dirty = False

    # 1. Check Alarms
    for alm in data.get("alarms", []):
        is_due, changed = _is_entry_due(alm, now, cur_min, today_date, repeat_key="repeat")
        if changed:
            dirty = True
        if is_due:
            if str(alm.get("repeat", "")).lower() == "once":
                alm["enabled"] = False
            due_item = {
                "id": alm.get("id"),
                "category": "alarm",
                "title": alm.get("title", "Alarm"),
                "time": format_12hr(alm.get("time", "")),
                "message": f"Sir, alarm ringing: {alm.get('title', 'Alarm')} ({format_12hr(alm.get('time', ''))}).",
                "icon": "⏰",
                "ring": bool(alm.get("sound", True)),
            }
            due_list.append(due_item)
            data["last_triggered_id"] = due_item["id"]
            dirty = True

    # 2. Check Prayer Times (plus optional pre-prayer alert)
    pre_min = int(data.get("settings", {}).get("pre_prayer_minutes", 0) or 0)
    for key, p in data.get("prayer_times", {}).items():
        if pre_min > 0 and p.get("enabled", True):
            t_min = _hhmm_to_minutes(p.get("time", ""))
            if t_min is not None and p.get("last_pre_triggered", "") != today_date:
                pre_target = t_min - pre_min
                if pre_target >= 0 and 0 <= (cur_min - pre_target) <= 1:
                    p["last_pre_triggered"] = today_date
                    dirty = True
                    due_list.append({
                        "id": f"prayer_pre_{key}",
                        "category": "prayer_pre",
                        "key": key,
                        "title": f"{p.get('name', key.capitalize())} in {pre_min}m",
                        "time": format_12hr(p.get("time", "")),
                        "message": f"Sir, {p.get('name', key.capitalize())} prayer is in {pre_min} minutes ({format_12hr(p.get('time', ''))}).",
                        "icon": "🕌",
                        "ring": False,
                    })

        is_due, changed = _is_entry_due(p, now, cur_min, today_date, repeat_key="days")
        if changed:
            dirty = True
        if is_due:
            due_item = {
                "id": f"prayer_{key}",
                "category": "prayer",
                "key": key,
                "title": p.get("name", key.capitalize()),
                "time": format_12hr(p.get("time", "")),
                "message": f"Sir, it is time for {p.get('name', key.capitalize())} Prayer. (தொழுகை நேரம் வந்துவிட்டது)",
                "icon": "🕌",
                "ring": True,
            }
            due_list.append(due_item)
            data["last_triggered_id"] = due_item["id"]
            dirty = True

    # 3. Check Custom Reminders
    for rem in data.get("custom_reminders", []):
        is_due, changed = _is_entry_due(rem, now, cur_min, today_date, repeat_key="days")
        if changed:
            dirty = True
        if is_due:
            days_val = rem.get("days", ["daily"])
            if days_val == ["once"] or days_val == "once":
                rem["enabled"] = False
            due_item = {
                "id": rem.get("id"),
                "category": "custom",
                "title": rem.get("title", "Scheduled Reminder"),
                "time": format_12hr(rem.get("time", "")),
                "message": f"Sir, reminder: {rem.get('title', 'Scheduled event')}",
                "icon": "🔔",
                "ring": True,
            }
            due_list.append(due_item)
            data["last_triggered_id"] = due_item["id"]
            dirty = True

    if dirty:
        save_reminders(data)

    return due_list


def normalize_time_str(time_str: str) -> Optional[str]:
    """Converts diverse user time inputs ('5:00 am', '17:30', '5pm', '6.30 am') to strict 'HH:MM' 24-hr format."""
    s = time_str.strip().lower().replace(".", ":")
    s = re.sub(r"\s+", " ", s)
    for fmt in ("%H:%M", "%I:%M %p", "%I:%M%p", "%I %p", "%I%p"):
        try:
            dt = datetime.datetime.strptime(s, fmt)
            return dt.strftime("%H:%M")
        except ValueError:
            pass
    return None


def format_12hr(time_24: str) -> str:
    """Formats 'HH:MM' into friendly 'hh:mm AM/PM'."""
    try:
        dt = datetime.datetime.strptime(time_24, "%H:%M")
        return dt.strftime("%I:%M %p").lstrip("0")
    except Exception:
        return time_24


def handle_reminder_intent(query: str, call_me: str = "Sir") -> Tuple[bool, str, str, str]:
    """
    Checks if user text matches alarms, timers, prayer times, or reminder intents (English & Tanglish).
    Returns: (is_handled, category, tool_name, result_string)
    """
    cleaned = query.strip()
    lower = cleaned.lower()

    # 1. Check Accept / Stop / Dismiss / Snooze responses to active alarm or reminder
    if lower in ("accept", "accept reminder", "done", "completed", "stop alarm", "dismiss alarm", "dismiss", "mudinjithu", "thozhuthuten", "thozhuthaachu", "alarm stop pannu", "alarm niruthu"):
        ok, msg = record_reminder_response("latest", "accept")
        return True, "reminder", "record_reminder_response", f"{call_me}, {msg}"

    snooze_m = re.match(r"^(?:deny|deny reminder|snooze|snooze alarm|snooze reminder|later|aprom|aprom pandren)(?:\s+(?:for\s+)?(\d+)\s*(?:m|min|mins|minutes?))?$", lower)
    if snooze_m:
        s_min = int(snooze_m.group(1)) if snooze_m.group(1) else None
        ok, msg = record_reminder_response("latest", "deny", snooze_minutes=s_min)
        return True, "reminder", "record_reminder_response", f"{call_me}, {msg}"

    # 2. Countdown Timer / Pomodoro Intents
    if re.search(r"\b(?:start|begin|set)?\s*pomodoro\b", lower):
        return True, "timer", "start_timer", "__TIMER__:1500:Pomodoro Focus (25m)"

    timer_m = (
        re.search(r"^(?:please\s+)?(?:set|start|run)\s+(?:a\s+)?timer\s+(?:for\s+)?(\d+)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)(?:\s+(?:for|named|called)\s+(.+))?$", lower)
        or re.search(r"^(\d+)\s*(hours?|hrs?|minutes?|mins?|nimisham|seconds?|secs?)\s+timer\s+(?:podu|set\s*pannu|start\s*pannu|vai)$", lower)
    )
    if timer_m:
        val = int(timer_m.group(1))
        unit = timer_m.group(2)
        label = (timer_m.group(3) if len(timer_m.groups()) >= 3 and timer_m.group(3) else "").strip()
        if unit.startswith("h"):
            secs = val * 3600
            disp = f"{val}h"
        elif unit.startswith("s"):
            secs = val
            disp = f"{val}s"
        else:
            secs = val * 60
            disp = f"{val}m"
        final_label = label.title() if label else f"Timer ({disp})"
        return True, "timer", "start_timer", f"__TIMER__:{secs}:{final_label}"

    # 3. Alarm Set Intents (English & Tanglish)
    alarm_m = (
        re.search(r"^(?:please\s+)?(?:set|add|create)\s+(?:an?\s+)?alarm\s+(?:at|for)\s+(\d{1,2}(?:[:.]\d{2})?(?:\s*[ap]\.?m\.?)?)(?:\s+(?:for|labeled|named|to)?\s*(.+))?$", cleaned, re.IGNORECASE)
        or re.search(r"^(\d{1,2}(?:[:.]\d{2})?(?:\s*[ap]\.?m\.?)?)\s*(?:ku|mani\s*ku)?\s+(?:an?\s+)?alarm\s+(?:vai|set\s*pannu|podu)(?:\s+(.+))?$", cleaned, re.IGNORECASE)
    )
    if alarm_m:
        t_raw = alarm_m.group(1).replace(".", ":").replace(" ", "")
        # Preserve space before am/pm for parser
        t_raw = re.sub(r"([ap])m$", r" \1m", t_raw, flags=re.IGNORECASE)
        label = (alarm_m.group(2) or "Alarm").strip()
        repeat = "once" if "once" in label.lower() else ("weekdays" if "weekday" in label.lower() else "daily")
        ok, _, msg = add_alarm(label, t_raw, repeat=repeat)
        return True, "alarm", "add_alarm", f"{call_me}, {msg}"

    if re.search(r"\b(?:list\s+alarms?|show\s+alarms?|my\s+alarms?|alarms?\s+list)\b", lower):
        data = load_reminders()
        alarms = data.get("alarms", [])
        if not alarms:
            return True, "alarm", "list_alarms", f"{call_me}, you have no alarms set. Click the Time (⏱️) pill or say 'set alarm for 6:30 am'."
        lines = [f"{call_me}, here are your scheduled alarms:"]
        for a in alarms:
            icon = "🟢" if a.get("enabled", True) else "⚪ [OFF]"
            lines.append(f"• **{a.get('title', 'Alarm')}**: `{format_12hr(a.get('time', ''))}` ({a.get('repeat', 'daily')}) {icon}")
        return True, "alarm", "list_alarms", "\n".join(lines)

    # 4. Query all Prayer Times
    if re.search(r"\b(?:prayer\s*times?|namaz\s*times?|salah\s*times?|thozhugai\s*neram|5\s*prayers?)\b", lower):
        data = load_reminders()
        prayers = data.get("prayer_times", {})
        lines = [f"{call_me}, here are the scheduled 5 Daily Prayer Times (தொழுகை நேரங்கள்):"]
        for k in ("fajr", "dhuhr", "asr", "maghrib", "isha"):
            if k in prayers:
                p = prayers[k]
                status_icon = "🟢" if p.get("enabled", True) else "⚪ [OFF]"
                lines.append(f"• **{p.get('name', k.capitalize())}**: `{format_12hr(p['time'])}` {status_icon}")
        lines.append("\n*Click the Time (⏱️) pill in the top bar to manage alarms, timers, and prayer times.*")
        return True, "prayer_times", "get_prayer_times", "\n".join(lines)

    # 5. Edit / Set specific Prayer Time
    set_prayer_m = re.search(
        r"(?:set|change|update)\s+(?:the\s+)?(fajr|dhuhr|asr|maghrib|isha)\s+(?:prayer\s+)?(?:time\s+)?(?:to\s+)?(\d{1,2}(?::\d{2})?(?:\s*[ap]m)?)",
        cleaned,
        re.IGNORECASE,
    )
    if set_prayer_m:
        p_name = set_prayer_m.group(1).lower()
        new_t = set_prayer_m.group(2).strip()
        ok, msg = update_prayer_time(p_name, new_t)
        return True, "prayer_times", "update_prayer_time", f"{call_me}, {msg}"

    # 6. Add Custom Reminder: "remind me to [task] at [time]"
    rem_match = re.search(
        r"^(?:please\s+)?(?:remind\s+me\s+to|set\s+(?:a\s+)?reminder\s+to|add\s+(?:a\s+)?reminder\s+(?:for|to)?)\s+(.+?)\s+(?:at|on)\s+(\d{1,2}(?::\d{2})?(?:\s*[ap]m)?)$",
        cleaned,
        re.IGNORECASE,
    )
    if rem_match:
        task = rem_match.group(1).strip()
        time_str = rem_match.group(2).strip()
        ok, _, msg = add_custom_reminder(task, time_str)
        return True, "custom_reminder", "add_custom_reminder", f"{call_me}, {msg}"

    # 7. List Custom Reminders
    if re.search(r"\b(?:list\s+reminders?|show\s+reminders?|my\s+reminders?|reminders?\s+list)\b", lower):
        data = load_reminders()
        customs = data.get("custom_reminders", [])
        if not customs:
            return True, "custom_reminder", "list_reminders", f"{call_me}, you have no active custom reminders scheduled."
        lines = [f"{call_me}, here are your active custom reminders:"]
        for r in customs:
            status_icon = "🟢" if r.get("enabled", True) else "⚪ [OFF]"
            lines.append(f"• **{r.get('title', 'Event')}**: `{format_12hr(r.get('time', ''))}` {status_icon}")
        return True, "custom_reminder", "list_reminders", "\n".join(lines)

    return False, "", "", ""
