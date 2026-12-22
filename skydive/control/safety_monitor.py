"""Human-in-the-loop safety monitor: physical mouse takeover, auto-resume, and Double-Esc kill-switch."""

from __future__ import annotations

import math
import threading
import time
from typing import Callable, Optional

from skydive.platform.win32_utils import get_physical_cursor_pos


class SafetyMonitor:
    """Monitors physical mouse takeover and global keyboard shortcuts (Esc×2, Ctrl+Shift+Space)."""

    def __init__(
        self,
        double_esc_window_ms: int = 800,
        takeover_enabled: bool = True,
        takeover_distance_px: int = 42,
        auto_resume_enabled: bool = True,
        auto_resume_delay_sec: float = 2.5,
        toggle_hotkey: str = "<ctrl>+<shift>+<space>",
        on_emergency_stop: Optional[Callable[[], None]] = None,
        on_human_takeover: Optional[Callable[[], None]] = None,
        on_human_resume: Optional[Callable[[], None]] = None,
        on_toggle_hud: Optional[Callable[[], None]] = None,
        cursor_provider: Callable[[], Optional[tuple[int, int]]] = get_physical_cursor_pos,
    ) -> None:
        self.double_esc_window_ms = double_esc_window_ms
        self.takeover_enabled = takeover_enabled
        self.takeover_distance_px = takeover_distance_px
        self.auto_resume_enabled = auto_resume_enabled
        self.auto_resume_delay_sec = auto_resume_delay_sec
        self.toggle_hotkey = toggle_hotkey

        self.on_emergency_stop = on_emergency_stop
        self.on_human_takeover = on_human_takeover
        self.on_human_resume = on_human_resume
        self.on_toggle_hud = on_toggle_hud
        self._cursor_provider = cursor_provider

        self._lock = threading.Lock()
        self._last_esc_ts: float = 0.0
        self._expected_cursor: Optional[tuple[int, int]] = None
        self._agent_executing: bool = False
        self._in_takeover: bool = False
        self._last_human_observed_pos: Optional[tuple[int, int]] = None
        self._last_human_move_ts: float = 0.0

        self._running = False
        self._poll_thread: Optional[threading.Thread] = None
        self._kb_listener = None
        self._hotkey_listener = None

    @property
    def in_takeover(self) -> bool:
        with self._lock:
            return self._in_takeover

    def set_agent_executing(self, executing: bool) -> None:
        """Mark whether the agent is actively controlling the desktop."""
        pos = self._cursor_provider()
        with self._lock:
            self._agent_executing = executing
            if executing:
                self._in_takeover = False
                self._expected_cursor = pos
            else:
                self._in_takeover = False
                self._expected_cursor = None

    def notify_agent_cursor(self, x: int, y: int) -> None:
        """Called right before/after synthetic cursor movement so takeover detector ignores agent moves."""
        with self._lock:
            self._expected_cursor = (int(x), int(y))

    def clear_takeover(self) -> None:
        pos = self._cursor_provider()
        with self._lock:
            self._in_takeover = False
            self._expected_cursor = pos

    def record_esc_press(self, now: Optional[float] = None) -> bool:
        """Record an Esc press; returns True and triggers emergency stop if double-pressed within window."""
        ts = now if now is not None else time.monotonic()
        triggered = False
        with self._lock:
            delta_ms = (ts - self._last_esc_ts) * 1000.0
            if self._last_esc_ts > 0 and delta_ms <= self.double_esc_window_ms:
                self._last_esc_ts = 0.0
                self._in_takeover = False
                self._agent_executing = False
                triggered = True
            else:
                self._last_esc_ts = ts

        if triggered and self.on_emergency_stop:
            self.on_emergency_stop()
        return triggered

    def poll_cursor_once(self, now: Optional[float] = None) -> Optional[str]:
        """Single cursor check iteration; returns 'takeover', 'resume', or None."""
        if not self.takeover_enabled:
            return None
        pos = self._cursor_provider()
        if pos is None:
            return None
        ts = now if now is not None else time.monotonic()

        event: Optional[str] = None
        with self._lock:
            if not self._agent_executing:
                return None

            if not self._in_takeover:
                if self._expected_cursor is None:
                    self._expected_cursor = pos
                    return None
                dist = math.hypot(
                    pos[0] - self._expected_cursor[0],
                    pos[1] - self._expected_cursor[1],
                )
                if dist > self.takeover_distance_px:
                    self._in_takeover = True
                    self._last_human_observed_pos = pos
                    self._last_human_move_ts = ts
                    event = "takeover"
            else:
                # Currently paused due to human takeover; track when user stops moving mouse
                if (
                    self._last_human_observed_pos is None
                    or math.hypot(
                        pos[0] - self._last_human_observed_pos[0],
                        pos[1] - self._last_human_observed_pos[1],
                    )
                    > 4.0
                ):
                    self._last_human_observed_pos = pos
                    self._last_human_move_ts = ts
                elif (
                    self.auto_resume_enabled
                    and (ts - self._last_human_move_ts) >= self.auto_resume_delay_sec
                ):
                    self._in_takeover = False
                    self._expected_cursor = pos
                    event = "resume"

        if event == "takeover" and self.on_human_takeover:
            self.on_human_takeover()
        elif event == "resume" and self.on_human_resume:
            self.on_human_resume()
        return event

    def start(self) -> None:
        """Start background mouse takeover polling and global keyboard listeners."""
        if self._running:
            return
        self._running = True
        self._poll_thread = threading.Thread(
            target=self._poll_loop, name="SkydiveSafetyPoll", daemon=True
        )
        self._poll_thread.start()
        self._start_keyboard_hooks()

    def stop(self) -> None:
        self._running = False
        for listener in (self._kb_listener, self._hotkey_listener):
            if listener is not None:
                try:
                    listener.stop()
                except Exception:
                    pass
        self._kb_listener = None
        self._hotkey_listener = None

    def _poll_loop(self) -> None:
        while self._running:
            try:
                self.poll_cursor_once()
            except Exception:
                pass
            time.sleep(0.045)

    def _start_keyboard_hooks(self) -> None:
        try:
            from pynput import keyboard

            def _on_press(key) -> None:
                if key == keyboard.Key.esc:
                    self.record_esc_press()

            self._kb_listener = keyboard.Listener(on_press=_on_press)
            self._kb_listener.daemon = True
            self._kb_listener.start()

            if self.toggle_hotkey and self.on_toggle_hud:
                self._hotkey_listener = keyboard.GlobalHotKeys(
                    {self.toggle_hotkey: self.on_toggle_hud}
                )
                self._hotkey_listener.daemon = True
                self._hotkey_listener.start()
        except Exception:
            # Headless or restricted hook environment: UI shortcuts still work inside app
            pass
