"""
KIRAHT AI - Tools Engine (Laptop Operations, Desktop Apps, Precision Audio & System Automation)
Provides local, secure, and instant Windows automation for KIRAHT AI.

Capabilities:
- Dynamic Installed Desktop App Launcher with Typo Tolerance & Browser Fallback (WhatsApp, ChatGPT, Android Studio, etc.)
- App Killer / Task Closer (taskkill)
- File Management Engine (File size, open in VS Code, list directory files, read code)
- Precision Windows Master Volume Control (Set exact %, ±10% defaults, custom delta, mute)
- Native Bulletproof Screen Capture (ctypes GDI + PIL)
- System Hardware Metrics (Battery, CPU, RAM) with Low-Battery Guardian
- Current Date & Time Engine
- Network Ping & Latency Diagnostics
- Quick Notes Notepad System
- Audio & Volume Controls
- Web & YouTube Direct Search (Opens in default browser)
- Directory Explorer (Downloads, Documents, Desktop, Project Folders)
- Security Controls (Lock Workstation)
"""

import ast
import ctypes
import datetime
import difflib
import json
import math
import operator
import os
import re
import subprocess
import urllib.parse
import urllib.request
import webbrowser
import psutil
import shutil
import time

# Import file operations engine
from file_tools import (
    get_file_info,
    open_file_in_editor,
    list_workspace_files,
    read_file_content,
    safe_create_or_modify_file,
    create_folder,
    get_last_path,
    safe_delete_file,
    safe_delete_folder,
    resolve_path,
    search_files_across_folders,
    open_system_item,
)
from security import (
    are_writes_allowed,
    request_permission,
    is_destructive_shell_command,
)

# Import system tools engine (Clipboard, Terminal, Screenshot, Volume, Notes, OS controls)
from system_tools import (
    get_clipboard_text,
    set_clipboard_text,
    clear_clipboard,
    run_terminal_command,
    take_screenshot,
    empty_recycle_bin,
    get_wifi_status,
    check_ping,
    show_desktop_notification,
    get_current_volume,
    set_volume_level,
    adjust_volume_delta,
    toggle_mute,
    toggle_mic_mute,
    adjust_volume,
    sleep_laptop,
    shutdown_laptop,
    restart_laptop,
    cancel_shutdown,
    hibernate_laptop,
    turn_off_display,
    get_running_processes,
    get_screen_brightness,
    set_screen_brightness,
    adjust_screen_brightness,
    add_note,
    get_notes,
    clear_notes,
    take_note,
    list_notes,
    search_notes,
    delete_note,
    add_contact,
    add_contact_alias,
    add_group,
    list_contacts,
    import_google_contacts_csv,
    resolve_contact,
    resolve_group,
    send_whatsapp_message,
    switch_to_app_window,
    minimize_window,
    maximize_window,
    restore_window,
    close_active_window,
)

# Virtual-Key codes for Windows user32 keybd_event fallback
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_STOP = 0xB2
VK_MEDIA_PLAY_PAUSE = 0xB3

WORKSPACE_DIR = r"d:\KIRAHT AI"
APPS_CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "apps_cache.json")

# Nickname & common typo aliases for instant matching
APP_ALIASES = {
    # Atomic Boom Game
    "atomic boom": "atomic boom",
    "atomic game": "atomic boom",
    "atomic boom game": "atomic boom",
    "atomic": "atomic boom",
    "kiraht project": "atomic boom",
    "kirahts project": "atomic boom",

    # 1. VS Code / Code Editors
    "vscode": "visual studio code",
    "vs code": "visual studio code",
    "vsc": "visual studio code",
    "code": "visual studio code",
    "vscod": "visual studio code",
    "vs": "visual studio code",
    "visual code": "visual studio code",
    "visual studio": "visual studio code",
    "visual std": "visual studio code",
    "vstudio": "visual studio code",
    "vs code editor": "visual studio code",
    "code editor": "visual studio code",

    # 2. WhatsApp
    "whatsapp": "whatsapp",
    "whatsap": "whatsapp",
    "whatapp": "whatsapp",
    "whatsappp": "whatsapp",
    "whatssap": "whatsapp",
    "watapp": "whatsapp",
    "whtsapp": "whatsapp",
    "whtsap": "whatsapp",
    "whtsp": "whatsapp",
    "watsapp": "whatsapp",
    "watsp": "whatsapp",
    "wp": "whatsapp",
    "wa": "whatsapp",
    "whats app": "whatsapp",
    "whapp" : "whatsapp",
    "whasap" : "whatsapp",

    # 3. ChatGPT & AI Tools
    "chatgpt": "chatgpt",
    "chatgbt": "chatgpt",
    "chat gpt": "chatgpt",
    "chat-gpt": "chatgpt",
    "chagpt": "chatgpt",
    "cha gpt": "chatgpt",
    "chatg": "chatgpt",
    "gpt": "chatgpt",
    "gpt4": "chatgpt",
    "openai": "chatgpt",
    "open ai": "chatgpt",
    "chat gbt": "chatgpt",
    "chat gpt 4": "chatgpt",
    "copilot": "microsoft 365 copilot",
    "ms copilot": "microsoft 365 copilot",
    "365 copilot": "microsoft 365 copilot",
    "ai copilot": "microsoft 365 copilot",
    "ollama": "ollama",
    "olama": "ollama",

    # 4. IDEs & Developer Environments
    "studio": "android studio",
    "android studio": "android studio",
    "androidstudio": "android studio",
    "as": "android studio",
    "adt": "android studio",
    "android ide": "android studio",
    "arduino": "arduino ide",
    "arduino ide": "arduino ide",
    "arduinoid": "arduino ide",
    "arduin": "arduino ide",
    "cursor": "cursor",
    "cursor ai": "cursor",
    "cursor ide": "cursor",
    "antigravity": "antigravity ide",
    "antigravity ide": "antigravity ide",
    "agy": "antigravity ide",
    "agy ide": "antigravity ide",

    # 5. Web Browsers
    "chrome": "google chrome",
    "google chrome": "google chrome",
    "chrom": "google chrome",
    "googlechrome": "google chrome",
    "browser": "google chrome",
    "web browser": "google chrome",
    "gchrome": "google chrome",
    "chome": "google chrome",
    "crome": "google chrome",
    "brave": "brave",
    "brave browser": "brave",
    "brav": "brave",
    "bravebrowser": "brave",
    "firefox": "firefox",
    "ff": "firefox",
    "mozilla": "firefox",
    "mozilla firefox": "firefox",
    "fire fox": "firefox",
    "firefox private": "firefox private browsing",
    "edge": "microsoft edge",
    "ms edge": "microsoft edge",
    "msedge": "microsoft edge",
    "microsoft edge": "microsoft edge",
    "msedg": "microsoft edge",

    # 6. Notepad & Text Editors
    "notepad": "notepad",
    "notepd": "notepad",
    "note pad": "notepad",
    "notpd": "notepad",
    "txt": "notepad",
    "text editor": "notepad",
    "sticky notes": "sticky notes (new)",
    "sticky note": "sticky notes (new)",
    "stickynotes": "sticky notes (new)",
    "sticky": "sticky notes (new)",
    "notes app": "sticky notes (new)",

    # 7. Calculator & Math
    "calc": "calculator",
    "calculator": "calculator",
    "calculater": "calculator",
    "cal": "calculator",
    "calcy": "calculator",
    "calci": "calculator",
    "calculate": "calculator",
    "clac": "calculator",

    # 8. Media Players & Audio
    "spotify": "spotify",
    "spotfy": "spotify",
    "spoty": "spotify",
    "spoti": "spotify",
    "vlc": "vlc media player",
    "vlc player": "vlc media player",
    "vlc media player": "vlc media player",
    "videolan": "vlc media player",
    "media player": "media player",
    "music player": "media player",
    "video player": "media player",
    "windows media player": "media player",
    "sound recorder": "sound recorder",
    "voice recorder": "sound recorder",
    "audio recorder": "sound recorder",
    "recorder": "sound recorder",

    # 9. Terminal, Shells & Git
    "terminal": "terminal",
    "windows terminal": "terminal",
    "wt": "terminal",
    "cmd": "command prompt",
    "command prompt": "command prompt",
    "prompt": "command prompt",
    "powershell": "windows powershell",
    "ps": "windows powershell",
    "pwsh": "windows powershell",
    "powershell ise": "windows powershell ise",
    "ise": "windows powershell ise",
    "git bash": "git bash",
    "bash": "git bash",
    "git": "git bash",
    "git gui": "git gui",
    "git cmd": "git cmd",
    "github": "github desktop",
    "github desktop": "github desktop",
    "gh desktop": "github desktop",

    # 10. Microsoft Office & Productivity
    "word": "word",
    "ms word": "word",
    "microsoft word": "word",
    "msword": "word",
    "doc": "word",
    "docx": "word",
    "excel": "excel",
    "ms excel": "excel",
    "microsoft excel": "excel",
    "msexcel": "excel",
    "xls": "excel",
    "xlsx": "excel",
    "spreadsheet": "excel",
    "powerpoint": "powerpoint",
    "ppt": "powerpoint",
    "pptx": "powerpoint",
    "ms powerpoint": "powerpoint",
    "presentation": "powerpoint",
    "onenote": "onenote",
    "ms onenote": "onenote",
    "one note": "onenote",
    "outlook": "outlook (classic)",
    "ms outlook": "outlook (classic)",
    "mail": "outlook (classic)",
    "email": "outlook (classic)",
    "access": "access",
    "ms access": "access",
    "publisher": "publisher",
    "ms publisher": "publisher",

    # 11. Communication & Meetings
    "teams": "microsoft teams classic (work or school)",
    "ms teams": "microsoft teams classic (work or school)",
    "microsoft teams": "microsoft teams classic (work or school)",
    "zoom": "zoom workplace",
    "zoom workplace": "zoom workplace",
    "zm": "zoom workplace",
    "telegram": "telegram web",
    "telegram web": "telegram web",
    "tg": "telegram web",

    # 12. Windows System & Hardware Tools
    "settings": "settings",
    "windows settings": "settings",
    "setting": "settings",
    "config": "settings",
    "control panel": "control panel",
    "cpanel": "control panel",
    "task manager": "task manager",
    "taskmgr": "task manager",
    "task man": "task manager",
    "taskmanager": "task manager",
    "file explorer": "file explorer",
    "explorer": "file explorer",
    "files": "file explorer",
    "my computer": "file explorer",
    "this pc": "file explorer",
    "device manager": "device manager",
    "devmgmt": "device manager",
    "disk cleanup": "disk cleanup",
    "cleanmgr": "disk cleanup",
    "defrag": "defragment and optimize drives",
    "services": "services",
    "services.msc": "services",
    "event viewer": "event viewer",
    "resource monitor": "resource monitor",
    "resmon": "resource monitor",
    "perfmon": "performance monitor",
    "performance monitor": "performance monitor",
    "system info": "system information",
    "sysinfo": "system information",
    "msinfo32": "system information",
    "registry editor": "registry editor",
    "regedit": "registry editor",

    # 13. Graphics, Screen Capture & Utility
    "paint": "paint",
    "mspaint": "paint",
    "ms paint": "paint",
    "photos": "photos",
    "photo viewer": "photos",
    "picture viewer": "photos",
    "camera": "camera",
    "webcam": "camera",
    "cam": "camera",
    "snipping tool": "snipping tool",
    "snip": "snipping tool",
    "screenshot tool": "snipping tool",
    "snipper": "snipping tool",
    "snip tool": "snipping tool",
    "clipchamp": "microsoft clipchamp",
    "video editor": "microsoft clipchamp",
    "clock": "clock",
    "alarm": "clock",
    "timer": "clock",
    "stopwatch": "clock",
    "phone link": "phone link",
    "phonelink": "phone link",
    "quick assist": "quick assist",
    "user guide": "user guide",

    # 14. Compression & Archives
    "7zip": "7-zip file manager",
    "7-zip": "7-zip file manager",
    "7z": "7-zip file manager",
    "zip": "7-zip file manager",
    "winzip": "7-zip file manager",

    # 15. Databases & Programming Environments
    "mysql": "mysql 9.7 command line client",
    "mysql client": "mysql 9.7 command line client",
    "sql": "mysql 9.7 command line client",
    "node": "node.js",
    "nodejs": "node.js",
    "node.js": "node.js",
    "npm": "node.js command prompt",
    "python": "idle (python 3.13 64-bit)",
    "python idle": "idle (python 3.13 64-bit)",
    "idle": "idle (python 3.13 64-bit)",
    "py": "idle (python 3.13 64-bit)",
    "wsl": "wsl",
    "ubuntu": "ubuntu",
    "linux": "ubuntu",

    # 16. Lenovo & Audio Utilities
    "lenovo vantage": "lenovo vantage",
    "vantage": "lenovo vantage",
    "lenovo": "lenovo vantage",
    "lenovo now": "lenovo now",
    "dolby": "dolby access",
    "dolby access": "dolby access",
    "dolby audio": "dolby access",
    "store": "microsoft store",
    "ms store": "microsoft store",
    "windows store": "microsoft store",
}


# Fallback Application Launch Commands
APP_COMMANDS = {
    "chrome": "start chrome",
    "google chrome": "start chrome",
    "whatsapp": "start whatsapp:",
    "brave": "start brave",
    "edge": "start msedge",
    "notepad": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "code": "code",
    "spotify": "spotify",
    "antigravity": "antigravity",
    "explorer": "explorer",
    "file explorer": "explorer",
    "cmd": "cmd /c start cmd",
    "command prompt": "cmd /c start cmd",
    "powershell": "cmd /c start powershell",
    "terminal": "cmd /c start powershell",
    "task manager": "taskmgr.exe",
    "taskmgr": "taskmgr.exe",
    "settings": "start ms-settings:",
}

# Common Process Names for Closing Apps
PROCESS_NAMES = {
    "chrome": ["chrome.exe"],
    "google chrome": ["chrome.exe"],
    "notepad": ["notepad.exe"],
    "calculator": ["CalculatorApp.exe", "calc.exe"],
    "calc": ["CalculatorApp.exe", "calc.exe"],
    "spotify": ["Spotify.exe"],
    "vscode": ["Code.exe"],
    "vs code": ["Code.exe"],
    "visual studio code": ["Code.exe"],
    "code": ["Code.exe"],
    "vsc": ["Code.exe"],
    "whatsapp": ["WhatsApp.exe", "WhatsApp.Root.exe"],
    "chatgpt": ["ChatGPT.exe"],
    "antigravity": ["antigravity.exe", "Antigravity Ide.exe"],
    "edge": ["msedge.exe"],
    "ms edge": ["msedge.exe"],
    "microsoft edge": ["msedge.exe"],
    "task manager": ["taskmgr.exe"],
    "taskmgr": ["taskmgr.exe"],
}

# Known Web Destinations
WEB_SITES = {
    "youtube": "https://www.youtube.com",
    "github": "https://www.github.com",
    "gmail": "https://mail.google.com",
    "google": "https://www.google.com",
    "linkedin": "https://www.linkedin.com",
    "twitter": "https://x.com",
    "x": "https://x.com",
    "chatgpt": "https://chatgpt.com",
    "gemini": "https://gemini.google.com",
    "claude": "https://claude.ai",
    "canva": "https://www.canva.com",
    "figma": "https://www.figma.com",
    "notion": "https://www.notion.so",
    "instagram": "https://www.instagram.com",
    "facebook": "https://www.facebook.com",
    "reddit": "https://www.reddit.com",
    "netflix": "https://www.netflix.com",
    "pinterest": "https://www.pinterest.com",
    "pintrest": "https://www.pinterest.com",
    "spotify": "https://open.spotify.com",
    "amazon": "https://www.amazon.in",
    "flipkart": "https://www.flipkart.com",
    "whatsapp": "https://web.whatsapp.com",
    "drive": "https://drive.google.com",
    "maps": "https://maps.google.com",
}


