"""Closed-loop DesktopActions for KIRAHT AI (Phase 3).

Combines Phase 1 (KillSwitch, SafetyGate, ActionExecutor, tagged SendInput),
Phase 2 (observe_screen, find_element, screen_changed, EN/TA/Tanglish intent),
and KIRAHT's existing launchers/tools without duplicating implementations.
"""

from __future__ import annotations

import time
import urllib.parse
import webbrowser
from typing import Any, Callable

from .executor import ActionExecutor, ActionResult
from .killswitch import KillSwitch
from .safety_gate import SafetyGate
from .screen_observer import ScreenObservation, find_element, observe_screen, screen_changed
from .state import StateBus, state_bus
from .win_input import WindowsInputBackend

SITE_SEARCH_URLS: dict[str, str] = {
    "youtube": "https://www.youtube.com/results?search_query={q}",
    "google": "https://www.google.com/search?q={q}",
    "github": "https://github.com/search?q={q}",
    "amazon": "https://www.amazon.in/s?k={q}",
    "wikipedia": "https://en.wikipedia.org/wiki/Special:Search?search={q}",
    "reddit": "https://www.reddit.com/search/?q={q}",
    "bing": "https://www.bing.com/search?q={q}",
    "duckduckgo": "https://duckduckgo.com/?q={q}",
}


def build_site_search_url(site: str, query: str) -> str:
    """Build a direct search URL for a site (defaults to Google site-scoped search)."""
    s = (site or "google").strip().lower().replace("www.", "").replace(".com", "")
    q = urllib.parse.quote_plus((query or "").strip())
    template = SITE_SEARCH_URLS.get(s)
    if template:
        return template.format(q=q)
    return f"https://www.google.com/search?q={urllib.parse.quote_plus(f'{site} {query}'.strip())}"


def _open_url_in_browser(url: str, browser: str = "") -> dict[str, Any]:
    """Open a URL in the requested browser (or system default via webbrowser)."""
    b = (browser or "").strip().lower()
    if b in {"chrome", "google chrome"}:
        try:
            from tools import open_url_in_chrome
            ok = bool(open_url_in_chrome(url))
            return {"opened": ok, "url": url, "browser": "chrome"}
        except Exception:
            pass
    ok = bool(webbrowser.open(url, new=2))
    return {"opened": ok, "url": url, "browser": b or "default"}


