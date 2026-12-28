"""Windows 10/11 Win32 DPI awareness, transparent click-through styles, and cursor helpers."""

from __future__ import annotations

import ctypes
import sys
import time
from typing import Optional

IS_WINDOWS = sys.platform == "win32"

# Win32 Extended Window Style Constants
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOPMOST = 0x00000008

# Win32 Display Affinity & SetWindowPos Constants
WDA_EXCLUDEFROMCAPTURE = 0x00000011
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020

# Win32 SendInput Mouse & Keyboard Constants
INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
GW_HWNDNEXT = 2
MAPVK_VK_TO_VSC = 0

_ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", ctypes.c_ulong),
        ("wParamL", ctypes.c_ushort),
        ("wParamH", ctypes.c_ushort),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", _MOUSEINPUT),
        ("ki", _KEYBDINPUT),
        ("hi", _HARDWAREINPUT),
    ]


class _INPUT(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_ulong),
        ("union", _INPUT_UNION),
    ]


_MOUSE_DOWN_FLAGS = {
    "left": MOUSEEVENTF_LEFTDOWN,
    "right": MOUSEEVENTF_RIGHTDOWN,
    "middle": MOUSEEVENTF_MIDDLEDOWN,
}
_MOUSE_UP_FLAGS = {
    "left": MOUSEEVENTF_LEFTUP,
    "right": MOUSEEVENTF_RIGHTUP,
    "middle": MOUSEEVENTF_MIDDLEUP,
}


def _send_mouse_flag(flag: int) -> bool:
    if not IS_WINDOWS:
        return False
    try:
        inp = _INPUT(type=INPUT_MOUSE, union=_INPUT_UNION(mi=_MOUSEINPUT(dwFlags=flag)))
        sent = ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))
        return bool(sent == 1)
    except Exception:
        return False


def win32_mouse_move(x: int, y: int) -> bool:
    """Move cursor using hardware-style SendInput absolute virtual-desktop coordinates."""
    if not IS_WINDOWS:
        return False
    try:
        user32 = ctypes.windll.user32
        vx = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        vy = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        vw = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
        vh = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
        if vw <= 1 or vh <= 1:
            return False
        abs_x = int(round(((int(x) - vx) * 65535.0) / float(vw - 1)))
        abs_y = int(round(((int(y) - vy) * 65535.0) / float(vh - 1)))
        abs_x = max(0, min(65535, abs_x))
        abs_y = max(0, min(65535, abs_y))
        flags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK
        inp = _INPUT(
            type=INPUT_MOUSE,
            union=_INPUT_UNION(mi=_MOUSEINPUT(dx=abs_x, dy=abs_y, dwFlags=flags)),
        )
        sent = user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))
        return bool(sent == 1)
    except Exception:
        return False


def win32_mouse_down(button: str = "left") -> bool:
    """Press a mouse button using Win32 SendInput (reliable for games and DirectInput)."""
    flag = _MOUSE_DOWN_FLAGS.get(button, MOUSEEVENTF_LEFTDOWN)
    return _send_mouse_flag(flag)


def win32_mouse_up(button: str = "left") -> bool:
    """Release a mouse button using Win32 SendInput."""
    flag = _MOUSE_UP_FLAGS.get(button, MOUSEEVENTF_LEFTUP)
    return _send_mouse_flag(flag)


def win32_mouse_click(button: str = "left", hold_sec: float = 0.085) -> bool:
    """Perform a press-and-hold mouse click via Win32 SendInput."""
    if not win32_mouse_down(button):
        return False
    if hold_sec > 0:
        time.sleep(hold_sec)
    return win32_mouse_up(button)