# ============================================================
# 1. INSTALLED DESKTOP APPLICATION SCANNER & LAUNCHER
# ============================================================
def scan_installed_apps() -> dict:
    """
    Scans Windows Start Menu shortcuts (.lnk) and Windows UWP AppIDs (Get-StartApps).
    Caches results into apps_cache.json for instantaneous local lookup.
    """
    apps = {}

    # 1. Start Menu Shortcuts (.lnk)
    folders = [
        os.path.join(os.environ.get("ProgramData", ""), "Microsoft", "Windows", "Start Menu", "Programs"),
        os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs"),
    ]
    for folder in folders:
        if os.path.exists(folder):
            for root, _, files in os.walk(folder):
                for f in files:
                    if f.lower().endswith(".lnk"):
                        name = f[:-4].strip()
                        lower_name = name.lower()
                        if "uninstall" not in lower_name and "help" not in lower_name:
                            apps[lower_name] = {
                                "name": name,
                                "type": "lnk",
                                "target": os.path.join(root, f),
                            }

    # 2. Windows Modern / UWP AppIDs via PowerShell Get-StartApps
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Get-StartApps | ConvertTo-Json -Compress"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=0x08000000 if os.name == "nt" else 0,
            timeout=10,
        )
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            if isinstance(data, list):
                for item in data:
                    name = item.get("Name", "").strip()
                    appid = item.get("AppID", "").strip()
                    if name and appid:
                        lower = name.lower()
                        apps[lower] = {
                            "name": name,
                            "type": "uwp" if ("!" in appid or "." in appid or "{" in appid) else "lnk",
                            "target": appid,
                        }
    except Exception:
        pass

    # 3. Windows Registry App Paths (HKLM & HKCU)
    try:
        import winreg
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                key = winreg.OpenKey(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths")
                num_subkeys = winreg.QueryInfoKey(key)[0]
                for i in range(num_subkeys):
                    try:
                        sub_name = winreg.EnumKey(key, i)
                        sub_key = winreg.OpenKey(key, sub_name)
                        exe_path, _ = winreg.QueryValueEx(sub_key, "")
                        if exe_path and os.path.exists(exe_path):
                            clean_k = os.path.splitext(sub_name)[0].lower().strip()
                            display_n = os.path.splitext(sub_name)[0].replace(".exe", "").title()
                            if clean_k not in apps:
                                apps[clean_k] = {
                                    "name": display_n,
                                    "type": "exe",
                                    "target": exe_path,
                                }
                    except Exception:
                        continue
            except Exception:
                continue
    except Exception:
        pass

    # 4. WindowsApps execution aliases (%LOCALAPPDATA%\Microsoft\WindowsApps)
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    winapps_dir = os.path.join(local_app_data, "Microsoft", "WindowsApps")
    if os.path.exists(winapps_dir):
        try:
            for item in os.listdir(winapps_dir):
                if item.lower().endswith(".exe"):
                    name_k = os.path.splitext(item)[0].lower()
                    if name_k not in apps and name_k not in ("winget", "python", "python3"):
                        apps[name_k] = {
                            "name": name_k.title(),
                            "type": "exe",
                            "target": os.path.join(winapps_dir, item),
                        }
        except Exception:
            pass

    try:
        with open(APPS_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(apps, f, indent=2, ensure_ascii=False)
    except Exception:
        pass

    return apps


def load_apps_cache() -> dict:
    """
    Loads apps cache from disk or triggers a scan if not yet cached.
    """
    if os.path.exists(APPS_CACHE_FILE):
        try:
            with open(APPS_CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return scan_installed_apps()


LAST_ACCESSED_APP = "whatsapp"


def set_last_app(app_name: str):
    """
    Tracks the most recently referenced application for context and pronoun resolution ('it', 'that').
    """
    global LAST_ACCESSED_APP
    clean = app_name.lower().strip() if app_name else ""
    if clean and clean not in ("it", "that", "this", "app", "the app", "again", "it again"):
        LAST_ACCESSED_APP = clean


def get_last_app() -> str:
    """
    Returns the most recently referenced application name.
    """
    global LAST_ACCESSED_APP
    return LAST_ACCESSED_APP


def find_installed_app(app_query: str) -> dict | None:
    """
    Resolves user query to an installed Windows desktop application.
    Supports aliases, exact matches, prefix matches, and fuzzy typo tolerance.
    Pronouns and generic words ('it', 'that', 'this', 'app') are strictly rejected.
    """
    clean = app_query.lower().strip() if app_query else ""
    if not clean or clean in ("it", "that", "this", "app", "the app", "again", "now", "it now", "that now", "it again", "last app", "the last app", "last one"):
        return None

    cache = load_apps_cache()
    clean = APP_ALIASES.get(clean, clean)

    # 1. Exact match
    if clean in cache:
        return cache[clean]

    # 2. Starts with match (minimum 3 characters to avoid accidental 1-2 letter prefix collisions)
    if len(clean) >= 3:
        for k, info in cache.items():
            if k.startswith(clean):
                return info

    # 3. Whole-word substring match (e.g. "word" matches "microsoft word", but NOT "it" in "iscsi initiator")
    if len(clean) >= 3:
        pattern = re.compile(rf"\b{re.escape(clean)}\b", re.IGNORECASE)
        for k, info in cache.items():
            if pattern.search(k):
                return info

    # 4. Fuzzy typo matching (minimum 4 characters, strict cutoff)
    if len(clean) >= 4:
        close_matches = difflib.get_close_matches(clean, cache.keys(), n=1, cutoff=0.7)
        if close_matches:
            return cache[close_matches[0]]

    return None


def normalize_app_name(raw: str) -> str:
    """
    Normalizes spaced/hyphenated/typo app names to a single canonical key.
    Examples: 'note pad' / 'note-pad' -> 'notepad', 'you tube' -> 'youtube', 'whats app' -> 'whatsapp'.
    """
    clean = (raw or "").lower().strip()
    if not clean:
        return ""
    if clean in APP_ALIASES:
        return APP_ALIASES[clean]
    compact = re.sub(r"[\s_\-\.]+", "", clean)
    for k, v in APP_ALIASES.items():
        if re.sub(r"[\s_\-\.]+", "", k) == compact:
            return v
    for k in APP_COMMANDS:
        if re.sub(r"[\s_\-\.]+", "", k) == compact:
            return k
    for k in WEB_SITES:
        if re.sub(r"[\s_\-\.]+", "", k) == compact:
            return k
    return clean


def launch_desktop_app(app_name: str, call_me: str = "Sir", force_new: bool = False) -> tuple[bool, str]:
    """
    Launches a native installed application directly on Windows.
    Includes "Bring-to-Front" focus for already running applications to prevent duplicate windows.
    Includes automatic browser fallback for services like ChatGPT.
    Supports pronoun resolution ('open it', 'launch that') to the last referenced application.
    """
    clean_name = app_name.lower().strip() if app_name else ""

    # Contextual pronoun resolution ('it', 'that', 'again', 'now', etc.)
    pronoun_set = (
        "it", "that", "this", "again", "now", "the app", "that app", "this app",
        "it now", "that now", "it again", "that again", "last app", "the last app",
        "last one", "the last one", "previous app", "the previous app"
    )
    if clean_name in pronoun_set:
        last = get_last_app()
        if last:
            clean_name = last
        else:
            return False, f"{call_me}, which application would you like me to open?"

    if not clean_name:
        return False, f"{call_me}, which application would you like me to open?"

    # Check for "new window" requests (e.g. "open new chrome", "new vs code")
    if clean_name.startswith("new "):
        force_new = True
        clean_name = clean_name[4:].strip()

    # 0. "Bring-to-Front" check: If app is already open and running, switch to its active window!
    if not force_new and clean_name not in ("cmd", "terminal", "powershell", "python"):
        switched, switch_msg = switch_to_app_window(clean_name, call_me=call_me)
        if switched:
            set_last_app(clean_name)
            return True, switch_msg

    # Dedicated launcher for Tharik's Atomic Boom Game project
    if clean_name in ("atomic boom", "atomic game", "atomic boom game", "atomic", "kiraht project", "kirahts project", "kiraht's project"):
        atomic_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "Kiraht's project", "atomic.html"))
        if os.path.exists(atomic_path):
            set_last_app("atomic boom")
            try:
                import webbrowser
                webbrowser.open(f"file:///{atomic_path}")
                return True, f"{call_me}, launching your 'Atomic Boom' arcade game in browser."
            except Exception as e:
                return False, f"{call_me}, failed to open Atomic Boom game: {e}"

    # Dedicated direct handler for Task Manager application
    if clean_name in ("task manager", "taskmgr", "task man", "taskmanager"):
        set_last_app("task manager")
        try:
            subprocess.Popen("taskmgr.exe", shell=True)
            return True, f"{call_me}, launching Task Manager desktop app."
        except Exception as e:
            return False, f"{call_me}, failed to launch Task Manager: {e}"

    # Dedicated high-speed native launch for Visual Studio Code
    if clean_name in ("visual studio code", "vscode", "vs code", "code", "vsc"):
        vscode_paths = [
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe"),
            os.path.expandvars(r"%PROGRAMFILES%\Microsoft VS Code\Code.exe"),
            os.path.expandvars(r"%PROGRAMFILES(X86)%\Microsoft VS Code\Code.exe"),
        ]
        for vpath in vscode_paths:
            if os.path.exists(vpath):
                set_last_app("visual studio code")
                try:
                    os.startfile(vpath)
                    return True, f"{call_me}, launching Visual Studio Code."
                except Exception:
                    pass
        code_cmd = shutil.which("code")
        if code_cmd:
            set_last_app("visual studio code")
            try:
                subprocess.Popen(["code"], shell=True)
                return True, f"{call_me}, launching Visual Studio Code."
            except Exception:
                pass

    # Dedicated high-speed native launch for Antigravity IDE
    if clean_name in ("antigravity", "antigravity ide", "agy", "anti gravity"):
        agy_paths = [
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\Antigravity IDE\Antigravity IDE.exe"),
            os.path.expandvars(r"%PROGRAMFILES%\Antigravity IDE\Antigravity IDE.exe"),
        ]
        for apath in agy_paths:
            if os.path.exists(apath):
                set_last_app("antigravity ide")
                try:
                    os.startfile(apath)
                    return True, f"{call_me}, launching Antigravity IDE."
                except Exception:
                    pass
        agy_cmd = shutil.which("antigravity") or shutil.which("agy")
        if agy_cmd:
            set_last_app("antigravity ide")
            try:
                subprocess.Popen([agy_cmd], shell=True)
                return True, f"{call_me}, launching Antigravity IDE."
            except Exception:
                pass

    clean_name = normalize_app_name(clean_name)
    app_info = find_installed_app(clean_name)

    if app_info:
        set_last_app(clean_name)
        display_name = app_info.get("name", clean_name.title())
        target = app_info.get("target", "")
        app_type = app_info.get("type", "lnk")

        try:
            if app_type == "uwp" or (not os.path.exists(target) and "\\" not in target):
                subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{target}"])
                return True, f"{call_me}, launching {display_name} desktop app."
            elif os.path.exists(target):
                os.startfile(target)
                return True, f"{call_me}, launching {display_name}."
            else:
                subprocess.Popen(f"start {target}", shell=True)
                return True, f"{call_me}, launched {display_name}."
        except Exception:
            # Fallback if desktop app launch throws
            if clean_name in ("chatgpt", "chatgbt", "chat gpt", "gpt"):
                webbrowser.open("https://chatgpt.com")
                return True, f"{call_me}, opened ChatGPT in your browser (Desktop fallback)."

    # Fallback to standard APP_COMMANDS
    cmd = APP_COMMANDS.get(clean_name)
    if cmd:
        try:
            subprocess.Popen(cmd, shell=True)
            return True, f"{call_me}, {clean_name.title()} launched."
        except Exception:
            pass

    # Fallback to web if known destination
    if clean_name in ("chatgpt", "chatgbt", "chat gpt", "gpt"):
        webbrowser.open("https://chatgpt.com")
        return True, f"{call_me}, opened ChatGPT in your browser."

    if clean_name in WEB_SITES:
        set_last_app(clean_name)
        return True, open_web(clean_name, call_me=call_me)

    # Smart Auto-Web Fallback: if desktop app isn't installed locally, search/open it on the web
    set_last_app(clean_name)
    try:
        search_url = f"https://www.google.com/search?q={urllib.parse.quote_plus(app_name.strip())}"
        _open_url_visible(search_url)
        return True, f"{call_me}, '{app_name}' is not installed locally — opened a web search for it in your browser."
    except Exception:
        return False, f"{call_me}, no installed desktop app found for '{app_name}'."


# ============================================================
# 2. SYSTEM HARDWARE METRICS, AUDIO & TIME
# ============================================================
def get_current_time_and_date(call_me: str = "Sir") -> str:
    """
    Returns current local time (including seconds), day of the week, and formatted date.
    """
    now = datetime.datetime.now()
    time_str = now.strftime("%I:%M:%S %p")
    date_str = now.strftime("%A, %d %B %Y")
    return f"{call_me}, the current time is {time_str} on {date_str}."


def get_system_stats(call_me: str = "Sir") -> str:
    """
    Returns battery percentage, charging state, CPU load, and RAM usage.
    Includes low battery guardian warning if below 20% and discharging.
    """
    try:
        battery = psutil.sensors_battery()
        battery_text = "Battery info unavailable"
        warning = ""
        if battery is not None:
            status = "charging" if battery.power_plugged else "discharging"
            battery_text = f"battery is at {battery.percent}% ({status})"
            if battery.percent <= 20 and not battery.power_plugged:
                warning = f"\n  [!] Warning: Battery is low ({battery.percent}%). Please connect your charger, {call_me}!"

        cpu = psutil.cpu_percent(interval=0.1)
        ram = psutil.virtual_memory().percent

        return f"{call_me}, {battery_text}. Current CPU load is {cpu}% and RAM usage is {ram}%.{warning}"
    except Exception as err:
        return f"{call_me}, unable to fetch system metrics: {err}"


def close_app(app_name: str, call_me: str = "Sir") -> str:
    """
    Terminates a running application by process name using alias resolution,
    fuzzy matching, and dynamic process inspection via psutil.
    Supports pronoun resolution ('close it', 'kill that').
    """
    clean_name = app_name.lower().strip() if app_name else ""
    close_pronoun_set = (
        "it", "that", "this", "the app", "that app", "this app",
        "now", "it now", "that now", "last app", "the last app",
        "last one", "the last one", "previous app", "the previous app"
    )
    if clean_name in close_pronoun_set:
        last = get_last_app()
        if last:
            clean_name = last
        else:
            return f"{call_me}, which application would you like me to close?"

    if not clean_name:
        return f"{call_me}, which application would you like me to close?"

    set_last_app(clean_name)

    # 1. Resolve known aliases (e.g. chatgbt -> chatgpt, vs code -> vscode)
    clean_name = APP_ALIASES.get(clean_name, clean_name)

    # 2. Fuzzy match against PROCESS_NAMES or APP_ALIASES
    if clean_name not in PROCESS_NAMES:
        candidate_keys = list(PROCESS_NAMES.keys()) + list(APP_ALIASES.keys())
        close_keys = difflib.get_close_matches(clean_name, candidate_keys, n=1, cutoff=0.55)
        if close_keys:
            resolved = close_keys[0]
            clean_name = APP_ALIASES.get(resolved, resolved)

    target_procs = PROCESS_NAMES.get(clean_name, [f"{clean_name}.exe"])
    closed_any = False

    # 3. Direct taskkill attempt on target process names
    for proc in target_procs:
        try:
            res = subprocess.run(
                ["taskkill", "/f", "/im", proc],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=0x08000000 if os.name == "nt" else 0,
            )
            if res.returncode == 0:
                closed_any = True
        except Exception:
            continue

    # 4. Dynamic inspection via psutil for matching processes
    if not closed_any:
        try:
            for p in psutil.process_iter(["pid", "name"]):
                try:
                    p_name = (p.info.get("name") or "").lower()
                    if clean_name in p_name or any(tp.lower() in p_name for tp in target_procs):
                        p.terminate()
                        closed_any = True
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        except Exception:
            pass

    if closed_any:
        return f"{call_me}, {clean_name.title()} has been closed."

    # 5. Helpful guidance if it is a known web application running in a browser tab
    if clean_name in ("chatgpt", "chatgbt", "youtube", "github", "gmail", "linkedin", "twitter") or clean_name in WEB_SITES:
        return (
            f"{call_me}, no standalone desktop process found for '{clean_name.title()}'.\n"
            f"If it is currently open inside your web browser, please close that browser tab."
        )

    return f"{call_me}, no active process found for {clean_name.title()}."


def _get_default_browser_name() -> str:
    """Detects Windows HTTPS default browser name ('brave', 'chrome', 'edge', or '')."""
    try:
        import winreg
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice",
        ) as key:
            prog_id, _ = winreg.QueryValueEx(key, "ProgId")
            pl = str(prog_id).lower()
            if "brave" in pl:
                return "brave"
            if "chrome" in pl:
                return "chrome"
            if "edge" in pl:
                return "edge"
    except Exception:
        pass
    return ""