class DesktopActions:
    """High-level verified desktop & web actions routed through ActionExecutor."""

    def __init__(
        self,
        *,
        executor: ActionExecutor | None = None,
        backend: Any | None = None,
        killswitch: KillSwitch | None = None,
        safety_gate: SafetyGate | None = None,
        bus: StateBus | None = None,
        observer: Callable[[], ScreenObservation | None] | None = None,
        dry_run: bool = False,
        settle_s: float = 0.25,
    ) -> None:
        self.killswitch = killswitch or KillSwitch()
        self.safety_gate = safety_gate or SafetyGate()
        self.bus = bus or state_bus
        self.executor = executor or ActionExecutor(
            killswitch=self.killswitch,
            safety_gate=self.safety_gate,
            bus=self.bus,
            dry_run=dry_run,
        )
        self._backend = backend
        self._observer = observer or (lambda: observe_screen(bus=self.bus, include_png=True))
        self.settle_s = settle_s

    @property
    def backend(self) -> Any:
        if self._backend is None:
            self._backend = WindowsInputBackend()
        return self._backend

    def click_at(
        self,
        x: float,
        y: float,
        *,
        button: str = "left",
        count: int = 1,
        target_label: str = "",
        verify_change: bool = False,
    ) -> ActionResult:
        before = self._observer() if (verify_change and not self.executor.dry_run) else None

        def _act() -> dict[str, Any]:
            self.backend.click(x, y, button=button, count=count)
            if verify_change and self.settle_s > 0:
                time.sleep(self.settle_s)
            return {"x": x, "y": y, "button": button, "count": count}

        def _verify(_out: Any) -> bool:
            if not verify_change:
                return True
            after = self._observer()
            return screen_changed(before, after)

        return self.executor.execute(
            "click",
            _act,
            verify=_verify if verify_change else None,
            target_label=target_label,
            detail=f"Clicking {target_label or f'({int(x)}, {int(y)})'}",
        )

    def click_element(
        self,
        query: str,
        *,
        role: str | None = None,
        button: str = "left",
        verify_change: bool = True,
    ) -> ActionResult:
        obs = self._observer()
        el = find_element(obs, query, role=role)
        if el is None:
            return ActionResult(
                action="click_element",
                status="FAILED",
                verified=False,
                error=f"Could not find UI element matching {query!r}.",
            )
        return self.click_at(
            float(el["x"]),
            float(el["y"]),
            button=button,
            target_label=str(el.get("name") or query),
            verify_change=verify_change,
        )

    def type_text(
        self,
        text: str,
        *,
        is_send_message: bool = False,
        confirmed: bool = False,
    ) -> ActionResult:
        return self.executor.execute(
            "type",
            lambda: self.backend.type_text(text) or {"typed_chars": len(text)},
            text=text,
            is_send_message=is_send_message,
            confirmed=confirmed,
            detail=f"Typing {len(text)} character(s)",
        )

    def press_keys(
        self,
        keys: list[str],
        *,
        target_label: str = "",
        is_send_message: bool = False,
        confirmed: bool = False,
    ) -> ActionResult:
        return self.executor.execute(
            "press",
            lambda: self.backend.press(keys) or {"keys": list(keys)},
            target_label=target_label,
            is_send_message=is_send_message,
            confirmed=confirmed,
            detail=f"Pressing {'+'.join(keys)}",
        )

    def scroll(self, dy: int = -4, dx: int = 0) -> ActionResult:
        return self.executor.execute(
            "scroll",
            lambda: self.backend.scroll(dy=dy, dx=dx) or {"dx": dx, "dy": dy},
            detail=f"Scrolling (dy={dy}, dx={dx})",
        )

    def open_app(self, app_name: str, call_me: str = "Sir") -> ActionResult:
        def _act() -> dict[str, Any]:
            from tools import launch_desktop_app
            ok, msg = launch_desktop_app(app_name, call_me=call_me)
            return {"opened": bool(ok), "message": msg, "app": app_name}

        return self.executor.execute(
            "open_app",
            _act,
            verify=lambda out: bool(out and out.get("opened")),
            text=app_name,
            detail=f"Opening {app_name}",
        )

    def open_and_search_site(self, site: str, query: str, browser: str = "") -> ActionResult:
        url = build_site_search_url(site, query)
        return self.executor.execute(
            "search_site",
            lambda: _open_url_in_browser(url, browser=browser),
            verify=lambda out: bool(out and out.get("opened")),
            text=query,
            detail=f"Searching {site} for {query}",
        )

    def send_app_message(
        self,
        app: str,
        target: str,
        message: str,
        *,
        confirmed: bool = False,
        call_me: str = "Sir",
    ) -> ActionResult:
        """Send a message via existing KIRAHT WhatsApp tool, gated by SafetyGate."""

        def _act() -> dict[str, Any]:
            if app.lower() == "whatsapp":
                from system_tools import send_whatsapp_message
                resp = send_whatsapp_message(target, message, call_me=call_me, auto_send=True)
                ok = not str(resp).lower().startswith(("sorry", "error", "failed", "could not"))
                return {"sent": ok, "app": app, "target": target, "response": str(resp)}
            return {"sent": False, "app": app, "target": target, "response": f"Direct send not yet configured for {app}."}

        return self.executor.execute(
            "send_message",
            _act,
            verify=lambda out: bool(out and out.get("sent")),
            text=message,
            target_label=f"Send to {target}",
            is_send_message=True,
            confirmed=confirmed,
            detail=f"Sending message to {target} on {app}",
        )

    def run_intent(self, user_text: str, *, confirmed: bool = False, call_me: str = "Sir") -> ActionResult:
        """Classify an English/Tamil/Tanglish command and execute the real action."""
        from intent_planner import classify_user_intent

        plan = classify_user_intent(user_text)
        if plan.intent == "launch_app":
            return self.open_app(plan.app, call_me=call_me)
        if plan.intent == "search_site":
            return self.open_and_search_site(plan.app, plan.payload)
        if plan.intent == "open_in_browser":
            url = plan.target if plan.target.startswith(("http://", "https://")) else build_site_search_url("google", plan.target)
            return self.executor.execute(
                "open_in_browser",
                lambda: _open_url_in_browser(url, browser=plan.browser),
                verify=lambda out: bool(out and out.get("opened")),
                detail=f"Opening {plan.target} in {plan.browser}",
            )
        if plan.intent == "send_app_message":
            return self.send_app_message(plan.app, plan.target, plan.payload, confirmed=confirmed, call_me=call_me)
        if plan.intent == "type_app_message":
            res = self.open_app(plan.app, call_me=call_me)
            if res.status != "COMPLETED":
                return res
            if plan.payload:
                return self.type_text(plan.payload, is_send_message=False, confirmed=confirmed)
            return res
        return ActionResult(
            action=plan.intent,
            status="FAILED",
            verified=False,
            error=f"Intent '{plan.intent}' is handled by chat/LLM rather than direct desktop action.",
        )