_SPECIAL_VK_MAP: dict[str, tuple[int, bool]] = {
    "backspace": (0x08, False),
    "bksp": (0x08, False),
    "tab": (0x09, False),
    "enter": (0x0D, False),
    "return": (0x0D, False),
    "shift": (0x10, False),
    "lshift": (0xA0, False),
    "rshift": (0xA1, True),
    "ctrl": (0x11, False),
    "control": (0x11, False),
    "lctrl": (0xA2, False),
    "rctrl": (0xA3, True),
    "alt": (0x12, False),
    "lalt": (0xA4, False),
    "ralt": (0xA5, True),
    "pause": (0x13, False),
    "capslock": (0x14, False),
    "caps": (0x14, False),
    "esc": (0x1B, False),
    "escape": (0x1B, False),
    "space": (0x20, False),
    "pageup": (0x21, True),
    "pagedown": (0x22, True),
    "end": (0x23, True),
    "home": (0x24, True),
    "left": (0x25, True),
    "up": (0x26, True),
    "right": (0x27, True),
    "down": (0x28, True),
    "printscreen": (0x2C, True),
    "insert": (0x2D, True),
    "delete": (0x2E, True),
    "del": (0x2E, True),
    "win": (0x5B, True),
    "lwin": (0x5B, True),
    "rwin": (0x5C, True),
    "numlock": (0x90, True),
    "scrolllock": (0x91, False),
    ";": (0xBA, False),
    "=": (0xBB, False),
    ",": (0xBC, False),
    "-": (0xBD, False),
    ".": (0xBE, False),
    "/": (0xBF, False),
    "`": (0xC0, False),
    "[": (0xDB, False),
    "\\": (0xDC, False),
    "]": (0xDD, False),
    "'": (0xDE, False),
}


def _resolve_vk_and_extended(key: str) -> Optional[tuple[int, bool]]:
    """Map a normalized key name to a Win32 Virtual-Key code and extended-key flag."""
    k = key.strip().lower()
    if not k:
        return None
    if k in _SPECIAL_VK_MAP:
        return _SPECIAL_VK_MAP[k]
    if k == " ":
        return (0x20, False)
    if len(k) == 1:
        ch = k[0]
        if "a" <= ch <= "z":
            return (ord(ch.upper()), False)
        if "0" <= ch <= "9":
            return (ord(ch), False)
    if k.startswith("f") and k[1:].isdigit():
        num = int(k[1:])
        if 1 <= num <= 24:
            return (0x70 + (num - 1), False)
    return None


def _vk_to_scancode_info(key: str) -> Optional[tuple[int, bool]]:
    """Resolve a key name to (hardware_scancode, is_extended) via MapVirtualKeyW."""
    vk_info = _resolve_vk_and_extended(key)
    if vk_info is None:
        return None
    vk, extended = vk_info
    if not IS_WINDOWS:
        return (vk, extended)
    try:
        scan = int(ctypes.windll.user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC))
        if scan == 0:
            return None
        return (scan, extended)
    except Exception:
        return None


def _send_scancode(scan: int, extended: bool, key_up: bool) -> bool:
    if not IS_WINDOWS or scan <= 0:
        return False
    try:
        flags = KEYEVENTF_SCANCODE
        if extended:
            flags |= KEYEVENTF_EXTENDEDKEY
        if key_up:
            flags |= KEYEVENTF_KEYUP
        inp = _INPUT(
            type=INPUT_KEYBOARD,
            union=_INPUT_UNION(
                ki=_KEYBDINPUT(wVk=0, wScan=scan, dwFlags=flags, time=0, dwExtraInfo=0)
            ),
        )
        sent = ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT))
        return bool(sent == 1)
    except Exception:
        return False


def win32_key_down(key: str) -> bool:
    """Press a keyboard key down using DirectInput hardware ScanCode."""
    info = _vk_to_scancode_info(key)
    if info is None:
        return False
    return _send_scancode(info[0], info[1], key_up=False)


def win32_key_up(key: str) -> bool:
    """Release a keyboard key using DirectInput hardware ScanCode."""
    info = _vk_to_scancode_info(key)
    if info is None:
        return False
    return _send_scancode(info[0], info[1], key_up=True)