def _open_url_visible(url: str, target_browser: str = "") -> str:
    """
    Opens a URL reliably in the default or requested browser.
    Uses Windows Shell activation (os.startfile / webbrowser.open) for the default browser
    so active profiles (e.g. Brave Default/Profile 1) receive tabs and focus cleanly.
    """
    browser_exes = {
        "brave": [
            r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
            r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
        ],
        "chrome": [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        ],
        "edge": [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ],
    }

    default_browser = _get_default_browser_name()
    req_browser = (target_browser or "").strip().lower()

    # For default browser (or when explicit browser IS already Windows default), use native ShellExecute
    if not req_browser or req_browser not in browser_exes or req_browser == default_browser:
        try:
            os.startfile(url)
            return req_browser or default_browser or "browser"
        except Exception:
            try:
                webbrowser.open(url)
                return req_browser or default_browser or "browser"
            except Exception:
                pass

    # Explicit non-default browser launch (e.g. 'open youtube in chrome' while Brave is default)
    launch_browser = req_browser if req_browser in browser_exes else default_browser
    if launch_browser:
        for exe in browser_exes.get(launch_browser, []):
            if os.path.exists(exe):
                try:
                    kwargs = {
                        "stdout": subprocess.DEVNULL,
                        "stderr": subprocess.DEVNULL,
                        "stdin": subprocess.DEVNULL,
                        "close_fds": True,
                    }
                    if os.name == "nt":
                        kwargs["creationflags"] = 0x08000000 | 0x00000200
                    args = [exe, "--single-argument", url] if launch_browser == "brave" else [exe, url]
                    subprocess.Popen(args, **kwargs)
                    time.sleep(0.25)
                    try:
                        switch_to_app_window(launch_browser, call_me="Sir")
                    except Exception:
                        pass
                    return launch_browser
                except Exception:
                    pass

    try:
        webbrowser.open(url)
    except Exception:
        pass
    return launch_browser or "browser"


def open_web(site_name: str, search_query: str = "", call_me: str = "Sir") -> str:
    """
    Opens web services or performs direct searches on YouTube/Google.
    """
    clean_site = re.sub(r"^(?:open|launch|start)\s+", "", site_name.lower().strip()).strip()
    set_last_app(clean_site)

    if clean_site == "youtube" and search_query:
        encoded = urllib.parse.quote(search_query)
        _open_url_visible(f"https://www.youtube.com/results?search_query={encoded}")
        return f"{call_me}, opened YouTube search for '{search_query}'."

    if clean_site == "google" and search_query:
        encoded = urllib.parse.quote(search_query)
        _open_url_visible(f"https://www.google.com/search?q={encoded}")
        return f"{call_me}, opened Google search for '{search_query}'."

    url = WEB_SITES.get(clean_site)
    if not url:
        url = f"https://{clean_site}.com" if "." not in clean_site else f"https://{clean_site}"

    _open_url_visible(url)
    return f"{call_me}, opening {clean_site.title()} in your browser."


def open_in_target_browser(target_query: str, browser_name: str = "chrome", call_me: str = "Sir") -> tuple[bool, str]:
    """
    Opens a website, service, or search query in a specific browser:
    - chrome: Google Chrome
    - brave: Brave Browser
    - edge: Microsoft Edge
    - web / default: System default browser
    Supports pronoun resolution ('open in chrome', 'open that in brave', 'in chrome').
    """
    clean_target = (target_query or "").strip().lower()
    clean_browser = (browser_name or "").strip().lower()

    # Contextual pronoun resolution
    if not clean_target or clean_target in ("it", "that", "this", "the app", "that app", "website", "the site"):
        last = get_last_app()
        if last:
            clean_target = last.lower().strip()
        else:
            clean_target = "google"

    clean_target = normalize_app_name(clean_target) or clean_target
    set_last_app(clean_target)

    # Determine URL
    if clean_target in WEB_SITES:
        url = WEB_SITES[clean_target]
        site_title = clean_target.title()
    elif clean_target.startswith("http://") or clean_target.startswith("https://"):
        url = clean_target
        site_title = clean_target
    elif "." in clean_target and " " not in clean_target:
        url = f"https://{clean_target}"
        site_title = clean_target
    else:
        encoded = urllib.parse.quote(clean_target)
        url = f"https://www.google.com/search?q={encoded}"
        site_title = f"'{clean_target}'"

    # Browser launch logic (unified detached --new-tab + window activation)
    browser_labels = {
        "chrome": "Google Chrome",
        "brave": "Brave Browser",
        "edge": "Microsoft Edge",
    }
    if clean_browser in browser_labels:
        _open_url_visible(url, target_browser=clean_browser)
        return True, f"{call_me}, opened {site_title} in {browser_labels[clean_browser]}."

    try:
        opened_in = _open_url_visible(url)
        label = browser_labels.get(opened_in, "your browser")
        return True, f"{call_me}, opened {site_title} in {label}."
    except Exception as e:
        return False, f"{call_me}, failed to open browser: {e}"


def open_folder(folder_name: str, call_me: str = "Sir") -> str:
    """
    Opens any user, workspace, or system folder in Windows File Explorer.
    """
    from file_tools import resolve_path, set_last_path, get_last_path
    clean = folder_name.strip() if folder_name else ""
    if clean.lower() in ("that", "it", "this", "that folder", "the folder", "same"):
        target = get_last_path()
    else:
        target = resolve_path(clean)

    if os.path.exists(target):
        set_last_path(target)
        if os.path.isdir(target):
            try:
                os.startfile(target)
                return f"{call_me}, opened folder: {target}."
            except Exception as err:
                return f"{call_me}, error opening folder '{target}': {err}"
        else:
            parent = os.path.dirname(target)
            if os.path.exists(parent):
                set_last_path(parent)
                os.startfile(parent)
                return f"{call_me}, opened containing folder: {parent}."

    return f"{call_me}, folder '{folder_name}' was not found on your system."


def parse_and_create_folder(user_text: str, call_me: str = "Sir") -> tuple[bool, str]:
    """
    Detects and executes directory/folder creation commands in English and Tanglish.
    Supports parent folder resolution ("in that", "in kiraht's project", "in workspace", "athula").
    """
    cleaned = user_text.strip()
    cleaned_no_punct = re.sub(r"[?!.,;]+$", "", cleaned).strip()
    lower = cleaned_no_punct.lower()

    # Must contain folder / directory / dir / mkdir keyword
    if not re.search(r"\b(folder|folders|directory|dir|mkdir)\b", lower):
        return False, ""

    # Reject commands asking to open, explore, view, or read existing folders
    if re.search(r"^(?:open|show|view|explore|list|read|search|inspect)\s+", lower) and not re.search(r"\b(create|make|add|new|podu|pannu)\b", lower):
        return False, ""

    # Pattern 1: "add/create/make/new folder in that / in <parent> named/called <name>"
    m1 = re.search(
        r"^(?:please\s+)?(?:add|create|make|new)\s+(?:a\s+)?(?:new\s+)?(?:folder|directory|dir)\s+in\s+([a-zA-Z0-9_\-'\s\\]+?)\s+(?:named|called|name)\s+([a-zA-Z0-9_\-\.]+)\s*$",
        lower,
    )
    if m1:
        parent_part = m1.group(1).strip()
        folder_name = m1.group(2).strip()
        return True, create_folder(folder_name, parent_folder=parent_part, call_me=call_me)

    # Pattern 2: "add/create/make/new folder (named/called)? <name> in/inside <parent>"
    m2 = re.search(
        r"^(?:please\s+)?(?:add|create|make|new)\s+(?:a\s+)?(?:new\s+)?(?:folder|directory|dir)\s+(?:named\s+|called\s+|name\s+)?([a-zA-Z0-9_\-\.]+)\s+(?:in|inside|into)\s+([a-zA-Z0-9_\-'\s\\]+)\s*$",
        lower,
    )
    if m2:
        folder_name = m2.group(1).strip()
        parent_part = m2.group(2).strip()
        return True, create_folder(folder_name, parent_folder=parent_part, call_me=call_me)

    # Pattern 3: "add/create/make/new folder (named/called)? <name>"
    m3 = re.search(
        r"^(?:please\s+)?(?:add|create|make|new)\s+(?:a\s+)?(?:new\s+)?(?:folder|directory|dir)\s+(?:named\s+|called\s+|name\s+)?([a-zA-Z0-9_\-\.]+)\s*$",
        lower,
    )
    if m3:
        folder_name = m3.group(1).strip()
        return True, create_folder(folder_name, call_me=call_me)

    # Pattern 4: Tanglish: "(athula | in that )?<name> nu (folder|directory|dir) (create|add|make|podu)( pannu)?"
    m4 = re.search(
        r"^(?:athula|in\s+that)?\s*([a-zA-Z0-9_\-\.]+)\s*nu\s+(?:folder|directory|dir)\s+(?:create|add|make|podu)(?:\s+pannu)?\s*$",
        lower,
    )
    if m4:
        folder_name = m4.group(1).strip()
        parent_part = "that" if ("athula" in lower or "in that" in lower) else None
        return True, create_folder(folder_name, parent_folder=parent_part, call_me=call_me)

    # Pattern 5: Tanglish: "(athula )?(folder|directory|dir) (create|add|make|podu)( pannu)? (named |called )?<name>"
    m5 = re.search(
        r"^(?:athula\s+)?(?:folder|directory|dir)\s+(?:create|add|make|podu)(?:\s+pannu)?\s+(?:named\s+|called\s+)?([a-zA-Z0-9_\-\.]+)\s*$",
        lower,
    )
    if m5:
        folder_name = m5.group(1).strip()
        parent_part = "that" if "athula" in lower else None
        return True, create_folder(folder_name, parent_folder=parent_part, call_me=call_me)

    # Pattern 6: "mkdir <name_or_path>"
    m6 = re.search(r"^mkdir\s+([a-zA-Z0-9_\-\./\\]+)\s*$", lower)
    if m6:
        folder_path = m6.group(1).strip()
        return True, create_folder(folder_path, call_me=call_me)

    return False, ""


def adjust_volume(action: str, call_me: str = "Sir", steps: int = 5) -> str:
    """
    Legacy keystroke volume control (mute toggle or basic steps).
    """
    act = action.lower().strip()
    try:
        if act in ("mute", "unmute", "toggle mute"):
            ctypes.windll.user32.keybd_event(VK_VOLUME_MUTE, 0, 0, 0)
            ctypes.windll.user32.keybd_event(VK_VOLUME_MUTE, 0, 2, 0)
            return f"{call_me}, volume mute toggled."
        return f"{call_me}, unrecognized volume action."
    except Exception as err:
        return f"{call_me}, audio adjustment failed: {err}"


def lock_workstation(call_me: str = "Sir") -> str:
    """
    Locks the Windows user session.
    """
    try:
        ctypes.windll.user32.LockWorkStation()
        return f"{call_me}, workstation is now locked."
    except Exception as err:
        return f"{call_me}, unable to lock PC: {err}"


# ============================================================
# 3. UNIFIED COMMAND ROUTER (APPS, FILES, HARDWARE & UTILITIES)
# ============================================================
def is_file_target(target: str) -> bool:
    """
    Determines if target string refers to a file (has extension or is an actual file on disk).
    Does NOT match directories or known application aliases.
    """
    clean = target.strip().strip("'\"")
    clean_lower = clean.lower()
    if clean_lower in APP_ALIASES or clean_lower in APP_COMMANDS:
        return False
    known_exts = (".py", ".json", ".txt", ".md", ".env", ".csv", ".log", ".html", ".js", ".css", ".bat", ".sh", ".c", ".cpp", ".java", ".xml", ".yaml", ".yml")
    if any(clean_lower.endswith(ext) for ext in known_exts):
        return True
    resolved = resolve_path(clean)
    return os.path.isfile(resolved)


# ============================================================
# DETERMINISTIC TOOLS (MATH, UNITS, WEATHER, MEDIA, QR, DOCS, TRANSLATION)
# ============================================================
SAFE_MATH_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}
SAFE_MATH_FUNCS = {
    "sqrt": math.sqrt,
    "sin": lambda x: round(math.sin(math.radians(x)), 6),
    "cos": lambda x: round(math.cos(math.radians(x)), 6),
    "tan": lambda x: round(math.tan(math.radians(x)), 6),
    "log": math.log10,
    "ln": math.log,
    "abs": abs,
    "round": round,
    "ceil": math.ceil,
    "floor": math.floor,
    "factorial": math.factorial,
    "pi": math.pi,
    "e": math.e,
}


def _eval_math_ast(node):
    if isinstance(node, ast.Constant):
        return node.value
    elif isinstance(node, ast.BinOp):
        op = SAFE_MATH_OPERATORS.get(type(node.op))
        if not op:
            raise ValueError("Unsupported operation")
        return op(_eval_math_ast(node.left), _eval_math_ast(node.right))
    elif isinstance(node, ast.UnaryOp):
        op = SAFE_MATH_OPERATORS.get(type(node.op))
        if not op:
            raise ValueError("Unsupported unary operation")
        return op(_eval_math_ast(node.operand))
    elif isinstance(node, ast.Call):
        func_name = node.func.id if isinstance(node.func, ast.Name) else ""
        if func_name not in SAFE_MATH_FUNCS:
            raise ValueError(f"Unsupported function '{func_name}'")
        args = [_eval_math_ast(a) for a in node.args]
        return SAFE_MATH_FUNCS[func_name](*args)
    elif isinstance(node, ast.Name):
        if node.id in SAFE_MATH_FUNCS:
            return SAFE_MATH_FUNCS[node.id]
        raise ValueError(f"Unknown symbol '{node.id}'")
    raise ValueError("Invalid mathematical expression")


def evaluate_math(query: str, call_me: str = "Sir") -> tuple[bool, str]:
    """
    Evaluates math expressions deterministically without calling LLM.
    Supports basic arithmetic, powers, percentages, roots, trigonometry, and factorial.
    """
    cleaned = query.strip()
    lower = cleaned.lower()

    # Percentage calculation: "15% of 250" or "calculate 20% of 1500"
    pct_match = re.search(r"^(?:(?:what(?:'s|\s+is)?|calculate|calc)?\s+)?(\d+(?:\.\d+)?)\s*%\s+of\s+(\d+(?:\.\d+)?)$", lower)
    if pct_match:
        pct = float(pct_match.group(1))
        base = float(pct_match.group(2))
        res = (pct / 100.0) * base
        val_str = f"{res:.2f}".rstrip("0").rstrip(".")
        return True, f"{call_me}, {pct}% of {base} is {val_str}."

    # Direct math command trigger: "calculate 25 * 4", "calc 144 / 12", "solve 2^8"
    calc_match = re.search(r"^(?:calculate|calc|evaluate|solve|compute)\s+(.+)$", lower)
    expr = calc_match.group(1).strip() if calc_match else cleaned

    # Sanitize symbols
    sanitized = expr.replace("^", "**").replace("×", "*").replace("÷", "/")

    has_operator = any(op in sanitized for op in ("+", "-", "*", "/", "**", "%", "sqrt", "sin", "cos", "tan", "log", "factorial"))
    if not has_operator and not calc_match:
        return False, ""

    # Reject non-math characters and letters except allowed functions
    allowed_names = set(SAFE_MATH_FUNCS.keys())
    found_words = set(re.findall(r"[a-zA-Z_]+", sanitized))
    if found_words and not found_words.issubset(allowed_names):
        return False, ""

    try:
        tree = ast.parse(sanitized, mode="eval")
        ans = _eval_math_ast(tree.body)
        if isinstance(ans, float):
            ans_str = f"{ans:.6f}".rstrip("0").rstrip(".")
        else:
            ans_str = str(ans)
        return True, f"{call_me}, {expr} = {ans_str}."
    except Exception:
        return False, ""


UNIT_CONVERSIONS = {
    # Length (base: meters)
    "m": 1.0, "meter": 1.0, "meters": 1.0,
    "km": 1000.0, "kilometer": 1000.0, "kilometers": 1000.0,
    "cm": 0.01, "centimeter": 0.01, "centimeters": 0.01,
    "mm": 0.001, "millimeter": 0.001, "millimeters": 0.001,
    "mile": 1609.344, "miles": 1609.344, "mi": 1609.344,
    "yard": 0.9144, "yards": 0.9144, "yd": 0.9144,
    "foot": 0.3048, "feet": 0.3048, "ft": 0.3048,
    "inch": 0.0254, "inches": 0.0254, "in": 0.0254,

    # Weight / Mass (base: grams)
    "g": 1.0, "gram": 1.0, "grams": 1.0,
    "kg": 1000.0, "kilogram": 1000.0, "kilograms": 1000.0,
    "mg": 0.001, "milligram": 0.001, "milligrams": 0.001,
    "lb": 453.59237, "lbs": 453.59237, "pound": 453.59237, "pounds": 453.59237,
    "oz": 28.3495, "ounce": 28.3495, "ounces": 28.3495,
    "ton": 1000000.0, "tons": 1000000.0,

    # Data Storage (base: bytes)
    "b": 1, "byte": 1, "bytes": 1,
    "kb": 1024, "kilobyte": 1024, "kilobytes": 1024,
    "mb": 1024**2, "megabyte": 1024**2, "megabytes": 1024**2,
    "gb": 1024**3, "gigabyte": 1024**3, "gigabytes": 1024**3,
    "tb": 1024**4, "terabyte": 1024**4, "terabytes": 1024**4,

    # Speed (base: km/h)
    "km/h": 1.0, "kmph": 1.0, "kph": 1.0,
    "mph": 1.60934,
    "m/s": 3.6,
    "knot": 1.852, "knots": 1.852,
}


