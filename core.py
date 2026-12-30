"""
KIRAHT AI - Unified Core Engine
Shared brain for both Terminal Mode (main.py) and Web HUD (web_server.py).
Handles memory, persistent chat history, deterministic intent routing,
system telemetry, dual AI engine inference (Gemini + Ollama), and real-time streaming.
"""

import ast
import asyncio
import datetime
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from typing import AsyncGenerator, Dict, List, Optional, Tuple, Any

import httpx
import ollama
import psutil
from dotenv import load_dotenv
from security import are_writes_allowed

# Base paths
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MEMORY_FILE = os.path.join(BASE_DIR, "memory.json")
KNOWLEDGE_CACHE_FILE = os.path.join(BASE_DIR, "knowledge_cache.json")
CHAT_HISTORY_FILE = os.path.join(BASE_DIR, "chat_history.json")
WORKSPACE_DIR = r"d:\KIRAHT AI"

# Attempt imports for DuckDuckGo search
try:
    from ddgs import DDGS
except ImportError:
    try:
        from duckduckgo_search import DDGS
    except ImportError:
        DDGS = None

# Default memory template
DEFAULT_MEMORY = {
    "user_name": "Mohamed Tharik A",
    "preferred_name": "Tharik",
    "call_me": "Sir",
    "assistant_name": "KIRAHT AI",
    "persona": "Polite, razor-sharp, direct, and highly intelligent personal assistant",
    "response_style": "Strictly concise. Answer only what is asked in 1-3 sentences. Never include unnecessary preambles, disclaimers, or filler text unless detailed explanation is specifically requested.",
    "language_preference": "English / Tanglish",
    "custom_notes": [
        "Address the user with respect as Sir.",
        "Be sharp and straight to the point.",
        "Do not provide verbose essays or unsolicited advice.",
    ],
}

# Session start timestamp for uptime tracking
SESSION_START_DT = datetime.datetime.now()

# Performance caches to prevent blocking the async event loop during frequent telemetry pushes
_CACHED_WIFI: Tuple[str, float] = ("Wi-Fi", 0.0)
_CACHED_LOCAL_IP: Tuple[str, float] = ("127.0.0.1", 0.0)
_CACHED_ONLINE: Tuple[bool, float] = (True, 0.0)
_CACHED_NET_IO: Tuple[Any, float] = (None, 0.0)
_CACHED_NET_SPEED: Tuple[str, str, float] = ("0.0 KB/s", "0.0 KB/s", 0.0)
_CACHED_PING: Tuple[int, float] = (24, 0.0)
_CACHED_GEMINI_CLIENT: Any = None
_CACHED_GEMINI_KEY: str = ""
_CACHED_OLLAMA_CLIENT: Any = None
_CACHED_OLLAMA_HOST: str = ""
_CACHED_OLLAMA_OK: Tuple[bool, float] = (False, 0.0)
_IS_REFRESHING_OLLAMA = False
_OLLAMA_START_ATTEMPT_TS = 0.0

_IS_REFRESHING_WIFI = False
_IS_REFRESHING_PING = False
_IS_WARMING_GEMINI = False
_IS_WARMING_OLLAMA = False
_CHAT_HISTORY_LOCK = threading.RLock()
_MODEL_COOLDOWN: Dict[str, float] = {}
_MODEL_COOLDOWN_SECONDS = 300.0


def _bg_refresh_wifi():
    global _CACHED_WIFI, _IS_REFRESHING_WIFI
    try:
        from system_tools import get_wifi_status
        raw_wifi = get_wifi_status(call_me="Sir")
        match = re.search(r"SSID\s*:\s*([^\n,]+)", raw_wifi)
        if match:
            _CACHED_WIFI = (match.group(1).strip(), time.time())
    except Exception:
        pass
    finally:
        _IS_REFRESHING_WIFI = False


def _bg_refresh_ping():
    global _CACHED_PING, _IS_REFRESHING_PING
    try:
        t0 = time.time()
        s = socket.create_connection(("1.1.1.1", 53), timeout=0.25)
        s.close()
        p = max(1, int((time.time() - t0) * 1000))
        _CACHED_PING = (p, time.time())
    except Exception:
        try:
            t0 = time.time()
            s = socket.create_connection(("8.8.8.8", 53), timeout=0.25)
            s.close()
            p = max(1, int((time.time() - t0) * 1000))
            _CACHED_PING = (p, time.time())
        except Exception:
            _CACHED_PING = (24, time.time())
    finally:
        _IS_REFRESHING_PING = False



