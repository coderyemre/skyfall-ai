"""Desktop mouse & keyboard execution with smooth trajectories and Turkish Unicode support."""

from __future__ import annotations

import contextlib
import threading
import time
from typing import Iterator, Optional

from skyfall.config import MouseSpeed
from skyfall.control.safety_monitor import SafetyMonitor
from skyfall.models.actions import ActionType, DesktopAction, MonitorBounds
from skyfall.platform.win32_utils import (
    IS_WINDOWS,
    get_physical_cursor_pos,
    set_win32_click_through,
    win32_focus_window_below,
    win32_hotkey,
    win32_key_press,
    win32_mouse_click,
    win32_mouse_down,
    win32_mouse_move,
    win32_mouse_up,
)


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

    # Realistic press-and-hold timings so Windows apps and frame-polled games register clicks & keys
    CLICK_SETTLE_SEC: float = 0.04
    CLICK_HOLD_SEC: float = 0.085
    KEY_HOLD_SEC: float = 0.085
    DOUBLE_CLICK_GAP_SEC: float = 0.065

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
        self._protected_hwnd: Optional[int] = None

    def set_protected_hwnd(self, hwnd: Optional[int]) -> None:
        """Register Skyfall's own HUD window handle so automated clicks pass right through it."""
        self._protected_hwnd = hwnd

    @contextlib.contextmanager
    def _pass_through_hud(self) -> Iterator[None]:
        hwnd = self._protected_hwnd
        toggled = False
        if IS_WINDOWS and hwnd:
            toggled = set_win32_click_through(hwnd, True)
            if toggled:
                time.sleep(0.015)
        try:
            yield
        finally:
            if toggled and hwnd:
                set_win32_click_through(hwnd, False)

    def _ensure_target_focused(self) -> None:
        """If SkyfallHUD stole focus, restore foreground focus to the app/game underneath before sending keys."""
        if IS_WINDOWS and self._protected_hwnd:
            if win32_focus_window_below(self._protected_hwnd):
                time.sleep(0.04)

    def _move_cursor_raw(self, x: int, y: int) -> None:
        if IS_WINDOWS and win32_mouse_move(x, y):
            return
        self._gui().moveTo(x, y)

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
            self._move_cursor_raw(target_x, target_y)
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
            self._move_cursor_raw(nx, ny)
            time.sleep(step_sleep)

    def _mouse_down(self, button: str = "left") -> None:
        if IS_WINDOWS and win32_mouse_down(button):
            return
        self._gui().mouseDown(button=button)

    def _mouse_up(self, button: str = "left") -> None:
        if IS_WINDOWS and win32_mouse_up(button):
            return
        self._gui().mouseUp(button=button)

    def _perform_click(
        self,
        button: str = "left",
        hold_sec: Optional[float] = None,
        settle_sec: Optional[float] = None,
        tx: Optional[int] = None,
        ty: Optional[int] = None,
    ) -> None:
        """Click with hardware cursor sync, settle pause, and press-and-hold via Win32 SendInput."""
        settle = self.CLICK_SETTLE_SEC if settle_sec is None else settle_sec
        hold = self.CLICK_HOLD_SEC if hold_sec is None else hold_sec
        if tx is not None and ty is not None and IS_WINDOWS:
            win32_mouse_move(tx, ty)
        if settle > 0:
            time.sleep(settle)
        self._check_interrupt()
        if IS_WINDOWS and win32_mouse_click(button=button, hold_sec=hold):
            return
        gui = self._gui()
        gui.mouseDown(button=button)
        try:
            if hold > 0:
                time.sleep(hold)
        finally:
            gui.mouseUp(button=button)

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
            if kind != ActionType.MOVE:
                with self._pass_through_hud():
                    if kind == ActionType.CLICK:
                        self._perform_click(button="left", tx=tx, ty=ty)
                    elif kind == ActionType.DOUBLE_CLICK:
                        self._perform_click(button="left", tx=tx, ty=ty)
                        time.sleep(self.DOUBLE_CLICK_GAP_SEC)
                        self._perform_click(button="left", settle_sec=0.0, tx=tx, ty=ty)
                    elif kind == ActionType.RIGHT_CLICK:
                        self._perform_click(button="right", tx=tx, ty=ty)
            return action.summary_tr()

        if kind == ActionType.DRAG:
            sx, sy = action.resolve_primary_xy(bounds)
            ex, ey = action.resolve_end_xy(bounds)
            self.move_smooth(sx, sy)
            self._check_interrupt()
            with self._pass_through_hud():
                if IS_WINDOWS:
                    win32_mouse_move(sx, sy)
                time.sleep(self.CLICK_SETTLE_SEC)
                self._mouse_down(button="left")
                time.sleep(0.035)
                try:
                    self.move_smooth(ex, ey, duration=max(0.22, self.SPEED_DURATION_MAP.get(self.mouse_speed, 0.2)))
                    time.sleep(0.03)
                finally:
                    self._mouse_up(button="left")
            return action.summary_tr()

        if kind == ActionType.TYPE_TEXT:
            if action.x is not None and action.y is not None:
                tx, ty = action.resolve_primary_xy(bounds)
                self.move_smooth(tx, ty)
                self._check_interrupt()
                with self._pass_through_hud():
                    self._perform_click(button="left", tx=tx, ty=ty)
                time.sleep(0.06)
            else:
                self._ensure_target_focused()
            if action.clear_before_typing:
                if not (IS_WINDOWS and win32_hotkey(["ctrl", "a"], hold_sec=0.05)):
                    gui.hotkey("ctrl", "a")
                time.sleep(0.03)
                if not (IS_WINDOWS and win32_key_press("backspace", hold_sec=0.05)):
                    gui.press("backspace")
                time.sleep(0.03)
            self._type_unicode_safe(action.text or "")
            if action.press_enter:
                time.sleep(0.03)
                if not (IS_WINDOWS and win32_key_press("enter", hold_sec=0.06)):
                    gui.press("enter")
            return action.summary_tr()

        if kind == ActionType.HOTKEY:
            keys = [normalize_key_name(k) for k in (action.keys or []) if k.strip()]
            if keys:
                self._ensure_target_focused()
                hold = max(self.KEY_HOLD_SEC, min(3.0, action.duration_sec)) if action.duration_sec > 0 else self.KEY_HOLD_SEC
                if not (IS_WINDOWS and win32_hotkey(keys, hold_sec=hold)):
                    gui.hotkey(*keys)
            return action.summary_tr()

        if kind == ActionType.PRESS_KEY:
            raw_key = (action.keys[0] if action.keys else action.text) or "enter"
            norm_key = normalize_key_name(raw_key)
            self._ensure_target_focused()
            hold = max(self.KEY_HOLD_SEC, min(3.0, action.duration_sec)) if action.duration_sec > 0 else self.KEY_HOLD_SEC
            if not (IS_WINDOWS and win32_key_press(norm_key, hold_sec=hold)):
                gui.press(norm_key)
            return action.summary_tr()

        if kind == ActionType.SCROLL:
            if action.x is not None and action.y is not None:
                tx, ty = action.resolve_primary_xy(bounds)
                self.move_smooth(tx, ty)
            clicks = int(action.scroll_dy) * 120 if IS_WINDOWS else int(action.scroll_dy)
            with self._pass_through_hud():
                if clicks != 0:
                    gui.scroll(clicks)
                if action.scroll_dx != 0 and hasattr(gui, "hscroll"):
                    gui.hscroll(int(action.scroll_dx))
            return action.summary_tr()

        return action.summary_tr()