def convert_units(query: str, call_me: str = "Sir") -> tuple[bool, str]:
    """
    Converts units deterministically across length, weight, data, temperature, and speed.
    """
    cleaned = query.strip().lower()

    # Temperature conversion: "100 C to F", "convert 98.6 f to c", "0 c in k"
    temp_match = re.search(r"^(?:convert\s+)?(-?\d+(?:\.\d+)?)\s*(?:°|deg|degrees)?\s*([cfk])\s+(?:to|in|into)\s*(?:°|deg|degrees)?\s*([cfk])$", cleaned)
    if temp_match:
        val = float(temp_match.group(1))
        from_u = temp_match.group(2).upper()
        to_u = temp_match.group(3).upper()

        if from_u == "C":
            c_val = val
        elif from_u == "F":
            c_val = (val - 32) * 5 / 9
        elif from_u == "K":
            c_val = val - 273.15

        if to_u == "C":
            res = c_val
        elif to_u == "F":
            res = (c_val * 9 / 5) + 32
        elif to_u == "K":
            res = c_val + 273.15

        return True, f"{call_me}, {val}°{from_u} = {res:.2f}°{to_u}."

    # General conversion: "convert 100 km to miles", "50 kg in lbs", "10 gb to mb"
    conv_match = re.search(r"^(?:convert\s+)?(\d+(?:\.\d+)?)\s*([a-zA-Z/]+)\s+(?:to|in|into)\s+([a-zA-Z/]+)$", cleaned)
    if not conv_match:
        return False, ""

    val = float(conv_match.group(1))
    from_u = conv_match.group(2).lower()
    to_u = conv_match.group(3).lower()

    if from_u in UNIT_CONVERSIONS and to_u in UNIT_CONVERSIONS:
        length_units = {"m", "meter", "meters", "km", "kilometer", "kilometers", "cm", "centimeter", "centimeters", "mm", "millimeter", "millimeters", "mile", "miles", "mi", "yard", "yards", "yd", "foot", "feet", "ft", "inch", "inches", "in"}
        weight_units = {"g", "gram", "grams", "kg", "kilogram", "kilograms", "mg", "milligram", "milligrams", "lb", "lbs", "pound", "pounds", "oz", "ounce", "ounces", "ton", "tons"}
        data_units = {"b", "byte", "bytes", "kb", "kilobyte", "kilobytes", "mb", "megabyte", "megabytes", "gb", "gigabyte", "gigabytes", "tb", "terabyte", "terabytes"}
        speed_units = {"km/h", "kmph", "kph", "mph", "m/s", "knot", "knots"}

        for unit_group in (length_units, weight_units, data_units, speed_units):
            if from_u in unit_group and to_u in unit_group:
                base_val = val * UNIT_CONVERSIONS[from_u]
                converted = base_val / UNIT_CONVERSIONS[to_u]
                conv_str = f"{converted:.4f}".rstrip("0").rstrip(".")
                return True, f"{call_me}, {val} {from_u} = {conv_str} {to_u}."

    return False, ""