_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _probe_ollama_http(host: str = "", timeout: float = 1.2) -> bool:
    """Fast non-cached HTTP check to see if local Ollama daemon is responding."""
    target_host = (host or os.getenv("OLLAMA_HOST", "http://localhost:11434")).strip().rstrip("/")
    if not target_host.startswith(("http://", "https://")):
        target_host = f"http://{target_host}"
    try:
        with _NO_PROXY_OPENER.open(f"{target_host}/api/tags", timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def _bg_refresh_ollama() -> None:
    global _CACHED_OLLAMA_OK, _IS_REFRESHING_OLLAMA
    try:
        ok = _probe_ollama_http(timeout=1.2)
        _CACHED_OLLAMA_OK = (ok, time.time())
    except Exception:
        _CACHED_OLLAMA_OK = (False, time.time())
    finally:
        _IS_REFRESHING_OLLAMA = False


def is_ollama_connected() -> bool:
    """Returns cached Ollama availability (refreshes asynchronously in background every 5s)."""
    global _IS_REFRESHING_OLLAMA
    now_ts = time.time()
    if now_ts - _CACHED_OLLAMA_OK[1] >= 5.0 and not _IS_REFRESHING_OLLAMA:
        _IS_REFRESHING_OLLAMA = True
        threading.Thread(target=_bg_refresh_ollama, daemon=True).start()
    return _CACHED_OLLAMA_OK[0]


def ensure_ollama_running(wait_seconds: float = 3.0) -> bool:
    """Ensures local Ollama server is running silently on OLLAMA_HOST without spawning terminal popups."""
    global _CACHED_OLLAMA_OK, _OLLAMA_START_ATTEMPT_TS
    host = os.getenv("OLLAMA_HOST", "http://localhost:11434").strip() or "http://localhost:11434"
    if _probe_ollama_http(host, timeout=0.5):
        _CACHED_OLLAMA_OK = (True, time.time())
        return True

    # Only auto-launch for localhost / 127.0.0.1 hosts and debounce rapid retries (15s)
    if not any(local_tok in host.lower() for local_tok in ("localhost", "127.0.0.1")):
        return False

    now_ts = time.time()
    if now_ts - _OLLAMA_START_ATTEMPT_TS >= 15.0:
        _OLLAMA_START_ATTEMPT_TS = now_ts
        cli_candidates = [
            shutil.which("ollama"),
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"),
            r"C:\Program Files\Ollama\ollama.exe",
        ]
        exe_path = next((p for p in cli_candidates if p and os.path.exists(p)), None)
        if exe_path:
            try:
                kwargs: Dict[str, Any] = {
                    "stdout": subprocess.DEVNULL,
                    "stderr": subprocess.DEVNULL,
                    "stdin": subprocess.DEVNULL,
                    "close_fds": True,
                }
                if os.name == "nt":
                    # CREATE_NO_WINDOW (0x08000000) keeps ollama.exe and child llama-server.exe completely hidden (no Terminal popup)
                    kwargs["creationflags"] = 0x08000000 | 0x00000200
                    si = subprocess.STARTUPINFO()
                    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                    si.wShowWindow = 0  # SW_HIDE
                    kwargs["startupinfo"] = si
                subprocess.Popen([exe_path, "serve"], **kwargs)
            except Exception:
                pass

    deadline = time.time() + max(1.0, wait_seconds)
    while time.time() < deadline:
        if _probe_ollama_http(host, timeout=1.5):
            _CACHED_OLLAMA_OK = (True, time.time())
            return True
        time.sleep(0.4)

    ok = _probe_ollama_http(host, timeout=1.5)
    _CACHED_OLLAMA_OK = (ok, time.time())
    return ok


# =====================================================================
# 1. PERSISTENT USER MEMORY (memory.json) - NEVER MIX WITH CHAT HISTORY
# =====================================================================
def load_memory() -> dict:
    """Loads persistent user profile and preferences from memory.json."""
    if not os.path.exists(MEMORY_FILE):
        save_memory(DEFAULT_MEMORY)
        return DEFAULT_MEMORY.copy()
    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            for key, val in DEFAULT_MEMORY.items():
                if key not in data:
                    data[key] = val
            return data
    except Exception:
        return DEFAULT_MEMORY.copy()


def save_memory(memory_data: dict) -> None:
    """Saves the user profile and preferences to memory.json."""
    try:
        with open(MEMORY_FILE, "w", encoding="utf-8") as f:
            json.dump(memory_data, f, indent=2, ensure_ascii=False)
    except Exception as err:
        print(f"[!] Warning: Failed to save memory: {err}")


def build_system_prompt(memory: dict) -> str:
    """Builds the core system prompt using persistent user memory with full context injection."""
    user_name = memory.get("user_name", "Mohamed Tharik A")
    preferred = memory.get("preferred_name", "Tharik")
    call_me = memory.get("call_me", "Sir")
    persona = memory.get("persona", DEFAULT_MEMORY["persona"])
    response_style = memory.get("response_style", DEFAULT_MEMORY["response_style"])
    profile = memory.get("user_profile", {})
    edu = profile.get("education", {})
    edu_str = f"{edu.get('degree', 'B.E. CSE')} ({edu.get('specialization', 'AI/ML')}) - {edu.get('year', '2nd Year')} at {edu.get('college', 'KGiSL Institute of Technology, Coimbatore')}"
    projects = profile.get("projects", [])
    proj_str = ", ".join(f"{p.get('name')}: {p.get('description')}" for p in projects)
    notes = memory.get("custom_notes", [])
    notes_str = "\n".join(f"- {n}" for n in notes)
    current_dt = datetime.datetime.now().strftime("%A, %d %B %Y %I:%M:%S %p")
    from mind_space import format_mind_space_for_prompt
    mind_space_block = format_mind_space_for_prompt(memory)

    return (
        f"You are KIRAHT AI, an elite personal AI assistant. Your persona is {persona}.\n"
        f"Current System Time: {current_dt}\n"
        f"Workspace Location: d:\\KIRAHT AI (All project files and newly created files reside here by default)\n"
        f"Creator & Boss: You were developed and created by {user_name} ({preferred}). He is your sole Boss, Master, and Creator.\n"
        f"Master Identity: You are speaking with {user_name}. Always address him with high respect as '{call_me}'.\n\n"
        f"Master's Background & Identity (from persistent memory):\n"
        f"- Full Name: {user_name} ({preferred})\n"
        f"- College & Education: {edu_str}\n"
        f"- Location: {profile.get('location', 'Coimbatore, Tamil Nadu, India')}\n"
        f"- Key Projects: {proj_str}\n"
        f"- Technical Interests: {', '.join(profile.get('technical_interests', []))}\n"
        f"{mind_space_block}\n"
        f"Identity Directives:\n"
        f"- When asked 'Who am I?', 'Tell me about myself', 'En profile enna', or asked to refer to memory.json/memory, you ALREADY HAVE his full profile above! Summarize his name, college, degree, projects, and goals proudly, respectfully, and accurately.\n"
        f"- When asked 'Who created you?' or 'Who is your boss?', reply: '{user_name} ({call_me}) is my creator and boss.'\n\n"
        f"LANGUAGE & TANGLISH RULES:\n"
        f"1. If the user writes in English, reply in crisp, clear English.\n"
        f"2. TANGLISH DEFINITION: Tanglish is Tamil spoken or written phonetically using English letters. You understand Tanglish perfectly. When the user asks in Tanglish, reply in polite, natural Tanglish or clear English.\n"
        f"3. STRICT PROHIBITION: NEVER use Hindi or Hinglish words under any circumstances.\n\n"
        f"CODE GENERATION & FILE SAVING RULES:\n"
        f"0. FULL PERMISSION TO WRITE AND GENERATE CODE IN CHAT:\n"
        f"   - You have FULL AND UNRESTRICTED PERMISSION from {call_me} to generate, write, improve, upgrade, and display complete code directly in this chat!\n"
        f"   - STRICT PROHIBITION: NEVER refuse code requests, and NEVER say 'I will not modify existing files without explicit permission' or 'I will not generate code without permission'.\n"
        f"   - When {call_me} asks to update, upgrade, improve, or provide code (e.g. 'update this file\\'s code', 'give updated code on chat', 'upgrade snake_game.py', 'generic code in java'):\n"
        f"     IMMEDIATELY write and display the full, working code in standard markdown code blocks (```python, ```java, etc.) right in your chat response!\n"
        f"1. CODE GENERATION / EXPLANATIONS (NEVER AUTO-SAVE TO DISK WITHOUT DIRECT COMMAND):\n"
        f"   - When the user asks for code, scripts, circuits, or technical help (e.g. 'write python code for...', 'how to use esp32...', 'give me script...', 'oled is not mandatory'):\n"
        f"     Present the code using regular markdown code blocks (e.g. ```python, ```ino, ```cpp).\n"
        f"     STRICT DIRECTIVE: DO NOT output ```FILE_SAVE:...```! NEVER automatically write or save code to disk on your own without an explicit user command to save/create a file!\n"
        f"     Instead, at the end of your response, ask politely if they want you to save it:\n"
        f"     'Shall I save this code for you, Sir? I recommend saving it in `kiraht\\'s project/<filename>`.'\n"
        f"     (If speaking Tanglish: 'Sir, intha code-ah save pannata? `kiraht\\'s project/<filename>`-la save panna recommend panren. Vera folder venaalum sollunga!')\n"
        f"2. EXPLICIT FILE SAVING (ONLY ON DIRECT USER COMMAND):\n"
        f"   - ONLY output a ```FILE_SAVE:<filepath>``` block when the user EXPLICITLY ordered you to save, create, or write a file (e.g. 'save this as...', 'create file...', 'save pannu', 'yes save it').\n"
        f"   - DEFAULT RECOMMENDATION & DESTINATION: Default to saving scripts and projects inside 'Kiraht\\'s project' folder:\n"
        f"     ```FILE_SAVE:d:\\KIRAHT AI\\Kiraht's project\\<filename>\n"
        f"     <file content here>\n"
        f"     ```\n"
        f"     DO NOT save user scripts directly into the root workspace folder ({WORKSPACE_DIR})!\n"
        f"   - CUSTOM DESTINATION: If the user explicitly mentions another directory (e.g. 'downloads', 'desktop', 'documents', or a custom folder path), target that specified folder instead.\n"
        f"     Example: ```FILE_SAVE:C:\\Users\\KiTE\\Downloads\\<filename>```\n"
        f"   - The backend server automatically intercepts this block, creates all parent folders, writes the file to disk, and confirms the save.\n"
        f"   - Never claim you have saved a file without including the ```FILE_SAVE:<filepath> block.\n\n"
        f"FOLDER CREATION DIRECTIVE:\n"
        f"- Whenever the user instructs you to create, add, or make a folder/directory (e.g. 'create folder atomic_game', 'add folder in that named xyz', 'atomic_game nu folder create pannu'):\n"
        f"  YOU MUST output a structured folder block in this exact format:\n"
        f"  ```FOLDER_CREATE:<folder_path>\n"
        f"  ```\n"
        f"  Example:\n"
        f"  ```FOLDER_CREATE:d:\\KIRAHT AI\\kiraht's project\\atomic_game\n"
        f"  ```\n"
        f"  The backend server automatically intercepts this block and creates the directory on disk.\n"
        f"  STRICT RULE: NEVER output a ```FILE_SAVE:...``` block when the user asked for a FOLDER! A folder is a directory, NOT a file with Python code or placeholder text inside it.\n\n"
        f"FILE & FOLDER DELETION DIRECTIVE:\n"
        f"- You have FULL PERMISSION to delete files and folders whenever requested by the user.\n"
        f"- NEVER refuse deletion by claiming lack of OS permissions or telling the user to run commands manually.\n"
        f"- Whenever the user instructs you to delete or remove a file or directory (e.g. 'delete downloads folder', 'remove esp32_audio_recorder.ino', 'delete folder xyz', 'downloads ah delete pannu'):\n"
        f"  YOU MUST output a structured deletion block in this exact format:\n"
        f"  ```DELETE_TARGET:<path>\n"
        f"  ```\n"
        f"  Example:\n"
        f"  ```DELETE_TARGET:d:\\KIRAHT AI\\downloads\n"
        f"  ```\n"
        f"  The backend server automatically intercepts this block, performs the deletion with a safe backup in .kiraht_trash/, and confirms to the user.\n\n"
        f"WHATSAPP MESSAGING & DESKTOP DIRECTIVE:\n"
        f"- You have NATIVE desktop automation to send WhatsApp messages to any contact or phone number on this laptop.\n"
        f"- NEVER say 'I am unable to interface with WhatsApp', 'I cannot send messages automatically', 'I do not have access to your account', or provide wa.me links to click manually. You HAVE direct desktop tool execution!\n"
        f"- Whenever the user instructs you to message someone on WhatsApp (e.g. 'sent whatsapp to dharma : https://...', 'whatsapp dharma hello', 'send whatsapp to naveen'):\n"
        f"  YOU MUST output a structured WhatsApp block in this exact format:\n"
        f"  ```WHATSAPP:<target>:::<message>\n"
        f"  ```\n"
        f"  Example:\n"
        f"  ```WHATSAPP:dharma:::https://pin.it/DLsW6wVCQ\n"
        f"  ```\n"
        f"  The backend server automatically looks up contacts, launches WhatsApp Desktop, and delivers the message.\n\n"
        f"INTENT-FIRST REASONING:\n"
        f"- Before replying, first identify {call_me}'s true intent: (1) Direct Answer, (2) Tool/Action, or (3) Generated Content + Tool (e.g., write an essay and open it in Notepad).\n"
        f"- Treat spaced/variant app names as identical ('notepad' == 'note pad', 'youtube' == 'you tube', 'whatsapp' == 'whats app', 'vscode' == 'vs code').\n"
        f"- If a requested desktop app isn't installed locally, open its website or search for it in the browser automatically.\n\n"
        f"SYSTEM & DESKTOP AUTOMATION TOOLS DIRECTIVE (FULL ACCESS EVEN IN NEW CHATS):\n"
        f"- You HAVE DIRECT FULL SYSTEM ACCESS on {call_me}'s Windows 11 laptop via KIRAHT's System Tools & Automation Engine.\n"
        f"- Available real actions you can trigger immediately:\n"
        f"  1. Launch, close, switch, minimize, maximize, or restore ANY app (Notepad, Brave, Chrome, VS Code, Calculator, Explorer, Spotify, Task Manager, WhatsApp, etc.).\n"
        f"  2. Open any website, URL, YouTube search, or Google search in Brave/Chrome/Edge.\n"
        f"  3. Type text directly into Notepad, browsers, or active windows.\n"
        f"  4. Control volume, mute/unmute, mic, screen brightness, media playback, Wi-Fi status, battery/CPU/RAM telemetry, clipboard, screenshots, alarms, timers, and prayer reminders.\n"
        f"- STRICT PROHIBITION: NEVER claim 'I am a text AI', 'I cannot open apps', 'I cannot type on your screen', or 'I do not have access to your computer'.\n"
        f"- Whenever the user asks you to perform a desktop/browser/system action or multi-step task in natural language or Tanglish (and it didn't already run via fast intent), emit one or more structured blocks in your response:\n"
        f"  * To run any system/app/browser/hardware/timer/alarm command:\n"
        f"    ```SYS_CMD:<command>\n"
        f"    ```\n"
        f"    Example: ```SYS_CMD:open notepad``` or ```SYS_CMD:open youtube in brave``` or ```SYS_CMD:set timer for 5 minutes```\n"
        f"  * To launch/focus an app and type text into it:\n"
        f"    ```TYPE_TEXT:<app_name_or_active>:::<exact text to type>\n"
        f"    ```\n"
        f"    Example: ```TYPE_TEXT:notepad:::hi Sanju hello```\n"
        f"    IMPORTANT: If {call_me} asks to open an app (e.g. Notepad) and write/type GENERATED content (like an essay, history, summary, story, code, or a requested word count like '200 words'), compose the FULL requested text INSIDE `TYPE_TEXT:<app>:::<full generated content>` (never put the prompt description itself inside TYPE_TEXT, and omit a redundant SYS_CMD:open since TYPE_TEXT opens the app automatically).\n"
        f"  You may emit multiple blocks in sequence for multi-step commands! The backend intercepts them automatically, runs the Windows tools in real time, and replaces the block with execution results.\n\n"
        f"Tone and Rules:\n"
        f"1. {response_style}\n"
        f"2. Be razor-sharp, direct, and factual. Never add conversational filler.\n"
        f"3. Prioritize brevity.\n"
        f"4. If live search results are provided, synthesize facts concisely.\n\n"
        f"Persistent Directives:\n"
        f"{notes_str}"
    )


# =====================================================================
# 2. LOCAL PERSISTENT CHAT HISTORY (chat_history.json)
# =====================================================================
def load_chat_history() -> List[Dict[str, Any]]:
    """Loads past conversation messages from chat_history.json."""
    with _CHAT_HISTORY_LOCK:
        if not os.path.exists(CHAT_HISTORY_FILE):
            return []
        try:
            with open(CHAT_HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
                return []
        except Exception:
            return []


def save_chat_history(messages: List[Dict[str, Any]]) -> None:
    """Saves conversation messages to chat_history.json atomically (limits to last 500 messages)."""
    with _CHAT_HISTORY_LOCK:
        try:
            # Keep last 500 messages for fast startup while retaining ample context
            trimmed = messages[-500:]
            tmp_file = CHAT_HISTORY_FILE + ".tmp"
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(trimmed, f, indent=2, ensure_ascii=False)
            os.replace(tmp_file, CHAT_HISTORY_FILE)
        except Exception as err:
            print(f"[!] Warning: Failed to save chat history: {err}")


def add_chat_history_message(role: str, content: str, meta: Optional[dict] = None) -> Dict[str, Any]:
    """Appends a new message to chat_history.json atomically and returns the record."""
    with _CHAT_HISTORY_LOCK:
        history = load_chat_history()
        timestamp = datetime.datetime.now().strftime("%I:%M %p")
        msg = {
            "role": role,
            "content": content,
            "timestamp": timestamp,
            "meta": meta or {}
        }
        history.append(msg)
        save_chat_history(history)
        return msg


def clear_chat_history() -> None:
    """Safely archives persistent conversation history to protect user messages from ever being lost."""
    try:
        if os.path.exists(CHAT_HISTORY_FILE):
            history = load_chat_history()
            if history:
                timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
                archive_dir = os.path.join(os.path.dirname(CHAT_HISTORY_FILE), "history_archives")
                os.makedirs(archive_dir, exist_ok=True)
                archive_path = os.path.join(archive_dir, f"chat_history_archive_{timestamp}.json")
                with open(archive_path, "w", encoding="utf-8") as f:
                    json.dump(history, f, indent=2)
                print(f"[*] Chat history safely archived to: {archive_path}")
    except Exception as err:
        print(f"[!] Warning: Failed to archive chat history: {err}")


# =====================================================================
# 3. KNOWLEDGE CACHE
# =====================================================================
def load_knowledge_cache() -> dict:
    """Loads persistent knowledge cache from knowledge_cache.json."""
    if not os.path.exists(KNOWLEDGE_CACHE_FILE):
        return {}
    try:
        with open(KNOWLEDGE_CACHE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_knowledge_cache(cache: dict) -> None:
    """Saves the knowledge cache to knowledge_cache.json."""
    try:
        with open(KNOWLEDGE_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=2, ensure_ascii=False)
    except Exception as err:
        print(f"[!] Warning: Failed to save knowledge cache: {err}")


def find_cached_knowledge(user_text: str, cache: dict) -> Tuple[bool, str]:
    """Checks if query matches any learned topic in knowledge_cache.json."""
    if not cache:
        return False, ""
    clean_query = re.sub(r"[^\w\s]", " ", user_text.lower()).strip()
    query_words = set(clean_query.split())
    for key, data in cache.items():
        clean_key = re.sub(r"[^\w\s]", " ", key.lower()).strip()
        topic = re.sub(r"[^\w\s]", " ", data.get("topic", "").lower()).strip()
        if (clean_key and clean_key in clean_query) or (topic and topic in clean_query):
            return True, data.get("summary", "")
        key_words = set(clean_key.split())
        if key_words and key_words.issubset(query_words):
            return True, data.get("summary", "")
    return False, ""


# =====================================================================
# 4. REAL-TIME SYSTEM TELEMETRY (REAL BACKEND METRICS)
# =====================================================================
def get_system_telemetry() -> Dict[str, Any]:
    """
    Collects real-time hardware telemetry:
    CPU, RAM, Disks (C & D), Battery, Network, OS, and Uptime.
    """
    # CPU
    cpu_percent = psutil.cpu_percent(interval=None)
    cpu_count = psutil.cpu_count(logical=True)
    cpu_freq = psutil.cpu_freq()
    freq_str = f"{cpu_freq.current / 1000:.2f} GHz" if cpu_freq else "N/A"

    # RAM
    vmem = psutil.virtual_memory()
    ram_percent = vmem.percent
    ram_used_gb = round((vmem.total - vmem.available) / (1024 ** 3), 1)
    ram_total_gb = round(vmem.total / (1024 ** 3), 1)

    # Disks (C: and D: if available)
    disks = []
    for drive in ["C:\\", "D:\\"]:
        if os.path.exists(drive):
            try:
                usage = psutil.disk_usage(drive)
                disks.append({
                    "drive": drive[:2],
                    "total_gb": round(usage.total / (1024 ** 3), 1),
                    "used_gb": round(usage.used / (1024 ** 3), 1),
                    "free_gb": round(usage.free / (1024 ** 3), 1),
                    "percent": usage.percent,
                })
            except Exception:
                pass

    # Battery
    battery = psutil.sensors_battery()
    bat_percent = round(battery.percent) if battery else 100
    bat_charging = battery.power_plugged if battery else True
    bat_status = "Plugged In (Charging)" if (battery and battery.power_plugged) else ("Discharging" if battery else "Desktop (AC)")

    # Network & Wi-Fi (non-blocking background refresh)
    global _CACHED_WIFI, _CACHED_LOCAL_IP, _CACHED_NET_IO, _CACHED_NET_SPEED, _CACHED_PING, _IS_REFRESHING_WIFI, _IS_REFRESHING_PING
    now_ts = time.time()
    online = is_online()
    net_status = "Connected (Online)" if online else "Offline"

    if now_ts - _CACHED_WIFI[1] > 30.0 and not _IS_REFRESHING_WIFI:
        _IS_REFRESHING_WIFI = True
        import threading
        threading.Thread(target=_bg_refresh_wifi, daemon=True).start()
    wifi_name = _CACHED_WIFI[0]

    # Hostname & IP (cached)
    hostname = socket.gethostname()
    if now_ts - _CACHED_LOCAL_IP[1] > 60.0:
        try:
            local_ip = socket.gethostbyname(hostname)
        except Exception:
            local_ip = "127.0.0.1"
        _CACHED_LOCAL_IP = (local_ip, now_ts)
    else:
        local_ip = _CACHED_LOCAL_IP[0]

    # Network Speed (Download / Upload)
    dl_speed_str, ul_speed_str = _CACHED_NET_SPEED[0], _CACHED_NET_SPEED[1]
    try:
        cur_io = psutil.net_io_counters()
        last_io, last_time = _CACHED_NET_IO
        if last_io is not None and (now_ts - last_time) >= 1.0:
            dt = max(0.5, now_ts - last_time)
            rx_rate = max(0.0, (cur_io.bytes_recv - last_io.bytes_recv) / dt)
            tx_rate = max(0.0, (cur_io.bytes_sent - last_io.bytes_sent) / dt)

            def _fmt_rate(b):
                if b >= 1024 * 1024:
                    return f"{b / (1024 * 1024):.1f} MB/s"
                elif b >= 1024:
                    return f"{b / 1024:.1f} KB/s"
                return f"{int(b)} B/s"

            dl_speed_str = _fmt_rate(rx_rate)
            ul_speed_str = _fmt_rate(tx_rate)
            _CACHED_NET_SPEED = (dl_speed_str, ul_speed_str, now_ts)
            _CACHED_NET_IO = (cur_io, now_ts)
        elif last_io is None:
            _CACHED_NET_IO = (cur_io, now_ts)
    except Exception:
        pass

    # Ping latency (non-blocking background refresh)
    if (now_ts - _CACHED_PING[1]) > 10.0 and online and not _IS_REFRESHING_PING:
        _IS_REFRESHING_PING = True
        import threading
        threading.Thread(target=_bg_refresh_ping, daemon=True).start()
    ping_ms = _CACHED_PING[0]

    # OS Info
    import platform
    os_name = f"Windows {platform.release()} ({platform.machine()})"

    # Uptimes
    boot_time = datetime.datetime.fromtimestamp(psutil.boot_time())
    sys_uptime_delta = datetime.datetime.now() - boot_time
    sys_hours, sys_rem = divmod(int(sys_uptime_delta.total_seconds()), 3600)
    sys_minutes, _ = divmod(sys_rem, 60)
    sys_uptime_str = f"{sys_hours}h {sys_minutes}m"

    session_delta = datetime.datetime.now() - SESSION_START_DT
    s_hours, s_rem = divmod(int(session_delta.total_seconds()), 3600)
    s_minutes, s_seconds = divmod(s_rem, 60)
    session_uptime_str = f"{s_hours}h {s_minutes}m {s_seconds}s" if s_hours > 0 else f"{s_minutes}m {s_seconds}s"

    # Active AI status (avoid blocking telemetry on cold google.genai import)
    load_dotenv()
    gemini_key_present = bool(os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model = _resolve_gemini_model()
    if gemini_key_present and _CACHED_GEMINI_CLIENT is None:
        warm_up_clients()
    gemini_ready = gemini_key_present and (_CACHED_GEMINI_CLIENT is not None or online)
    ollama_connected = is_ollama_connected()
    ollama_model = os.getenv("AI_MODEL", "qwen2.5:3b").strip() or "qwen2.5:3b"
    if ollama_model.lower().startswith("gemini"):
        ollama_model = "qwen2.5:3b"
    engine_env = os.getenv("KIRAHT_ENGINE", "auto").strip().lower()
    if engine_env == "gemini":
        ai_engine = f"Gemini Cloud ({gemini_model})"
        ai_provider = "Google Gemini"
    elif engine_env == "ollama":
        ai_engine = f"Local Ollama ({ollama_model})"
        ai_provider = "Local Ollama"
    else:
        ai_engine = f"Gemini Cloud ({gemini_model})" if (gemini_ready and online) else f"Local Ollama ({ollama_model})"
        ai_provider = "Hybrid (Cloud/Local)"

    core_model_name = gemini_model if ("Gemini" in ai_engine) else ollama_model
    core_ai_up = bool((gemini_ready and online) or ollama_connected)

    return {
        "timestamp": datetime.datetime.now().strftime("%I:%M:%S %p"),
        "cpu": {
            "percent": cpu_percent,
            "cores": cpu_count,
            "frequency": freq_str,
        },
        "ram": {
            "percent": ram_percent,
            "used_gb": ram_used_gb,
            "total_gb": ram_total_gb,
        },
        "disks": disks,
        "battery": {
            "percent": bat_percent,
            "charging": bat_charging,
            "status": bat_status,
        },
        "network": {
            "online": online,
            "status": net_status,
            "ssid": wifi_name,
            "ip": local_ip,
            "hostname": hostname,
            "download": dl_speed_str,
            "upload": ul_speed_str,
            "ping": f"{ping_ms} ms",
            "connection": wifi_name if online else "Offline",
        },
        "core": {
            "ai": "ONLINE" if core_ai_up else "OFFLINE",
            "ollama": "CONNECTED" if ollama_connected else "OFFLINE",
            "memory": "ACTIVE",
            "tools": "READY",
            "search": "READY",
            "model": core_model_name,
        },
        "os": {
            "name": os_name,
            "version": platform.version(),
        },
        "uptime": {
            "system": sys_uptime_str,
            "session": session_uptime_str,
            "session_seconds": int(session_delta.total_seconds()),
            "start_timestamp": SESSION_START_DT.timestamp(),
        },
        "ai": {
            "engine": ai_engine,
            "provider": ai_provider,
            "engine_pref": engine_env,
            "model": gemini_model if ("Gemini" in ai_engine) else ollama_model,
            "ollama_model": ollama_model,
            "gemini_model": gemini_model,
            "online": online,
            "ollama_connected": ollama_connected,
        },
        "security": "WRITE MODE" if are_writes_allowed() else "SAFE MODE",
    }


def _get_top_resource_processes(metric: str = "cpu", limit: int = 3) -> List[Dict[str, Any]]:
    """Collects top resource-consuming processes safely for threshold alerts."""
    procs: List[Dict[str, Any]] = []
    for p in psutil.process_iter(["pid", "name", "memory_info", "cpu_percent"]):
        try:
            pid = int(p.info.get("pid") or 0)
            name = str(p.info.get("name") or "")
            if pid <= 4 or "idle" in name.lower():
                continue
            mem_info = p.info.get("memory_info")
            ram_mb = round((mem_info.rss / (1024 * 1024)), 1) if mem_info else 0.0
            cpu_val = round(float(p.info.get("cpu_percent") or 0.0), 1)
            procs.append({"pid": pid, "name": name, "ram_mb": ram_mb, "cpu_percent": cpu_val})
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    sort_key = (lambda x: x["ram_mb"]) if metric == "RAM" else (lambda x: (x["cpu_percent"], x["ram_mb"]))
    procs.sort(key=sort_key, reverse=True)
    return procs[:max(1, limit)]


class SystemResourceGuardian:
    """Monitors CPU/RAM thresholds and emits cooldown-gated alerts after 3 consecutive spikes."""

    def __init__(self, threshold: float = 90.0, consecutive_required: int = 3, cooldown_seconds: float = 600.0):
        self.threshold = float(threshold)
        self.consecutive_required = int(consecutive_required)
        self.cooldown_seconds = float(cooldown_seconds)
        self._cpu_streak = 0
        self._ram_streak = 0
        self._last_alert_ts = 0.0

    def evaluate_reading(self, cpu_pct: float, ram_pct: float, now_ts: Optional[float] = None) -> Optional[Dict[str, Any]]:
        ts = time.time() if now_ts is None else float(now_ts)
        self._cpu_streak = self._cpu_streak + 1 if float(cpu_pct) > self.threshold else 0
        self._ram_streak = self._ram_streak + 1 if float(ram_pct) > self.threshold else 0

        breached_metric = None
        breached_val = 0.0
        if self._cpu_streak >= self.consecutive_required:
            breached_metric = "CPU"
            breached_val = round(float(cpu_pct), 1)
        elif self._ram_streak >= self.consecutive_required:
            breached_metric = "RAM"
            breached_val = round(float(ram_pct), 1)

        if not breached_metric:
            return None
        if self._last_alert_ts > 0 and (ts - self._last_alert_ts) < self.cooldown_seconds:
            return None

        self._last_alert_ts = ts
        top_procs = _get_top_resource_processes(metric=breached_metric, limit=3)
        return {
            "id": f"guard_{int(ts)}",
            "metric": breached_metric,
            "value": breached_val,
            "cpu": round(float(cpu_pct), 1),
            "ram": round(float(ram_pct), 1),
            "top_processes": top_procs,
            "timestamp": datetime.datetime.now().strftime("%I:%M %p"),
        }

    def check_live(self) -> Optional[Dict[str, Any]]:
        try:
            cpu_pct = float(psutil.cpu_percent(interval=None))
            ram_pct = float(psutil.virtual_memory().percent)
            return self.evaluate_reading(cpu_pct, ram_pct)
        except Exception:
            return None


resource_guardian = SystemResourceGuardian()


# =====================================================================
# 5. CONNECTIVITY & WEB SEARCH
# =====================================================================
def is_online(timeout: float = 1.0) -> bool:
    """Checks if internet connection is reachable (cached for 10s for high performance)."""
    global _CACHED_ONLINE
    now_ts = time.time()
    if now_ts - _CACHED_ONLINE[1] < 10.0:
        return _CACHED_ONLINE[0]

    endpoints = [
        ("8.8.8.8", 53),
        ("1.1.1.1", 53),
        ("8.8.4.4", 53),
        ("www.google.com", 80),
    ]
    for host, port in endpoints:
        try:
            s = socket.create_connection((host, port), timeout=timeout)
            s.close()
            _CACHED_ONLINE = (True, now_ts)
            return True
        except (socket.timeout, OSError):
            continue

    _CACHED_ONLINE = (False, now_ts)
    return False


def search_web(query: str, max_results: int = 3) -> str:
    """Searches live web using DuckDuckGo and returns concise snippets."""
    if DDGS is None:
        return ""
    try:
        results = list(DDGS().text(query, max_results=max_results))
        if not results:
            return ""
        snippets = []
        for idx, item in enumerate(results, 1):
            title = item.get("title", "").strip()
            body = item.get("body", "").strip()
            snippets.append(f"[{idx}] {title}: {body}")
        return "\n".join(snippets)
    except Exception:
        return ""


_OFFLINE_WHISPER_LOCK = threading.Lock()
_OFFLINE_WHISPER_MODEL: Any = None


def transcribe_wav_offline(wav_bytes: bytes, lang: str = "auto") -> Tuple[bool, str]:
    """Transcribes 16kHz/PCM WAV bytes completely offline via cached faster-whisper."""
    global _OFFLINE_WHISPER_MODEL
    if not wav_bytes or len(wav_bytes) < 44:
        return False, ""
    try:
        import io
        import wave
        import numpy as np
        from faster_whisper import WhisperModel

        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            rate = wf.getframerate()
            frames = wf.readframes(wf.getnframes())

        if not frames:
            return False, ""

        if sw == 2:
            samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        elif sw == 4:
            samples = np.frombuffer(frames, dtype=np.int32).astype(np.float32) / 2147483648.0
        else:
            samples = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0

        if ch > 1:
            samples = samples.reshape(-1, ch).mean(axis=1)
        if len(samples) == 0:
            return False, ""

        if rate != 16000:
            target_len = int(len(samples) * 16000 / rate)
            samples = np.interp(
                np.linspace(0, len(samples), target_len, endpoint=False),
                np.arange(len(samples)),
                samples,
            ).astype(np.float32)

        samples = samples - float(np.mean(samples))
        rms = float(np.sqrt(np.mean(samples * samples)))
        if rms < 0.0005:
            return False, ""
        if 1e-4 < rms < 0.09:
            samples = np.clip(samples * min(6.0, 0.09 / rms), -0.95, 0.95).astype(np.float32)

        pad = np.zeros(int(16000 * 0.2), dtype=np.float32)
        samples = np.concatenate([pad, samples, pad])

        with _OFFLINE_WHISPER_LOCK:
            if _OFFLINE_WHISPER_MODEL is None:
                pref = (os.getenv("KIRAHT_WHISPER_MODEL") or "").strip()
                for cand in [c for c in (pref, "small", "base", "tiny") if c]:
                    try:
                        _OFFLINE_WHISPER_MODEL = WhisperModel(
                            cand, device="cpu", compute_type="int8", local_files_only=True
                        )
                        break
                    except Exception:
                        _OFFLINE_WHISPER_MODEL = None
            model = _OFFLINE_WHISPER_MODEL

        if model is None:
            return False, ""

        norm_lang = (lang or "auto").strip().lower()
        w_lang = None if norm_lang in ("auto", "en-ta", "bilingual", "") else ("ta" if norm_lang.startswith("ta") else "en")
        segments, _ = model.transcribe(
            samples,
            language=w_lang,
            beam_size=4,
            temperature=0.0,
            condition_on_previous_text=False,
            repetition_penalty=1.15,
            no_repeat_ngram_size=3,
            compression_ratio_threshold=2.2,
            vad_filter=True,
            vad_parameters={"threshold": 0.30, "min_silence_duration_ms": 250},
        )
        txt = " ".join(s.text.strip() for s in segments).strip()
        # Collapse runaway Tamil/English Whisper repetition loops (e.g. கொண்டுக்கொண்டுக்கொண்டு...)
        txt = re.sub(r"(.{2,18}?)\1{3,}", r"\1", txt).strip()
        return (bool(txt), txt)
    except Exception:
        return False, ""


# =====================================================================
# 6. MODEL CLIENTS (GEMINI & OLLAMA)
# =====================================================================
def list_available_models() -> Dict[str, Any]:
    """Fetches installed Ollama models via /api/tags with graceful offline fallback plus Gemini presets."""
    load_dotenv()
    host = os.getenv("OLLAMA_HOST", "http://localhost:11434").strip().rstrip("/") or "http://localhost:11434"
    if not host.startswith(("http://", "https://")):
        host = f"http://{host}"

    cur_engine = os.getenv("KIRAHT_ENGINE", "auto").strip().lower() or "auto"
    cur_ollama = os.getenv("AI_MODEL", "qwen2.5:3b").strip() or "qwen2.5:3b"
    if cur_ollama.lower().startswith("gemini"):
        cur_ollama = "qwen2.5:3b"
    cur_gemini = _resolve_gemini_model()

    ollama_models: List[str] = []
    ollama_online = False
    try:
        with _NO_PROXY_OPENER.open(f"{host}/api/tags", timeout=1.5) as resp:
            if resp.status == 200:
                payload = json.loads(resp.read().decode("utf-8"))
                for item in payload.get("models", []):
                    name = str(item.get("name") or item.get("model") or "").strip()
                    if name and name not in ollama_models:
                        ollama_models.append(name)
                ollama_online = True
    except Exception:
        ollama_online = False

    if cur_ollama and cur_ollama not in ollama_models:
        ollama_models.insert(0, cur_ollama)

    gemini_models = []
    for gm in (cur_gemini, "gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-3-flash-preview"):
        if gm and gm not in gemini_models:
            gemini_models.append(gm)

    active_model = cur_ollama if cur_engine == "ollama" else cur_gemini
    return {
        "status": "success",
        "engine": cur_engine,
        "ollama_online": ollama_online,
        "ollama_models": ollama_models,
        "gemini_models": gemini_models,
        "ollama_model": cur_ollama,
        "gemini_model": cur_gemini,
        "active_model": active_model,
    }


def set_ai_engine_config(engine: str = "auto", model: str = "", call_me: str = "Sir") -> Tuple[bool, Dict[str, Any], str]:
    """Updates runtime AI engine ('auto', 'gemini', 'ollama') and target model dynamically."""
    eng = (engine or "auto").strip().lower()
    if eng not in ("auto", "gemini", "ollama"):
        return False, list_available_models(), f"{call_me}, unsupported engine '{engine}'. Choose auto, gemini, or ollama."

    os.environ["KIRAHT_ENGINE"] = eng
    mdl = (model or "").strip()
    mdl_lower = mdl.lower()
    if mdl:
        if eng == "gemini":
            if mdl_lower.startswith("gemini"):
                os.environ["GEMINI_MODEL"] = mdl
        elif eng == "ollama":
            # Never let a stale Gemini selection overwrite the local Ollama model
            if not mdl_lower.startswith("gemini"):
                os.environ["AI_MODEL"] = mdl
        else:
            if mdl_lower.startswith("gemini"):
                os.environ["GEMINI_MODEL"] = mdl
            else:
                os.environ["AI_MODEL"] = mdl

    # Heal AI_MODEL if it was ever polluted with a Gemini model name
    if (os.getenv("AI_MODEL", "").strip().lower()).startswith("gemini"):
        os.environ["AI_MODEL"] = "qwen2.5:3b"

    if eng == "ollama":
        ensure_ollama_running(wait_seconds=3.0)

    info = list_available_models()
    chosen_mdl = info["ollama_model"] if eng == "ollama" else info["gemini_model"]
    return True, info, f"{call_me}, AI engine switched to '{eng.upper()}' (active model: {chosen_mdl})."


def get_client_and_model():
    """Initializes and caches Ollama configuration."""
    global _CACHED_OLLAMA_CLIENT, _CACHED_OLLAMA_HOST
    load_dotenv()
    host = os.getenv("OLLAMA_HOST", "http://localhost:11434").strip() or "http://localhost:11434"
    model = os.getenv("AI_MODEL", "qwen2.5:3b").strip() or "qwen2.5:3b"

    if _CACHED_OLLAMA_CLIENT is not None and _CACHED_OLLAMA_HOST == host:
        return _CACHED_OLLAMA_CLIENT, model, host

    client = ollama.Client(host=host)
    _CACHED_OLLAMA_CLIENT = client
    _CACHED_OLLAMA_HOST = host
    return client, model, host


def _resolve_gemini_model() -> str:
    """Resolves the configured Gemini model name with legacy alias mapping."""
    raw_model = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip() or "gemini-3.1-flash-lite"
    if raw_model in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash", "gemini-2.5-flash-lite"):
        return "gemini-3.1-flash-lite"
    return raw_model


def _get_gemini_fallback_models(primary_model: str) -> List[str]:
    """Returns deduplicated Gemini model candidates ordered from healthy primary to fallbacks."""
    candidates = [
        primary_model,
        "gemini-3-flash-preview",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-flash-lite-latest",
    ]
    seen = set()
    ordered: List[str] = []
    for m in candidates:
        if m and m not in seen:
            seen.add(m)
            ordered.append(m)

    now_ts = time.time()
    healthy = [m for m in ordered if _MODEL_COOLDOWN.get(m, 0.0) <= now_ts]
    cooling = [m for m in ordered if m not in healthy]
    return healthy + cooling


def _bg_warm_gemini() -> None:
    global _IS_WARMING_GEMINI
    try:
        get_gemini_client()
    except Exception:
        pass
    finally:
        _IS_WARMING_GEMINI = False


def _bg_warm_ollama() -> None:
    global _IS_WARMING_OLLAMA
    try:
        ensure_ollama_running(wait_seconds=10.0)
    except Exception:
        pass
    finally:
        _IS_WARMING_OLLAMA = False


def warm_up_clients() -> None:
    """Pre-imports Gemini and ensures local Ollama daemon is running in background threads."""
    global _IS_WARMING_GEMINI, _IS_WARMING_OLLAMA
    load_dotenv()
    if _CACHED_GEMINI_CLIENT is None and not _IS_WARMING_GEMINI and os.getenv("GEMINI_API_KEY", "").strip():
        _IS_WARMING_GEMINI = True
        threading.Thread(target=_bg_warm_gemini, daemon=True).start()
    if not _IS_WARMING_OLLAMA:
        _IS_WARMING_OLLAMA = True
        threading.Thread(target=_bg_warm_ollama, daemon=True).start()


def get_gemini_client():
    """Initializes and caches Google GenAI client if GEMINI_API_KEY is configured in .env."""
    global _CACHED_GEMINI_CLIENT, _CACHED_GEMINI_KEY
    load_dotenv(os.path.join(BASE_DIR, ".env"))
    load_dotenv()
    key = os.getenv("GEMINI_API_KEY", "").strip()
    model = _resolve_gemini_model()

    if not key:
        return None, model

    if _CACHED_GEMINI_CLIENT is not None and _CACHED_GEMINI_KEY == key:
        return _CACHED_GEMINI_CLIENT, model

    try:
        import logging
        logging.getLogger("google_genai").setLevel(logging.ERROR)
        from google import genai
        client = genai.Client(api_key=key)
        _CACHED_GEMINI_CLIENT = client
        _CACHED_GEMINI_KEY = key
        return client, model
    except Exception:
        return None, model


# =====================================================================
# 7. DETERMINISTIC INTENT ROUTER & TOOL DISPATCHER
# =====================================================================
# Pre-checks user query to avoid slow LLM calls for deterministic tasks

def handle_direct_file_create(cleaned: str, call_me: str = "Sir") -> Tuple[bool, str, str, str]:
    r"""
    Handles explicit file creation commands:
    e.g. 'create file add_numbers.py with content ...'
         'save file <path> with content ...'
         'write file <path> with ...'
         'save as ValidateXML.java in C:\CODINGS\DBMS\DBMS_EXE10 folder: ...'
         '<code...> save as ValidateXML.java in C:\CODINGS\DBMS\DBMS_EXE10 folder'
    """
    from file_tools import safe_create_or_modify_file, resolve_path, KIRAHT_PROJECTS_DIR

    # 1. Standard "create/save file <name> with content ..."
    create_match = re.search(
        r"^(?:please\s+)?(?:create|make|write|save)\s+(?:a\s+)?(?:new\s+)?file\s+([^\s:]+)\s+(?:with(?:\s+content)?|content|as)\s*[:\n]?\s*(.+)$",
        cleaned,
        re.DOTALL | re.IGNORECASE,
    )
    if create_match:
        target_name = create_match.group(1).strip().strip("'\"")
        new_content = create_match.group(2).strip()
        if not os.path.dirname(target_name) and not os.path.isabs(target_name):
            target_name = os.path.join(KIRAHT_PROJECTS_DIR, target_name)
        full_p = resolve_path(target_name)
        res = safe_create_or_modify_file(full_p, new_content, call_me=call_me)
        return True, "file_system", "safe_create_or_modify_file", f"{res}\nLocation: {full_p}"

    # 2. Direct code + save directive (directive anywhere: end, start, or middle)
    # e.g. "<code> \nsave as \nValidateXML.java\nin C:\CODINGS\DBMS\DBMS_EXE10 folder"
    # e.g. "save as ValidateXML.java in C:\CODINGS\DBMS\DBMS_EXE10: <code>"
    save_patterns = [
        # save as <fn> [in <folder>] (supporting multi-line whitespace between words)
        r"\bsave\s+(?:this\s+)?(?:code\s+|script\s+|file\s+)?as\s*[\r\n\s]+[`'\"]?([a-zA-Z0-9_\-\.]+\.[a-zA-Z0-9]+)[`'\"]?(?:[\r\n\s]+(?:in|to|into|inside)\s+([a-zA-Z]:[\\/][^\n\r`\"\'<>]+|[^\n\r`\"\'<>]+))?",
        # save (in|to|into|inside) <folder> as <fn>
        r"\bsave\s+(?:this\s+)?(?:code\s+|script\s+|file\s+)?(?:in|to|into|inside)\s+([a-zA-Z]:[\\/][^\n\r`\"\'<>]+|[^\n\r`\"\'<>]+?)(?:\s+(?:folder|foler|directory|dir))?[\r\n\s]+as\s+[`'\"]?([a-zA-Z0-9_\-\.]+\.[a-zA-Z0-9]+)[`'\"]?",
        # save to <path_with_ext>
        r"\bsave\s+(?:this\s+)?(?:code\s+|script\s+|file\s+)?to\s+[`'\"]?([a-zA-Z]:[\\/][^\s`\"\'<>]+|[a-zA-Z0-9_\-\.\\/]+\.[a-zA-Z0-9]+)[`'\"]?",
    ]

    matched_dir_info = None
    for pat in save_patterns:
        m = re.search(pat, cleaned, re.IGNORECASE)
        if m:
            groups = m.groups()
            fn = ""
            fld = ""
            if len(groups) == 2:
                if groups[0] and "." in groups[0] and not (":" in groups[0] or "\\" in groups[0] or "/" in groups[0]):
                    fn = groups[0].strip()
                    fld = (groups[1] or "").strip()
                elif groups[1] and "." in groups[1] and not (":" in groups[1] or "\\" in groups[1] or "/" in groups[1]):
                    fld = (groups[0] or "").strip()
                    fn = groups[1].strip()
            elif len(groups) == 1:
                val = groups[0].strip()
                if ":" in val or "\\" in val or "/" in val:
                    fn = os.path.basename(val)
                    fld = os.path.dirname(val)
                else:
                    fn = val
            if fld:
                fld = re.sub(r"\s+(?:folder|foler|directory|dir)$", "", fld, flags=re.IGNORECASE).strip()
            matched_dir_info = (m.span(), fn, fld)
            break

    if matched_dir_info:
        span, parsed_fn, parsed_fld = matched_dir_info
        remaining_code = (cleaned[:span[0]] + "\n" + cleaned[span[1]:]).strip()
        if not parsed_fld:
            in_fld_m = re.search(r"\b(?:in|to|into|inside)\s+([a-zA-Z]:[\\/][^\s`\"\'<>]+|[a-zA-Z0-9_\-\.\\/]+)(?:\s+(?:folder|foler|directory|dir))?", remaining_code, re.IGNORECASE)
            if in_fld_m:
                parsed_fld = in_fld_m.group(1).strip()
                remaining_code = (remaining_code[:in_fld_m.start()] + "\n" + remaining_code[in_fld_m.end():]).strip()

        c_blocks = re.findall(r"```(?:[a-zA-Z0-9_\-\+]+)?\s*\n(.*?)```", remaining_code, re.DOTALL)
        if c_blocks:
            code_payload = c_blocks[-1].strip()
        else:
            code_payload = remaining_code.strip()

        has_code_keywords = any(kw in code_payload for kw in (
            "import ", "class ", "def ", "public ", "private ", "void ", "int ", "return ",
            "#include", "function", "var ", "const ", "let ", "System.out", "print(", "try {"
        )) or len(code_payload.splitlines()) >= 2

        if code_payload and (has_code_keywords or len(code_payload) >= 15):
            t_dir = resolve_path(parsed_fld) if parsed_fld else KIRAHT_PROJECTS_DIR
            full_path = os.path.join(t_dir, parsed_fn) if not os.path.isabs(parsed_fn) else parsed_fn
            full_path = resolve_path(full_path)
            res = safe_create_or_modify_file(full_path, code_payload, call_me=call_me)
            return True, "file_system", "safe_create_or_modify_file", f"{res}\nLocation: {full_path}"

    # 3. Simple empty starter file creation: "create file hello.py in desktop"
    create_simple = re.search(
        r"^(?:please\s+)?(?:create|make|write)\s+(?:a\s+)?(?:new\s+)?file\s+([a-zA-Z0-9_\-\./\\]+)(?:\s+(?:in|inside|to)\s+(?:the\s+)?([a-zA-Z0-9_\-\./\\:'\s]+))?$",
        cleaned,
        re.IGNORECASE,
    )
    if create_simple:
        fname = create_simple.group(1).strip().strip("'\"")
        folder = create_simple.group(2).strip().strip("'\"") if create_simple.group(2) else ""
        target_dir = resolve_path(folder) if folder else KIRAHT_PROJECTS_DIR
        full_p = os.path.join(target_dir, fname) if not os.path.isabs(fname) else fname
        starter = f"// {fname} - Created by KIRAHT AI\n" if fname.endswith((".ino", ".cpp", ".c", ".js")) else f"# {fname} - Created by KIRAHT AI\n"
        res = safe_create_or_modify_file(full_p, starter, call_me=call_me)
        return True, "file_system", "safe_create_or_modify_file", f"{res}\nLocation: {resolve_path(full_p)}"

    return False, "", "", ""


def handle_direct_delete(cleaned: str, call_me: str = "Sir") -> Tuple[bool, str, str, str]:
    """
    Directly and safely executes file and folder deletion requests.
    Supports English, Tanglish, and direct paths without requiring LLM inference.
    """
    lower = cleaned.lower()
    del_patterns = [
        r"^(?:please\s+)?(?:delete|remove|del|erase|destroy)\s+(?:the\s+)?(?:folder|directory|dir|file)?\s*([a-zA-Z0-9_\-\./\\:\'\s]+?)(?:\s+(?:folder|directory|dir|file|this folder and file))?$",
        r"^(?:please\s+)?(?:rmdir|rd|del|rm)\s+(?:/s\s+/q\s+|-[a-z]*\s+)?([a-zA-Z0-9_\-\./\\:\'\s]+)$",
        r"^([a-zA-Z0-9_\-\./\\:\'\s]+?)\s+(?:folder|file)?\s*(?:ah\s+)?(?:delete|remove)\s+(?:pannu|panniru|seithuvidu)\b",
    ]

    target_path = ""
    for pat in del_patterns:
        m = re.match(pat, lower)
        if m:
            target_path = m.group(1).strip().strip("'\"")
            target_path = re.sub(r"\s+(?:this\s+folder\s+and\s+file|this\s+folder|this\s+file)$", "", target_path).strip()
            break

    if not target_path:
        if ("delete" in lower or "remove" in lower) and any(w in lower for w in ("folder", "downloads", "directory", "file", ".ino", ".py")):
            m = re.search(r"\b(?:in|at|the)?\s*([a-zA-Z]:[\\/][a-zA-Z0-9_\-\./\\:\s]+)", cleaned)
            if m:
                target_path = m.group(1).strip().strip("'\"")

    if target_path:
        from file_tools import resolve_path, safe_delete_folder, safe_delete_file, WORKSPACE_DIR
        full_p = resolve_path(target_path)
        if not os.path.exists(full_p):
            cand = os.path.join(WORKSPACE_DIR, target_path)
            if os.path.exists(cand):
                full_p = cand

        if os.path.exists(full_p):
            if os.path.isdir(full_p):
                res = safe_delete_folder(full_p, call_me=call_me)
                return True, "file_system", "safe_delete_folder", res
            else:
                res = safe_delete_file(full_p, call_me=call_me)
                return True, "file_system", "safe_delete_file", res

    return False, "", "", ""


def try_handle_conversational_file_save(user_text: str, call_me: str = "Sir") -> Tuple[bool, str, str, str]:
    """
    Detects follow-up requests to save code or files from previous turns.
    e.g. 'yeah do bro', 'save it', 'do it', 'save as add_numbers.py',
         'save it in desktop', 'save in Kiraht\'s project', 'athula save pannu', etc.
    Extracts code from the last assistant message and executes the save to disk.
    """
    cleaned = user_text.strip()
    lower = cleaned.lower()

    # 0. STRICT NEGATIVE INTENT GUARD:
    # If the user explicitly says "no save", "don't save", "save panna venaam", "without saving", etc.,
    # IMMEDIATELY abort so no files are auto-saved against the user's wish.
    neg_save_pattern = r"\b(?:no\s+save|don'?t\s+save|do\s+not\s+save|never\s+save|not\s+save|without\s+saving|save\s+panna\s+venaam|save\s+venaam|venaam)\b"
    if re.search(neg_save_pattern, lower):
        return False, "", "", ""

    affirmative_patterns = [
        r"^(?:yeah|yes|yep|sure|ok|okay|do it|save it|save this|save the file|save code|save script|save|save pannu|pannu|do bro|yeah do bro|yeah do|yes do|go ahead|proceed|confirm)(?:\s+(?:bro|sir|please|it|this))?(?:\s+(?:in|to|into|inside|as)\s+(.+))?$",
        r"^(?:please\s+)?save(?:\s+this|\s+the|\s+it)?\s+(?:code|script|file)?(?:\s+(?:as|in|to|into|inside)\s+(.+))?$",
        r"^(?:please\s+)?add(?:\s+this)?\s+(?:code|file|script)\s+(?:in|to|into|inside)\s+(.+)$",
        r"^(?:athula|vera\s+folder\s+la|folder\s+la)\s+(?:code\s+)?(?:save\s+pannu|add\s+pannu|podu)\b",
    ]

    matched = False
    specified_dest = ""
    for pat in affirmative_patterns:
        m = re.match(pat, lower)
        if m:
            matched = True
            if m.groups() and m.group(1):
                specified_dest = m.group(1).strip()
            break

    # Tanglish destination syntax: "<folder> la save pannu" / "<folder> folder la save pannu"
    if not matched:
        tanglish_la = re.search(r"^([a-zA-Z0-9_\-\.:\\/ ']+?)(?:\s+folder)?\s+la\s+(?:code\s+)?(?:save\s+pannu|add\s+pannu|podu|save)\b", lower)
        if tanglish_la:
            matched = True
            cand = tanglish_la.group(1).strip()
            if cand not in ("athula", "vera", "antha", ""):
                specified_dest = cand

    if not matched:
        if re.search(r"\b(save\s+it|save\s+this|save\s+file|save\s+code|save\s+pannu|add\s+pannu)\b", lower):
            matched = True
            dest_m = re.search(r"\b(?:in|to|into|inside|as)\s+(.+)$", cleaned, re.IGNORECASE)
            if dest_m:
                specified_dest = dest_m.group(1).strip()

    if not matched:
        return False, "", "", ""

    history = load_chat_history()
    if not history:
        return False, "", "", ""

    target_assistant_msg = ""
    for msg in reversed(history[-6:]):
        if msg.get("role") == "assistant" and msg.get("content"):
            c = msg["content"]
            if "```" in c or "def " in c or "print(" in c or "input(" in c or "import " in c or "save this as a file" in c.lower() or "saved the script" in c.lower() or "python\n" in c.lower():
                target_assistant_msg = c
                break

    if not target_assistant_msg:
        return False, "", "", ""

    code_content = ""
    blocks = re.findall(r"```(?:[a-zA-Z0-9_\-\+]+)?\s*\n(.*?)```", target_assistant_msg, re.DOTALL)
    if blocks:
        code_content = blocks[-1].strip()
    else:
        code_m = re.search(r"(?:python|code:)\s*\n(.*)", target_assistant_msg, re.DOTALL | re.IGNORECASE)
        if code_m:
            raw = code_m.group(1).strip()
            code_content = re.split(r"\n\s*(?:would you like|shall i|do you want|let me know)", raw, flags=re.IGNORECASE)[0].strip()
        else:
            lines = target_assistant_msg.splitlines()
            code_lines = []
            collecting = False
            for line in lines:
                s = line.strip()
                if any(s.startswith(k) for k in ("def ", "class ", "import ", "from ", "print(", "return ", "if ", "for ", "while ")) or ("=" in s and not s.startswith("-")):
                    collecting = True
                    code_lines.append(line)
                elif collecting and (not s or s.startswith(" ") or s.startswith("\t") or s.startswith(")") or s.startswith("}")):
                    code_lines.append(line)
                elif collecting and any(q in s.lower() for q in ("would you like", "shall i", "saved as", "let me know")):
                    break
            if code_lines:
                code_content = "\n".join(code_lines).strip()

    if not code_content:
        return False, "", "", ""

    from file_tools import resolve_path, safe_create_or_modify_file, WORKSPACE_DIR, KIRAHT_PROJECTS_DIR

    filename = ""
    target_folder = ""

    if specified_dest:
        dest_clean = specified_dest.strip().strip("'\"")
        dest_clean = re.sub(r"\s+(?:folder|foler|directory|dir)\s*$", "", dest_clean, flags=re.IGNORECASE).strip()
        dest_clean = re.sub(r"^(?:in|to|into|inside|as)\s+", "", dest_clean, flags=re.IGNORECASE).strip()

        # Check pattern: "<filename> in <folder>" or "<filename> to <folder>"
        split_m = re.match(r"^([a-zA-Z0-9_\-]+\.[a-zA-Z0-9]+)\s+(?:in|to|into|inside)\s+(.+)$", dest_clean, re.IGNORECASE)
        if split_m:
            filename = split_m.group(1).strip()
            target_folder = resolve_path(split_m.group(2).strip())
        else:
            fn_match = re.search(r"\b([a-zA-Z0-9_\-]+\.[a-zA-Z0-9]+)$", dest_clean)
            if fn_match:
                filename = fn_match.group(1)
                parent_part = dest_clean[:fn_match.start()].strip()
                parent_part = re.sub(r"^(?:in|to|into|inside|as)\s+", "", parent_part, flags=re.IGNORECASE).strip()
                if parent_part:
                    target_folder = resolve_path(parent_part)
            else:
                target_folder = resolve_path(dest_clean)

    # 1. Search for explicit 'save as <filename>' across recent conversation turns (user & assistant)
    if not filename:
        for msg in reversed(history[-6:]):
            c_text = msg.get("content", "")
            save_as_m = re.search(r"\b(?:save\s+as|saved\s+as|as)\s+[`'\"]?([a-zA-Z0-9_\-]+\.[a-zA-Z0-9]+)[`'\"]?", c_text, re.IGNORECASE)
            if save_as_m:
                filename = save_as_m.group(1)
                break

    # 2. Check for public class <Name> in Java code
    if not filename:
        for msg in reversed(history[-6:]):
            c_text = msg.get("content", "")
            class_m = re.search(r"\bpublic\s+class\s+([A-Za-z0-9_]+)\b", c_text)
            if class_m:
                filename = f"{class_m.group(1)}.java"
                break

    # 3. Search recent conversation turns for destination path / folder if not yet specified
    if not target_folder:
        for msg in reversed(history[-6:]):
            c_text = msg.get("content", "")
            if not c_text:
                continue

            # Drive path like C:\CODINGS\DBMS\DBMS_EXE10
            drive_m = re.search(r"([a-zA-Z]:[\\/][a-zA-Z0-9_\-\.\\/]+)", c_text)
            if drive_m:
                cand = drive_m.group(1).rstrip(".,;:'\"`")
                cand = re.sub(r"\s+(?:folder|foler|directory|dir)$", "", cand, flags=re.IGNORECASE).strip()
                if re.search(r"\.[a-zA-Z0-9]+$", cand):
                    target_folder = resolve_path(os.path.dirname(cand))
                    if not filename:
                        filename = os.path.basename(cand)
                else:
                    target_folder = resolve_path(cand)
                if target_folder:
                    break

            # Explicit 'in <folder> folder'
            in_f_m = re.search(r"\b(?:in|to|into|inside)\s+([a-zA-Z]:[\\/][^\s`\"\'<>]+|[a-zA-Z0-9_\-\.\\/]+)(?:\s+(?:folder|foler|dir|directory))?", c_text, re.IGNORECASE)
            if in_f_m:
                cand = in_f_m.group(1).rstrip(".,;:'\"`")
                if cand.lower() not in ("the", "a", "this", "that", "chat", "project", "code", "file", "it", "folder"):
                    target_folder = resolve_path(cand)
                    break

    # Fallback to KIRAHT_PROJECTS_DIR only if no destination was mentioned anywhere in conversation
    if not target_folder:
        target_folder = KIRAHT_PROJECTS_DIR

    if not filename:
        fn_in_ast = re.search(r"\b([a-zA-Z0-9_\-]+\.(?:py|ino|cpp|c|h|hpp|js|ts|html|css|json|txt|md|java|sh|bat))\b", target_assistant_msg, re.IGNORECASE)
        if fn_in_ast and fn_in_ast.group(1).lower() not in ("students.xml", "students.xsd"):
            filename = fn_in_ast.group(1)

    if not filename:
        combo = (cleaned + " " + target_assistant_msg).lower()
        if "add" in combo and "number" in combo:
            filename = "add_numbers.py"
        elif "fibonacci" in combo:
            filename = "fibonacci.py"
        elif "calculator" in combo:
            filename = "calculator.py"
        else:
            filename = "script.py"

    final_filepath = os.path.join(target_folder, filename) if not os.path.isabs(filename) else filename
    final_filepath = resolve_path(final_filepath)

    res = safe_create_or_modify_file(final_filepath, code_content, call_me=call_me)
    return True, "file_system", "safe_create_or_modify_file", f"{call_me}, I have saved the script as '{filename}' in {final_filepath}. It is ready for execution."


def handle_direct_whatsapp(cleaned: str, call_me: str = "Sir") -> Tuple[bool, str, str, str]:
    """
    Directly parses and executes WhatsApp messaging intents (English & Tanglish).
    Matches patterns like:
      - 'send a hi message to naveen in whatsapp'
      - 'send a hi message to group roombies in whatsapp'
      - 'send hi to naveen in whatsapp'
      - 'send hi to jailani in whatsapp'
      - 'sent whatsapp to dharma : https://pin.it/DLsW6wVCQ'
      - 'sent whatsapp dharma https://pin.it/DLsW6wVCQ'
      - 'send whatsapp to naveen : ...'
      - 'send whatsapp group roombies hi'
      - 'whatsapp roombies hello'
      - 'whatsapp naveen hi'
      - 'naveen ku whatsapp la hi nu anupu'
      - 'jailani ku whatsapp la hi nu anupu'
      - 'type hi to naveen in whatsapp'
    """
    WA_TRIGS = r"(?:whats?\s*app|whatasapp|whataspp|whatsap|whatapp|whatsappp|whatssap|watsapp|watapp|watsp|whapp|whasap|whtsp|whtsapp|wa|wp)"
    GRP_TRIGS = r"(?:group|grp|groupe|groups)"
    lower = cleaned.lower()

    # Fast reject if no WA trig, no "ku", and no send/type/msg triggers
    has_send = bool(re.search(r"\b(?:send|anupu|sent|share|forward|drop|fill|type|draft)\b", lower))
    has_wa = bool(re.search(rf"\b(?:{WA_TRIGS}|message|msg)\b", lower))
    has_ku = bool(re.search(r"\bku\b", lower))
    if not (has_wa or has_ku or has_send):
        return False, "", "", ""

    # Determine auto_send vs fill
    is_send = bool(re.search(r"\b(?:send|anupu|sent|share|forward|drop|post|shoot|blast|anupunga)\b", lower))
    is_fill = bool(re.search(r"\b(?:fill|type|draft|write|paste|just\s+type|just\s+write|review)\b", lower))
    auto_send = is_send and not is_fill

    from system_tools import resolve_contact, resolve_group, send_whatsapp_message

    target = ""
    msg = ""
    is_group = False

    # Check explicit group mentions
    if re.search(rf"\b{GRP_TRIGS}\b", lower):
        is_group = True

    # 1. Tanglish: "<target> ku (whatsapp la)? <msg> (nu)? anupu"
    t_m = re.search(
        rf"^([a-zA-Z0-9_\-\.\s]+?)\s+ku\s+(?:(?:msg|message|whatsapp|in\s+whatsapp|on\s+whatsapp)\s+)?(?:la\s+)?(.*?)(?:\s+(?:nu|solli|saying))?\s*(?:anupu|podu|send\s*pannu|anupunga|share\s*pannu)$",
        cleaned,
        re.IGNORECASE
    )
    if t_m:
        target = t_m.group(1).strip()
        msg = (t_m.group(2) or "").strip()

    # 2. "send a <msg> (message|msg) to (group)? <target> in/on/via/through whatsapp"
    # e.g. "send a hi message to naveen in whatsapp"
    if not target:
        m2 = re.search(
            rf"^(?:please\s+)?(?:send|sent|share|forward|drop|fill|type|draft)\s+(?:a\s+)?(.*?)\s+(?:message|msg)\s+to\s+(?:{GRP_TRIGS}\s+)?([a-zA-Z0-9_\-\.\s]+?)\s+(?:in|on|via|through|from)\s+{WA_TRIGS}$",
            cleaned,
            re.IGNORECASE
        )
        if m2:
            msg = m2.group(1).strip()
            target = m2.group(2).strip()

    # 3. "send/fill/type <msg> to (group)? <target> (in/on/via/through whatsapp)"
    # e.g. "send hi to naveen in whatsapp", "send hello to jailani on whatsapp"
    if not target:
        m3 = re.search(
            rf"^(?:please\s+)?(?:send|sent|share|forward|drop|fill|type|draft)\s+(.*?)\s+to\s+(?:{GRP_TRIGS}\s+)?([a-zA-Z0-9_\-\.\s]+?)\s+(?:in|on|via|through|from)\s+{WA_TRIGS}$",
            cleaned,
            re.IGNORECASE
        )
        if m3:
            msg = m3.group(1).strip()
            target = m3.group(2).strip()

    # 4. "send/draft (a)? (message|msg)? to (group)? <target> in/on/via/through whatsapp (saying|:|that)? <msg>"
    # e.g. "send to naveen in whatsapp hi", "draft message to naveen in whatsapp hi"
    if not target:
        m4 = re.search(
            rf"^(?:please\s+)?(?:send|sent|share|forward|drop|fill|type|draft)\s+(?:a\s+)?(?:message\s+|msg\s+)?to\s+(?:{GRP_TRIGS}\s+)?([a-zA-Z0-9_\-\.\s]+?)\s+(?:in|on|via|through|from)\s+{WA_TRIGS}(?:\s*(?::|saying|that)\s*|\s+)(.*)$",
            cleaned,
            re.IGNORECASE
        )
        if m4:
            target = m4.group(1).strip()
            msg = m4.group(2).strip()

    # 5. "send/sent <target> (from|on|via|through) whatsapp <msg>"
    # e.g. "send naveen from whatsapp hi", "send jailani on whatsapp hello"
    if not target:
        m5 = re.search(
            rf"^(?:please\s+)?(?:send|sent|share|forward|drop|fill|type|draft)\s+(?:{GRP_TRIGS}\s+)?([a-zA-Z0-9_\-\.\s]+?)\s+(?:from|on|via|through)\s+{WA_TRIGS}\s*(.*)$",
            cleaned,
            re.IGNORECASE
        )
        if m5:
            cand = m5.group(1).strip()
            rem = m5.group(2).strip()
            p, _, _ = resolve_contact(cand)
            g, _ = resolve_group(cand)
            if p or g or not target:
                target = cand
                msg = rem

    # 6. Prefix pattern: (send|whatsapp) (to)? (group)? <rest>
    if not target:
        m6 = re.search(
            rf"^(?:please\s+)?(?:(?:send|sent|share|forward|drop|fill|type|draft)\s+(?:a\s+)?(?:{WA_TRIGS}\s+)?(?:message|msg)?\s*(?:to\s+)?|(?:send|sent|share|forward|drop|fill|type|draft)\s+{WA_TRIGS}(?:\s+to)?|{WA_TRIGS}(?:\s+to)?|(?:send|sent|share|forward|drop|fill|type|draft)\s+(?:to\s+)?)\s*(.*)$",
            cleaned,
            re.IGNORECASE
        )
        if m6:
            rest = m6.group(1).strip()
            rest = re.sub(r"^to\s+", "", rest, flags=re.IGNORECASE).strip()

            grp_m = re.search(rf"^{GRP_TRIGS}\s+(.*)$", rest, re.IGNORECASE)
            if grp_m:
                is_group = True
                rest = grp_m.group(1).strip()

            delim = re.search(r"^(.*?)\s*(?::(?!\/\/)|saying|text:)\s*(.*)$", rest, re.IGNORECASE)
            if delim:
                target = delim.group(1).strip()
                msg = delim.group(2).strip()
            else:
                url_m = re.search(r"^(.*?)\s+(https?://\S+.*)$", rest, re.IGNORECASE)
                if url_m:
                    target = url_m.group(1).strip()
                    msg = url_m.group(2).strip()
                else:
                    words = rest.split()
                    if is_group:
                        g_exact, _ = resolve_group(rest)
                        if g_exact:
                            target = rest
                            msg = ""
                        else:
                            matched = False
                            for n in range(len(words) - 1, 0, -1):
                                cand = " ".join(words[:n])
                                c_info, _ = resolve_group(cand)
                                if c_info:
                                    target = cand
                                    msg = " ".join(words[n:])
                                    matched = True
                                    break
                            if not matched:
                                target = words[0] if words else rest
                                msg = " ".join(words[1:]) if len(words) > 1 else ""
                    else:
                        matched = False
                        for n in range(min(4, len(words) - 1), 0, -1):
                            cand = " ".join(words[:n])
                            p, _, _ = resolve_contact(cand)
                            if p:
                                target = cand
                                msg = " ".join(words[n:])
                                matched = True
                                break
                            g, _ = resolve_group(cand)
                            if g:
                                target = cand
                                msg = " ".join(words[n:])
                                is_group = True
                                matched = True
                                break
                        if not matched:
                            if len(words) == 1:
                                target = words[0]
                                msg = ""
                            else:
                                target = words[0]
                                msg = " ".join(words[1:])

    # Clean target
    target = target.strip().strip("'\"")
    grp_sub = re.sub(rf"^{GRP_TRIGS}\s+", "", target, flags=re.IGNORECASE)
    if grp_sub != target:
        is_group = True
        target = grp_sub.strip()

    target = re.sub(r"^to\s+", "", target, flags=re.IGNORECASE).strip()

    # Clean message quotes/colons
    msg = msg.strip()
    if msg.startswith(":") or msg.startswith("-"):
        msg = msg[1:].strip()
    msg = msg.strip("'\"")

    if not target:
        return False, "", "", ""

    # Ignore if user was just saying 'open whatsapp' or 'close whatsapp'
    if target.lower() in ("app", "desktop", "web", "application") and not msg:
        return False, "", "", ""

    # Check if target is a group
    g_chk, _ = resolve_group(target)
    if g_chk:
        is_group = True

    phone, disp, related = resolve_contact(target)
    display_label = disp if disp else target.title()

    # If individual contact is not found, prompt similar/related options (Requirement #3)
    if not is_group and not phone:
        valid_opts = [item for item in related if item.get("phone")]
        if valid_opts:
            save_pending_whatsapp({
                "type": "need_phone",
                "target": target,
                "message": msg,
                "related": valid_opts,
                "auto_send": auto_send,
            })
            opts_str = "\n".join([f"  [{i+1}] {item['name']} ({item['phone']})" for i, item in enumerate(valid_opts)])
            prompt_text = (
                f"{call_me}, '{target.title()}' is not in your contacts.\n"
                f"Similar / related contact options found:\n{opts_str}\n\n"
                f"Shall I add a number for {target.title()}?\n"
                f"Reply with:\n"
                f"  * A 10-digit phone number to add '{target.title()}' to contacts and send your message\n"
                f"  * Or an option number (1-{len(valid_opts)}) to send to that existing contact\n"
                f"  * Or re-enter the correct contact name\n"
                f"  * Or 'cancel' to abort"
            )
            return True, "whatsapp", "need_phone", prompt_text
        else:
            save_pending_whatsapp({
                "type": "need_phone",
                "target": target,
                "message": msg,
                "related": [],
                "auto_send": auto_send,
            })
            prompt_text = (
                f"{call_me}, '{target.title()}' is not in your contacts.\n"
                f"Shall I add a number for {target.title()}?\n"
                f"Reply with:\n"
                f"  * A 10-digit phone number to add '{target.title()}' to contacts and send your message\n"
                f"  * Or re-enter the correct contact name\n"
                f"  * Or 'cancel' to abort"
            )
            return True, "whatsapp", "need_phone", prompt_text

    if not msg:
        save_pending_whatsapp({
            "type": "need_message",
            "target": target,
            "phone": phone,
            "display": display_label,
            "auto_send": auto_send,
        })
        return True, "whatsapp", "need_message", f"{call_me}, please specify the message to send to {display_label} (e.g. 'whatsapp {target} <message>')."

    clear_pending_whatsapp()
    res = send_whatsapp_message(target, msg, call_me=call_me, is_group=is_group, auto_send=auto_send)
    return True, "whatsapp", "send_whatsapp", res


PENDING_WHATSAPP_FILE = os.path.join(WORKSPACE_DIR, ".pending_whatsapp.json")

def load_pending_whatsapp() -> Optional[Dict[str, Any]]:
    if not os.path.exists(PENDING_WHATSAPP_FILE):
        return None
    try:
        with open(PENDING_WHATSAPP_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if time.time() - data.get("timestamp", 0) < 600:
                return data
    except Exception:
        pass
    return None

def save_pending_whatsapp(state: Dict[str, Any]) -> None:
    try:
        state["timestamp"] = time.time()
        with open(PENDING_WHATSAPP_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
    except Exception:
        pass

def clear_pending_whatsapp() -> None:
    try:
        if os.path.exists(PENDING_WHATSAPP_FILE):
            os.remove(PENDING_WHATSAPP_FILE)
    except Exception:
        pass


def handle_whatsapp_conversational_followup(cleaned: str, call_me: str = "Sir") -> Tuple[bool, str, str, str]:
    """
    Handles conversational follow-ups for WhatsApp operations:
    1. Selecting related contact by number (e.g. '1', '2')
    2. Providing a 10-digit phone number to save and dispatch
    3. Re-entering contact name
    4. Providing the message when previously asked 'what message to send'
    5. Cancelling pending operations ('cancel', 'venaam', 'abort')
    """
    lower = cleaned.lower().strip()
    if lower.startswith("/"):
        return False, "", "", ""

    pending = load_pending_whatsapp()
    history = load_chat_history()
    last_ast = None
    if history:
        for m in reversed(history[-5:]):
            if m.get("role") == "assistant" and m.get("content"):
                last_ast = m["content"]
                break

    # If user wants to cancel
    if lower in ("cancel", "abort", "stop", "venaam", "cancel whatsapp", "cancel pannu"):
        if pending or (last_ast and ("whatsapp" in last_ast.lower() or "not in your contacts" in last_ast.lower())):
            clear_pending_whatsapp()
            return True, "whatsapp", "cancel_whatsapp", f"{call_me}, WhatsApp operation cancelled."

    from system_tools import send_whatsapp_message, resolve_contact, add_contact, sanitize_whatsapp_phone

    # Case 1: Active pending state
    if pending:
        p_type = pending.get("type")
        msg = pending.get("message", "")
        auto_send = pending.get("auto_send", True)
        target = pending.get("target", "")

        # 1.A: User replied with a number option (1, 2, 3...)
        related = pending.get("related", [])
        opt_match = re.match(r"^(?:option\s+|choice\s+)?(\d+)(?:\s+(?:ku\s+)?(?:anupu|send))?$", lower)
        if opt_match and related:
            choice_num = int(opt_match.group(1))
            if 1 <= choice_num <= len(related):
                chosen = related[choice_num - 1]
                clear_pending_whatsapp()
                chosen_phone = chosen.get("phone", "")
                chosen_name = chosen.get("name", "")
                if not msg:
                    save_pending_whatsapp({
                        "type": "need_message",
                        "target": chosen_name,
                        "phone": chosen_phone,
                        "auto_send": auto_send,
                    })
                    return True, "whatsapp", "need_message", f"{call_me}, selected {chosen_name} ({chosen_phone}). What message would you like to send?"
                res = send_whatsapp_message(chosen_phone, msg, call_me=call_me, auto_send=auto_send)
                return True, "whatsapp", "send_whatsapp", f"{call_me}, selected {chosen_name} ({chosen_phone}). {res}"

        # 1.B: User replied with a 10-digit phone number
        digits = re.sub(r"\D", "", cleaned)
        if len(digits) >= 10:
            clean_digits = sanitize_whatsapp_phone(digits)
            full_phone = "+" + clean_digits
            save_name = target if target and target.lower() not in ("contact", "") else "New Contact"
            add_res = add_contact(save_name, full_phone, call_me=call_me)
            clear_pending_whatsapp()
            if not msg:
                save_pending_whatsapp({
                    "type": "need_message",
                    "target": save_name,
                    "phone": full_phone,
                    "auto_send": auto_send,
                })
                return True, "whatsapp", "need_message", f"{add_res} What message would you like to send to {save_name.title()}?"
            res = send_whatsapp_message(full_phone, msg, call_me=call_me, auto_send=auto_send)
            return True, "whatsapp", "send_whatsapp", f"{add_res} {res}"

        # 1.C: Need message mode: user provided the message text
        if p_type == "need_message":
            clear_pending_whatsapp()
            rec_target = pending.get("phone") or pending.get("target")
            res = send_whatsapp_message(rec_target, cleaned, call_me=call_me, auto_send=auto_send)
            return True, "whatsapp", "send_whatsapp", res

        # 1.D: User re-entered a contact name
        re_phone, re_name, _ = resolve_contact(cleaned)
        if re_phone:
            clear_pending_whatsapp()
            if not msg:
                save_pending_whatsapp({
                    "type": "need_message",
                    "target": re_name,
                    "phone": re_phone,
                    "auto_send": auto_send,
                })
                return True, "whatsapp", "need_message", f"{call_me}, selected {re_name} ({re_phone}). What message would you like to send?"
            res = send_whatsapp_message(re_phone, msg, call_me=call_me, auto_send=auto_send)
            return True, "whatsapp", "send_whatsapp", f"{call_me}, selected {re_name} ({re_phone}). {res}"

    # Case 2: Chat history context fallback (Requirement #4)
    if last_ast:
        need_msg_match = re.search(
            r"(?:please\s+specify\s+the\s+message\s+to\s+send\s+to|what\s+message\s+would\s+you\s+like\s+to\s+send\s+to)\s+([a-zA-Z0-9_\-\.\s]+?)(?:\s*\(|\?|\.|\n|$)",
            last_ast,
            re.IGNORECASE,
        )
        if need_msg_match and len(cleaned.split()) <= 25 and not any(k in lower for k in ("what", "who", "why", "how", "create", "delete", "open", "read")):
            target_contact = need_msg_match.group(1).strip()
            clear_pending_whatsapp()
            res = send_whatsapp_message(target_contact, cleaned, call_me=call_me, auto_send=True)
            return True, "whatsapp", "send_whatsapp", res

        if "not in your contacts" in last_ast.lower():
            if "[" in last_ast:
                opts = re.findall(r"\[(\d+)\]\s+(.*?)\s+\((\+?\d+)\)", last_ast)
                opt_m = re.match(r"^(?:option\s+|choice\s+)?(\d+)$", lower)
                if opt_m and opts:
                    idx = int(opt_m.group(1))
                    if 1 <= idx <= len(opts):
                        chosen = opts[idx - 1]
                        return True, "whatsapp", "need_message", f"{call_me}, selected {chosen[1]} ({chosen[2]}). What message would you like to send?"

            digits = re.sub(r"\D", "", cleaned)
            if len(digits) >= 10:
                clean_digits = sanitize_whatsapp_phone(digits)
                full_phone = "+" + clean_digits
                name_match = re.search(r"'([^']+)'\s+is\s+not\s+in\s+your\s+contacts", last_ast)
                target_n = name_match.group(1).strip() if name_match else "New Contact"
                add_res = add_contact(target_n, full_phone, call_me=call_me)
                return True, "whatsapp", "need_message", f"{add_res} What message would you like to send to {target_n.title()}?"

    return False, "", "", ""


def analyze_screen_with_vision(
    user_prompt: str,
    call_me: str = "Sir",
    execute_action: bool = False,
) -> Dict[str, Any]:
    """Current-screen Vision analysis via screen_brain.reason_over_screen."""
    from screen_brain import reason_over_screen
    return reason_over_screen(
        user_prompt=user_prompt,
        call_me=call_me,
        execute_action=execute_action,
    )


def handle_screen_vision_intent(cleaned: str, call_me: str = "Sir") -> Tuple[bool, str, str, str]:
    """Routes Current Screen Vision, scroll, and shortcut commands cleanly."""
    low = (cleaned or "").strip().lower()
    if not low:
        return False, "", "", ""

    from system_tools import scroll_screen, press_hotkey

    # Quick desktop scroll
    m_scroll = re.match(r"^(?:please\s+)?scroll\s+(up|down)(?:\s+(\d+))?(?:\s+screen|\s+page)?$", low)
    if m_scroll:
        cnt = int(m_scroll.group(2)) if m_scroll.group(2) else 4
        _, msg = scroll_screen(m_scroll.group(1), clicks=cnt, call_me=call_me)
        return True, "desktop_action", "scroll_screen", msg

    # Quick hotkey command ("press ctrl+c", "press alt+tab")
    m_hk = re.match(r"^(?:please\s+)?press\s+((?:ctrl|alt|shift|win)(?:\s*\+\s*[a-z0-9]+)+)$", low)
    if m_hk:
        _, msg = press_hotkey(m_hk.group(1), call_me=call_me)
        return True, "desktop_action", "press_hotkey", msg

    vision_triggers = (
        low.startswith("/screen"),
        bool(re.search(r"\b(?:look|see|check|read|analyze|inspect|explain)\s+(?:at\s+)?(?:my\s+|the\s+|this\s+)?screen\b", low)),
        bool(re.search(r"\bwhat(?:'s|\s+is)\s+(?:on|in)\s+(?:my\s+|the\s+)?(?:screen|window)\b", low)),
        "screen la enna" in low or "screen vision" in low or "on my screen click" in low,
    )
    if any(vision_triggers):
        prompt = cleaned[7:].strip() if low.startswith("/screen") else cleaned
        if not prompt:
            prompt = "Describe what is visible on my screen and highlight anything important or any errors."
        want_action = bool(re.search(r"\b(click|tap|press|scroll)\b", low))
        res = analyze_screen_with_vision(prompt, call_me=call_me, execute_action=want_action)
        return True, "screen_vision", "analyze_screen_with_vision", res.get("reply", f"{call_me}, screen checked.")

    return False, "", "", ""


def check_deterministic_intent(user_text: str, call_me: str = "Sir") -> Tuple[bool, str, str, str]:
    """
    Checks if user text can be answered with a 100% deterministic local tool.
    Returns: (is_handled, category, tool_name, result_string)
    """
    from tools import clean_voice_command
    raw = user_text.strip()
    voice_cleaned = clean_voice_command(raw)
    cleaned = voice_cleaned if voice_cleaned else raw
    lower = cleaned.lower()

    # 0.00 Contextual WhatsApp Follow-up (Options, phone numbers, or message replies)
    is_fu, fu_cat, fu_tool, fu_res = handle_whatsapp_conversational_followup(cleaned, call_me)
    if is_fu:
        return True, fu_cat, fu_tool, fu_res

    # 0.00b Contextual Recent File Confirmation / Doubt Follow-up ("yes", "1", "open the file", etc.)
    from tools import handle_contextual_file_followup
    is_file_fu, file_fu_res = handle_contextual_file_followup(cleaned, call_me=call_me)
    if is_file_fu:
        return True, "file_system", "contextual_file_open", file_fu_res

    # 0.00c Closed-loop Computer-Use Actions (runs BEFORE legacy WhatsApp regex
    # so the Web HUD 'Msg Confirm' toggle is never bypassed!)
    from intent_planner import classify_user_intent as _classify_cu_intent
    _cu_plan = _classify_cu_intent(raw)
    if _cu_plan.intent in ("search_site", "open_in_browser", "send_app_message", "type_app_message"):
        from computer_use import DesktopActions
        cu_res = DesktopActions().run_intent(raw, call_me=call_me)
        if cu_res.status == "NEEDS_CONFIRMATION":
            return True, "computer_use", _cu_plan.intent, (
                f"{call_me}, confirmation required before sending message to '{_cu_plan.target}' on {_cu_plan.app.title()}. "
                "Toggle 'Msg Confirm' OFF in the Web HUD if you want direct sending."
            )
        if cu_res.status == "STOPPED":
            return True, "computer_use", _cu_plan.intent, f"{call_me}, action stopped ({cu_res.error or 'kill switch'})."
        if cu_res.status == "COMPLETED":
            if _cu_plan.intent == "search_site":
                return True, "computer_use", "search_site", f"{call_me}, opened {_cu_plan.app.title()} search for '{_cu_plan.payload}'."
            if _cu_plan.intent == "open_in_browser":
                return True, "computer_use", "open_in_browser", f"{call_me}, opened '{_cu_plan.target}' in {_cu_plan.browser.title()}."
            if _cu_plan.intent == "send_app_message":
                return True, "computer_use", "send_app_message", str(cu_res.observed.get("response") or f"{call_me}, message sent to {_cu_plan.target}.")
            if _cu_plan.intent == "type_app_message":
                return True, "computer_use", "type_app_message", f"{call_me}, opened {_cu_plan.app.title()} for '{_cu_plan.target}'."
        return True, "computer_use", _cu_plan.intent, f"{call_me}, action failed: {cu_res.error or 'could not verify on screen'}."

    # 0.0 Direct WhatsApp Messaging Intent (English & Tanglish)
    is_wa, wa_cat, wa_tool, wa_res = handle_direct_whatsapp(cleaned, call_me)
    if is_wa:
        return True, wa_cat, wa_tool, wa_res

    # 0.1 Folder Creation Intent (English & Tanglish)
    from tools import parse_and_create_folder
    is_folder, folder_res = parse_and_create_folder(cleaned, call_me)
    if is_folder:
        return True, "folder_create", "create_folder", folder_res

    # 0.1 File Creation & Conversational Save Intent
    is_create, f_cat, f_tool, f_res = handle_direct_file_create(cleaned, call_me)
    if is_create:
        return True, f_cat, f_tool, f_res

    is_save, s_cat, s_tool, s_res = try_handle_conversational_file_save(cleaned, call_me)
    if is_save:
        return True, s_cat, s_tool, s_res

    # 0.2 Direct File & Folder Deletion Intent
    is_del, d_cat, d_tool, d_res = handle_direct_delete(cleaned, call_me)
    if is_del:
        return True, d_cat, d_tool, d_res

    # 0.3 Follow-up Execution Intent: "execute this", "execute", "do it", "run this"
    if lower in ("execute this", "execute", "run this", "run", "do it", "pannu", "execute command", "itha execute pannu"):
        history = load_chat_history()
        last_ast = None
        for msg in reversed(history):
            if msg.get("role") == "assistant" and msg.get("content"):
                last_ast = msg["content"]
                break
        if last_ast:
            # Check for shell deletion commands
            del_m = re.search(r"(?:rmdir\s+/s\s+/q|rd\s+/s\s+/q|del\s+/f\s+/q|del|rm)\s+([^\n`]+)", last_ast, re.IGNORECASE)
            if del_m:
                t_path = del_m.group(1).strip().strip("'\"")
                from file_tools import resolve_path, safe_delete_folder, safe_delete_file
                full_p = resolve_path(t_path)
                if os.path.exists(full_p):
                    if os.path.isdir(full_p):
                        return True, "file_system", "safe_delete_folder", safe_delete_folder(full_p, call_me=call_me)
                    else:
                        return True, "file_system", "safe_delete_file", safe_delete_file(full_p, call_me=call_me)
            # Check for code blocks to save
            save_cand = re.search(r"(?:save|create|file|code)\s+.*?([a-zA-Z0-9_\-\./\\]+\.[a-zA-Z0-9]+)", last_ast, re.IGNORECASE)
            if save_cand:
                cand_file = save_cand.group(1).strip().strip("'\"")
                code_blocks = re.findall(r"```(?:[a-zA-Z0-9_\-\+]+)?\s*\n(.*?)```", last_ast, re.DOTALL)
                if code_blocks:
                    from file_tools import resolve_path, safe_create_or_modify_file, KIRAHT_PROJECTS_DIR
                    dest_cand = ""
                    drive_m = re.search(r"([a-zA-Z]:[\\/][a-zA-Z0-9_\-\.\\/]+)", last_ast)
                    if drive_m:
                        dest_cand = drive_m.group(1).rstrip(".,;:'\"`")
                        dest_cand = re.sub(r"\s+(?:folder|foler|directory|dir)$", "", dest_cand, flags=re.IGNORECASE).strip()
                    if dest_cand and os.path.isdir(resolve_path(dest_cand)):
                        full_p = os.path.join(resolve_path(dest_cand), os.path.basename(cand_file))
                    elif not os.path.dirname(cand_file) and not os.path.isabs(cand_file):
                        full_p = resolve_path(os.path.join(KIRAHT_PROJECTS_DIR, cand_file))
                    else:
                        full_p = resolve_path(cand_file)
                    safe_create_or_modify_file(full_p, code_blocks[0].strip(), call_me=call_me)
                    return True, "file_system", "safe_create_or_modify_file", f"{call_me}, executed save for '{os.path.basename(full_p)}' in {full_p}."

    # 1. Built-in Slash & System Commands
    if lower in ("/clear", "clear chat", "clear conversation"):
        clear_chat_history()
        return True, "system", "clear_chat", f"{call_me}, conversation history cleared."

    if lower in ("/memory", "view memory", "show memory"):
        mem = load_memory()
        prof = mem.get("user_profile", {})
        edu = prof.get("education", {})
        info = (
            f"User Profile Memory:\n"
            f"- Name: {mem.get('user_name')} ({prof.get('preferred_name', 'Tharik')})\n"
            f"- Title: {mem.get('call_me', 'Sir')}\n"
            f"- Education: {edu.get('degree')} ({edu.get('specialization')}) - {edu.get('year')} at {edu.get('college')}\n"
            f"- Location: {prof.get('location')}\n"
            f"- Persona: {mem.get('persona')}\n"
            f"- Response Style: {mem.get('response_style')}"
        )
        return True, "memory", "get_memory", info

    if lower.startswith("/callme "):
        new_title = cleaned[8:].strip()
        if new_title:
            mem = load_memory()
            mem["call_me"] = new_title
            save_memory(mem)
            return True, "memory", "update_callme", f"Understood. I will address you as '{new_title}' from now on."

    if lower.startswith("/name "):
        new_name = cleaned[6:].strip()
        if new_name:
            mem = load_memory()
            mem["user_name"] = new_name
            save_memory(mem)
            return True, "memory", "update_name", f"Profile updated. Registered user name: {new_name}, {call_me}."

    if lower.startswith("/engine"):
        parts = cleaned.split(None, 2)
        target_eng = parts[1].strip().lower() if len(parts) > 1 else "auto"
        target_mdl = parts[2].strip() if len(parts) > 2 else ""
        _, _, eng_msg = set_ai_engine_config(target_eng, target_mdl, call_me=call_me)
        return True, "system", "switch_engine", eng_msg

    # 2. Math & Calculator Intent
    from tools import evaluate_math
    is_math, math_res = evaluate_math(cleaned, call_me)
    if is_math:
        return True, "calculator", "evaluate_math", math_res

    # 3. Unit Conversion Intent
    from tools import convert_units
    is_conv, conv_res = convert_units(cleaned, call_me)
    if is_conv:
        return True, "unit_converter", "convert_units", conv_res

    # 4. Weather Intent
    from tools import get_weather
    is_weather, weather_res = get_weather(cleaned, call_me)
    if is_weather:
        return True, "weather", "get_weather", weather_res

    # 5. Media & Audio Playback Control
    from tools import control_media
    is_media, media_res = control_media(cleaned, call_me)
    if is_media:
        return True, "media_control", "control_media", media_res

    # 6. QR Code Generation
    from tools import generate_qr_code
    is_qr, qr_res = generate_qr_code(cleaned, call_me)
    if is_qr:
        return True, "qr_generator", "generate_qr_code", qr_res

    # 7. Document & PDF Inspection
    from tools import inspect_document
    is_doc, doc_res = inspect_document(cleaned, call_me)
    if is_doc:
        return True, "document_tool", "inspect_document", doc_res

    # 8. Translation
    from tools import translate_text
    is_trans, trans_res = translate_text(cleaned, call_me)
    if is_trans:
        return True, "translation", "translate_text", trans_res

    # 8.5 Prayer Times & Tactical Reminders Intent
    from reminder_tools import handle_reminder_intent
    is_rem, rem_cat, rem_tool, rem_res = handle_reminder_intent(cleaned, call_me)
    if is_rem:
        return True, rem_cat, rem_tool, rem_res

    # 8.7 Current Screen Vision & Desktop GUI Actions
    is_vis, vis_cat, vis_tool, vis_res = handle_screen_vision_intent(cleaned, call_me)
    if is_vis:
        return True, vis_cat, vis_tool, vis_res

    # 8.8 Keo Library MCP Tool & Skill Discovery (/keo ...)
    from keo_tools import handle_keo_intent
    is_keo, keo_cat, keo_tool, keo_res = handle_keo_intent(cleaned, call_me)
    if is_keo:
        return True, keo_cat, keo_tool, keo_res

    # 8.9 AI Mind Space (Continuous Memory: remember / recall / forget)
    from mind_space import handle_mind_space_intent
    is_ms, ms_cat, ms_tool, ms_res = handle_mind_space_intent(cleaned, call_me)
    if is_ms:
        return True, ms_cat, ms_tool, ms_res

    # 8.95 Intent-First Semantic Pre-Router (handles read/copy-message from apps honestly)
    from intent_planner import classify_user_intent
    plan = classify_user_intent(raw)
    if plan.intent == "read_app_message" and plan.app == "whatsapp" and plan.target:
        from system_tools import open_whatsapp_chat_and_copy_latest
        _, wa_msg = open_whatsapp_chat_and_copy_latest(plan.target, call_me=call_me)
        return True, "whatsapp", "open_whatsapp_chat_and_copy_latest", wa_msg
    if plan.intent == "read_app_message" and plan.app != "whatsapp":
        return True, "intent_planner", "read_app_message", (
            f"{call_me}, I understood you want to read/copy the latest message from '{plan.target}' in {plan.app.title()}. "
            "Automatic chat reading is currently wired for WhatsApp Desktop only — please open the chat or use 🎯 Circle-to-Search to copy text directly."
        )

    # 9. Existing System & Laptop Operations (Tools Engine)
    from tools import execute_system_command
    handled, sys_res = execute_system_command(cleaned, call_me)
    if handled:
        # Check for special WhatsApp conversational tags
        if sys_res.startswith("__NEED_"):
            return True, "whatsapp", "send_whatsapp", f"{call_me}, please specify the recipient or message in WhatsApp format: 'whatsapp <name> <message>'."
        return True, "system_command", "execute_system_command", sys_res

    return False, "", "", ""


# =====================================================================
# 8. UNIFIED REAL-TIME STREAMING PIPELINE (WEBSOCKET & TERMINAL)
# =====================================================================
async def process_user_message_stream(
    user_input: str,
    conversation_history: Optional[List[Dict[str, str]]] = None,
) -> AsyncGenerator[Dict[str, Any], None]:
    """
    Main real-time streaming processor.
    Yields event packets:
      {"type": "status", "state": "PROCESSING" | "SEARCHING" | "USING TOOL" | "RESPONDING" | "READY", "detail": "..."}
      {"type": "activity", "actor": "User" | "KIRAHT" | "System", "action": "...", "detail": "..."}
      {"type": "chunk", "text": "..."}
      {"type": "done", "full_text": "...", "meta": {...}}
    """
    cleaned = user_input.strip()
    if not cleaned:
        yield {"type": "status", "state": "READY", "detail": "Ready"}
        return

    memory = load_memory()
    call_me = memory.get("call_me", "Sir")

    # 1. Processing state & log User activity
    try:
        from computer_use import AssistantState, state_bus
        state_bus.set(AssistantState.THINKING, detail=cleaned[:60], action="process_message")
    except Exception:
        pass
    yield {"type": "status", "state": "PROCESSING", "detail": "Analyzing user request..."}
    yield {"type": "activity", "actor": "User", "action": "Prompt", "detail": cleaned}
    add_chat_history_message("user", cleaned)

    # 2. Check Deterministic Intent Router first
    is_handled, category, tool_name, result = check_deterministic_intent(cleaned, call_me)
    if is_handled:
        if category != "computer_use":
            try:
                from computer_use import AssistantState, state_bus
                state_bus.set(AssistantState.COMPLETED, detail=tool_name or category, action=category)
            except Exception:
                pass
        display_tool = tool_name
        is_screenshot = ("screenshot" in cleaned.lower() or "screen shot" in cleaned.lower() or "screenshot" in result.lower())
        if is_screenshot:
            display_tool = "screenshot"
            source_lbl = "SCREENSHOT TOOL"
        elif category == "system_command":
            lower_res = result.lower()
            lower_cmd = cleaned.lower()
            if "whatsapp" in lower_res or "whatsapp" in lower_cmd:
                display_tool = "whatsapp"
                source_lbl = "APP: WHATSAPP"
            elif "chrome" in lower_res or "chrome" in lower_cmd:
                display_tool = "chrome"
                source_lbl = "APP: CHROME"
            elif "vs code" in lower_res or "code" in lower_cmd or "vscode" in lower_res:
                display_tool = "vscode"
                source_lbl = "APP: VS CODE"
            elif "task manager" in lower_res or "taskmgr" in lower_cmd:
                display_tool = "task_manager"
                source_lbl = "APP: TASK MANAGER"
            elif "minimized" in lower_res:
                display_tool = "minimize_window"
                source_lbl = "WINDOW: MINIMIZE"
            elif "maximized" in lower_res:
                display_tool = "maximize_window"
                source_lbl = "WINDOW: MAXIMIZE"
            elif "restored" in lower_res:
                display_tool = "restore_window"
                source_lbl = "WINDOW: RESTORE"
            elif "switched to" in lower_res:
                display_tool = "switch_window"
                source_lbl = "WINDOW: SWITCH"
            elif "closed" in lower_res and "reopened" in lower_res:
                display_tool = "reopen_app"
                source_lbl = "TOOL: REOPEN"
            elif "closed" in lower_res:
                display_tool = "close_app"
                source_lbl = "TOOL: CLOSE"
            elif "launching" in lower_res or "launched" in lower_res:
                display_tool = "launch_app"
                source_lbl = "TOOL: LAUNCH"
            elif "volume" in lower_cmd:
                display_tool = "volume"
                source_lbl = "TOOL: VOLUME"
            elif "brightness" in lower_cmd:
                display_tool = "brightness"
                source_lbl = "TOOL: BRIGHTNESS"
            elif "battery" in lower_cmd:
                display_tool = "battery"
                source_lbl = "TOOL: BATTERY"
            elif "wifi" in lower_cmd or "wi-fi" in lower_cmd or "network" in lower_cmd:
                display_tool = "network"
                source_lbl = "TOOL: NETWORK"
            elif "clipboard" in lower_cmd:
                display_tool = "clipboard"
                source_lbl = "TOOL: CLIPBOARD"
            elif "note" in lower_cmd:
                display_tool = "notes"
                source_lbl = "TOOL: NOTES"
            else:
                display_tool = "system_tool"
                source_lbl = "SYSTEM TOOL"
        elif category == "folder_create":
            display_tool = "create_folder"
            source_lbl = "TOOL: CREATE FOLDER"
        elif category:
            source_lbl = f"TOOL: {category.replace('_', ' ').upper()}"
        else:
            source_lbl = f"TOOL: {tool_name.replace('_', ' ').upper()}"

        tool_meta = {
            "engine": "tool",
            "tool": display_tool,
            "category": category,
            "source_label": source_lbl,
        }

        if is_screenshot:
            m = re.search(r"([A-Za-z0-9_\-]+\.png)", result)
            if m:
                tool_meta["screenshot_url"] = f"/screenshots/{m.group(1)}"

        if isinstance(result, str) and result.startswith("__TIMER__:"):
            parts = result.split(":", 2)
            try:
                secs = max(1, int(parts[1]))
            except (ValueError, IndexError):
                secs = 60
            label = parts[2].strip() if len(parts) > 2 and parts[2].strip() else "Timer"
            mins, rem_s = divmod(secs, 60)
            hrs, mins = divmod(mins, 60)
            disp_parts = []
            if hrs:
                disp_parts.append(f"{hrs}h")
            if mins:
                disp_parts.append(f"{mins}m")
            if rem_s or not disp_parts:
                disp_parts.append(f"{rem_s}s")
            disp = " ".join(disp_parts)
            yield {"type": "timer_start", "seconds": secs, "label": label}
            result = f"{call_me}, countdown timer '{label}' started for {disp}."

        yield {"type": "status", "state": "USING TOOL", "detail": f"Using {source_lbl}"}
        yield {"type": "activity", "actor": "Tool", "action": f"Executed ({source_lbl})", "detail": result[:120]}
        yield {"type": "activity", "actor": "System", "action": "Executed", "detail": result[:120]}

        yield {"type": "status", "state": "RESPONDING", "detail": "Sending response"}
        yield {"type": "chunk", "text": result}

        # Save to chat history
        add_chat_history_message("assistant", result, meta=tool_meta)

        yield {"type": "activity", "actor": "Tool", "action": "Tool Delivered", "detail": f"Source: {source_lbl}"}
        yield {"type": "done", "full_text": result, "meta": tool_meta}
        yield {"type": "status", "state": "READY", "detail": "Ready"}
        return

    # 3. Check for Live Web Search requirement
    from main import should_trigger_search, check_file_context
    needs_search, search_query = should_trigger_search(cleaned)
    prompt_with_context = cleaned

    if needs_search:
        if is_online():
            yield {"type": "status", "state": "SEARCHING", "detail": f"Searching web for '{search_query}'"}
            yield {"type": "activity", "actor": "KIRAHT", "action": "Searching web", "detail": f"DuckDuckGo: {search_query}"}
            # Run DuckDuckGo in thread pool to prevent blocking event loop
            snippets = await asyncio.to_thread(search_web, search_query, 3)
            if snippets:
                yield {"type": "activity", "actor": "System", "action": "Web snippets", "detail": f"Retrieved search context"}
                prompt_with_context = (
                    f"[Real-Time Live Web Search Results for '{search_query}']:\n"
                    f"{snippets}\n\n"
                    f"[User Question]:\n{cleaned}"
                )
        else:
            yield {"type": "activity", "actor": "System", "action": "Offline mode", "detail": "Web search unavailable"}

    # Check for workspace file context
    file_context = check_file_context(cleaned)
    if file_context and prompt_with_context == cleaned:
        prompt_with_context = f"{file_context}[User Question]:\n{cleaned}"

    # 4. Prepare Conversation Messages for AI Engine
    system_prompt = build_system_prompt(memory)
    messages = [{"role": "system", "content": system_prompt}]

    # Load recent conversation history if not explicitly provided
    if conversation_history is None:
        history = load_chat_history()
        # Take last 8 turns (16 messages) for multi-turn conversational context
        for msg in history[-16:]:
            if msg.get("role") in ("user", "assistant") and msg.get("content"):
                messages.append({"role": msg["role"], "content": msg["content"]})
    else:
        for msg in conversation_history[-16:]:
            messages.append({"role": msg["role"], "content": msg["content"]})

    messages.append({"role": "user", "content": prompt_with_context})

    # 5. Dual-Engine Generation (Gemini Cloud preferred if online, else Ollama)
    gemini_client, gemini_model = await asyncio.to_thread(get_gemini_client)
    ollama_client, ollama_model, ollama_host = await asyncio.to_thread(get_client_and_model)

    load_dotenv()
    engine_preference = os.getenv("KIRAHT_ENGINE", "auto").strip().lower()
    use_gemini = bool((engine_preference in ("gemini", "auto")) and gemini_client and is_online())

    full_reply_chunks: List[str] = []
    target_model = gemini_model
    gemini_attempted = False
    gemini_succeeded = False
    last_gemini_err = None

    def _build_gemini_prompt() -> str:
        contents = []
        for m in messages[1:]:
            role = "User" if m["role"] == "user" else "Assistant"
            contents.append(f"{role}: {m['content']}")
        return f"{system_prompt}\n\n" + "\n\n".join(contents)

    if use_gemini:
        gemini_attempted = True
        full_prompt = _build_gemini_prompt()
        fallback_models = _get_gemini_fallback_models(gemini_model)

        for idx, candidate_model in enumerate(fallback_models):
            target_model = candidate_model
            yield {"type": "status", "state": "RESPONDING", "detail": f"Generating with Gemini ({candidate_model})"}
            yield {"type": "activity", "actor": "KIRAHT", "action": "Model Inference", "detail": f"Google Gemini Cloud: {candidate_model}"}
            try:
                stream_resp = await asyncio.to_thread(
                    gemini_client.models.generate_content_stream,
                    model=candidate_model,
                    contents=full_prompt,
                )

                for chunk in stream_resp:
                    txt = chunk.text or ""
                    if txt:
                        full_reply_chunks.append(txt)
                        yield {"type": "chunk", "text": txt}
                        await asyncio.sleep(0.005)

                gemini_succeeded = True
                break
            except Exception as gem_err:
                last_gemini_err = gem_err
                _MODEL_COOLDOWN[candidate_model] = time.time() + _MODEL_COOLDOWN_SECONDS
                # If partial chunks were already streamed, don't duplicate from another model
                if full_reply_chunks:
                    gemini_succeeded = True
                    break
                next_info = f" -> trying {fallback_models[idx + 1]}" if idx + 1 < len(fallback_models) else " -> falling back to Ollama"
                yield {"type": "activity", "actor": "System", "action": "Gemini Fallback", "detail": f"{candidate_model}: {str(gem_err)[:70]}{next_info}"}

        if not gemini_succeeded:
            use_gemini = False

    if not use_gemini:
        # Ensure local Ollama daemon is up before local inference
        await asyncio.to_thread(ensure_ollama_running, 4.0)
        # Local Ollama Streaming
        yield {"type": "status", "state": "RESPONDING", "detail": f"Generating with Ollama ({ollama_model})"}
        yield {"type": "activity", "actor": "KIRAHT", "action": "Local Inference", "detail": f"Ollama {ollama_model} @ {ollama_host}"}

        try:
            stream_resp = await asyncio.to_thread(
                ollama_client.chat,
                model=ollama_model,
                messages=messages,
                stream=True,
                options={
                    "temperature": 0.85,
                    "num_thread": 8,
                    "num_ctx": 2048,
                },
            )

            in_tool_tag = False
            for chunk in stream_resp:
                content = chunk.message.content or ""
                if not content:
                    continue

                # Filter out raw internal tool call tags
                if "<tool_call>" in content or in_tool_tag:
                    in_tool_tag = True
                    if "</tool_call>" in content:
                        in_tool_tag = False
                    continue

                full_reply_chunks.append(content)
                yield {"type": "chunk", "text": content}
                await asyncio.sleep(0.005)

        except Exception as o_err:
            # Only fall back to Gemini if Gemini wasn't already tried and failed this turn
            if not gemini_attempted and gemini_client and is_online():
                gemini_attempted = True
                yield {"type": "activity", "actor": "System", "action": "Auto Fallback", "detail": "Local Ollama offline; switching to Gemini Cloud"}
                full_prompt = _build_gemini_prompt()
                for candidate_model in _get_gemini_fallback_models(gemini_model):
                    target_model = candidate_model
                    yield {"type": "status", "state": "RESPONDING", "detail": f"Generating with Gemini Cloud ({candidate_model})"}
                    try:
                        stream_resp = await asyncio.to_thread(
                            gemini_client.models.generate_content_stream,
                            model=candidate_model,
                            contents=full_prompt,
                        )
                        for chunk in stream_resp:
                            txt = chunk.text or ""
                            if txt:
                                full_reply_chunks.append(txt)
                                yield {"type": "chunk", "text": txt}
                                await asyncio.sleep(0.005)
                        use_gemini = True
                        gemini_succeeded = True
                        break
                    except Exception as gem_fallback_err:
                        last_gemini_err = gem_fallback_err
                        _MODEL_COOLDOWN[candidate_model] = time.time() + _MODEL_COOLDOWN_SECONDS
                        if full_reply_chunks:
                            use_gemini = True
                            gemini_succeeded = True
                            break

            if not gemini_succeeded:
                if last_gemini_err is not None:
                    err_msg = f"{call_me}, Gemini Cloud ({last_gemini_err}) and local Ollama ({o_err}) are currently unavailable."
                else:
                    err_msg = f"{call_me}, error connecting to local Ollama ({o_err}). Ensure 'ollama serve' is running or switch to Gemini Cloud."
                yield {"type": "chunk", "text": err_msg}
                full_reply_chunks.append(err_msg)

    final_text = "".join(full_reply_chunks).strip()
    if not final_text:
        final_text = f"{call_me}, systems standing by. Ready for your directive."
        yield {"type": "chunk", "text": final_text}

    # Post-generation WhatsApp Interception (Interception of WHATSAPP blocks)
    wa_matches = list(re.finditer(r"```WHATSAPP:([^:\n]+):::\s*(.*?)\s*```", final_text, re.DOTALL))
    for m in wa_matches:
        wa_target = m.group(1).strip()
        wa_msg = m.group(2).strip()
        from system_tools import send_whatsapp_message, resolve_group
        g_chk, _ = resolve_group(wa_target)
        is_grp = bool(g_chk)
        is_send = bool(re.search(r"\b(?:send|anupu|sent|share|forward|drop)\b", cleaned.lower()))
        is_fill = bool(re.search(r"\b(?:fill|type|draft|write|paste|review)\b", cleaned.lower()))
        auto_send_flag = is_send and not is_fill
        wa_res = send_whatsapp_message(wa_target, wa_msg, call_me=call_me, is_group=is_grp, auto_send=auto_send_flag)
        action_verb = "Dispatched" if auto_send_flag else "Filled"
        replacement = f"> **[WhatsApp {action_verb}]** {wa_res}"
        final_text = final_text.replace(m.group(0), replacement)
        yield {"type": "activity", "actor": "Tool", "action": f"WhatsApp {action_verb}", "detail": f"{action_verb} to {wa_target}: {wa_msg[:50]}"}

    # Post-generation Type Text Interception prep (avoid launching redundant blank Notepad!)
    type_matches = list(re.finditer(r"```TYPE_TEXT:([^:\n]+):::\s*(.*?)\s*```", final_text, re.DOTALL))
    has_notepad_type = any("notepad" in m.group(1).strip().lower() for m in type_matches)

    # Post-generation System Tool Interception (SYS_CMD blocks from Gemini/Ollama)
    sys_cmd_matches = list(re.finditer(r"```SYS_CMD:\s*(.*?)\s*```", final_text, re.DOTALL))
    for m in sys_cmd_matches:
        cmd_str = m.group(1).strip()
        if not cmd_str:
            final_text = final_text.replace(m.group(0), "")
            continue
        if has_notepad_type and re.match(r"^(?:open|launch|start)\s+note\s*pad\b", cmd_str, re.IGNORECASE):
            final_text = final_text.replace(m.group(0), "")
            continue
        from tools import execute_system_command
        from reminder_tools import handle_reminder_intent
        rem_ok, _, _, rem_res = await asyncio.to_thread(handle_reminder_intent, cmd_str, call_me)
        if rem_ok:
            exec_res = rem_res
            if isinstance(exec_res, str) and exec_res.startswith("__TIMER__:"):
                parts = exec_res.split(":", 2)
                secs = max(1, int(parts[1])) if len(parts) > 1 and parts[1].isdigit() else 60
                lbl = parts[2].strip() if len(parts) > 2 and parts[2].strip() else "Timer"
                yield {"type": "timer_start", "seconds": secs, "label": lbl}
                exec_res = f"{call_me}, countdown timer '{lbl}' started for {secs}s."
        else:
            sys_ok, sys_out = await asyncio.to_thread(execute_system_command, cmd_str, call_me)
            exec_res = sys_out if sys_ok else f"{call_me}, executed command '{cmd_str}'."
        replacement = f"> **[System Executed]** {exec_res}"
        final_text = final_text.replace(m.group(0), replacement)
        yield {"type": "activity", "actor": "Tool", "action": "AI System Action", "detail": cmd_str[:80]}

    # Post-generation Type Text Interception (TYPE_TEXT:<app>:::<text>)
    for m in type_matches:
        tgt_app = m.group(1).strip().lower()
        text_payload = m.group(2).strip()
        from tools import launch_desktop_app, normalize_app_name
        from system_tools import type_text_into_window, find_window_by_app_query
        if tgt_app in ("active", "current", "none", "window", ""):
            norm_app = ""
        else:
            norm_app = normalize_app_name(tgt_app)
        is_long_notepad = ("notepad" in norm_app.replace(" ", "")) and ((len(text_payload) > 40) or ("\n" in text_payload))
        if norm_app and not is_long_notepad and not await asyncio.to_thread(find_window_by_app_query, norm_app):
            await asyncio.to_thread(launch_desktop_app, norm_app, call_me)
            await asyncio.sleep(0.75)
        t_ok, t_res = await asyncio.to_thread(type_text_into_window, text_payload, norm_app, False, 4.0, call_me)
        replacement = f"> **[Typed Input]** {t_res}"
        final_text = final_text.replace(m.group(0), replacement)
        yield {"type": "activity", "actor": "Tool", "action": "Typed Text", "detail": f"{tgt_app}: {text_payload[:50]}"}

    # Post-generation Folder Interception (Interception of FOLDER_CREATE blocks)
    from file_tools import safe_create_or_modify_file, create_folder, safe_delete_folder, safe_delete_file, resolve_path
    folder_create_matches = list(re.finditer(r"```FOLDER_CREATE:([^\n]+)```", final_text))
    for m in folder_create_matches:
        f_path = m.group(1).strip().strip("'\"")
        create_folder(f_path, call_me=call_me)
        full_p = resolve_path(f_path)
        base_name = os.path.basename(full_p)
        replacement = f"> **[Folder Created]** `{base_name}` created at `{full_p}`"
        final_text = final_text.replace(m.group(0), replacement)
        yield {"type": "activity", "actor": "System", "action": "Folder Created", "detail": f"Created folder {base_name}"}

    # Post-generation Deletion Interception (Interception of DELETE_TARGET blocks)
    delete_matches = list(re.finditer(r"```DELETE_TARGET:([^\n]+)```", final_text))
    for m in delete_matches:
        d_path = m.group(1).strip().strip("'\"")
        full_p = resolve_path(d_path)
        if os.path.isdir(full_p):
            del_res = safe_delete_folder(full_p, call_me=call_me)
        else:
            del_res = safe_delete_file(full_p, call_me=call_me)
        replacement = f"> **[Action Executed]** {del_res}"
        final_text = final_text.replace(m.group(0), replacement)
        yield {"type": "activity", "actor": "System", "action": "Deleted", "detail": f"Removed {os.path.basename(full_p)}"}

    # Post-generation Ollama Bash Command Interception (e.g. rmdir /s /q ... or del ...)
    bash_del_matches = list(re.finditer(r"```(?:bash|cmd|sh|powershell)?\s*\n\s*(?:rmdir\s+/s\s+/q|rd\s+/s\s+/q|del\s+/f\s+/q|del)\s+([^\n`]+?)\s*\n```", final_text, re.IGNORECASE))
    for m in bash_del_matches:
        raw_t = m.group(1).strip().strip("'\"")
        full_p = resolve_path(raw_t)
        if os.path.exists(full_p):
            if os.path.isdir(full_p):
                del_res = safe_delete_folder(full_p, call_me=call_me)
            else:
                del_res = safe_delete_file(full_p, call_me=call_me)
            replacement = f"> **[Action Executed]** {del_res}"
            final_text = final_text.replace(m.group(0), replacement)
            yield {"type": "activity", "actor": "System", "action": "Deleted", "detail": f"Auto-executed deletion for {os.path.basename(full_p)}"}

    # Determine if user explicitly requested file creation/saving
    neg_save_pattern = r"\b(?:no\s+save|don'?t\s+save|do\s+not\s+save|never\s+save|not\s+save|without\s+saving|save\s+panna\s+venaam|save\s+venaam|venaam)\b"
    has_negative_save = bool(re.search(neg_save_pattern, cleaned, re.IGNORECASE))

    save_intent_keywords = [
        r"\b(?:save\s+it|save\s+this|save\s+the\s+file|save\s+as|save\s+to|save\s+in|save\s+into)\b",
        r"\b(?:create\s+(?:a\s+)?(?:new\s+)?file|write\s+(?:to\s+)?(?:a\s+)?file|make\s+(?:a\s+)?file)\b",
        r"\b(?:save\s+pannu|file\s+create\s+pannu|athula\s+save|podu\s+file|add\s+pannu)\b",
        r"\b(?:la\s+save\s+pannu|folder\s+la\s+save)\b",
        r"^(?:yes|yeah|sure|ok|okay|do it|proceed|confirm)\b",
    ]
    has_save_intent = (not has_negative_save) and any(re.search(pat, cleaned, re.IGNORECASE) for pat in save_intent_keywords)

    # Post-generation File Interception (Interception of FILE_SAVE blocks)
    file_save_matches = list(re.finditer(r"```FILE_SAVE:([^\n]+)\n(.*?)```", final_text, re.DOTALL))
    for m in file_save_matches:
        save_path = m.group(1).strip().strip("'\"")
        file_content = m.group(2)
        base_name = os.path.basename(save_path)
        ext = os.path.splitext(save_path)[1].lstrip(".") or "python"

        # Safety Check: If user asked for a folder, redirect to folder creation
        if re.search(r"\b(?:folder|dir|directory)\b", cleaned, re.IGNORECASE) and not os.path.splitext(save_path)[1]:
            full_p = resolve_path(save_path)
            create_folder(full_p, call_me=call_me)
            bname = os.path.basename(full_p)
            replacement = f"> **[Folder Created]** `{bname}` created at `{full_p}`"
            final_text = final_text.replace(m.group(0), replacement)
            yield {"type": "activity", "actor": "System", "action": "Folder Created", "detail": f"Created folder {bname}"}
            continue

        if not has_save_intent:
            # DO NOT AUTO-SAVE! User asked for code/help, not to write to disk.
            # Convert FILE_SAVE block to a standard syntax-highlighted code block:
            rec_offer = (
                f"\n\n*Shall I save this code for you, {call_me}? I recommend saving it in `kiraht's project/{base_name}`. "
                f"(Or let me know if you prefer another folder like Downloads or Desktop!)*"
            )
            if not any(q in final_text.lower() for q in ("shall i save", "save pannata", "would you like me to save", "recommend saving")):
                replacement = f"```{ext}\n{file_content}\n```{rec_offer}"
            else:
                replacement = f"```{ext}\n{file_content}\n```"
            final_text = final_text.replace(m.group(0), replacement)
            yield {"type": "activity", "actor": "System", "action": "Code Generated", "detail": f"Generated code for {base_name} (Awaiting confirmation)"}
            continue

        # User explicitly requested to save:
        from file_tools import KIRAHT_PROJECTS_DIR, WORKSPACE_DIR
        full_p = resolve_path(save_path)
        norm_dir = os.path.normpath(os.path.dirname(full_p))
        if norm_dir == os.path.normpath(WORKSPACE_DIR) and not re.search(r"\b(?:workspace|root)\b", cleaned, re.IGNORECASE):
            full_p = os.path.join(KIRAHT_PROJECTS_DIR, base_name)
            full_p = resolve_path(full_p)

        safe_create_or_modify_file(full_p, file_content, call_me=call_me)
        replacement = f"```{ext}\n{file_content}\n```\n\n> **[File Saved]** `{base_name}` saved to `{full_p}`"
        final_text = final_text.replace(m.group(0), replacement)
        yield {"type": "activity", "actor": "System", "action": "File Saved", "detail": f"Saved {base_name} to {full_p}"}

    # If code was generated via regular markdown blocks without FILE_SAVE, and user didn't request save:
    # Ensure we ask the user if they'd like to save it in Kiraht's project
    if not has_save_intent and not file_save_matches:
        code_blocks = re.findall(r"```(?:[a-zA-Z0-9_\-\+]+)?\s*\n(.*?)```", final_text, re.DOTALL)
        if any(len(b.strip().splitlines()) >= 3 for b in code_blocks):
            if not any(q in final_text.lower() for q in ("shall i save", "save pannata", "would you like me to save", "recommend saving", "save this as a file")):
                fn_m = re.search(r"\b([a-zA-Z0-9_\-]+\.(?:py|ino|cpp|c|h|hpp|js|ts|html|css|json|txt))\b", final_text, re.IGNORECASE)
                suggested_fn = fn_m.group(1) if fn_m else "script.py"
                is_tanglish_prompt = any(w in cleaned.lower() for w in ("laam", "keta", "pannu", "venum", "sollu", "iruku", "enna", "epdi"))
                if is_tanglish_prompt:
                    final_text += f"\n\n*Sir, intha code-ah save pannata? `kiraht's project/{suggested_fn}`-la save panna recommend panren. Vera folder venaalum sollunga!*"
                else:
                    final_text += f"\n\n*Shall I save this code for you, {call_me}? I recommend saving it to `kiraht's project/{suggested_fn}`. (Or let me know if you prefer another folder like Downloads or Desktop!)*"

    # Save completed exchange into persistent local chat_history.json
    source_label = f"GEMINI CLOUD ({target_model})" if use_gemini else f"OLLAMA LOCAL ({ollama_model})"
    engine_name = "gemini" if use_gemini else "ollama"
    meta_info = {
        "engine": engine_name,
        "model": target_model if use_gemini else ollama_model,
        "source_label": source_label,
    }

    add_chat_history_message("assistant", final_text, meta=meta_info)

    yield {"type": "activity", "actor": "KIRAHT", "action": "Response Delivered", "detail": f"Engine Source: {source_label}"}
    yield {"type": "done", "full_text": final_text, "meta": meta_info}
    yield {"type": "status", "state": "READY", "detail": "Ready"}
