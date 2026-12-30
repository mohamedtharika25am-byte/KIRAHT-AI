"""
KIRAHT AI - Web HUD Server
FastAPI & WebSocket backend providing a local, futuristic KIRAHT AI dashboard.
Runs locally at http://127.0.0.1:8000.
"""

import asyncio
from contextlib import asynccontextmanager
import datetime
import json
import os
import re
import sys
from typing import Dict, Any, List, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, UploadFile, File, Form, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import uvicorn

from core import (
    get_system_telemetry,
    load_memory,
    load_chat_history,
    save_chat_history,
    clear_chat_history,
    add_chat_history_message,
    process_user_message_stream,
    is_online,
    warm_up_clients,
    get_gemini_client,
    list_available_models,
    set_ai_engine_config,
    resource_guardian,
)
from tools import execute_system_command

@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Pre-warms AI clients and manages the shared reminder/guardian watcher lifecycle."""
    warm_up_clients()
    watcher = getattr(_app.state, "reminder_watcher_task", None)
    if watcher is None or watcher.done():
        _app.state.reminder_watcher_task = asyncio.create_task(reminder_watcher_loop())
    try:
        yield
    finally:
        task = getattr(_app.state, "reminder_watcher_task", None)
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


app = FastAPI(title="KIRAHT AI Web HUD", version="0.2.1", lifespan=lifespan)

# Allow localhost CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
GENERATED_DIR = os.path.join(STATIC_DIR, "generated")
SCREENSHOTS_DIR = os.path.join(os.path.expanduser("~"), "Pictures", "Screenshots")

os.makedirs(STATIC_DIR, exist_ok=True)
os.makedirs(GENERATED_DIR, exist_ok=True)

# Mount static folder
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

if os.path.exists(SCREENSHOTS_DIR):
    app.mount("/screenshots", StaticFiles(directory=SCREENSHOTS_DIR), name="screenshots")


# Quick Action request schema
class QuickActionRequest(BaseModel):
    action: str


# REST Endpoints
@app.get("/")
async def get_index():
    """Serves the main futuristic Web HUD dashboard."""
    index_path = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return JSONResponse({"status": "KIRAHT AI Web HUD", "message": "index.html loading..."})


@app.get("/api/telemetry")
async def get_telemetry():
    """Returns real-time system hardware telemetry."""
    return get_system_telemetry()


@app.get("/api/history")
async def get_history(limit: int = 50, offset: int = 0):
    """Returns conversation history with pagination support."""
    all_history = load_chat_history()
    if limit <= 0:
        return all_history
    if offset == 0:
        return all_history[-limit:]
    start = max(0, len(all_history) - offset - limit)
    end = max(0, len(all_history) - offset)
    return all_history[start:end]


@app.get("/chat_history.json")
async def get_chat_history_json():
    """Fallback endpoint for legacy chat history requests."""
    return load_chat_history()


@app.post("/api/clear")
async def clear_history():
    """Clears conversation history."""
    clear_chat_history()
    return {"status": "success", "message": "Conversation history cleared."}


@app.get("/api/reminders")
async def get_reminders_api():
    """Returns all prayer times and custom reminders."""
    from reminder_tools import load_reminders
    return load_reminders()


async def reminder_watcher_loop():
    """Shared background watcher for due alarms/prayers and CPU/RAM System Guardian threshold alerts."""
    while True:
        try:
            await asyncio.sleep(5.0)
            from reminder_tools import check_due_reminders
            from system_tools import show_desktop_notification
            due_list = await asyncio.to_thread(check_due_reminders)
            for due in due_list:
                await asyncio.to_thread(
                    show_desktop_notification,
                    due.get("title", "KIRAHT Reminder"),
                    due.get("message", "Time for prayer"),
                )
                add_chat_history_message(
                    "assistant",
                    f"{due.get('icon', '🕌')} **{due.get('title')}**: {due.get('message')}",
                    meta={"engine": "reminder", "source_label": "KIRAHT REMINDER", "reminder_id": due.get("id")}
                )
                for ws in list(manager.active_connections):
                    await manager.send_json(ws, {
                        "type": "reminder_alert",
                        "reminder": due
                    })
                    await manager.send_json(ws, {
                        "type": "activity",
                        "actor": "Reminder",
                        "action": due.get("title", "Alert"),
                        "detail": due.get("message", ""),
                        "timestamp": datetime.datetime.now().strftime("%I:%M:%S %p"),
                    })

            guard_alert = await asyncio.to_thread(resource_guardian.check_live)
            if guard_alert and manager.active_connections:
                for ws in list(manager.active_connections):
                    await manager.send_json(ws, {
                        "type": "resource_warning",
                        "alert": guard_alert,
                    })
                    await manager.send_json(ws, {
                        "type": "activity",
                        "actor": "Guardian",
                        "action": f"{guard_alert.get('metric')} Alert",
                        "detail": f"Sustained {guard_alert.get('value')}% usage",
                        "timestamp": datetime.datetime.now().strftime("%I:%M:%S %p"),
                    })
        except asyncio.CancelledError:
            break
        except Exception:
            await asyncio.sleep(2.0)


@app.post("/api/reminders/save")
async def save_reminders_api(request: Request):
    """Merges and saves updated prayer times, alarms, custom reminders, or settings."""
    from reminder_tools import load_reminders, save_reminders
    try:
        patch = await request.json()
        current = load_reminders()
        if isinstance(patch, dict):
            for key in ("prayer_times", "alarms", "memorable_dates", "custom_reminders", "settings", "history", "last_triggered_id"):
                if key in patch:
                    current[key] = patch[key]
        ok = save_reminders(current)
        return {"status": "success" if ok else "error", "data": current}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.post("/api/reminders/action")
async def handle_reminder_action_api(request: Request):
    """Handles accept/deny/snooze response to a reminder or alarm."""
    from reminder_tools import record_reminder_response
    try:
        body = await request.json()
        rem_id = body.get("id", "")
        action = body.get("action", "accept")
        snooze_mins = body.get("snooze_minutes")
        ok, msg = record_reminder_response(rem_id, action, snooze_minutes=snooze_mins)
        return {"status": "success" if ok else "error", "message": msg}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.post("/api/reminders/sync-prayers")
async def sync_prayers_api(request: Request):
    """Auto-syncs 5 daily prayer times via AlAdhan API for a given city/country."""
    from reminder_tools import sync_prayer_times_for_city
    try:
        body = {}
        try:
            body = await request.json()
        except Exception:
            body = {}
        city = str(body.get("city", "Coimbatore") or "Coimbatore").strip()
        country = str(body.get("country", "India") or "India").strip()
        ok, data, msg = await asyncio.to_thread(sync_prayer_times_for_city, city, country)
        return {"status": "success" if ok else "error", "message": msg, "data": data}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.get("/api/notes")
async def get_notes_api():
    """Returns all saved persistent notes from notes.json."""
    from system_tools import load_notes
    return {"status": "success", "notes": load_notes()}


@app.post("/api/notes")
async def post_notes_api(request: Request):
    """Creates or deletes a persistent note in notes.json."""
    from system_tools import load_notes, take_note, delete_note
    try:
        body = await request.json()
        action = str(body.get("action", "add")).strip().lower()
        if action == "delete":
            ok, msg = delete_note(str(body.get("id") or body.get("title") or ""))
            return {"status": "success" if ok else "error", "message": msg, "notes": load_notes()}

        title = str(body.get("title") or "").strip()
        content = str(body.get("content") or body.get("text") or "").strip()
        ok, entry, msg = take_note(title, content)
        return {"status": "success" if ok else "error", "message": msg, "note": entry, "notes": load_notes()}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.delete("/api/notes/{note_id}")
async def delete_note_api(note_id: str):
    """Deletes a saved note by ID."""
    from system_tools import load_notes, delete_note
    ok, msg = delete_note(note_id)
    return {"status": "success" if ok else "error", "message": msg, "notes": load_notes()}


@app.get("/api/models")
async def get_models_api():
    """Lists installed Ollama models plus Gemini presets and active engine selection."""
    return await asyncio.to_thread(list_available_models)


@app.post("/api/engine")
async def post_engine_api(request: Request):
    """Switches runtime AI engine and active model immediately without restarting server."""
    try:
        body = await request.json()
        eng = str(body.get("engine") or "auto").strip().lower()
        mdl = str(body.get("model") or "").strip()
        ok, info, msg = await asyncio.to_thread(set_ai_engine_config, eng, mdl)
        return {"status": "success" if ok else "error", "message": msg, "data": info}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.post("/api/orb/ask")
async def post_orb_ask(request: Request):
    """Lightweight prompt endpoint for the Floating Skydive-Style Desktop Mini-Orb."""
    try:
        body = await request.json()
        prompt = str(body.get("message") or body.get("prompt") or "").strip()
        if not prompt:
            return {"status": "error", "message": "Empty prompt"}
        final_text = ""
        meta: Dict[str, Any] = {}
        async for ev in process_user_message_stream(prompt):
            ev_type = ev.get("type")
            if ev_type == "chunk":
                final_text += str(ev.get("text") or "")
            elif ev_type == "done":
                if ev.get("full_text"):
                    final_text = str(ev["full_text"])
                meta = ev.get("meta") or meta
        return {
            "status": "success",
            "reply": final_text.strip(),
            "meta": meta,
            "telemetry": list_available_models(),
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.post("/api/orb/launch")
async def post_orb_launch(request: Request):
    """Launches or brings the Floating Desktop Pill/Orb to front."""
    try:
        expanded = False
        try:
            body = await request.json()
            expanded = bool(body.get("expanded", False))
        except Exception:
            pass
        from floating_orb import launch_orb_process
        await asyncio.to_thread(launch_orb_process, expanded)
        return {"status": "success", "message": "Floating KIRAHT Pill launched on desktop."}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.post("/api/system/taskmanager")
async def post_open_task_manager():
    """Opens Windows Task Manager so the user can inspect and close high CPU/RAM apps."""
    try:
        import subprocess
        subprocess.Popen(["taskmgr.exe"])
        return {"status": "success", "message": "Task Manager opened."}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.get("/api/mindspace")
async def get_mindspace():
    """Returns AI Mind Space learned_facts and personal_events from memory.json."""
    from mind_space import get_mind_space_items
    data = await asyncio.to_thread(get_mind_space_items)
    return {"status": "success", "facts": data["facts"], "events": data["events"]}


@app.post("/api/mindspace")
async def post_mindspace(request: Request):
    """Saves a new fact or event into AI Mind Space (memory.json)."""
    try:
        body = await request.json()
        text = str(body.get("text") or "").strip()
        if not text:
            return {"status": "error", "message": "Please enter a fact or event to save."}
        from mind_space import remember_item, get_mind_space_items
        ok, msg = await asyncio.to_thread(remember_item, text)
        data = await asyncio.to_thread(get_mind_space_items)
        return {"status": "success" if ok else "error", "message": msg, "facts": data["facts"], "events": data["events"]}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.delete("/api/mindspace/{item_id}")
async def delete_mindspace_item(item_id: str):
    """Deletes a specific AI Mind Space item by id."""
    from mind_space import delete_item_by_id, get_mind_space_items
    ok, msg = await asyncio.to_thread(delete_item_by_id, item_id)
    data = await asyncio.to_thread(get_mind_space_items)
    return {"status": "success" if ok else "error", "message": msg, "facts": data["facts"], "events": data["events"]}


@app.get("/api/island/apps")
async def get_island_allowed_apps():
    """Returns customizable Dynamic Island notification allowlist."""
    from island_notifications import load_allowed_apps, DEFAULT_ALLOWED_APPS
    return {
        "status": "success",
        "allowed_apps": await asyncio.to_thread(load_allowed_apps),
        "available_apps": list(DEFAULT_ALLOWED_APPS),
    }


@app.post("/api/island/apps")
async def post_island_allowed_apps(request: Request):
    """Saves user-selected Dynamic Island notification apps."""
    try:
        body = await request.json()
        apps = body.get("allowed_apps")
        if not isinstance(apps, list):
            return {"status": "error", "message": "allowed_apps must be a list."}
        from island_notifications import save_allowed_apps
        saved = await asyncio.to_thread(save_allowed_apps, apps)
        return {"status": "success", "allowed_apps": saved}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.get("/api/computer-use/config")
async def get_computer_use_config():
    """Returns KIRAHT computer-use safety toggle, backend info, and live state."""
    from computer_use import is_rust_backend_available, load_safety_policy, state_bus

    policy = await asyncio.to_thread(load_safety_policy)
    return {
        "status": "success",
        "confirm_send_messages": policy.confirm_send_messages,
        "rust_backend_available": is_rust_backend_available(),
        "state": state_bus.current().to_dict(),
    }


@app.post("/api/computer-use/config")
async def post_computer_use_config(request: Request):
    """Updates KIRAHT computer-use safety toggle (confirm before sending messages)."""
    try:
        body = await request.json()
        if "confirm_send_messages" not in body or not isinstance(body["confirm_send_messages"], bool):
            return {"status": "error", "message": "confirm_send_messages must be a boolean."}
        from computer_use import SafetyPolicy, save_safety_policy

        saved = await asyncio.to_thread(save_safety_policy, SafetyPolicy(confirm_send_messages=body["confirm_send_messages"]))
        return {"status": "success", "confirm_send_messages": saved.confirm_send_messages}
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.post("/api/vision/screen")
async def post_vision_screen(request: Request):
    """On-demand Current Screen Vision endpoint."""
    try:
        prompt = "Describe what is currently visible on my screen and flag any errors or helpful next actions."
        execute_action = False
        try:
            body = await request.json()
            if body.get("prompt"):
                prompt = str(body["prompt"]).strip()
            execute_action = bool(body.get("execute_action", False))
        except Exception:
            pass
        from core import analyze_screen_with_vision
        mem = load_memory()
        call_me = mem.get("call_me", "Sir")
        res = await asyncio.to_thread(analyze_screen_with_vision, prompt, call_me, execute_action)
        shot_url = ""
        if res.get("screenshot_path") and os.path.exists(res["screenshot_path"]):
            shot_url = f"/screenshots/{os.path.basename(res['screenshot_path'])}"
        return {
            "status": res.get("status", "success"),
            "reply": res.get("reply", ""),
            "screenshot_url": shot_url,
            "action": res.get("action"),
            "coords": res.get("coords"),
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.post("/api/vision/circle")
async def post_vision_circle(request: Request):
    """Circle-to-Search dual-image Vision endpoint (circled closeup + page context)."""
    import base64
    try:
        body = await request.json()
        crop_b64 = str(body.get("crop_b64") or "").strip()
        ctx_b64 = str(body.get("context_b64") or "").strip()
        prompt = str(body.get("prompt") or "").strip()
        if not crop_b64:
            return {"status": "error", "message": "Missing circled crop image."}
        crop_bytes = base64.b64decode(crop_b64)
        ctx_bytes = base64.b64decode(ctx_b64) if ctx_b64 else b""
        from screen_brain import reason_over_screen_region
        mem = load_memory()
        call_me = mem.get("call_me", "Sir")
        res = await asyncio.to_thread(reason_over_screen_region, crop_bytes, ctx_bytes, prompt, call_me)
        return res
    except Exception as e:
        return {"status": "error", "message": str(e)}


@app.post("/api/quick-action")
async def handle_quick_action(req: QuickActionRequest):
    """Executes predefined dashboard quick actions."""
    action = req.action.lower().strip()
    mem = load_memory()
    call_me = mem.get("call_me", "Sir")

    res_text = ""
    activity_action = ""
    meta_info: Dict[str, Any] = {
        "engine": "tool",
        "tool": action,
        "source_label": f"TOOL: {action.replace('_', ' ').upper()}",
    }

    if action == "system_status":
        telem = get_system_telemetry()
        res_text = (
            f"System Status Diagnostic:\n"
            f"- CPU: {telem['cpu']['percent']}% load ({telem['cpu']['cores']} cores @ {telem['cpu']['frequency']})\n"
            f"- RAM: {telem['ram']['percent']}% used ({telem['ram']['used_gb']} GB / {telem['ram']['total_gb']} GB)\n"
            f"- Battery: {telem['battery']['percent']}% ({telem['battery']['status']})\n"
            f"- Network: {telem['network']['status']} (SSID: {telem['network']['ssid']})\n"
            f"- Uptime: {telem['uptime']['system']} (Session: {telem['uptime']['session']})"
        )
        activity_action = "System Status Diagnostic"

    elif action == "open_chrome":
        _, res_text = execute_system_command("open chrome", call_me=call_me)
        activity_action = "Open Chrome"

    elif action in ("open_antigravity", "antigravity"):
        from tools import launch_desktop_app
        _, res_text = launch_desktop_app("antigravity", call_me=call_me)
        activity_action = "Open Antigravity IDE"
        meta_info["source_label"] = "APP: ANTIGRAVITY"

    elif action == "open_vscode":
        _, res_text = execute_system_command("open vs code", call_me=call_me)
        activity_action = "Open VS Code"

    elif action == "screenshot":
        from system_tools import take_silent_screenshot
        shot_path = take_silent_screenshot()
        if shot_path and os.path.exists(shot_path):
            filename = os.path.basename(shot_path)
            res_text = f"{call_me}, screenshot captured and saved.\n![Screenshot](/screenshots/{filename})"
            meta_info["screenshot_url"] = f"/screenshots/{filename}"
            meta_info["tool"] = "screenshot"
            meta_info["source_label"] = "SCREENSHOT TOOL"
        else:
            from system_tools import take_screenshot
            res_text = take_screenshot(call_me=call_me)
            meta_info["tool"] = "screenshot"
            meta_info["source_label"] = "SCREENSHOT TOOL"
        activity_action = "Capture Screenshot"

    elif action == "file_manager":
        from tools import open_folder
        res_text = open_folder("d:\\KIRAHT AI", call_me=call_me)
        activity_action = "Open File Manager"

    elif action == "open_whatsapp":
        _, res_text = execute_system_command("open whatsapp", call_me=call_me)
        activity_action = "Open WhatsApp"

    elif action == "open_brave":
        _, res_text = execute_system_command("open brave", call_me=call_me)
        activity_action = "Open Brave"

    elif action == "open_task_manager":
        _, res_text = execute_system_command("open task manager", call_me=call_me)
        activity_action = "Open Task Manager"

    elif action == "minimize_window":
        from system_tools import minimize_window
        res_text = minimize_window("active", call_me=call_me)
        activity_action = "Minimize Window"

    elif action == "maximize_window":
        from system_tools import maximize_window
        res_text = maximize_window("active", call_me=call_me)
        activity_action = "Maximize Window"

    elif action == "clear_chat":
        clear_chat_history()
        res_text = f"{call_me}, chat history cleared."
        activity_action = "Clear Chat"

    else:
        handled, res_text = execute_system_command(action, call_me=call_me)
        if not handled:
            res_text = f"{call_me}, unknown action '{action}'."
        activity_action = action

    # Record message in chat history
    add_chat_history_message("assistant", res_text, meta=meta_info)

    return {
        "status": "success",
        "action": activity_action,
        "result": res_text,
        "meta": meta_info,
    }


class VoiceSpeakRequest(BaseModel):
    text: str
    voice_index: int = 0
    rate: int = 175


_whisper_instance = None
_whisper_model_name = None

VOICE_ENTITY_REPLACEMENTS = (
    (r"\byou\s*tube\b", "youtube"),
    (r"\byou\s*dube\b", "youtube"),
    (r"\byou\s*,?\s*dude\b", "youtube"),
    (r"\byoutude\b", "youtube"),
    (r"\bu\s*tube\b", "youtube"),
    (r"\bopen\s+panel\b", "open pannu"),
    (r"\bclose\s+panel\b", "close pannu"),
    (r"\bpanorow\b", "pannu"),
    (r"\bpanu\b", "pannu"),
    (r"\bwhat'?s\s*app\b", "whatsapp"),
    (r"\bchat\s*g\s*p\s*t\b", "chatgpt"),
    (r"\bvs\s*code\b", "vscode"),
    (r"\bwi[\s-]*fi\b", "wifi"),
)
VOICE_COMMAND_VERBS = {
    "open", "close", "search", "play", "pause", "stop", "launch", "start", "send",
    "call", "message", "lock", "shutdown", "restart", "mute", "unmute", "increase",
    "decrease", "turn", "switch", "go", "check", "set", "add", "delete", "remind",
    "pannu", "panna", "mudu", "va", "sollu",
}
VOICE_COMMAND_TARGETS = {
    "youtube", "chrome", "brave", "edge", "google", "gmail", "github", "whatsapp",
    "spotify", "notepad", "calculator", "vscode", "chatgpt", "volume", "wifi",
    "bluetooth", "screen", "display", "system", "camera", "microphone", "alarm",
    "timer", "prayer", "reminder", "settings", "explorer", "terminal",
}
TANGLISH_HINT_WORDS = {
    "pannu", "panna", "pannunga", "panra", "panu", "mudu", "moodu", "va", "sollu",
    "kaattu", "kattu", "eduthu", "vidu", "manikku", "naalai", "innaiku", "enna",
}
WHISPER_HALLUCINATIONS = {
    "thank you", "thank you.", "thanks for watching", "thanks for watching.",
    "you", "bye", "bye.", "subtitles by", "amara.org", "it was you, dude.",
}


def _normalize_transcript_text(text: str) -> str:
    raw = (text or "").strip()
    raw = re.sub(r"[\u2018\u2019]", "'", raw)
    raw = re.sub(r'^["\']+|["\']+$', "", raw)
    raw = re.sub(r"\s+", " ", raw)
    # Strip trailing period Whisper appends to short commands while keeping Tamil/multi-sentence punctuation clean
    if raw.endswith(".") and raw.count(".") == 1 and len(raw.split()) <= 8:
        raw = raw[:-1].strip()
    for pattern, replacement in VOICE_ENTITY_REPLACEMENTS:
        raw = re.sub(pattern, replacement, raw, flags=re.IGNORECASE)
    return raw.strip()


def _score_transcript_candidate(text: str, engine: str = "") -> tuple[int, str]:
    normalized = _normalize_transcript_text(text)
    if not normalized:
        return -10, ""

    low = normalized.lower()
    if low in WHISPER_HALLUCINATIONS and engine.startswith("faster-whisper/"):
        return -10, ""

    words = low.split()
    score = 0
    if engine.startswith("gemini/"):
        score += 3
    if words and words[0] in VOICE_COMMAND_VERBS:
        score += 3
    if re.search(
        r"^(?:please\s+)?(?:open|close|search|play|pause|stop|launch|start|send|call|message|lock|shutdown|restart|mute|unmute|turn|switch|check|set|add|delete|remind)\b",
        low,
    ):
        score += 3
    if any(w in TANGLISH_HINT_WORDS for w in words):
        score += 3
    target_hits = sum(1 for target in VOICE_COMMAND_TARGETS if target in low)
    score += min(4, target_hits * 2)
    if 1 <= len(words) <= 8:
        score += 1
    return score, normalized


def _pick_best_transcript_candidate(candidates: list[dict]) -> Optional[dict]:
    best = None
    for candidate in candidates:
        raw_text = (candidate or {}).get("text", "")
        eng = str((candidate or {}).get("engine", ""))
        command_score, normalized = _score_transcript_candidate(raw_text, engine=eng)
        if not normalized or command_score < 0:
            continue
        enriched = dict(candidate)
        enriched["normalized"] = normalized
        enriched["command_score"] = command_score
        enriched["confidence"] = float(enriched.get("confidence") or 0.0)
        if best is None:
            best = enriched
            continue
        current_key = (
            enriched["command_score"],
            enriched["confidence"],
            len(enriched["normalized"].split()) <= 8,
        )
        best_key = (
            best["command_score"],
            best["confidence"],
            len(best["normalized"].split()) <= 8,
        )
        if current_key > best_key:
            best = enriched
    return best


def get_whisper_model(allow_download: bool = True):
    """Loads locally cached faster-whisper model immediately without stalling on HuggingFace network checks."""
    global _whisper_instance, _whisper_model_name
    if _whisper_instance is None:
        from faster_whisper import WhisperModel

        preferred_model = (os.getenv("KIRAHT_WHISPER_MODEL") or "").strip()
        model_candidates = []
        for name in (preferred_model, "small", "base", "tiny"):
            if name and name not in model_candidates:
                model_candidates.append(name)

        # Pass 1: Strictly check already-cached local models first (zero network latency)
        for model_name in model_candidates:
            try:
                _whisper_instance = WhisperModel(
                    model_name, device="cpu", compute_type="int8", local_files_only=True
                )
                _whisper_model_name = model_name
                break
            except Exception:
                _whisper_instance = None
                _whisper_model_name = None

        # Pass 2: Only if nothing is cached locally and downloads are allowed, fetch lightweight tiny
        if _whisper_instance is None and allow_download:
            for model_name in (preferred_model or "tiny", "tiny"):
                try:
                    _whisper_instance = WhisperModel(model_name, device="cpu", compute_type="int8")
                    _whisper_model_name = model_name
                    break
                except Exception as e:
                    print(f"[!] Warning: faster-whisper load failed for model '{model_name}': {e}")
                    _whisper_instance = None
                    _whisper_model_name = None
    return _whisper_instance


@app.get("/api/voice/status")
async def get_voice_status():
    """Returns local Python voice engine status (TTS & STT availability) without blocking event loop."""
    def _probe_voice():
        tts_available = False
        stt_available = False
        whisper_available = False
        voices_list = []
        com_initialized = False
        try:
            import pyttsx3
            import pythoncom
            pythoncom.CoInitialize()
            com_initialized = True
            engine = pyttsx3.init()
            tts_available = True
            raw_voices = engine.getProperty("voices") or []
            for idx, v in enumerate(raw_voices):
                voices_list.append({
                    "id": str(getattr(v, "id", idx)),
                    "name": str(getattr(v, "name", f"Voice {idx}")),
                    "languages": getattr(v, "languages", [])
                })
            engine.stop()
        except Exception:
            pass
        finally:
            if com_initialized:
                try:
                    import pythoncom
                    pythoncom.CoUninitialize()
                except Exception:
                    pass

        try:
            import speech_recognition as sr  # noqa: F401
            stt_available = True
        except Exception:
            pass

        try:
            whisper_available = get_whisper_model(allow_download=False) is not None
        except Exception:
            pass

        return {
            "status": "online",
            "tts_available": tts_available,
            "stt_available": stt_available,
            "whisper_available": whisper_available,
            "offline_stt": whisper_available,
            "engine": "pyttsx3/sapi5" if tts_available else "none",
            "voices": voices_list
        }

    return await asyncio.to_thread(_probe_voice)


@app.post("/api/voice/transcribe")
async def voice_transcribe(audio: UploadFile = File(...), lang: str = Form("auto")):
    """
    Hybrid High-Accuracy Speech Recognition supporting English, Tamil, and Bilingual (EN+TA).
    Uses Google Speech Recognition (en-IN / ta-IN) when online for high Tamil/English accuracy
    across all browsers (including Brave/Firefox/Edge/Chrome), with automatic offline
    faster-whisper fallback.
    """
    import io
    import wave
    from concurrent.futures import ThreadPoolExecutor

    try:
        import numpy as np
    except ModuleNotFoundError:
        return {
            "status": "error",
            "message": "Server dependency missing: numpy. Install requirements and restart the web server."
        }

    content = await audio.read()
    if not content or len(content) < 44:
        return {"status": "error", "message": "Empty or corrupted audio stream"}

    try:
        with wave.open(io.BytesIO(content), "rb") as wf:
            n_channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            framerate = wf.getframerate()
            frames = wf.readframes(wf.getnframes())
    except wave.Error as err:
        return {"status": "error", "message": f"Unsupported audio format: {err}"}

    try:
        if sampwidth == 2:
            samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        elif sampwidth == 1:
            samples = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
        elif sampwidth == 4:
            samples = np.frombuffer(frames, dtype=np.int32).astype(np.float32) / 2147483648.0
        else:
            samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0

        if n_channels > 1:
            samples = samples.reshape(-1, n_channels).mean(axis=1)

        if len(samples) == 0:
            return {"status": "success", "text": "", "language": lang, "engine": "none"}

        # Resample to 16000 Hz if recorded at 44.1k / 48k
        if framerate != 16000:
            target_len = int(len(samples) * 16000 / framerate)
            samples = np.interp(
                np.linspace(0, len(samples), target_len, endpoint=False),
                np.arange(len(samples)),
                samples
            ).astype(np.float32)

        # Remove DC offset & check real RMS/peak energy
        samples = samples - float(np.mean(samples))
        peak = float(np.max(np.abs(samples)))
        rms = float(np.sqrt(np.mean(samples * samples)))
        if peak < 0.002 or rms < 0.0005:
            return {"status": "success", "text": "", "language": lang, "engine": "silence_gate"}

        # Trim excessive silence at start/end while keeping 250ms padding around speech
        active_idx = np.where(np.abs(samples) > max(0.006, peak * 0.05))[0]
        if len(active_idx) > 0:
            pad_samples = int(16000 * 0.25)
            start_idx = max(0, int(active_idx[0]) - pad_samples)
            end_idx = min(len(samples), int(active_idx[-1]) + pad_samples)
            samples = samples[start_idx:end_idx]

        # RMS loudness normalization (avoids amplifying single-sample clicks like peak-only gain)
        rms = float(np.sqrt(np.mean(samples * samples)))
        if rms > 1e-4 and rms < 0.09:
            gain = min(6.0, 0.09 / rms)
            samples = np.clip(samples * gain, -0.95, 0.95).astype(np.float32)

        norm_lang = (lang or "auto").strip().lower()
        is_auto = norm_lang in ("auto", "en-ta", "bilingual", "")
        is_tamil = norm_lang.startswith("ta")

        # Re-encode clean 16kHz PCM WAV with 200ms leading & trailing silence for ASR accuracy
        edge_pad = np.zeros(int(16000 * 0.20), dtype=np.float32)
        padded_samples = np.concatenate([edge_pad, samples, edge_pad])
        norm_pcm = (np.clip(padded_samples, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()
        wav_buf = io.BytesIO()
        with wave.open(wav_buf, "wb") as out_wf:
            out_wf.setnchannels(1)
            out_wf.setsampwidth(2)
            out_wf.setframerate(16000)
            out_wf.writeframes(norm_pcm)
        norm_wav_bytes = wav_buf.getvalue()

        def _gemini_audio_sr():
            client, _ = get_gemini_client()
            if client is None:
                return [], True
            try:
                from google.genai import types
                if is_tamil:
                    lang_instruction = "Transcribe the exact spoken words in Tamil script (தமிழ்) or English loanwords if spoken."
                elif is_auto:
                    lang_instruction = "Transcribe the exact spoken words in English, Tamil, or romanized Tanglish (e.g., 'youtube open pannu', 'close youtube')."
                else:
                    lang_instruction = f"Transcribe the exact spoken words in {lang} English."

                prompt = (
                    f"{lang_instruction} "
                    "This is a short voice command or question for a Windows AI assistant (common terms: YouTube, Chrome, Brave, Edge, WhatsApp, Gmail, Spotify, VS Code, ChatGPT, WiFi, alarm, timer). "
                    "Output ONLY the exact transcribed words with no quotes, markdown, or explanation. If only silence/noise, output empty."
                )
                for model_name in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite"):
                    try:
                        resp = client.models.generate_content(
                            model=model_name,
                            contents=[
                                types.Part.from_bytes(data=norm_wav_bytes, mime_type="audio/wav"),
                                prompt,
                            ],
                            config=types.GenerateContentConfig(
                                temperature=0.0,
                                max_output_tokens=64,
                                http_options=types.HttpOptions(timeout=4500),
                            ),
                        )
                        txt = (getattr(resp, "text", None) or "").strip()
                        if txt and txt.lower() not in ("empty", "(silence)", "silence", "none"):
                            return [{
                                "text": txt,
                                "confidence": 0.94,
                                "language": "ta-IN" if is_tamil else ("en-ta" if is_auto else lang),
                                "engine": f"gemini/{model_name}",
                            }], False
                        return [], False
                    except Exception as mod_err:
                        err_str = str(mod_err).lower()
                        if "not_found" in err_str or "404" in err_str:
                            continue
                        return [], True
                return [], True
            except Exception:
                return [], True

        def _google_sr_single(lang_code: str):
            import speech_recognition as sr
            rec = sr.Recognizer()
            rec.operation_timeout = 7.0
            with sr.AudioFile(io.BytesIO(norm_wav_bytes)) as src:
                audio_data = rec.record(src)
            try:
                raw = rec.recognize_google(audio_data, language=lang_code, show_all=True)
                if isinstance(raw, dict) and raw.get("alternative"):
                    candidates = []
                    for idx, alt in enumerate(raw["alternative"][:5]):
                        transcript = (alt.get("transcript") or "").strip()
                        if not transcript:
                            continue
                        conf = alt.get("confidence")
                        score = float(conf) if conf is not None else max(0.55, 0.90 - (idx * 0.08))
                        candidates.append({
                            "text": transcript,
                            "confidence": score,
                            "language": lang_code,
                            "engine": f"google-asr/{lang_code}",
                        })
                    return candidates, False
                return [], False
            except sr.UnknownValueError:
                return [], False
            except sr.RequestError:
                return [], True

        def _run_whisper_candidate():
            model = get_whisper_model(allow_download=True)
            if not model:
                return None

            whisper_lang = None if is_auto else ("ta" if is_tamil else "en")
            segments, info = model.transcribe(
                padded_samples,
                language=whisper_lang,
                beam_size=5,
                temperature=0.0,
                condition_on_previous_text=False,
                repetition_penalty=1.15,
                no_repeat_ngram_size=3,
                compression_ratio_threshold=2.2,
                no_speech_threshold=0.55,
                log_prob_threshold=-0.8,
                vad_filter=True,
                vad_parameters={"threshold": 0.30, "min_silence_duration_ms": 250},
                initial_prompt=(
                    "Short voice command for a Windows assistant. Common commands and apps: "
                    "open YouTube, close YouTube, Chrome, Brave, Edge, WhatsApp, Gmail, Spotify, ChatGPT, VS Code, alarm, timer."
                ),
            )
            raw_text = " ".join(s.text.strip() for s in segments).strip()
            # Collapse runaway Tamil/English Whisper repetition loops
            raw_text = re.sub(r"(.{2,18}?)\1{3,}", r"\1", raw_text).strip()
            if not raw_text:
                return None
            return {
                "text": raw_text,
                "confidence": float(getattr(info, "language_probability", 0.0) or 0.0),
                "language": (getattr(info, "language", None) or lang),
                "engine": f"faster-whisper/{_whisper_model_name or 'tiny'}",
            }

        def _run_transcribe():
            # Tier 1: Parallel Gemini Flash Audio + Google Speech Recognition (fast & accurate for EN + Tamil + Tanglish)
            online_candidates = []
            online_errors = []
            if is_online():
                try:
                    if is_auto:
                        lang_codes = ["en-IN", "ta-IN"]
                    else:
                        sr_lang = "ta-IN" if is_tamil else (lang if "-" in lang else "en-IN")
                        lang_codes = [sr_lang]

                    from concurrent.futures import wait as cf_wait, FIRST_COMPLETED
                    import time as _time
                    pool = ThreadPoolExecutor(max_workers=1 + len(lang_codes))
                    try:
                        gem_future = pool.submit(_gemini_audio_sr)
                        g_futures = {code: pool.submit(_google_sr_single, code) for code in lang_codes}
                        pending = {gem_future, *g_futures.values()}
                        deadline = _time.time() + 10.0

                        while pending and _time.time() < deadline:
                            rem = max(0.05, deadline - _time.time())
                            done_now, pending = cf_wait(pending, timeout=rem, return_when=FIRST_COMPLETED)
                            if not done_now:
                                break
                            for fut in done_now:
                                try:
                                    cands, had_err = fut.result(timeout=0)
                                    online_candidates.extend(cands)
                                    online_errors.append(had_err)
                                except Exception as fut_exc:
                                    online_errors.append(True)
                                    print(f"[!] Cloud ASR notice: {fut_exc!r}")

                            cur_best = _pick_best_transcript_candidate(online_candidates)
                            if cur_best:
                                # Immediate fast exit on strong verified English/Tanglish command or once Gemini finishes
                                if cur_best["command_score"] >= 9:
                                    break
                                if gem_future not in pending and cur_best["command_score"] >= 4:
                                    break

                        for fut in pending:
                            online_errors.append(True)
                    finally:
                        pool.shutdown(wait=False, cancel_futures=True)

                    best_online = _pick_best_transcript_candidate(online_candidates)
                    if best_online:
                        return best_online["normalized"], best_online["language"], False, best_online["engine"]
                    if online_errors and not all(online_errors):
                        return "", lang, False, "online-asr/no-speech"
                except Exception as sr_err:
                    print(f"[!] Online ASR pipeline notice: {sr_err}")

            # Tier 2: Offline faster-whisper fallback (only when offline or all online engines errored)
            whisper_candidate = _run_whisper_candidate()
            best_whisper = _pick_best_transcript_candidate([whisper_candidate] if whisper_candidate else [])
            if best_whisper:
                return best_whisper["normalized"], best_whisper["language"], True, best_whisper["engine"]

            if online_errors and not all(online_errors):
                return "", lang, False, "online-asr/no-speech"
            return "", lang, True, "unavailable"

        transcribed_text, detected_lang, used_offline, engine_used = await asyncio.to_thread(_run_transcribe)
        if engine_used == "unavailable":
            return {"status": "error", "message": "No speech recognition engine available on host"}

        return {
            "status": "success",
            "text": transcribed_text,
            "language": detected_lang or lang,
            "offline": used_offline,
            "engine": engine_used
        }

    except Exception as err:
        print(f"[!] Speech transcribe error: {err}")
        return {"status": "error", "message": str(err)}


@app.post("/api/voice/speak")
async def voice_speak(req: VoiceSpeakRequest):
    """Speaks text aloud using local Windows SAPI5 / pyttsx3 backend."""
    import re
    import threading

    text = (req.text or "").strip()
    if not text:
        return {"status": "error", "message": "No text provided"}

    # Strip markdown code blocks, links, formatting
    clean = re.sub(r"```[\s\S]*?```", "Code block omitted.", text)
    clean = re.sub(r"[*_#~>`]", "", clean)
    clean = re.sub(r"https?://\S+", "link", clean).strip()
    if not clean:
        return {"status": "error", "message": "Text is empty after markdown cleaning"}

    def _speak_worker(clean_text: str, voice_idx: int, rate: int):
        com_initialized = False
        try:
            import pyttsx3
            import pythoncom
            pythoncom.CoInitialize()
            com_initialized = True
            engine = pyttsx3.init()
            engine.setProperty("rate", rate)
            voices = engine.getProperty("voices") or []
            if voices and 0 <= voice_idx < len(voices):
                engine.setProperty("voice", voices[voice_idx].id)
            engine.say(clean_text)
            engine.runAndWait()
            engine.stop()
        except Exception as err:
            print(f"[!] pyttsx3 background speech error: {err}")
        finally:
            if com_initialized:
                try:
                    import pythoncom
                    pythoncom.CoUninitialize()
                except Exception:
                    pass

    t = threading.Thread(target=_speak_worker, args=(clean, req.voice_index, req.rate), daemon=True)
    t.start()

    return {"status": "success", "message": "Voice synthesis triggered", "preview": clean[:80]}


# WebSocket Manager for Real-Time Streaming & Telemetry Push
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []
        self._locks: Dict[WebSocket, asyncio.Lock] = {}
        self._shutdown_task: Optional[asyncio.Task] = None
        self._has_had_connection: bool = False

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
        self._locks[websocket] = asyncio.Lock()
        self._has_had_connection = True
        self.cancel_shutdown_timer()

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        self._locks.pop(websocket, None)
        # If all browser windows/tabs closed after at least one connected session, schedule auto-shutdown
        if self._has_had_connection and len(self.active_connections) == 0:
            self.schedule_shutdown(delay=12.0)

    def cancel_shutdown_timer(self):
        if self._shutdown_task and not self._shutdown_task.done():
            self._shutdown_task.cancel()
            self._shutdown_task = None

    def schedule_shutdown(self, delay: float = 12.0):
        self.cancel_shutdown_timer()
        try:
            loop = asyncio.get_running_loop()
            self._shutdown_task = loop.create_task(self._delayed_shutdown(delay))
        except RuntimeError:
            pass

    async def _delayed_shutdown(self, delay: float):
        try:
            await asyncio.sleep(delay)
            if len(self.active_connections) == 0 and self._has_had_connection:
                print("\n" + "=" * 64)
                print("  🔌 All browser windows/tabs closed.")
                print("  🛑 Shutting down KIRAHT AI server process gracefully...")
                print("=" * 64 + "\n")
                try:
                    save_chat_history(load_chat_history())
                except Exception:
                    pass
                os._exit(0)
        except asyncio.CancelledError:
            pass

    async def send_json(self, websocket: WebSocket, data: dict):
        lock = self._locks.get(websocket)
        if lock:
            async with lock:
                try:
                    await websocket.send_text(json.dumps(data, ensure_ascii=False))
                except Exception:
                    pass
        else:
            try:
                await websocket.send_text(json.dumps(data, ensure_ascii=False))
            except Exception:
                pass


manager = ConnectionManager()


@app.post("/api/system/client-exit")
async def client_exit():
    """Triggered via navigator.sendBeacon when HUD window/tab unloads."""
    if manager._has_had_connection and len(manager.active_connections) == 0:
        manager.schedule_shutdown(delay=10.0)
    return {"status": "closing"}


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)

    # Initial payload on client connection
    try:
        # 1. Telemetry
        telem = await asyncio.to_thread(get_system_telemetry)
        await manager.send_json(websocket, {"type": "telemetry", "data": telem})

        # 2. Past Chat History
        history = load_chat_history()
        await manager.send_json(websocket, {"type": "chat_history", "messages": history})

        # 3. Status READY + live computer-use state
        await manager.send_json(websocket, {
            "type": "status",
            "state": "READY",
            "detail": "KIRAHT AI Online",
        })
        try:
            from computer_use import state_bus
            await manager.send_json(websocket, {"type": "cu_state", **state_bus.current().to_dict()})
        except Exception:
            pass
    except Exception as err:
        print(f"[!] WebSocket handshake error: {err}")

    # Background task to push live telemetry + live computer-use state
    async def telemetry_pusher():
        last_cu_ts = 0.0
        tick = 0
        while True:
            try:
                await asyncio.sleep(0.5)
                if websocket not in manager.active_connections:
                    break
                tick += 1
                try:
                    from computer_use import state_bus
                    snap = state_bus.current()
                    if snap.timestamp != last_cu_ts:
                        last_cu_ts = snap.timestamp
                        await manager.send_json(websocket, {"type": "cu_state", **snap.to_dict()})
                except Exception:
                    pass
                if tick % 3 == 0:
                    live_telem = await asyncio.to_thread(get_system_telemetry)
                    await manager.send_json(websocket, {"type": "telemetry", "data": live_telem})
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(1.0)

    push_task = asyncio.create_task(telemetry_pusher())

    active_stream_task = None
    try:
        while True:
            raw_data = await websocket.receive_text()
            if not raw_data:
                continue

            try:
                msg_obj = json.loads(raw_data)
            except Exception:
                msg_obj = {"type": "chat", "message": raw_data}

            msg_type = msg_obj.get("type", "chat")

            if msg_type == "ping":
                await manager.send_json(websocket, {"type": "pong"})
                continue

            if msg_type == "clear_chat":
                clear_chat_history()
                await manager.send_json(websocket, {"type": "chat_cleared"})
                await manager.send_json(websocket, {
                    "type": "activity",
                    "actor": "User",
                    "action": "Clear Chat",
                    "detail": "Conversation history reset"
                })
                continue

            if msg_type == "reminder_action":
                rem_id = msg_obj.get("id", "")
                action = msg_obj.get("action", "accept")
                snooze_mins = msg_obj.get("snooze_minutes")
                from reminder_tools import record_reminder_response
                ok, resp_str = record_reminder_response(rem_id, action, snooze_minutes=snooze_mins)
                await manager.send_json(websocket, {
                    "type": "activity",
                    "actor": "User",
                    "action": f"Reminder {action.capitalize()}",
                    "detail": resp_str
                })
                await manager.send_json(websocket, {
                    "type": "chat_message",
                    "role": "assistant",
                    "content": f"Sir, {resp_str}",
                    "timestamp": datetime.datetime.now().strftime("%I:%M %p"),
                    "meta": {"engine": "reminder", "source_label": "KIRAHT REMINDER"}
                })
                continue

            if msg_type == "guardian_action":
                g_act = str(msg_obj.get("action") or "inspect").strip().lower()
                top_procs = msg_obj.get("top_processes") or []
                if g_act == "inspect":
                    lines = [
                        f"- **{p.get('name')}** (PID `{p.get('pid')}`): CPU `{p.get('cpu_percent', 0)}%`, RAM `{p.get('ram_mb', 0)} MB`"
                        for p in top_procs
                    ]
                    if not lines:
                        from core import _get_top_resource_processes
                        top_live = await asyncio.to_thread(_get_top_resource_processes, "CPU", 3)
                        lines = [
                            f"- **{p.get('name')}** (PID `{p.get('pid')}`): CPU `{p.get('cpu_percent', 0)}%`, RAM `{p.get('ram_mb', 0)} MB`"
                            for p in top_live
                        ]
                    detail_msg = "Sir, top resource-consuming processes right now:\n" + "\n".join(lines)
                    await manager.send_json(websocket, {
                        "type": "chat_message",
                        "role": "assistant",
                        "content": detail_msg,
                        "timestamp": datetime.datetime.now().strftime("%I:%M %p"),
                        "meta": {"engine": "guardian", "source_label": "SYSTEM GUARDIAN"}
                    })
                continue

            if msg_type == "quick_action":
                act_name = msg_obj.get("action", "")
                await manager.send_json(websocket, {
                    "type": "activity",
                    "actor": "User",
                    "action": "Action Trigger",
                    "detail": act_name.replace("_", " ").upper(),
                })
                req_obj = QuickActionRequest(action=act_name)
                res = await handle_quick_action(req_obj)

                await manager.send_json(websocket, {
                    "type": "activity",
                    "actor": "Tool",
                    "action": res.get("action", act_name),
                    "detail": f"Execution complete ({res.get('meta', {}).get('source_label', 'TOOL')})",
                })
                await manager.send_json(websocket, {
                    "type": "chat_message",
                    "role": "assistant",
                    "content": res.get("result", ""),
                    "timestamp": datetime.datetime.now().strftime("%I:%M %p"),
                    "meta": res.get("meta", {}),
                })
                # Always dispatch stream_end and ready status so frontend button resets from STOP to EXECUTE
                await manager.send_json(websocket, {
                    "type": "stream_end",
                    "full_text": res.get("result", ""),
                    "meta": res.get("meta", {}),
                })
                await manager.send_json(websocket, {
                    "type": "status",
                    "state": "READY",
                    "detail": "Ready",
                })
                continue

            if msg_type in ("cancel", "cancel_generation"):
                if active_stream_task and not active_stream_task.done():
                    active_stream_task.cancel()
                    active_stream_task = None
                    await manager.send_json(websocket, {
                        "type": "activity",
                        "actor": "User",
                        "action": "Cancel Response",
                        "detail": "Streaming aborted by user",
                    })
                    await manager.send_json(websocket, {
                        "type": "stream_end",
                        "full_text": "[Response cancelled by user]",
                        "meta": {"engine": "system", "source_label": "CANCELLED"},
                    })
                    await manager.send_json(websocket, {
                        "type": "status",
                        "state": "READY",
                        "detail": "Ready",
                    })
                continue

            if msg_type == "chat":
                user_text = msg_obj.get("message", "").strip()
                if not user_text:
                    continue

                # Echo user message immediately to the frontend
                await manager.send_json(websocket, {
                    "type": "chat_message",
                    "role": "user",
                    "content": user_text,
                    "timestamp": datetime.datetime.now().strftime("%I:%M %p"),
                })

                # Cancel any previous in-flight task
                if active_stream_task and not active_stream_task.done():
                    active_stream_task.cancel()

                # Stream response inside a cancellable background task
                async def stream_worker(prompt: str):
                    has_sent_done = False
                    try:
                        async for event in process_user_message_stream(prompt):
                            event_type = event.get("type")

                            if event_type == "status":
                                await manager.send_json(websocket, {
                                    "type": "status",
                                    "state": event.get("state"),
                                    "detail": event.get("detail", ""),
                                })

                            elif event_type == "activity":
                                await manager.send_json(websocket, {
                                    "type": "activity",
                                    "actor": event.get("actor", "System"),
                                    "action": event.get("action", ""),
                                    "detail": event.get("detail", ""),
                                    "timestamp": datetime.datetime.now().strftime("%I:%M:%S %p"),
                                })

                            elif event_type == "timer_start":
                                await manager.send_json(websocket, {
                                    "type": "start_timer",
                                    "seconds": event.get("seconds", 60),
                                    "label": event.get("label", "Timer"),
                                })

                            elif event_type == "chunk":
                                await manager.send_json(websocket, {
                                    "type": "stream_chunk",
                                    "chunk": event.get("text", ""),
                                })

                            elif event_type == "done":
                                has_sent_done = True
                                await manager.send_json(websocket, {
                                    "type": "stream_end",
                                    "full_text": event.get("full_text", ""),
                                    "meta": event.get("meta", {}),
                                })
                    except asyncio.CancelledError:
                        pass
                    except Exception as stream_err:
                        err_msg = f"Sir, an error occurred while processing command: {stream_err}"
                        await manager.send_json(websocket, {
                            "type": "activity",
                            "actor": "System",
                            "action": "Execution Error",
                            "detail": str(stream_err)[:100],
                        })
                        await manager.send_json(websocket, {
                            "type": "stream_chunk",
                            "chunk": err_msg,
                        })
                        await manager.send_json(websocket, {
                            "type": "stream_end",
                            "full_text": err_msg,
                            "meta": {"engine": "system", "source_label": "SYSTEM ERROR"},
                        })
                        has_sent_done = True
                    finally:
                        if not has_sent_done:
                            try:
                                await manager.send_json(websocket, {
                                    "type": "stream_end",
                                    "full_text": "",
                                    "meta": {"engine": "system", "source_label": "COMPLETE"},
                                })
                                await manager.send_json(websocket, {
                                    "type": "status",
                                    "state": "READY",
                                    "detail": "Ready",
                                })
                            except Exception:
                                pass

                active_stream_task = asyncio.create_task(stream_worker(user_text))

    except WebSocketDisconnect:
        pass
    except Exception as err:
        pass
    finally:
        if active_stream_task and not active_stream_task.done():
            active_stream_task.cancel()
        manager.disconnect(websocket)
        push_task.cancel()


def free_port(port: int = 8000) -> None:
    """
    Checks if the specified port is occupied by a stale process and frees it.
    """
    try:
        import subprocess
        import time
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", f"(Get-NetTCPConnection -LocalPort {port} -ErrorAction SilentlyContinue).OwningProcess"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=0x08000000 if os.name == "nt" else 0,
            timeout=3,
        )
        pids = [p.strip() for p in res.stdout.split() if p.strip().isdigit()]
        current_pid = str(os.getpid())
        for pid in pids:
            if pid != current_pid and pid != "0":
                print(f"[*] Reclaiming port {port} from stale process (PID {pid})...")
                subprocess.run(
                    ["taskkill", "/F", "/PID", pid],
                    capture_output=True,
                    creationflags=0x08000000 if os.name == "nt" else 0,
                    timeout=2,
                )
                time.sleep(0.5)
    except Exception:
        pass


def _auto_open_browser(url: str, delay: float = 1.0) -> None:
    """Opens the Web HUD in default browser after server initializes."""
    import time
    import webbrowser
    time.sleep(delay)
    try:
        webbrowser.open(url)
    except Exception:
        pass


def run_server(host: str = "127.0.0.1", port: int = 8000):
    """Starts the FastAPI Web HUD local server with auto-port conflict resolution."""
    free_port(port)
    url = f"http://{host}:{port}"
    print("=" * 64)
    print("  ⚡ KIRAHT AI - Web HUD Server")
    print(f"  🌐 Running locally on: {url}")
    print(f"  🔌 WebSocket Stream   : ws://{host}:{port}/ws")
    print(f"  🛡️ Security Mode      : Localhost-Only")
    print("=" * 64)
    import threading
    try:
        from global_hotkeys import start_global_hotkeys
        start_global_hotkeys()
    except Exception as hk_err:
        print(f"[!] Global hotkeys warning: {hk_err}")
    if "--no-orb" not in sys.argv and os.getenv("KIRAHT_NO_ORB", "0").strip() != "1":
        try:
            from floating_orb import launch_orb_process
            launch_orb_process(expanded=False)
        except Exception as orb_err:
            print(f"[!] Floating Orb warning: {orb_err}")
    threading.Thread(target=_auto_open_browser, args=(url,), daemon=True).start()
    dev_reload = os.getenv("KIRAHT_DEV_RELOAD", "0").strip() == "1"
    uvicorn_kwargs: Dict[str, Any] = {
        "host": host,
        "port": port,
        "log_level": "warning",
    }
    if dev_reload:
        uvicorn_kwargs["reload"] = True
        uvicorn_kwargs["reload_includes"] = ["*.py"]
    try:
        uvicorn.run("web_server:app", **uvicorn_kwargs)
    except OSError as err:
        if "10048" in str(err):
            print(f"\n[!] Port {port} is occupied. Attempting cleanup and retry...")
            free_port(port)
            uvicorn.run("web_server:app", **uvicorn_kwargs)
        else:
            raise err


if __name__ == "__main__":
    run_server()
