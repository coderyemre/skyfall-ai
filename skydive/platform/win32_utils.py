"""Windows 10/11 Win32 DPI awareness, transparent click-through styles, and cursor helpers."""

from __future__ import annotations

import ctypes
import sys
from typing import Optional

IS_WINDOWS = sys.platform == "win32"

# Win32 Extended Window Style Constants
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOPMOST = 0x00000008


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def enable_windows_dpi_awareness() -> None:
    """Enable Per-Monitor V2 DPI awareness on Windows 10/11 so physical & logical pixels align."""
    if not IS_WINDOWS:
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4 (Windows 10 1703+ / Windows 11)
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        # PROCESS_PER_MONITOR_DPI_AWARE = 2
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def _get_exstyle(hwnd: int) -> int:
    user32 = ctypes.windll.user32
    if ctypes.sizeof(ctypes.c_void_p) == 8 and hasattr(user32, "GetWindowLongPtrW"):
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
        return int(user32.GetWindowLongPtrW(ctypes.c_void_p(hwnd), GWL_EXSTYLE))
    return int(user32.GetWindowLongW(hwnd, GWL_EXSTYLE))


def _set_exstyle(hwnd: int, style: int) -> None:
    user32 = ctypes.windll.user32
    if ctypes.sizeof(ctypes.c_void_p) == 8 and hasattr(user32, "SetWindowLongPtrW"):
        user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowLongPtrW.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_ssize_t,
        ]
        user32.SetWindowLongPtrW(ctypes.c_void_p(hwnd), GWL_EXSTYLE, style)
    else:
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


def apply_win32_click_through(hwnd: int) -> bool:
    """Make an overlay window 100% mouse click-through and hidden from Alt+Tab on Windows."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        current = _get_exstyle(hwnd)
        updated = (
            current
            | WS_EX_LAYERED
            | WS_EX_TRANSPARENT
            | WS_EX_TOOLWINDOW
            | WS_EX_NOACTIVATE
        )
        _set_exstyle(hwnd, updated)
        return True
    except Exception:
        return False


def apply_win32_toolwindow(hwnd: int) -> bool:
    """Hide floating HUD from Alt+Tab switcher while keeping it interactive."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        current = _get_exstyle(hwnd)
        _set_exstyle(hwnd, current | WS_EX_TOOLWINDOW)
        return True
    except Exception:
        return False


def get_physical_cursor_pos() -> Optional[tuple[int, int]]:
    """Fast OS-level physical cursor position lookup."""
    if IS_WINDOWS:
        try:
            pt = _POINT()
            if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
                return (int(pt.x), int(pt.y))
        except Exception:
            pass
    try:
        from pynput.mouse import Controller

        pos = Controller().position
        if pos is not None:
            return (int(pos[0]), int(pos[1]))
    except Exception:
        pass
    try:
        import pyautogui

        pos = pyautogui.position()
        return (int(pos[0]), int(pos[1]))
    except Exception:
        return None


def get_active_window_title() -> str:
    """Return the title of the currently focused desktop window on Windows 10/11."""
    if not IS_WINDOWS:
        return ""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        return str(buf.value or "").strip()
    except Exception:
        return ""

