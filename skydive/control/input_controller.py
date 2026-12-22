"""Desktop mouse & keyboard execution with smooth trajectories and Turkish Unicode support."""

from __future__ import annotations

import threading
import time
from typing import Optional

from skydive.config import MouseSpeed
from skydive.control.safety_monitor import SafetyMonitor
from skydive.models.actions import ActionType, DesktopAction, MonitorBounds
from skydive.platform.win32_utils import IS_WINDOWS, get_physical_cursor_pos


KEY_ALIASES: dict[str, str] = {
    "control": "ctrl",
    "ctl": "ctrl",
    "command": "win" if IS_WINDOWS else "command",
    "cmd": "win" if IS_WINDOWS else "command",
    "super": "win",
    "meta": "win",
    "windows": "win",
    "return": "enter",
    "escape": "esc",
    " arrowup": "up",
    "arrowup": "up",
    "arrowdown": "down",
    "arrowleft": "left",
    "arrowright": "right",
    "pageup": "pageup",
    "page_up": "pageup",
    "pagedown": "pagedown",
    "page_down": "pagedown",
}


def normalize_key_name(key: str) -> str:
    k = key.strip().lower()
    return KEY_ALIASES.get(k, k)


class ActionInterruptedError(RuntimeError):
    """Raised when human takeover or emergency stop interrupts an in-flight action."""