def win32_key_press(key: str, hold_sec: float = 0.085) -> bool:
    """Press and hold a single key using hardware ScanCode so games register it across frames."""
    info = _vk_to_scancode_info(key)
    if info is None:
        return False
    scan, extended = info
    if not _send_scancode(scan, extended, key_up=False):
        return False
    if hold_sec > 0:
        time.sleep(hold_sec)
    return _send_scancode(scan, extended, key_up=True)


def win32_hotkey(keys: list[str], hold_sec: float = 0.085) -> bool:
    """Press and release a key combination using hardware ScanCodes."""
    resolved = []
    for k in keys:
        info = _vk_to_scancode_info(k)
        if info is None:
            return False
        resolved.append(info)
    if not resolved:
        return False
    for scan, extended in resolved:
        if not _send_scancode(scan, extended, key_up=False):
            return False
        time.sleep(0.015)
    if hold_sec > 0:
        time.sleep(hold_sec)
    for scan, extended in reversed(resolved):
        _send_scancode(scan, extended, key_up=True)
        time.sleep(0.012)
    return True


def win32_focus_window_below(exclude_hwnd: int) -> bool:
    """If our HUD (or one of its child widgets) holds focus, restore focus to the top window underneath."""
    if not IS_WINDOWS or not exclude_hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        user32.GetWindow.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        user32.GetWindow.restype = ctypes.c_void_p
        user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
        user32.IsIconic.argtypes = [ctypes.c_void_p]
        user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]

        fg = user32.GetForegroundWindow()
        if not fg:
            return False
        fg_int = int(fg)

        # Check if foreground window is our HUD itself or belongs to the same process (e.g. QComboBox popup)
        fg_pid = ctypes.c_ulong(0)
        ex_pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(ctypes.c_void_p(fg_int), ctypes.byref(fg_pid))
        user32.GetWindowThreadProcessId(ctypes.c_void_p(exclude_hwnd), ctypes.byref(ex_pid))
        if fg_int != exclude_hwnd and fg_pid.value != ex_pid.value:
            return False

        class _RECT(ctypes.Structure):
            _fields_ = [
                ("left", ctypes.c_long),
                ("top", ctypes.c_long),
                ("right", ctypes.c_long),
                ("bottom", ctypes.c_long),
            ]

        hwnd = user32.GetWindow(ctypes.c_void_p(exclude_hwnd), GW_HWNDNEXT)
        while hwnd:
            h_int = int(hwnd)
            if h_int != exclude_hwnd and user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
                h_pid = ctypes.c_ulong(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(h_pid))
                if h_pid.value != ex_pid.value:
                    exstyle = _get_exstyle(h_int)
                    if not (exstyle & (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT)):
                        rect = _RECT()
                        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                            w = rect.right - rect.left
                            h = rect.bottom - rect.top
                            if w >= 120 and h >= 80:
                                title_len = user32.GetWindowTextLengthW(hwnd)
                                if title_len > 0:
                                    return bool(user32.SetForegroundWindow(hwnd))
            hwnd = user32.GetWindow(hwnd, GW_HWNDNEXT)
        return False
    except Exception:
        return False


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


def exclude_window_from_capture(hwnd: int) -> bool:
    """Hide a window from screen capture (mss/BitBlt) on Windows 10 2004+ / 11 while keeping it visible on screen."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        user32.SetWindowDisplayAffinity.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        user32.SetWindowDisplayAffinity.restype = ctypes.c_bool
        return bool(
            user32.SetWindowDisplayAffinity(ctypes.c_void_p(hwnd), WDA_EXCLUDEFROMCAPTURE)
        )
    except Exception:
        return False


def set_win32_click_through(hwnd: int, enabled: bool) -> bool:
    """Temporarily toggle WS_EX_TRANSPARENT on a window so agent clicks pass through to apps underneath."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        current = _get_exstyle(hwnd)
        if enabled:
            updated = current | WS_EX_LAYERED | WS_EX_TRANSPARENT
        else:
            updated = current & ~WS_EX_TRANSPARENT
        if updated != current:
            _set_exstyle(hwnd, updated)
            user32 = ctypes.windll.user32
            user32.SetWindowPos(
                ctypes.c_void_p(hwnd),
                None,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            )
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