def get_weather(query: str, call_me: str = "Sir") -> tuple[bool, str]:
    """
    Checks real-time weather deterministically using wttr.in JSON API.
    Supports queries like: 'weather', 'weather in Coimbatore', 'how is the weather in Chennai', etc.
    """
    cleaned = query.strip().lower()
    weather_match = re.search(r"^(?:(?:what(?:'s|\s+is)?\s+(?:the\s+)?(?:current\s+)?weather(?:\s+(?:like|today|in|for|at))?)|(?:how(?:\s+is)?\s+(?:the\s+)?weather(?:\s+in)?)|weather(?:\s+in|\s+for|\s+at)?)\s*(.*)$", cleaned)
    if not weather_match and "weather" not in cleaned:
        return False, ""

    city = weather_match.group(1).strip() if weather_match else ""
    city = re.sub(r"[?!.,]+$", "", city).strip()
    if not city:
        city = "Coimbatore"

    try:
        url = f"https://wttr.in/{urllib.parse.quote(city)}?format=j1"
        req = urllib.request.Request(url, headers={"User-Agent": "curl/7.68.0"})
        with urllib.request.urlopen(req, timeout=3.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            cur = data["current_condition"][0]
            temp_c = cur.get("temp_C", "N/A")
            feels_c = cur.get("FeelsLikeC", temp_c)
            desc = cur.get("weatherDesc", [{}])[0].get("value", "Clear")
            humidity = cur.get("humidity", "N/A")
            wind_kmph = cur.get("windspeedKmph", "N/A")
            return True, f"{call_me}, the weather in {city.title()} is {temp_c}°C ({desc}), feels like {feels_c}°C. Humidity: {humidity}%, Wind: {wind_kmph} km/h."
    except Exception as err:
        return True, f"{call_me}, could not fetch live weather for {city.title()}: {err}"


def control_media(action_text: str, call_me: str = "Sir") -> tuple[bool, str]:
    """
    Controls media playback natively in Windows (Spotify, YouTube, Media Player).
    """
    cleaned = re.sub(r"[?!.,;]+$", "", action_text.strip().lower()).strip()
    if not cleaned or "youtube" in cleaned or re.search(r"^(?:what|how|why|when|where|who|which|explain|write|create|open|search)\b", cleaned):
        return False, ""

    actions = {
        "play pause": (VK_MEDIA_PLAY_PAUSE, "toggled media playback"),
        "play/pause": (VK_MEDIA_PLAY_PAUSE, "toggled media playback"),
        "play": (VK_MEDIA_PLAY_PAUSE, "resumed / played media"),
        "pause": (VK_MEDIA_PLAY_PAUSE, "paused media"),
        "resume": (VK_MEDIA_PLAY_PAUSE, "resumed media"),
        "next song": (VK_MEDIA_NEXT_TRACK, "skipped to next track"),
        "next track": (VK_MEDIA_NEXT_TRACK, "skipped to next track"),
        "next": (VK_MEDIA_NEXT_TRACK, "skipped to next track"),
        "skip": (VK_MEDIA_NEXT_TRACK, "skipped to next track"),
        "prev song": (VK_MEDIA_PREV_TRACK, "went to previous track"),
        "prev track": (VK_MEDIA_PREV_TRACK, "went to previous track"),
        "previous song": (VK_MEDIA_PREV_TRACK, "went to previous track"),
        "previous track": (VK_MEDIA_PREV_TRACK, "went to previous track"),
        "previous": (VK_MEDIA_PREV_TRACK, "went to previous track"),
        "prev": (VK_MEDIA_PREV_TRACK, "went to previous track"),
        "stop music": (VK_MEDIA_STOP, "stopped media playback"),
        "stop song": (VK_MEDIA_STOP, "stopped media playback"),
        "stop media": (VK_MEDIA_STOP, "stopped media playback"),
        "stop": (VK_MEDIA_STOP, "stopped media playback"),
    }

    matched_vk = None
    matched_desc = None
    for pattern, (vk, desc) in actions.items():
        if re.match(rf"^(?:please\s+|just\s+)?{re.escape(pattern)}(?:\s+(?:the\s+)?(?:music|song|track|audio|video|media|playback|now|please))*\s*$", cleaned):
            matched_vk = vk
            matched_desc = desc
            break

    if matched_vk:
        try:
            user32 = ctypes.windll.user32
            KEYEVENTF_EXTENDEDKEY = 0x0001
            KEYEVENTF_KEYUP = 0x0002
            user32.keybd_event(matched_vk, 0, KEYEVENTF_EXTENDEDKEY, 0)
            user32.keybd_event(matched_vk, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, 0)
            return True, f"{call_me}, {matched_desc}."
        except Exception as err:
            return True, f"{call_me}, failed to execute media control: {err}"

    return False, ""


def generate_qr_code(query: str, call_me: str = "Sir") -> tuple[bool, str]:
    """
    Generates a high-resolution QR code image for a text, link, or Wi-Fi string.
    Saves to static/generated/qr_<timestamp>.png.
    """
    cleaned = query.strip()
    lower = cleaned.lower()

    # Fast detection: must contain qr or qrcode as a word/prefix
    if not re.search(r"\bqr\b|\bqrcode\b", lower):
        return False, ""

    # Never hijack conversational questions about previously generated QR files
    is_explicit_qr_cmd = bool(
        lower.startswith(("qr ", "qr:", "qrcode "))
        or re.search(r"^(?:please\s+)?(?:generate|create|make|podu|pannu|get|build)\s+(?:a\s+)?(?:new\s+)?qr\b", lower)
    )
    if re.search(r"\b(?:did you|have you|last|previous|created|open|where is|which file)\b", lower) and not is_explicit_qr_cmd:
        return False, ""

    # Look for explicit URL anywhere in query first
    url_match = re.search(r"https?://\S+|www\.\S+", cleaned)
    data = ""
    if url_match:
        data = url_match.group(0).strip(".,!?;:\"'")
    else:
        # Check standard phrasing patterns
        qr_match = re.search(
            r"(?:please\s+)?(?:generate|create|make|get|show)?\s*(?:a\s+)?qr(?:\s*code)?(?:\s+(?:for|of|with|to))?\s*[:\-]?\s*(.+)$",
            cleaned,
            re.IGNORECASE,
        )
        if qr_match:
            data = qr_match.group(1).strip()
        elif lower.startswith("qr:") or lower.startswith("qr "):
            data = cleaned[3:].strip()
        elif lower.startswith("qrcode"):
            data = cleaned[6:].strip()

    # Clean data of trailing punctuation or filler words
    data = re.sub(r"^(?:for|to|of|generate|create|make|code|pannu|podu|\:|\-|\s)+", "", data, flags=re.IGNORECASE).strip()
    data = re.sub(r"[?!.,;]+$", "", data).strip()

    # If user provided bare command or Tanglish troubleshooting phrase, default to KIRAHT AI repository
    if not data or data.lower() in ("code", "generate", "pannu", "image", "create", "link", "url", "agala", "aagala", "varala", "pannunga", "solunga"):
        data = "https://github.com/mohamedtharika25am-byte/KIRAHT-AI"

    try:
        import qrcode
        from PIL import Image, ImageDraw

        gen_dir = os.path.join(WORKSPACE_DIR, "static", "generated")
        os.makedirs(gen_dir, exist_ok=True)
        ts = int(time.time())
        filename = f"qr_{ts}.png"
        filepath = os.path.join(gen_dir, filename)

        # High error correction (30%) to allow logo placement in the center
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_H,
            box_size=12,
            border=3,
        )
        qr.add_data(data)
        qr.make(fit=True)
        qr_img = qr.make_image(fill_color="#040b17", back_color="#ffffff").convert("RGBA")

        # Overlay Kiraht AI branded logo in the exact center
        base_dir = os.path.dirname(os.path.abspath(__file__))
        logo_candidates = [
            os.path.join(base_dir, "static", "img", "kiraht_ai_logo.png"),
            os.path.join(WORKSPACE_DIR, "static", "img", "kiraht_ai_logo.png"),
            os.path.join(WORKSPACE_DIR, "Images", "kiraht_ai_logo_circle.png"),
            os.path.join(WORKSPACE_DIR, "Images", "kiraht_ai_logo.png"),
            os.path.join(WORKSPACE_DIR, "Images", "kiraht_ai_logo_transparent.png"),
        ]
        logo_path = next((p for p in logo_candidates if os.path.exists(p)), None)

        if logo_path:
            try:
                logo = Image.open(logo_path).convert("RGBA")
                qr_w, qr_h = qr_img.size
                logo_size = int(qr_w * 0.24)
                logo = logo.resize((logo_size, logo_size), Image.Resampling.LANCZOS)

                # Create circular background badge with cyan glowing border
                badge_size = logo_size + 14
                badge = Image.new("RGBA", (badge_size, badge_size), (0, 0, 0, 0))
                draw = ImageDraw.Draw(badge)
                # White backing circle
                draw.ellipse([0, 0, badge_size - 1, badge_size - 1], fill=(255, 255, 255, 255), outline=(0, 243, 255, 255), width=3)

                # Create circular mask for logo
                mask = Image.new("L", (logo_size, logo_size), 0)
                mask_draw = ImageDraw.Draw(mask)
                mask_draw.ellipse([0, 0, logo_size - 1, logo_size - 1], fill=255)

                badge.paste(logo, (7, 7), mask)
                pos = ((qr_w - badge_size) // 2, (qr_h - badge_size) // 2)
                qr_img.paste(badge, pos, badge)
            except Exception as logo_err:
                print(f"[!] Warning: Logo overlay in QR code failed: {logo_err}")

        qr_img.save(filepath, format="PNG")

        rel_url = f"/static/generated/{filename}"
        return True, f"{call_me}, generated branded KIRAHT QR code for '{data[:60]}'. Saved to: {rel_url}\n![QR Code]({rel_url})"
    except Exception as err:
        return True, f"{call_me}, failed to generate QR code: {err}"


def inspect_document(query: str, call_me: str = "Sir") -> tuple[bool, str]:
    """
    Reads and summarizes documents (PDF, DOCX, TXT, MD, CSV, JSON).
    """
    cleaned = query.strip()
    doc_match = re.search(r"^(?:(?:please\s+)?(?:read|inspect|analyze|parse|summarize|extract text from)\s+(?:pdf|document|doc|file)?\s*)(.+)$", cleaned, re.IGNORECASE)
    if not doc_match and not cleaned.lower().startswith(("pdf:", "doc:")):
        return False, ""

    target = doc_match.group(1).strip() if doc_match else cleaned[4:].strip()
    if not target or target.lower() in ("you", "screen", "wifi", "battery", "my screen"):
        return False, ""

    from file_tools import resolve_path
    full_path = resolve_path(target)
    if not os.path.exists(full_path):
        return False, ""

    ext = os.path.splitext(full_path)[1].lower()
    base_name = os.path.basename(full_path)

    if ext == ".pdf":
        try:
            import pypdf
            reader = pypdf.PdfReader(full_path)
            num_pages = len(reader.pages)
            sample_text = ""
            for i in range(min(3, num_pages)):
                sample_text += f"--- Page {i+1} ---\n" + reader.pages[i].extract_text()[:600] + "\n"
            return True, f"{call_me}, PDF '{base_name}' has {num_pages} pages.\nPreview:\n{sample_text.strip()}"
        except Exception as err:
            return True, f"{call_me}, error reading PDF '{base_name}': {err}"

    elif ext in (".txt", ".md", ".json", ".csv", ".log", ".py"):
        from file_tools import read_file_content
        return True, read_file_content(target, max_lines=40, call_me=call_me)

    return False, ""


def translate_text(query: str, call_me: str = "Sir") -> tuple[bool, str]:
    """
    Translates text deterministically using MyMemory API.
    Supports: "translate hello to tamil", "translate good morning in french", etc.
    """
    cleaned = query.strip()
    trans_match = re.search(r"^(?:please\s+)?translate\s+(?:['\"]?(.+?)['\"]?)\s+(?:to|in|into)\s+([a-zA-Z]+)$", cleaned, re.IGNORECASE)
    if not trans_match:
        return False, ""

    text = trans_match.group(1).strip()
    target_lang_str = trans_match.group(2).strip().lower()

    lang_map = {
        "tamil": "ta", "english": "en", "french": "fr", "german": "de",
        "spanish": "es", "hindi": "hi", "arabic": "ar", "japanese": "ja",
        "chinese": "zh", "russian": "ru", "italian": "it", "portuguese": "pt",
    }
    target_code = lang_map.get(target_lang_str, target_lang_str[:2])

    try:
        url = f"https://api.mymemory.translated.net/get?q={urllib.parse.quote(text)}&langpair=autodetect|{target_code}"
        req = urllib.request.Request(url, headers={"User-Agent": "KIRAHT-AI/1.0"})
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            translated = data.get("responseData", {}).get("translatedText", "")
            if translated:
                return True, f"{call_me}, Translation ({target_lang_str.title()}): \"{translated}\""
            return False, ""
    except Exception as err:
        return True, f"{call_me}, translation service error: {err}"


VOICE_ENTITY_PATTERNS = (
    (r"\byou\s*tube\b", "youtube"),
    (r"\byou\s*dube\b", "youtube"),
    (r"\byou\s*dude\b", "youtube"),
    (r"\byoutude\b", "youtube"),
    (r"\bu\s*tube\b", "youtube"),
    (r"\bwhat'?s\s*app\b", "whatsapp"),
    (r"\bchat\s*g\s*p\s*t\b", "chatgpt"),
    (r"\bvs\s*code\b", "vscode"),
    (r"\bvisual\s+studio\s+code\b", "vscode"),
)

VOICE_ACTION_PATTERNS = (
    (r"\bcloze\b", "close"),
    (r"\bclothes\b", "close"),
    (r"\bklose\b", "close"),
    (r"\bserch\b", "search"),
)


def normalize_recognized_command(text: str) -> str:
    """Normalizes common STT spelling splits and misheard app names before intent matching."""
    raw = (text or "").strip().lower()
    raw = re.sub(r"[\u2018\u2019]", "'", raw)
    raw = re.sub(r"\s+", " ", raw)
    for pattern, replacement in VOICE_ENTITY_PATTERNS:
        raw = re.sub(pattern, replacement, raw, flags=re.IGNORECASE)
    for pattern, replacement in VOICE_ACTION_PATTERNS:
        raw = re.sub(pattern, replacement, raw, flags=re.IGNORECASE)
    return raw.strip()


def clean_voice_command(text: str) -> str:
    """
    Strips conversational prefixes, polite phrases, and assistant wake-words
    (e.g., 'hey kiraht', 'kiraht', 'can you please open chrome' -> 'open chrome').
    Preserves essential command structure for deterministic tool matching.
    Strictly KIRAHT AI identity.
    """
    raw = normalize_recognized_command(text)
    raw = re.sub(r"^[\s,.:;!?-]+", "", raw)
    # Strictly KIRAHT, never Jarvis
    raw = re.sub(r"^(?:hey\s+|hi\s+|hello\s+)?(?:kiraht|kirath|kira)(?:\s+ai)?(?:\s*[,:]|\s+)?", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"^(?:can\s+you\s+(?:please\s+)?|could\s+you\s+(?:please\s+)?|would\s+you\s+(?:please\s+)?|please\s+|kindly\s+|i\s+want\s+you\s+to\s+|tell\s+me\s+to\s+|just\s+)", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"(?:,\s*)?(?:please|kiraht|kirath|ai)?[?!.,;]*$", "", raw, flags=re.IGNORECASE).strip()
    return raw


PENDING_FILE_PICK_NAME = ".kiraht_pending_file.json"

_FILE_EXT_PATTERN = re.compile(
    r"(/static/[^\s\)\"']+|/screenshots/[^\s\)\"']+|[A-Za-z]:[\\/][^\s\)\"']+|\b[A-Za-z0-9_\-\.]+\.(?:py|js|ts|tsx|html|css|json|md|txt|png|jpg|jpeg|webp|pdf|docx|xlsx|csv|mp4|mp3|bat|vbs|rs|log)\b)"
)


def _pending_file_pick_path() -> str:
    return os.path.join(WORKSPACE_DIR, PENDING_FILE_PICK_NAME)


def _save_pending_file_pick(candidates: list[dict]) -> None:
    try:
        with open(_pending_file_pick_path(), "w", encoding="utf-8") as f:
            json.dump(candidates, f, ensure_ascii=False)
    except Exception:
        pass


def _load_pending_file_pick() -> list[dict]:
    p = _pending_file_pick_path()
    if not os.path.exists(p):
        return []
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def clear_pending_file_pick() -> None:
    p = _pending_file_pick_path()
    if os.path.exists(p):
        try:
            os.remove(p)
        except Exception:
            pass


def _resolve_files_from_recent_discussion(user_text: str = "", limit: int = 4) -> list[dict]:
    """
    Scans the recent turns of chat_history.json for ANY discussed, created, edited,
    or generated file paths, scoring candidates against clues in `user_text`.
    """
    chat_path = os.path.join(WORKSPACE_DIR, "chat_history.json")
    low_q = (user_text or "").lower()
    want_qr = "qr" in low_q
    want_shot = any(k in low_q for k in ("screenshot", "screen", "vision"))
    want_img = want_qr or want_shot or any(k in low_q for k in ("image", "photo", "pic", "png", "jpg"))
    want_code = any(k in low_q for k in ("code", "python", "script", ".py", "js", "html", "css"))
    want_doc = any(k in low_q for k in ("pdf", "doc", "docx", "report", "note", "txt", "md", "csv", "excel"))

    seen_real: set[str] = set()
    candidates: list[dict] = []

    if os.path.exists(chat_path):
        try:
            with open(chat_path, "r", encoding="utf-8") as f:
                hist = json.load(f)
            if isinstance(hist, list):
                recent_entries = list(reversed(hist[-14:]))
                for turn_idx, entry in enumerate(recent_entries):
                    text = str(entry.get("content") or "")
                    if not text:
                        continue
                    for m in _FILE_EXT_PATTERN.finditer(text):
                        raw = m.group(1).strip().rstrip(".,;:'\"`)")
                        if raw.startswith("/static/"):
                            cand = os.path.join(WORKSPACE_DIR, raw.lstrip("/").replace("/", os.sep))
                        elif raw.startswith("/screenshots/"):
                            cand = os.path.join(os.path.expanduser("~"), "Pictures", "Screenshots", os.path.basename(raw))
                        elif re.match(r"^[A-Za-z]:[\\/]", raw):
                            cand = raw
                        else:
                            ws_cand = os.path.join(WORKSPACE_DIR, raw)
                            cand = ws_cand if os.path.exists(ws_cand) else resolve_path(raw)
                        if not cand or not os.path.exists(cand) or not os.path.isfile(cand):
                            continue
                        norm = os.path.normcase(os.path.abspath(cand))
                        if norm in seen_real:
                            continue
                        seen_real.add(norm)

                        bname = os.path.basename(cand)
                        blow = bname.lower()
                        score = max(0, 20 - turn_idx * 2)
                        if want_qr and "qr_" in blow:
                            score += 30
                        elif want_shot and "vision_" in blow:
                            score += 25
                        elif want_img and blow.endswith((".png", ".jpg", ".jpeg", ".webp")):
                            score += 18
                        elif want_code and blow.endswith((".py", ".js", ".ts", ".html", ".css")):
                            score += 20
                        elif want_doc and blow.endswith((".pdf", ".docx", ".txt", ".md", ".csv", ".xlsx")):
                            score += 20

                        candidates.append({
                            "path": os.path.abspath(cand),
                            "name": bname,
                            "turns_ago": turn_idx,
                            "role": str(entry.get("role") or "chat"),
                            "score": score,
                        })
        except Exception:
            pass

    candidates.sort(key=lambda c: (-c["score"], c["turns_ago"]))
    return candidates[:limit]


def _resolve_recent_generated_file(prefer_qr: bool = False) -> str:
    """Backward-compatible helper returning the top file path from recent discussion or generated dirs."""
    hint = "qr" if prefer_qr else ""
    found = _resolve_files_from_recent_discussion(hint, limit=2)
    if found:
        return found[0]["path"]

    search_dirs = [os.path.join(WORKSPACE_DIR, "static", "generated")]
    if not prefer_qr:
        search_dirs.append(os.path.join(os.path.expanduser("~"), "Pictures", "Screenshots"))
    newest_path = ""
    newest_mtime = -1.0
    for d in search_dirs:
        if os.path.isdir(d):
            for name in os.listdir(d):
                full = os.path.join(d, name)
                if os.path.isfile(full):
                    if prefer_qr and "qr_" not in name.lower():
                        continue
                    mt = os.path.getmtime(full)
                    if mt > newest_mtime:
                        newest_mtime = mt
                        newest_path = full
    return newest_path


def _is_contextual_file_open_query(cleaned: str) -> bool:
    low = (cleaned or "").strip().lower()
    patterns = (
        r"^(?:please\s+)?open\s+(?:the\s+|this\s+|that\s+|last\s+|recent\s+|latest\s+|created\s+|saved\s+|generated\s+)?(?:qr\s+|code\s+|python\s+|image\s+|pdf\s+|doc\s+|document\s+|text\s+)?(?:file|document|image|screenshot)$",
        r"^(?:antha|anda|intha|last|recent)\s+(?:file|qr\s+file|document|image)\s+(?:open|kattu|show)(?:\s+pannu)?$",
        r"^(?:entha|which)\s+(?:file|document)\b",
    )
    return any(re.search(p, low) for p in patterns)


def handle_contextual_file_followup(user_text: str, call_me: str = "Sir") -> tuple[bool, str]:
    """
    Handles confirmation replies ('yes', '1', '2', 'ithu thaan', 'cancel') when KIRAHT
    suggested possible file(s) from the recent chat discussion, plus contextual 'open the file' asks.
    """
    raw = (user_text or "").strip()
    low = raw.lower()
    pending = _load_pending_file_pick()

    if pending:
        if low in ("cancel", "no", "nope", "illai", "illa", "venaam", "skip"):
            clear_pending_file_pick()
            return True, f"{call_me}, cancelled opening any file."

        # Numeric pick: "1", "2", "open 1", "option 2"
        m_num = re.match(r"^(?:open\s+|option\s+|number\s+)?(\d+)$", low)
        if m_num:
            idx = int(m_num.group(1)) - 1
            if 0 <= idx < len(pending):
                chosen = pending[idx]
                clear_pending_file_pick()
                if os.path.exists(chosen["path"]):
                    return True, open_system_item(chosen["path"], call_me=call_me)
                return True, f"{call_me}, '{chosen['name']}' is no longer on disk."

        # Ordinal / confirmation pick
        if low in ("yes", "yeah", "yep", "yup", "ok", "okay", "sure", "ithu", "ithuva", "ithu thaan", "athu", "athu thaan", "athan", "open it", "first", "first one", "1st"):
            chosen = pending[0]
            clear_pending_file_pick()
            if os.path.exists(chosen["path"]):
                return True, open_system_item(chosen["path"], call_me=call_me)
            return True, f"{call_me}, '{chosen['name']}' is no longer on disk."
        if low in ("second", "second one", "2nd") and len(pending) >= 2:
            chosen = pending[1]
            clear_pending_file_pick()
            return True, open_system_item(chosen["path"], call_me=call_me)

        # Filename fragment match against pending suggestions
        for item in pending:
            if item["name"].lower() in low or (len(low) >= 3 and low in item["name"].lower()):
                clear_pending_file_pick()
                return True, open_system_item(item["path"], call_me=call_me)

    if _is_contextual_file_open_query(low):
        return True, resolve_and_open_contextual_file(raw, call_me=call_me)

    return False, ""


def resolve_and_open_contextual_file(user_text: str, call_me: str = "Sir") -> str:
    """
    Infers which file the user is referring to from the latest chat discussion.
    Opens immediately when unambiguous; suggests candidates and asks confirmation if doubtful.
    """
    candidates = _resolve_files_from_recent_discussion(user_text, limit=4)

    if not candidates:
        fallback = _resolve_recent_generated_file(prefer_qr=("qr" in (user_text or "").lower()))
        if fallback and os.path.exists(fallback):
            bname = os.path.basename(fallback)
            _save_pending_file_pick([{"path": fallback, "name": bname, "turns_ago": 99, "score": 1}])
            return (
                f"{call_me}, I didn't find an exact file path in our last messages — "
                f"did you mean **{bname}**?\nReply **yes** (or **1**) to open it, or tell me the file name."
            )
        return f"{call_me}, I couldn't find any recent file in our chat discussion. Please share the file name or path."

    top = candidates[0]
    has_clue = any(k in (user_text or "").lower() for k in ("qr", "screenshot", "image", "pdf", "code", "python", "html", "note"))

    # Unambiguous winner: single recent file (<=3 turns ago), or clear topic-clue winner, or immediate previous turn while #2 is old
    is_clear_winner = (
        (len(candidates) == 1 and top["turns_ago"] <= 3)
        or (has_clue and (len(candidates) == 1 or top["score"] >= candidates[1]["score"] + 15))
        or (len(candidates) > 1 and top["turns_ago"] <= 1 and candidates[1]["turns_ago"] >= 4)
    )
    if is_clear_winner:
        clear_pending_file_pick()
        return open_system_item(top["path"], call_me=call_me)

    # Doubt / multiple recent files (or single older file): suggest cleanly from context
    suggestions = candidates[:3]
    _save_pending_file_pick(suggestions)
    if len(suggestions) == 1:
        item = suggestions[0]
        return (
            f"{call_me}, from our recent discussion ({item['turns_ago']} messages ago), "
            f"did you mean **{item['name']}**?\nReply **yes** (or **1**) to open it, or tell me another file name."
        )

    lines = [
        f"  [{i + 1}] {c['name']}  ({ 'last message' if c['turns_ago'] <= 1 else str(c['turns_ago']) + ' msgs ago' })"
        for i, c in enumerate(suggestions)
    ]
    return (
        f"{call_me}, I found a few files in our recent discussion — did you mean one of these?\n"
        + "\n".join(lines)
        + "\nReply **1**, **2**, etc. (or the file name) to open it."
    )


def is_reference_copy_request(raw_payload: str) -> bool:
    """
    Returns True when 'copy ...' refers to external content (e.g. 'the message from cd group',
    'last message', 'that link') instead of literal text to place on the clipboard.
    """
    txt = (raw_payload or "").strip()
    if not txt:
        return True
    # Explicitly quoted strings are literal unless they contain a clear meta-reference
    if (txt.startswith('"') and txt.endswith('"')) or (txt.startswith("'") and txt.endswith("'")):
        return False
    low = txt.lower()
    if re.search(
        r"\b(?:the|last|latest|recent|new|first|this|that)\s+(?:message|msg|chat|reply|text|link|url|code|number|otp)\b",
        low,
    ):
        return True
    if re.search(r"\b(?:message|msg|chat|reply|messages)\s+from\b", low):
        return True
    if re.match(r"^(?:from|it|that|this|above|below|selected)\b", low):
        return True
    return False


def is_generative_type_request(raw_payload: str) -> bool:
    """
    Returns True when a 'type/write ...' request asks KIRAHT to compose original content
    (e.g. 'about Napoleon history for 200 words', 'an essay on AI') instead of literal verbatim text.
    """
    txt = (raw_payload or "").strip()
    if not txt:
        return False
    is_quoted = (txt.startswith('"') and txt.endswith('"')) or (txt.startswith("'") and txt.endswith("'"))
    unquoted = txt.strip('"').strip("'").strip()
    if is_quoted and not re.search(r"\b\d+\s*(?:words?|lines?|paragraphs?)\b", unquoted, re.IGNORECASE):
        return False

    if re.match(r"^(?:about|regarding|explaining|describing|summarizing)\b", unquoted, re.IGNORECASE):
        return True
    if re.search(
        r"\b(?:\d+\s*(?:words?|lines?|paragraphs?|points?|sentences?)|essay|history|paragraph|story|letter|email|speech|poem|article|report|summary|biography|code|script|program|notes?)\b",
        unquoted,
        re.IGNORECASE,
    ):
        return True
    return False


def execute_system_command(user_text: str, call_me: str = "Sir") -> tuple[bool, str]:
    """
    Matches user intent against desktop apps, file operations, audio, screen capture,
    and hardware automation tools. Returns (handled, response_string).
    """
    raw_cleaned = user_text.strip().lower()
    raw_cleaned = re.sub(r"[?!.,;]+$", "", raw_cleaned).strip()
    cleaned = clean_voice_command(raw_cleaned)
    if not cleaned:
        cleaned = raw_cleaned
    # Media Playback Controls
    is_media, media_res = control_media(cleaned, call_me)
    if is_media:
        return True, media_res

    # Deterministic Math & Calculator
    is_math, math_res = evaluate_math(cleaned, call_me)
    if is_math:
        return True, math_res

    # Deterministic Unit Conversion
    is_conv, conv_res = convert_units(cleaned, call_me)
    if is_conv:
        return True, conv_res

    # Live Weather Check
    is_weather, weather_res = get_weather(cleaned, call_me)
    if is_weather:
        return True, weather_res

    # QR Code Generation
    is_qr, qr_res = generate_qr_code(cleaned, call_me)
    if is_qr:
        return True, qr_res

    # Document & PDF Inspection
    is_doc, doc_res = inspect_document(cleaned, call_me)
    if is_doc:
        return True, doc_res

    # Deterministic Translation
    is_trans, trans_res = translate_text(cleaned, call_me)
    if is_trans:
        return True, trans_res

    # 0. Deterministic Folder Creation Engine (English & Tanglish)
    is_folder, folder_res = parse_and_create_folder(user_text, call_me)
    if is_folder:
        return True, folder_res

    # 1. Rescan Installed Applications Cache
    if cleaned in ("/scan_apps", "scan apps", "rescan apps", "refresh apps"):
        apps = scan_installed_apps()
        return True, f"{call_me}, scanned and indexed {len(apps)} installed desktop applications into apps_cache.json."

    # 2. Time and Date Engine (Strict matching to avoid hijacking instructional / conversational queries)
    time_or_date_match = (
        re.search(r"^(?:what(?:'s|\s+is)?\s+(?:the\s+)?(?:current\s+)?time(?:\s+now)?(?:\s+please)?|what\s+time\s+is\s+it|tell\s+me\s+(?:the\s+)?(?:current\s+)?time|current\s+time(?:\s+now)?|time\s+now|time)$", cleaned)
        or re.search(r"^(?:what(?:'s|\s+is)?\s+(?:the\s+)?(?:current\s+|today(?:'s)?\s+)?date(?:\s+today)?(?:\s+please)?|what\s+date\s+is\s+it|what\s+day\s+is\s+(?:it|today)|today(?:'s)?\s+date|current\s+date|date\s+today|date)$", cleaned)
        or re.search(r"^(?:tell\s+me\s+)?(?:the\s+)?(?:time\s+and\s+date|date\s+and\s+time)$", cleaned)
    )
    if time_or_date_match:
        return True, get_current_time_and_date(call_me)

    # 3. Battery / Power / System Performance
    if re.search(r"\b(battery|battery status|battery level|battery percentage|charging status)\b", cleaned):
        return True, get_system_stats(call_me)
    if re.search(r"\b(system status|pc status|system metrics|cpu status|ram status|cpu usage|ram usage)\b", cleaned):
        return True, get_system_stats(call_me)

    # 4. Windows Power Operations & Security Controls
    if re.search(r"\b(cancel\s+shutdown|abort\s+shutdown|stop\s+shutdown|don't\s+shutdown|dont\s+shutdown)\b", cleaned):
        return True, cancel_shutdown(call_me)

    if re.search(r"\b(sleep(?:\s+the)?\s*(?:laptop|pc|computer|system)?|put\s+(?:the\s+)?laptop\s+to\s+sleep|standby)\b", cleaned):
        return True, sleep_laptop(call_me)

    if re.search(r"\b(shut\s*down(?:\s+the)?\s*(?:laptop|pc|computer|system)?|turn\s*off\s+(?:the\s+)?(?:laptop|pc|computer|system)|power\s*off)\b", cleaned) and not re.search(r"\b(cancel|abort|stop)\b", cleaned):
        return True, shutdown_laptop(10, call_me)

    if re.search(r"\b(restart(?:\s+the)?\s*(?:laptop|pc|computer|system)?|reboot(?:\s+the)?\s*(?:laptop|pc|computer|system)?)\b", cleaned):
        return True, restart_laptop(10, call_me)

    if re.search(r"\b(hibernate(?:\s+the)?\s*(?:laptop|pc|computer|system)?)\b", cleaned):
        return True, hibernate_laptop(call_me)

    if re.search(r"\b(turn\s*off\s+(?:the\s+)?(?:screen|display|monitor)|screen\s*off|display\s*off)\b", cleaned):
        return True, turn_off_display(call_me)

    if re.search(r"\b(lock\s*(?:pc|screen|workstation|laptop|computer)?)\b", cleaned):
        return True, lock_workstation(call_me)

    # 5. Precision Windows Audio & Volume Controls
    vol_set_match = (
        re.search(r"\b(?:vol|volume)\s*(?:set)?\s*(?:to|=)?\s*(\d{1,3})\s*%?\b", cleaned)
        or re.search(r"\b(?:set|change|put)\s+(?:the\s+)?(?:vol|volume)\s*(?:level|to|=)?\s*(\d{1,3})\s*%?\b", cleaned)
        or re.search(r"\bst\s+vol\s+(\d{1,3})\b", cleaned)
    )
    if vol_set_match:
        target_val = int(vol_set_match.group(1))
        return True, set_volume_level(target_val, call_me)

    vol_inc_by = (
        re.search(r"\b(?:increase|raise|boost|up)\s+(?:the\s+)?(?:vol|volume)\s*(?:by)?\s*(\d{1,3})\b", cleaned)
        or re.search(r"\b(?:vol|volume)\s+up\s*(?:by)?\s*(\d{1,3})\b", cleaned)
    )
    if vol_inc_by:
        delta = int(vol_inc_by.group(1))
        return True, adjust_volume_delta(delta, call_me)

    vol_dec_by = (
        re.search(r"\b(?:decrease|lower|reduce|down)\s+(?:the\s+)?(?:vol|volume)\s*(?:by)?\s*(\d{1,3})\b", cleaned)
        or re.search(r"\b(?:vol|volume)\s+down\s*(?:by)?\s*(\d{1,3})\b", cleaned)
    )
    if vol_dec_by:
        delta = int(vol_dec_by.group(1))
        return True, adjust_volume_delta(-delta, call_me)

    if re.search(r"\b(volume up|vol up|increase volume|louder|vol \+|inc vol)\b", cleaned):
        return True, adjust_volume_delta(15, call_me)
    if re.search(r"\b(volume down|vol down|decrease volume|lower volume|quieter|softer|vol \-|dec vol)\b", cleaned):
        return True, adjust_volume_delta(-15, call_me)
    # 5.1 Microphone Control (Mute, Unmute, Mic Off, Mic On)
    if re.search(r"\b(?:unmute\s+(?:mic|microphone)|(?:mic|microphone)\s+(?:unmute|on|enable|start))\b", cleaned):
        return True, toggle_mic_mute("unmute", call_me)
    if re.search(r"\b(?:mute\s+(?:mic|microphone)|(?:mic|microphone)\s+(?:mute|off|disable|stop)|mic\s*off)\b", cleaned):
        return True, toggle_mic_mute("mute", call_me)
    if re.search(r"\b(?:toggle\s+(?:mic|microphone)|(?:mic|microphone)\s+toggle)\b", cleaned):
        return True, toggle_mic_mute("toggle", call_me)

    if re.search(r"\b(?:unmute(?:\s+volume|\s+vol|\s+pc|\s+audio)?|(?:volume|vol|audio)\s+unmute)\b", cleaned) and not re.search(r"\b(mic|microphone)\b", cleaned):
        return True, toggle_mute("unmute", call_me)
    if re.search(r"\b(?:mute(?:\s+volume|\s+vol|\s+pc|\s+audio)?|(?:volume|vol|audio)\s+mute|vol\s*mute|mute\s*vol)\b", cleaned) and not re.search(r"\b(mic|microphone)\b", cleaned):
        return True, toggle_mute("mute", call_me)

    # 6. Clipboard Operations
    if re.search(r"^(?:please\s+)?(?:read|check|view|show|what is in my|what's in my)\s+clipboard\b", cleaned) or cleaned in ("clipboard", "/clipboard"):
        return True, get_clipboard_text(call_me)
    if re.search(r"\b(clear clipboard|empty clipboard)\b", cleaned):
        return True, clear_clipboard(call_me)
    copy_match = re.search(r"^(?:please\s+)?copy\s+(?:to\s+clipboard\s+)?(.+)$", user_text.strip(), re.IGNORECASE)
    if copy_match and not cleaned.startswith("copy file"):
        text_to_copy = copy_match.group(1).strip()
        if is_reference_copy_request(text_to_copy):
            return False, ""
        return True, set_clipboard_text(text_to_copy.strip('"').strip("'"), call_me)

    # 7. Native Bulletproof Screenshot Engine
    if re.search(r"\b(take\s+(?:a\s+)?screen\s*shot|screen\s*shot|capture\s+screen|screen\s+capture)\b", cleaned):
        return True, take_screenshot(call_me)

    # 8. Wi-Fi, Ping & Network Latency Diagnostics
    if re.search(r"\b(ping|check ping|latency|network latency|ping test)\b", cleaned):
        return True, check_ping(call_me=call_me)
    if re.search(r"\b(wifi|wi-fi|wifi status|wi-fi status|check wifi|network status|internet connection status)\b", cleaned):
        return True, get_wifi_status(call_me)

    # 9. Persistent Notes & Scratchpad System (US-007)
    if cleaned in ("/notes", "notes"):
        return True, list_notes(call_me)

    note_search = re.search(r"^(?:please\s+)?(?:search|find|lookup)\s+(?:my\s+)?notes?(?:\s+for)?\s+(.+)$", user_text.strip(), re.IGNORECASE)
    if note_search:
        return True, search_notes(note_search.group(1).strip(), call_me)

    note_del = re.search(r"^(?:please\s+)?(?:delete|remove)\s+(?:the\s+)?note\s+(.+)$", user_text.strip(), re.IGNORECASE)
    if note_del:
        _, d_msg = delete_note(note_del.group(1).strip(), call_me)
        return True, d_msg

    note_titled = re.search(
        r"^(?:please\s+)?(?:take\s+(?:a\s+)?note|add\s+note|note\s+this\s+down|note\s+down|save\s+note|note)\s*(?::|-)\s*(.+)$",
        user_text.strip(),
        re.IGNORECASE | re.DOTALL,
    )
    if note_titled:
        body = note_titled.group(1).strip()
        if " - " in body and len(body.split(" - ", 1)[0]) <= 45:
            t_part, c_part = body.split(" - ", 1)
            _, _, n_msg = take_note(t_part, c_part, call_me)
        else:
            _, _, n_msg = take_note("", body, call_me)
        return True, n_msg

    note_natural = re.search(
        r"^(?:please\s+)?(?:take\s+(?:a\s+)?note\s+(?:that|about)?|note\s+this\s+down|save\s+a\s+note)\s+(.+)$",
        user_text.strip(),
        re.IGNORECASE,
    )
    if note_natural:
        _, _, n_msg = take_note("", note_natural.group(1).strip(), call_me)
        return True, n_msg

    if re.search(r"\b(show notes|read notes|my notes|view notes|list notes|notes list)\b", cleaned):
        return True, list_notes(call_me)
    if re.search(r"\b(clear notes|empty notes|delete all notes)\b", cleaned):
        if request_permission("clear_notes", "Permanently clear all saved notes in notes.json", call_me=call_me):
            return True, clear_notes(call_me)
        return True, f"{call_me}, clear notes operation was cancelled."

    # 10. Empty Recycle Bin
    if re.search(r"\b(empty recycle bin|clean recycle bin|clear recycle bin|empty trash)\b", cleaned):
        if request_permission("empty_recycle_bin", "Permanently empty the Windows Recycle Bin", call_me=call_me):
            return True, empty_recycle_bin(call_me)
        return True, f"{call_me}, Recycle Bin emptying was cancelled."

    # 10.1 Task Manager App vs Running Processes / System Load Listing
    if re.search(r"\b(?:open|launch|start)\s+(?:the\s+)?(?:task\s*manager|taskmgr)\b", cleaned):
        return True, launch_desktop_app("task manager", call_me=call_me)[1]

    if re.search(r"\b(running apps|active apps|what apps are running|list processes|running processes|show processes|show task manager|top apps|system processes|active processes|system load)\b", cleaned):
        return True, get_running_processes(10, call_me)

    # 10.2 Screen Brightness Controls
    bright_set = re.search(r"\b(?:set\s+)?brightness\s+(?:to\s+)?(\d{1,3})(?:%|\b)", cleaned)
    if bright_set:
        return True, set_screen_brightness(int(bright_set.group(1)), call_me)
    if re.search(r"\b(increase|boost|raise|more)\s+brightness\b", cleaned) or cleaned in ("brighter", "screen brighter"):
        return True, adjust_screen_brightness(15, call_me)
    if re.search(r"\b(decrease|lower|reduce|dim)\s+brightness\b", cleaned) or cleaned in ("dim screen", "less brightness"):
        return True, adjust_screen_brightness(-15, call_me)
    if re.search(r"\b(brightness|screen brightness|display brightness|check brightness|current brightness)\b", cleaned):
        return True, get_screen_brightness(call_me)

    # 10.3 Search Files Across Folders (Downloads, Desktop, Documents, Workspace)
    search_file_match = re.search(r"^(?:find|search\s+for|look\s+for)\s+(?:file\s+)?([a-zA-Z0-9_\-\.\s]+?)(?:\s+in\s+(downloads|desktop|documents|workspace))?$", cleaned)
    if search_file_match:
        f_query = search_file_match.group(1).strip()
        f_loc = search_file_match.group(2) or "all"
        return True, search_files_across_folders(f_query, f_loc, max_results=8, call_me=call_me)

    # 11. Direct Terminal / Developer Execution (Safe runner with Permission Gate)
    run_cmd_match = re.search(r"^(?:run|exec|execute|terminal|cmd)\s+(.+)$", user_text.strip(), re.IGNORECASE)
    if run_cmd_match:
        cmd = run_cmd_match.group(1).strip()
        if is_destructive_shell_command(cmd):
            if not request_permission("destructive_shell_command", f"Execute destructive shell command: '{cmd}'", call_me=call_me):
                return True, f"{call_me}, execution of '{cmd}' was cancelled."
        return True, run_terminal_command(cmd, call_me)
    if re.search(r"^git\s+(status|diff|branch|log|pull|commit|push)\b", cleaned):
        return True, run_terminal_command(user_text.strip(), call_me)
    if re.search(r"^pip\s+(list|show|check)\b", cleaned):
        return True, run_terminal_command(user_text.strip(), call_me)

    # 12. Desktop Notifications & Reminders
    notify_match = re.search(r"^(?:notify|send notification|remind me to)\s+(.+)$", user_text.strip(), re.IGNORECASE)
    if notify_match:
        reminder_msg = notify_match.group(1).strip()
        return True, show_desktop_notification("KIRAHT AI", reminder_msg, call_me)

    # 13. File & Folder Size / Inspection Engine (Any file or folder across drives, supports emojis & typos)
    size_match = (
        re.search(r"^(?:(?:what(?:'s|\s+is)?\s+(?:the\s+)?)?(?:size|file\s*size|folder\s*size|foler\s*size|floder\s*size|dir\s*size|directory\s*size)\s+(?:of\s+)?|(?:what(?:'s|\s+is)?\s+(?:the\s+)?info\s+(?:of|on)\s+))(.+?)\??$", user_text.strip(), re.IGNORECASE)
        or re.search(r"^(.+?)\s+(?:folder|foler|floder|dir|directory|file)?\s*size(?:\s+enna)?\??$", user_text.strip(), re.IGNORECASE)
        or re.search(r"\b(?:size of|file size of|folder size of|foler size of|floder size of|info of|details of)\s+(.+?)\??$", user_text.strip(), re.IGNORECASE)
    )
    if size_match:
        target_file = (size_match.group(1) or "").strip()
        target_file = re.sub(r"^[🎬📁📂📄\s]+|[🎬📁📂📄\s]+$", "", target_file).strip()
        if target_file and target_file.lower() not in ("you", "me", "my", "this", "that", "it", "the"):
            resolved = resolve_path(target_file)
            if os.path.exists(resolved) or any(k in target_file.lower() for k in ("workspace", "kiraht", "project", "downloads", "desktop", "documents", "movies", "videos", "pictures")):
                return True, get_file_info(target_file, call_me)

    # 13.1 Locate / Search File Location Across Workspace & System
    loc_file_match = (
        re.search(r"^(?:where\s+is\s+(?:the\s+)?(?:file\s+)?location\s+of|where\s+is\s+(?:the\s+)?file|where\s+is|find\s+file|search\s+file|locate\s+file|path\s+of)\s+([a-zA-Z0-9_\-\./\\]+)\b", cleaned)
        or re.search(r"^([a-zA-Z0-9_\-\./\\]+)\s+(?:file\s+)?(?:location|path)(?:\s+enna)?\b", cleaned)
    )
    if loc_file_match:
        target_f = loc_file_match.group(1).strip()
        if target_f not in ("you", "my", "the", "contacts", "wifi", "time", "date", "laptop", "current"):
            return True, search_files_across_folders(target_f, call_me=call_me)

    # 13.2 Check if file is in workspace / kiraht ai folder
    in_folder_match = re.search(r"^is\s+(?:it|([a-zA-Z0-9_\-\./\\]+))\s+in\s+(?:the\s+)?(?:kiraht|workspace|project)(?:\s+folder|\s+ai)?\??$", cleaned)
    if in_folder_match:
        chk_file = in_folder_match.group(1)
        if chk_file:
            chk_file = chk_file.strip()
            ws_path = os.path.join(WORKSPACE_DIR, chk_file)
            if os.path.exists(ws_path):
                return True, f"{call_me}, yes! '{chk_file}' is in the KIRAHT AI workspace folder at '{ws_path}'."
            else:
                return True, f"{call_me}, '{chk_file}' is not currently in the KIRAHT AI folder ('{WORKSPACE_DIR}')."
        else:
            return True, f"{call_me}, yes! By default, all project files and newly created files in this session reside in the KIRAHT AI workspace folder at '{WORKSPACE_DIR}'."

    # 14. List Workspace / Project Files
    if re.search(r"\b(list files|show files|files in project|project files|directory files|dir files|all files)\b", cleaned):
        return True, list_workspace_files(WORKSPACE_DIR, call_me)

    # 15. Read File Content
    read_match = re.search(r"^(?:please\s+)?(?:read|view|show content of|display code of|show code of|show|cat)\s+(?:the\s+)?(?:file\s+)?([^\n]+)$", cleaned, re.IGNORECASE)
    if read_match:
        target_file = read_match.group(1).strip().strip("'\"")
        target_file = re.sub(r"\s+(?:file|code|content)$", "", target_file, flags=re.IGNORECASE).strip()
        if target_file and target_file.lower() not in ("you", "me", "my", "this", "that", "it", "files"):
            return True, read_file_content(target_file, max_lines=100, call_me=call_me)

    # 15.1 Delete File or Folder with Safety Trash Backup
    del_match = re.search(
        r"^(?:please\s+)?(?:delete|remove|del)\s+(?:the\s+)?(?:folder|directory|dir|file)?\s*([a-zA-Z0-9_\-\./\\'\s]+?)(?:\s+(?:folder|directory|dir|file|this folder and file))?$",
        cleaned,
    )
    if del_match:
        target_item = del_match.group(1).strip().strip("'\"")
        full_p = resolve_path(target_item)
        if os.path.isdir(full_p):
            if request_permission("folder_delete", f"Delete folder '{target_item}'", call_me=call_me):
                return True, safe_delete_folder(target_item, call_me=call_me)
            else:
                return True, f"{call_me}, folder deletion for '{target_item}' was cancelled."
        elif os.path.isfile(full_p) or is_file_target(target_item):
            if request_permission("file_delete", f"Delete file '{target_item}'", call_me=call_me):
                return True, safe_delete_file(target_item, call_me=call_me)
            else:
                return True, f"{call_me}, file deletion for '{target_item}' was cancelled."

    # 16. YouTube Search with Query (Voice & Desktop Action)
    yt_match = (
        re.search(r"^(?:please\s+)?(?:open\s+)?youtube\s+(?:and\s+)?(?:search(?:\s+for)?|play)\s+(.+)$", cleaned)
        or re.search(r"^(?:please\s+)?search\s+(?:on\s+|in\s+)?youtube\s+(?:for\s+)?(.+)$", cleaned)
        or re.search(r"^(?:please\s+)?search\s+(.+)\s+(?:on|in)\s+youtube$", cleaned)
        or re.search(r"^(?:please\s+)?play\s+(.+)\s+(?:on|in)\s+youtube$", cleaned)
        or re.search(r"^(?:please\s+)?youtube\s+search(?:\s+for)?\s+(.+)$", cleaned)
    )
    if yt_match:
        query = yt_match.group(1).strip()
        query = re.sub(r"^(?:for|about)\s+", "", query, flags=re.IGNORECASE).strip()
        return True, open_web("youtube", search_query=query, call_me=call_me)

    # 17. Google Search with Query (Voice & Desktop Action)
    google_match = (
        re.search(r"^(?:please\s+)?(?:open\s+)?google\s+(?:and\s+)?search(?:\s+for)?\s+(.+)$", cleaned)
        or re.search(r"^(?:please\s+)?search\s+(?:on\s+|in\s+)?google\s+(?:for\s+)?(.+)$", cleaned)
        or re.search(r"^(?:please\s+)?search\s+(.+)\s+(?:on|in)\s+google$", cleaned)
        or re.search(r"^(?:please\s+)?google\s+search(?:\s+for)?\s+(.+)$", cleaned)
    )
    if google_match:
        query = google_match.group(1).strip()
        query = re.sub(r"^(?:for|about)\s+", "", query, flags=re.IGNORECASE).strip()
        return True, open_web("google", search_query=query, call_me=call_me)

    # 18. Open Web Destinations & Websites (single-target only so compound commands like 'open youtube and ...' aren't truncated)
    has_explicit_browser = bool(re.search(r"\bin\s+(?:chrome|google chrome|brave|brave browser|edge|web|browser|default browser)\b", cleaned))
    web_match = None
    if not has_explicit_browser:
        web_match = (
            re.search(r"^(?:please\s+)?(?:open|go to|launch|start)\s+(?:the\s+)?(?:website\s+|site\s+|web\s+)?(youtube|google|github|gmail|linkedin|twitter|reddit|instagram|facebook|netflix|spotify|chatgpt|wikipedia|amazon|canva|pinterest|flipkart)(?:\s+(?:app|site|website|page|now|please))*\s*$", cleaned)
            or re.search(r"^(?:please\s+)?(?:open|go to|launch|start)\s+(?:the\s+)?(?:website\s+|site\s+|web\s+)?([a-zA-Z0-9\-]+\.(?:com|org|net|io|in|edu|gov))(?:\s+(?:site|website|page|now|please))*\s*$", cleaned)
            or re.search(r"^(youtube|google|github|gmail|linkedin|twitter|reddit|instagram|facebook|netflix|spotify|chatgpt|wikipedia|amazon|canva|pinterest|flipkart)\s+(?:ah\s+)?(?:open\s+pannu|podu|open)$", cleaned)
        )
    if web_match:
        site = web_match.group(1).strip()
        return True, open_web(site, call_me=call_me)

    # 19. Open Folders (Universal: e.g. "open downloads", "open movies folder", "open folder Kaiko", "open 🎬movies folder")
    open_folder_explicit = (
        re.search(r"^(?:please\s+)?open\s+(?:the\s+)?(.+?)\s+(?:folder|foler|floder|dir|directory)$", user_text.strip(), re.IGNORECASE)
        or re.search(r"^(?:please\s+)?open\s+(?:the\s+)?(?:folder|foler|floder|dir|directory)\s+(?:of\s+|for\s+)?(.+)$", user_text.strip(), re.IGNORECASE)
    )
    if open_folder_explicit:
        f_target = open_folder_explicit.group(1).strip()
        f_target = re.sub(r"^[🎬📁📂\s]+|[🎬📁📂\s]+$", "", f_target).strip()
        return True, open_folder(f_target, call_me=call_me)

    known_folder_re = r"^(?:please\s+)?open\s+(downloads|documents|pictures|screenshots|desktop|project|workspace|kiraht|videos|movies|music)(?:\s+(?:folder|foler|dir|directory))?$"
    kf_match = re.search(known_folder_re, cleaned)
    if kf_match:
        f_target = kf_match.group(1).strip()
        return True, open_folder(f_target, call_me=call_me)

    # 20. Contacts & WhatsApp Messaging Engine
    contact_add_match = (
        re.search(
            r"^(?:please\s+)?(?:add\s+contact|save\s+contact|add\s+number|number\s+add\s+pannu|contact\s+add\s+pannu)\s+([a-zA-Z0-9_\s]+?)\s+([+0-9\s\-]{10,})$",
            user_text.strip(),
            re.IGNORECASE,
        )
        or re.search(
            r"^([a-zA-Z0-9_\s]+?)\s+(?:ku\s+)?(?:number|contact)\s+(?:add|save)\s*pannu\s+([+0-9\s\-]{10,})$",
            user_text.strip(),
            re.IGNORECASE,
        )
        or re.search(
            r"^(?:please\s+)?(?:add|save)\s+([a-zA-Z0-9_\s]+?)\s+([+0-9\s\-]{10,})$",
            user_text.strip(),
            re.IGNORECASE,
        )
    )
    if contact_add_match:
        c_name = contact_add_match.group(1).strip()
        c_phone = contact_add_match.group(2).strip()
        if c_name.lower() not in ("alias", "nickname", "note", "group", "grp", "folder", "file"):
            return True, add_contact(c_name, c_phone, call_me)

    grp_add_match = re.search(
        r"^(?:please\s+)?(?:add\s+group|save\s+group|add\s+grp)\s+([a-zA-Z0-9_\s]+)$",
        user_text.strip(),
        re.IGNORECASE,
    )
    if grp_add_match:
        g_name = grp_add_match.group(1).strip()
        return True, add_group(g_name, call_me)

    alias_match = (
        re.search(
            r"^(?:please\s+)?(?:add\s+)?(?:alias|nickname)\s+([a-zA-Z0-9_\s]+?)\s+(?:for|to|=|is)\s+([a-zA-Z0-9_\s]+)$",
            user_text.strip(),
            re.IGNORECASE,
        )
        or re.search(
            r"^(?:please\s+)?set\s+nickname\s+([a-zA-Z0-9_\s]+?)\s+as\s+([a-zA-Z0-9_\s]+)$",
            user_text.strip(),
            re.IGNORECASE,
        )
    )
    if alias_match:
        nick = alias_match.group(1).strip()
        target = alias_match.group(2).strip()
        return True, add_contact_alias(nick, target, call_me)

    if re.search(r"\b(import contacts|import google contacts|/import_contacts|sync contacts)\b", cleaned):
        return True, import_google_contacts_csv("googlecontacts.csv", call_me)

    if re.search(r"\b(list contacts|show contacts|view contacts|contacts list|my contacts)\b", cleaned):
        return True, list_contacts(call_me)

    # 20.1 Intercept Voice & Phone Calling Attempts (Calling is not supported; guide to WhatsApp)
    call_match = re.search(r"^(?:please\s+)?(?:call|make\s+(?:a\s+)?call\s+(?:to)?|voice\s*call|phone|dial)\s+([a-zA-Z0-9_\-\.\s]+)$", cleaned)
    if call_match:
        target_person = call_match.group(1).strip()
        return True, f"{call_me}, voice and phone calling are not supported on this laptop. To message on WhatsApp, please say 'whatsapp {target_person} <message>'."
    if cleaned in ("call", "make a call", "voice call", "phone call"):
        return True, f"{call_me}, calling is not supported on this laptop. You can send WhatsApp messages instead using 'whatsapp <name> <message>'."

    WA_TRIGS = r"(?:whats?\s*app|whatasapp|whataspp|whatsap|whatapp|whatsappp|whatssap|watsapp|watapp|watsp|whapp|whasap|whtsp|whtsapp|wa|wp)"
    GRP_TRIGS = r"(?:group|grp|grop|grup|groupp)"

    # 20.2 Intercept bare WhatsApp command phrases (e.g. 'send whatsapp', 'whatsapp', 'through whatsapp')
    bare_wa_match = re.search(
        rf"^(?:please\s+)?(?:send\s+(?:a\s+)?(?:{WA_TRIGS}\s+)?(?:message|msg)\s*(?:to)?|send\s+{WA_TRIGS}(?:\s+to)?|{WA_TRIGS}|through\s+{WA_TRIGS}|via\s+{WA_TRIGS}|on\s+{WA_TRIGS})$",
        cleaned,
        re.IGNORECASE
    )
    if bare_wa_match:
        is_auto = "send" in cleaned
        return True, f"__NEED_RECIPIENT__:{'send' if is_auto else 'review'}"

    # 20.3 Tanglish WhatsApp: "<target> ku <msg> nu (anupu|podu|msg anupu)"
    tanglish_nu_match = re.search(
        rf"^([a-zA-Z0-9_\-\.\s]+?)\s+ku\s+(.+?)\s+nu\s+(?:(?:msg|message|whatsapp)\s+)?(?:anupu|podu|send\s*pannu|anupunga)\b",
        cleaned,
        re.IGNORECASE
    )
    if tanglish_nu_match:
        t_name = tanglish_nu_match.group(1).strip()
        t_msg = tanglish_nu_match.group(2).strip()
        phone, dname, rel = resolve_contact(t_name)
        if phone:
            return True, send_whatsapp_message(phone, t_msg, call_me, auto_send=True)
        else:
            rel_json = json.dumps(rel) if rel else "[]"
            return True, f"__NEED_PHONE__;;;{t_name};;;{t_msg};;;{rel_json};;;send"

    # 20.4 Tanglish WhatsApp: "<target> ku (msg|message|whatsapp) (anupanum|anupu|podanum|podu|send pannu|pannu) [optional msg]"
    tanglish_wa_match = re.search(
        rf"^([a-zA-Z0-9_\-\.\s]+?)\s+ku\s+(?:msg|message|whatsapp|whats\s*app)\s+(?:anupanum|anupu|podanum|podu|pannu|send\s*pannu|send\s*panu|anupunga)(?:\s+(?:solli\s+|saying\s+|that\s+|:\s*)?(.*))?$",
        cleaned,
        re.IGNORECASE
    )
    if tanglish_wa_match:
        t_name = tanglish_wa_match.group(1).strip()
        t_msg = (tanglish_wa_match.group(2) or "").strip()
        phone, dname, rel = resolve_contact(t_name)
        disp = dname or t_name.title()
        if t_msg:
            if phone:
                return True, send_whatsapp_message(phone, t_msg, call_me, auto_send=True)
            else:
                rel_json = json.dumps(rel) if rel else "[]"
                return True, f"__NEED_PHONE__;;;{t_name};;;{t_msg};;;{rel_json};;;send"
        else:
            if phone:
                return True, f"__NEED_MESSAGE__;;;{t_name};;;{disp};;;individual;;;send"
            else:
                rel_json = json.dumps(rel) if rel else "[]"
                return True, f"__NEED_PHONE__;;;{t_name};;;;;;{rel_json};;;send"

    # Check "send/sent <target> (from|on|via|through) whatsapp <msg>" (e.g. "send juhail from whatsapp hi")
    wa_from_match = re.search(rf"^(?:please\s+)?(?:send|sent|share|forward)\s+([a-zA-Z0-9_\-\.\s]+?)\s+(?:from|on|via|through)\s+{WA_TRIGS}\s*(.*)$", user_text.strip(), re.IGNORECASE)
    if wa_from_match:
        target = wa_from_match.group(1).strip()
        msg_text = wa_from_match.group(2).strip()
        phone, display_name, related = resolve_contact(target)
        if not phone:
            if msg_text:
                return True, send_whatsapp_message(target, msg_text, call_me, is_group=False, auto_send=True)
            rel_json = json.dumps(related) if related else "[]"
            return True, f"__NEED_PHONE__;;;{target};;;{msg_text};;;{rel_json};;;send"
        disp = display_name if display_name else target.title()
        if not msg_text:
            return True, f"__NEED_MESSAGE__;;;{target};;;{disp};;;individual;;;send"
        return True, send_whatsapp_message(target, msg_text, call_me, is_group=False, auto_send=True)

    wa_pattern = rf"^(?:please\s+)?(?:(?:send|sent|share|forward|drop)\s+(?:a\s+)?(?:{WA_TRIGS}\s+)?(?:message|msg)\s+(?:to\s+)?|(?:send|sent|share|forward|drop)\s+{WA_TRIGS}(?:\s+to)?|{WA_TRIGS}(?:\s+to)?)\s+(.*)$"
    wa_match = re.search(wa_pattern, user_text.strip(), re.IGNORECASE)
    if wa_match:
        # Check if user explicitly used 'send'/'sent' (auto-send) or just 'whatsapp' (review mode)
        is_auto_send = bool(re.search(rf"^\s*(?:please\s+)?(?:send|sent|share|forward)\s+(?:a\s+)?(?:{WA_TRIGS}|message|msg)\b", user_text.strip(), re.IGNORECASE))
        send_flag = "send" if is_auto_send else "review"

        rest = wa_match.group(1).strip()
        rest = re.sub(r"^to\s+", "", rest, flags=re.IGNORECASE).strip()
        is_group = False

        # Check if starts with group keyword (e.g. "grp roombies" or "group clg project")
        grp_match = re.search(rf"^{GRP_TRIGS}\s+(.*)$", rest, re.IGNORECASE)
        if grp_match:
            is_group = True
            rest = grp_match.group(1).strip()

        target = ""
        msg_text = ""

        # Case A: explicit delimiter (: NOT followed by //, or saying or text:)
        delim_match = re.search(r"^(.*?)\s*(?::(?!\/\/)|saying|text:)\s*(.*)$", rest, re.IGNORECASE)
        if delim_match:
            target = delim_match.group(1).strip()
            msg_text = delim_match.group(2).strip()
        elif is_group:
            # Case B: For group, check words
            words = rest.split()
            g_exact, _ = resolve_group(rest)
            if g_exact:
                target = rest
                msg_text = ""
            else:
                matched_prefix = False
                # Pass 1: Prioritize exact group match in prefixes (e.g. 'aiml - b' in 'aiml - b hello class')
                for n in range(len(words) - 1, 0, -1):
                    cand = " ".join(words[:n])
                    c_info, _ = resolve_group(cand)
                    if c_info:
                        target = cand
                        msg_text = " ".join(words[n:])
                        matched_prefix = True
                        break
                # Pass 2: If no exact match prefix, check for candidates
                if not matched_prefix:
                    for n in range(len(words) - 1, 0, -1):
                        cand = " ".join(words[:n])
                        c_info, c_rel = resolve_group(cand)
                        if c_rel:
                            target = cand
                            msg_text = " ".join(words[n:])
                            matched_prefix = True
                            break
                if not matched_prefix:
                    target = rest
                    msg_text = ""
        else:
            # Case C: URL in rest (e.g. "dharma https://pin.it/...")
            url_match = re.search(r"^(.*?)\s+(https?://\S+.*)$", rest, re.IGNORECASE)
            if url_match:
                target = url_match.group(1).strip()
                msg_text = url_match.group(2).strip()
            else:
                # Case D: Check if entire rest is a known contact or alias
                phone, dname, rel = resolve_contact(rest)
                if phone:
                    target = rest
                    msg_text = ""
                else:
                    # Case E: Check if first N words match a known contact (greedy 3 words down to 1)
                    words = rest.split()
                    matched_prefix = False
                    for n in range(min(3, len(words) - 1), 0, -1):
                        cand = " ".join(words[:n])
                        c_phone, c_dname, c_rel = resolve_contact(cand)
                        if c_phone:
                            target = cand
                            msg_text = " ".join(words[n:])
                            matched_prefix = True
                            break
                    if not matched_prefix:
                        if len(words) == 1:
                            target = words[0]
                            msg_text = ""
                        else:
                            target = words[0]
                            msg_text = " ".join(words[1:])

        # Check if it's a group:
        if is_group:
            g_info, related_groups = resolve_group(target)

            if not g_info:
                related_data = []
                for item in related_groups:
                    name_str = item.get("raw_name") or item.get("display") or item.get("clean_name")
                    related_data.append({"name": name_str})
                return True, f"__NEED_GROUP__;;;{target};;;{msg_text};;;{json.dumps(related_data)};;;{send_flag}"

            target_display = g_info.get("raw_name") or g_info.get("display", target)
            if not msg_text:
                return True, f"__NEED_MESSAGE__;;;{target_display};;;{target_display};;;group;;;{send_flag}"
            else:
                return True, send_whatsapp_message(target_display, msg_text, call_me, is_group=True, auto_send=is_auto_send)

        # Individual contact:
        phone, display_name, related = resolve_contact(target)
        if not phone:
            if msg_text:
                return True, send_whatsapp_message(target, msg_text, call_me, is_group=False, auto_send=is_auto_send)
            related_data = []
            for item in related:
                related_data.append(item)
            return True, f"__NEED_PHONE__;;;{target};;;{msg_text};;;{json.dumps(related_data)};;;{send_flag}"

        disp = display_name if display_name else target.title()
        if not msg_text:
            return True, f"__NEED_MESSAGE__;;;{target};;;{disp};;;individual;;;{send_flag}"

        # If message text is provided, dispatch immediately!
        return True, send_whatsapp_message(target, msg_text, call_me, is_group=False, auto_send=is_auto_send)

    # 20.1 Compound Command: "close <app> and (then )?reopen it"
    reopen_compound = re.search(r"^(?:please\s+)?close\s+([a-zA-Z0-9\s\-]+?)\s+and\s+(?:then\s+)?(?:reopen|open)\s*(?:it)?$", cleaned)
    if reopen_compound:
        app_target = reopen_compound.group(1).strip()
        close_app(app_target, call_me=call_me)
        time.sleep(1.0)
        launched, msg = launch_desktop_app(app_target, call_me=call_me)
        return True, f"{call_me}, closed {app_target.title()} and reopened it."

    restart_match = re.search(r"^(?:please\s+)?(?:restart|reopen)\s+([a-zA-Z0-9\s\-]+)$", cleaned)
    if restart_match:
        app_target = restart_match.group(1).strip()
        if app_target in ("it", "that", "this", "the app"):
            app_target = get_last_app()
        if not app_target:
            return True, f"{call_me}, which application would you like me to restart?"
        close_app(app_target, call_me=call_me)
        time.sleep(1.0)
        launched, msg = launch_desktop_app(app_target, call_me=call_me)
        return True, f"{call_me}, closed {app_target.title()} and reopened it."

    # 20.5 Window Management Controls (Minimize, Maximize, Restore, Switch, Close Active Window)
    # 20.5.1 Minimize Window / App
    min_match = re.search(r"^(?:please\s+)?(?:minimize|minimise)\s*(?:the\s+)?(window|this\s+window|active\s+window|current\s+window|this|[a-zA-Z0-9\s\-]+)?$", cleaned)
    if min_match:
        target_win = (min_match.group(1) or "active").strip()
        if target_win in ("window", "this window", "active window", "current window", "this", ""):
            return True, minimize_window("active", call_me=call_me)
        return True, minimize_window(target_win, call_me=call_me)

    # 20.5.2 Maximize Window / App
    max_match = re.search(r"^(?:please\s+)?(?:maximize|maximise)\s*(?:the\s+)?(window|this\s+window|active\s+window|current\s+window|this|[a-zA-Z0-9\s\-]+)?$", cleaned)
    if max_match:
        target_win = (max_match.group(1) or "active").strip()
        if target_win in ("window", "this window", "active window", "current window", "this", ""):
            return True, maximize_window("active", call_me=call_me)
        return True, maximize_window(target_win, call_me=call_me)

    # 20.5.3 Restore / Unminimize Window / App
    rest_match = re.search(r"^(?:please\s+)?(?:restore|unminimize|unminimise)\s*(?:the\s+)?(window|this\s+window|active\s+window|current\s+window|this|[a-zA-Z0-9\s\-]+)?$", cleaned)
    if rest_match:
        target_win = (rest_match.group(1) or "active").strip()
        if target_win in ("window", "this window", "active window", "current window", "this", ""):
            return True, restore_window("active", call_me=call_me)
        return True, restore_window(target_win, call_me=call_me)

    # 20.5.4 Switch To / Focus Application Window
    switch_match = re.search(r"^(?:please\s+)?(?:switch\s+to|bring\s+(?:to\s+front\s+)?|focus\s+on|focus)\s+([a-zA-Z0-9\s\-]+)$", cleaned)
    if switch_match:
        target_app = switch_match.group(1).strip()
        switched, s_msg = switch_to_app_window(target_app, call_me=call_me)
        if switched:
            set_last_app(target_app)
            return True, s_msg
        # If no existing window is open, launch it
        launched, l_msg = launch_desktop_app(target_app, call_me=call_me)
        return True, l_msg

    # 20.5.5 Close Active Window Gracefully
    if re.search(r"^(?:please\s+)?close\s+(?:the\s+)?(?:active\s+window|current\s+window|this\s+window|window)$", cleaned):
        return True, close_active_window("active", call_me=call_me)

    # 21. Close Application (Process termination)
    close_match = re.search(r"^(?:please\s+)?(?:close|kill|quit|terminate)\s+([a-zA-Z0-9\s]+)\b", cleaned)
    if close_match:
        app_to_close = close_match.group(1).strip()
        if app_to_close in ("window", "the window", "this window", "active window", "current window", "this"):
            return True, close_active_window("active", call_me=call_me)
        return True, close_app(app_to_close, call_me=call_me)

    # 22. Open File or Folder (context-aware across recent chat history with doubt suggestion)
    open_file_match = re.search(r"^(?:please\s+)?open\s+(?:the\s+)?(?:file\s+)?([^\n]+)$", user_text.strip(), re.IGNORECASE)
    if open_file_match:
        target_item = open_file_match.group(1).strip()
        clean_item = target_item.lower()

        if _is_contextual_file_open_query(user_text) or clean_item in ("file", "the file", "this file", "that file", "last file", "recent file", "created file", "saved file", "qr file", "the qr file", "generated file", "image", "the image", "the screenshot", "last screenshot", "document", "the document"):
            return True, resolve_and_open_contextual_file(user_text, call_me=call_me)

        if clean_item not in ("app", "the app", "it", "that", "this", "terminal", "cmd", "browser") and clean_item not in APP_ALIASES and clean_item not in APP_COMMANDS:
            resolved = resolve_path(target_item)
            if os.path.exists(resolved):
                if os.path.isdir(resolved):
                    return True, open_folder(target_item, call_me=call_me)
                return True, open_system_item(resolved, call_me=call_me)

    # 22.1 Compound Open Command: "open <app> [and] <action>"
    # Handles both "open Notepad and type hi Sanju" and "open notepad write an essay..."
    raw_compound = re.search(
        r"^(?:please\s+)?(?:(?:hey|hi|hello)\s+(?:kiraht|kirath|kira)(?:\s+ai)?[\s,]+)?(?:please\s+)?(?:open|launch|start|run)\s+([a-zA-Z0-9_\-\s]+?)(?:\s+(?:and|then|&)\s+|[\s,]+(?=(?:type|write|enter|input|fill|compose|draft)\b))(.+)$",
        user_text.strip(),
        re.IGNORECASE,
    )
    if raw_compound:
        primary_app = raw_compound.group(1).strip()
        secondary_raw = raw_compound.group(2).strip()
        primary_low = primary_app.lower()
        clean_cand = normalize_app_name(primary_low)
        app_info = find_installed_app(clean_cand)
        is_known_desktop = bool(
            app_info
            or clean_cand in APP_COMMANDS
            or clean_cand in ("whatsapp", "chrome", "notepad", "spotify", "vscode", "vs code", "calculator", "word", "excel", "edge", "brave")
        )
        is_known_web = clean_cand in WEB_SITES or primary_low in WEB_SITES
        if is_known_desktop or is_known_web:
            type_sec = re.search(
                r"^(?:type|write|enter|input|fill|compose|draft)(?:\s+(?:this|text|the\s+message))?[\s:]+(.+)$",
                secondary_raw,
                re.IGNORECASE | re.DOTALL,
            )
            # If the user asks to generate content (e.g. "about napoleon history... 200 words"),
            # defer to the AI engine so it writes the full text inside TYPE_TEXT instead of typing the prompt verbatim.
            if type_sec and is_generative_type_request(type_sec.group(1)):
                return False, ""

            # Do not blindly execute semantic read/copy-message instructions as literal clipboard copy
            if re.search(r"\b(?:copy|read|get|fetch|grab|check)\b", secondary_raw, re.IGNORECASE) and is_reference_copy_request(secondary_raw):
                return False, ""

            if is_known_web and not is_known_desktop:
                msg = open_web(primary_low, call_me=call_me)
            else:
                launched, msg = launch_desktop_app(primary_low, call_me=call_me)
            if type_sec:
                from system_tools import type_text_into_window
                typed_text = type_sec.group(1).strip().strip('"').strip("'")
                t_ok, t_msg = type_text_into_window(typed_text, app_query=clean_cand, call_me=call_me)
                if t_ok:
                    return True, f"{call_me}, opened {primary_app.title()} and typed '{typed_text}'."
                return True, f"{msg} ({t_msg})"

            # Try delegating any other secondary action recursively (e.g. "open chrome and search ...")
            time.sleep(0.5)
            sub_ok, sub_msg = execute_system_command(secondary_raw, call_me=call_me)
            if sub_ok:
                return True, f"{msg}\n{sub_msg}"
            return True, msg

    # 22.1b Standalone Type / Write Text Command ("type hi Sanju hello", "type hello in notepad")
    type_in_app = re.search(
        r"^(?:please\s+)?(?:type|write|enter)\s+(.+?)\s+(?:in|into|inside|on)\s+(notepad|word|chrome|brave|edge|vscode|vs code|whatsapp|active window|this window)$",
        user_text.strip(),
        re.IGNORECASE,
    )
    if type_in_app:
        raw_payload = type_in_app.group(1).strip()
        if is_generative_type_request(raw_payload):
            return False, ""
        from system_tools import type_text_into_window, find_window_by_app_query
        payload = raw_payload.strip('"').strip("'")
        tgt_app = type_in_app.group(2).strip().lower()
        app_arg = "" if "window" in tgt_app else APP_ALIASES.get(tgt_app, tgt_app)
        if app_arg and not find_window_by_app_query(app_arg):
            launch_desktop_app(app_arg, call_me=call_me)
        _, t_msg = type_text_into_window(payload, app_query=app_arg, call_me=call_me)
        return True, t_msg

    type_direct = re.search(
        r"^(?:please\s+)?(?:type|write)\s+(?:this\s+|text\s+)?(.+)$",
        user_text.strip(),
        re.IGNORECASE,
    )
    if type_direct and len(user_text.strip()) < 220:
        raw_payload = type_direct.group(1).strip()
        if not is_generative_type_request(raw_payload):
            from system_tools import type_text_into_window
            payload = raw_payload.strip('"').strip("'")
            if payload:
                _, t_msg = type_text_into_window(payload, app_query="", call_me=call_me)
                return True, t_msg
    # 22.2 Browser-Specific Open Commands (Chrome, Brave, Edge, Web)
    # e.g. "open in chrome", "open on chrome", "open using brave", "open that in brave", "open in web"
    browser_only_match = re.search(
        r"^(?:(?:please|then|now|just|also|okay|ok)\s+)*(?:open|launch|start|opwn)?\s*(?:it|that|this|the app)?\s*(?:in|on|using|with|via)\s+(chrome|google chrome|brave|brave browser|edge|web|browser|default browser)$",
        cleaned, re.IGNORECASE
    )
    if browser_only_match:
        b_raw = browser_only_match.group(1).strip().lower()
        b_type = "chrome" if "chrome" in b_raw else ("brave" if "brave" in b_raw else ("edge" if "edge" in b_raw else "web"))
        last = get_last_app()
        return open_in_target_browser(last, b_type, call_me=call_me)

    # e.g. "open instagram on chrome", "open pinterest in brave", "open youtube using edge"
    target_in_browser = re.search(
        r"^(?:(?:please|then|now|just|also|okay|ok)\s+)*(?:open|launch|start|opwn)\s+(.+?)\s+(?:in|on|using|with|via)\s+(chrome|google chrome|brave|brave browser|edge|web|browser|default browser)$",
        cleaned, re.IGNORECASE
    )
    if target_in_browser:
        t_raw = target_in_browser.group(1).strip()
        b_raw = target_in_browser.group(2).strip().lower()
        b_type = "chrome" if "chrome" in b_raw else ("brave" if "brave" in b_raw else ("edge" if "edge" in b_raw else "web"))
        return open_in_target_browser(t_raw, b_type, call_me=call_me)

    # 23. Open Desktop Application (Native Laptop App First, with Browser Fallback)
    pronoun_tokens = (
        "it", "that", "this", "again", "now", "the app", "that app", "this app",
        "it now", "that now", "it again", "that again", "last app", "the last app",
        "last one", "the last one", "previous app", "the previous app"
    )

    if cleaned in ("open", "launch", "start", "run", "open it", "open that", "open now", "open this") or re.match(r"^(?:please\s+)?(?:open|launch|start|run)\s*$", cleaned):
        last = get_last_app()
        if last:
            launched, msg = launch_desktop_app(last, call_me=call_me)
            return True, msg
        return True, f"{call_me}, which application would you like me to open?"

    open_app_match = re.search(r"^(?:please\s+)?(?:open|launch|start|run|reopen|restart)\s+([a-zA-Z0-9\s\-\\\/]+)\b", cleaned)
    if open_app_match:
        app_to_open = open_app_match.group(1).strip()
        app_to_open = re.sub(r"[\\/]+$", "", app_to_open).strip()
        # Clean duplicate trigger words (e.g. "open open canva" -> "canva")
        app_to_open = re.sub(r"^(?:open|launch|start|run|reopen|restart)\s+", "", app_to_open, flags=re.IGNORECASE).strip()
        # Never treat a multi-word generative instruction as an installed app name
        if len(app_to_open.split()) > 3 and re.search(
            r"\b(?:write|type|compose|draft|essay|summary|story|letter|email|words?|lines?|about)\b",
            app_to_open,
            re.IGNORECASE,
        ):
            return False, ""
        if not app_to_open or app_to_open in pronoun_tokens:
            last = get_last_app()
            if last:
                app_to_open = last
            else:
                return True, f"{call_me}, which application would you like me to open?"
        if app_to_open not in ("folder", "file") and not is_file_target(app_to_open):
            launched, msg = launch_desktop_app(app_to_open, call_me=call_me)
            return True, msg

    return False, ""