class InputController:
    """Executes DesktopAction commands safely on Windows 10/11 and X11 desktops."""

    SPEED_DURATION_MAP: dict[MouseSpeed, float] = {
        MouseSpeed.SLOW: 0.55,
        MouseSpeed.NORMAL: 0.28,
        MouseSpeed.FAST: 0.14,
        MouseSpeed.INSTANT: 0.0,
    }

    def __init__(
        self,
        mouse_speed: MouseSpeed = MouseSpeed.FAST,
        safety_monitor: Optional[SafetyMonitor] = None,
        dry_run: bool = False,
    ) -> None:
        self.mouse_speed = mouse_speed
        self.safety_monitor = safety_monitor
        self.dry_run = dry_run
        self._cancel_event = threading.Event()
        self._pyautogui = None

    def _gui(self):
        if self._pyautogui is None:
            import pyautogui

            pyautogui.FAILSAFE = False
            pyautogui.PAUSE = 0.01
            self._pyautogui = pyautogui
        return self._pyautogui

    def cancel_current(self) -> None:
        self._cancel_event.set()

    def reset_cancel(self) -> None:
        self._cancel_event.clear()

    def _check_interrupt(self) -> None:
        if self._cancel_event.is_set():
            raise ActionInterruptedError("İşlem durduruldu.")
        if self.safety_monitor and self.safety_monitor.in_takeover:
            raise ActionInterruptedError("Kullanıcı fare kontrolünü devraldı.")

    def move_smooth(self, target_x: int, target_y: int, duration: Optional[float] = None) -> None:
        """Move mouse along cubic ease-out curve while keeping SafetyMonitor informed."""
        self._check_interrupt()
        if self.dry_run:
            if self.safety_monitor:
                self.safety_monitor.notify_agent_cursor(target_x, target_y)
            return

        gui = self._gui()
        dur = (
            duration
            if duration is not None
            else self.SPEED_DURATION_MAP.get(self.mouse_speed, 0.14)
        )
        start_pos = get_physical_cursor_pos() or (target_x, target_y)
        sx, sy = start_pos

        if dur <= 0.01 or (abs(target_x - sx) < 4 and abs(target_y - sy) < 4):
            if self.safety_monitor:
                self.safety_monitor.notify_agent_cursor(target_x, target_y)
            gui.moveTo(target_x, target_y)
            return

        steps = max(4, int(dur / 0.012))
        step_sleep = dur / steps
        for i in range(1, steps + 1):
            if self.safety_monitor:
                self.safety_monitor.poll_cursor_once()
            self._check_interrupt()

            t = i / float(steps)
            # Cubic ease-out: 1 - (1 - t)^3
            eased = 1.0 - ((1.0 - t) ** 3)
            nx = int(round(sx + (target_x - sx) * eased))
            ny = int(round(sy + (target_y - sy) * eased))
            if self.safety_monitor:
                self.safety_monitor.notify_agent_cursor(nx, ny)
            gui.moveTo(nx, ny)
            time.sleep(step_sleep)

    def _type_unicode_safe(self, text: str) -> None:
        """Type arbitrary text including Turkish characters (ğ, ü, ş, ı, ö, ç, İ) reliably."""
        if not text:
            return
        if self.dry_run:
            return

        gui = self._gui()
        is_pure_short_ascii = text.isascii() and len(text) <= 16 and "\n" not in text
        if is_pure_short_ascii:
            gui.write(text, interval=0.012)
            return

        # Clipboard paste with preservation of user's previous clipboard text
        try:
            import pyperclip

            previous_clip: Optional[str] = None
            try:
                previous_clip = pyperclip.paste()
            except Exception:
                previous_clip = None

            pyperclip.copy(text)
            time.sleep(0.03)
            paste_mod = "ctrl" if IS_WINDOWS or True else "command"
            gui.hotkey(paste_mod, "v")
            time.sleep(0.06)

            if previous_clip is not None:
                try:
                    pyperclip.copy(previous_clip)
                except Exception:
                    pass
            return
        except Exception:
            pass

        # Fallback: pynput Unicode character injection
        from pynput.keyboard import Controller as KBController

        KBController().type(text)

    def execute(self, action: DesktopAction, bounds: MonitorBounds) -> str:
        """Execute a DesktopAction and return status summary string."""
        self._check_interrupt()
        kind = action.action

        if kind in (
            ActionType.ANNOTATE,
            ActionType.CLEAR_ANNOTATIONS,
            ActionType.ASK_USER,
            ActionType.DONE,
        ):
            return action.summary_tr()

        if kind == ActionType.WAIT:
            wait_s = max(0.05, min(10.0, action.duration_sec))
            end_t = time.monotonic() + wait_s
            while time.monotonic() < end_t:
                self._check_interrupt()
                time.sleep(0.05)
            return action.summary_tr()

        if self.dry_run:
            return f"[DRY-RUN] {action.summary_tr()}"

        gui = self._gui()

        if kind in (
            ActionType.CLICK,
            ActionType.DOUBLE_CLICK,
            ActionType.RIGHT_CLICK,
            ActionType.MOVE,
        ):
            tx, ty = action.resolve_primary_xy(bounds)
            self.move_smooth(tx, ty)
            self._check_interrupt()
            if kind == ActionType.CLICK:
                gui.click(tx, ty, button="left")
            elif kind == ActionType.DOUBLE_CLICK:
                gui.doubleClick(tx, ty, button="left")
            elif kind == ActionType.RIGHT_CLICK:
                gui.click(tx, ty, button="right")
            return action.summary_tr()

        if kind == ActionType.DRAG:
            sx, sy = action.resolve_primary_xy(bounds)
            ex, ey = action.resolve_end_xy(bounds)
            self.move_smooth(sx, sy)
            self._check_interrupt()
            gui.mouseDown(button="left")
            try:
                self.move_smooth(ex, ey, duration=max(0.22, self.SPEED_DURATION_MAP.get(self.mouse_speed, 0.2)))
            finally:
                gui.mouseUp(button="left")
            return action.summary_tr()

        if kind == ActionType.TYPE_TEXT:
            if action.x is not None and action.y is not None:
                tx, ty = action.resolve_primary_xy(bounds)
                self.move_smooth(tx, ty)
                self._check_interrupt()
                gui.click(tx, ty, button="left")
                time.sleep(0.06)
            if action.clear_before_typing:
                gui.hotkey("ctrl", "a")
                time.sleep(0.03)
                gui.press("backspace")
                time.sleep(0.03)
            self._type_unicode_safe(action.text or "")
            if action.press_enter:
                time.sleep(0.03)
                gui.press("enter")
            return action.summary_tr()

        if kind == ActionType.HOTKEY:
            keys = [normalize_key_name(k) for k in (action.keys or []) if k.strip()]
            if keys:
                gui.hotkey(*keys)
            return action.summary_tr()

        if kind == ActionType.PRESS_KEY:
            raw_key = (action.keys[0] if action.keys else action.text) or "enter"
            gui.press(normalize_key_name(raw_key))
            return action.summary_tr()

        if kind == ActionType.SCROLL:
            if action.x is not None and action.y is not None:
                tx, ty = action.resolve_primary_xy(bounds)
                self.move_smooth(tx, ty)
            clicks = int(action.scroll_dy) * 120 if IS_WINDOWS else int(action.scroll_dy)
            if clicks != 0:
                gui.scroll(clicks)
            if action.scroll_dx != 0 and hasattr(gui, "hscroll"):
                gui.hscroll(int(action.scroll_dx))
            return action.summary_tr()

        return action.summary_tr()
