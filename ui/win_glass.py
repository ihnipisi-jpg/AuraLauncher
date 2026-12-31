import ctypes
from ctypes import wintypes


class ACCENT_POLICY(ctypes.Structure):
    _fields_ = [
        ("AccentState", ctypes.c_int),
        ("AccentFlags", ctypes.c_int),
        ("GradientColor", ctypes.c_uint),
        ("AnimationId", ctypes.c_int),
    ]


class WINDOWCOMPOSITIONATTRIBDATA(ctypes.Structure):
    _fields_ = [
        ("Attribute", ctypes.c_int),
        ("Data", ctypes.c_void_p),
        ("SizeOfData", ctypes.c_size_t),
    ]


class MARGINS(ctypes.Structure):
    _fields_ = [
        ("cxLeftWidth", ctypes.c_int),
        ("cxRightWidth", ctypes.c_int),
        ("cyTopHeight", ctypes.c_int),
        ("cyBottomHeight", ctypes.c_int),
    ]


def enable_windows_glass(hwnd: int, tint_abgr: int = 0x55181410, dark_mode: bool = True) -> None:
    """Enable real Windows 11 Acrylic frosted glass blur and taskbar minimize support."""
    try:
        dwmapi = ctypes.windll.dwmapi
        user32 = ctypes.windll.user32

        # 0. Ensure WS_MINIMIZEBOX & WS_SYSMENU are set so clicking the Windows taskbar
        #    icon minimizes and restores the frameless window natively!
        GWL_STYLE = -16
        WS_MINIMIZEBOX = 0x00020000
        WS_MAXIMIZEBOX = 0x00010000
        WS_SYSMENU = 0x00080000
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_NOZORDER = 0x0004
        SWP_FRAMECHANGED = 0x0020

        get_style = user32.GetWindowLongPtrW if hasattr(user32, "GetWindowLongPtrW") else user32.GetWindowLongW
        set_style = user32.SetWindowLongPtrW if hasattr(user32, "SetWindowLongPtrW") else user32.SetWindowLongW
        get_style.restype = ctypes.c_ssize_t
        get_style.argtypes = [wintypes.HWND, ctypes.c_int]
        set_style.restype = ctypes.c_ssize_t
        set_style.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]

        style = get_style(wintypes.HWND(hwnd), GWL_STYLE)
        new_style = style | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU
        if new_style != style:
            set_style(wintypes.HWND(hwnd), GWL_STYLE, new_style)
            user32.SetWindowPos(
                wintypes.HWND(hwnd),
                0,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED,
            )

        # 1. Dark / light mode title/frame preference
        dark_val = ctypes.c_int(1 if dark_mode else 0)
        dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            20,  # DWMWA_USE_IMMERSIVE_DARK_MODE
            ctypes.byref(dark_val),
            ctypes.sizeof(dark_val),
        )

        # 2. Windows 11 native rounded corners (clips the acrylic blur cleanly!)
        corner_pref = ctypes.c_int(2)  # DWMWCP_ROUND
        dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            33,  # DWMWA_WINDOW_CORNER_PREFERENCE
            ctypes.byref(corner_pref),
            ctypes.sizeof(corner_pref),
        )

        # 3. Extend DWM glass frame into the entire client area
        margins = MARGINS(-1, -1, -1, -1)
        dwmapi.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(margins))

        # 4. Enable Windows 11 Acrylic system backdrop (hardware accelerated, zero drag lag)
        backdrop_type = ctypes.c_int(3)  # DWMSBT_TRANSIENTWINDOW (Acrylic)
        hr = dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            38,  # DWMWA_SYSTEMBACKDROP_TYPE
            ctypes.byref(backdrop_type),
            ctypes.sizeof(backdrop_type),
        )

        # 5. Also apply SetWindowCompositionAttribute Acrylic for frameless windows
        #    so the real desktop blur is unmistakably visible behind the window.
        accent = ACCENT_POLICY()
        accent.AccentState = 4  # ACCENT_ENABLE_ACRYLICBLURBEHIND
        accent.AccentFlags = 2  # Draw all borders
        accent.GradientColor = tint_abgr
        accent.AnimationId = 0

        data = WINDOWCOMPOSITIONATTRIBDATA()
        data.Attribute = 19  # WCA_ACCENT_POLICY
        data.Data = ctypes.addressof(accent)
        data.SizeOfData = ctypes.sizeof(accent)

        set_wca = user32.SetWindowCompositionAttribute
        set_wca.argtypes = [wintypes.HWND, ctypes.POINTER(WINDOWCOMPOSITIONATTRIBDATA)]
        set_wca.restype = ctypes.c_bool
        set_wca(wintypes.HWND(hwnd), ctypes.byref(data))
    except Exception:
        pass


def disable_windows_glass(hwnd: int, corner_pref: int = 3, dark_mode: bool = True) -> None:
    """Disable Acrylic blur and DWM backdrop for crisp solid launcher styles without recreating HWND."""
    try:
        dwmapi = ctypes.windll.dwmapi
        user32 = ctypes.windll.user32

        dark_val = ctypes.c_int(1 if dark_mode else 0)
        dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            20,  # DWMWA_USE_IMMERSIVE_DARK_MODE
            ctypes.byref(dark_val),
            ctypes.sizeof(dark_val),
        )

        corner = ctypes.c_int(int(corner_pref))
        dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            33,  # DWMWA_WINDOW_CORNER_PREFERENCE
            ctypes.byref(corner),
            ctypes.sizeof(corner),
        )

        margins = MARGINS(0, 0, 0, 0)
        dwmapi.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(margins))

        backdrop_type = ctypes.c_int(1)  # DWMSBT_NONE
        dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            38,  # DWMWA_SYSTEMBACKDROP_TYPE
            ctypes.byref(backdrop_type),
            ctypes.sizeof(backdrop_type),
        )

        accent = ACCENT_POLICY()
        accent.AccentState = 0  # ACCENT_DISABLED
        accent.AccentFlags = 0
        accent.GradientColor = 0
        accent.AnimationId = 0

        data = WINDOWCOMPOSITIONATTRIBDATA()
        data.Attribute = 19  # WCA_ACCENT_POLICY
        data.Data = ctypes.addressof(accent)
        data.SizeOfData = ctypes.sizeof(accent)

        set_wca = user32.SetWindowCompositionAttribute
        set_wca.argtypes = [wintypes.HWND, ctypes.POINTER(WINDOWCOMPOSITIONATTRIBDATA)]
        set_wca.restype = ctypes.c_bool
        set_wca(wintypes.HWND(hwnd), ctypes.byref(data))
    except Exception:
        pass


def apply_window_backdrop(hwnd: int, style_id: str, theme, custom=None) -> None:
    """Apply the correct DWM/Acrylic backdrop for a (ui_style, theme, custom) tuple without recreating HWND."""
    from launcher_styles import resolve_style_palette

    pal = resolve_style_palette(style_id, theme, custom)
    if pal.uses_acrylic:
        enable_windows_glass(hwnd, tint_abgr=pal.acrylic_tint_abgr, dark_mode=pal.dwm_dark_mode)
        try:
            corner = ctypes.c_int(int(pal.dwm_corner_pref))
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(hwnd),
                33,  # DWMWA_WINDOW_CORNER_PREFERENCE
                ctypes.byref(corner),
                ctypes.sizeof(corner),
            )
        except Exception:
            pass
    else:
        disable_windows_glass(hwnd, corner_pref=pal.dwm_corner_pref, dark_mode=pal.dwm_dark_mode)


HOTKEY_ID_TOGGLE = 0xA001
HOTKEY_ID_TRANSLATE = 0xA002
HOTKEY_ID_CLIPBOARD = 0xA003
HOTKEY_ID_LIVE_TRANSLATE = 0xA004
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
VK_SPACE = 0x20
VK_T = 0x54
VK_V = 0x56

_SPECIAL_VK = {
    "SPACE": 0x20,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "RETURN": 0x0D,
    "BACKSPACE": 0x08,
    "INSERT": 0x2D,
    "DELETE": 0x2E,
    "HOME": 0x24,
    "END": 0x23,
    "PAGEUP": 0x21,
    "PAGEDOWN": 0x22,
    "UP": 0x26,
    "DOWN": 0x28,
    "LEFT": 0x25,
    "RIGHT": 0x27,
    "`": 0xC0,
    "~": 0xC0,
    "-": 0xBD,
    "=": 0xBB,
    "[": 0xDB,
    "]": 0xDD,
    ";": 0xBA,
    "'": 0xDE,
    ",": 0xBC,
    ".": 0xBE,
    "/": 0xBF,
}


def parse_hotkey_string(hotkey_str: str):
    """Parse 'Alt+Shift+T' / 'Ctrl+Space' into (win32_mods | MOD_NOREPEAT, vk_code) or None."""
    if not hotkey_str or not isinstance(hotkey_str, str):
        return None
    parts = [p.strip() for p in hotkey_str.split("+") if p.strip()]
    if len(parts) < 2:
        return None

    mods = 0
    vk = 0
    for token in parts:
        up = token.upper()
        if up == "ALT":
            mods |= MOD_ALT
        elif up in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif up == "SHIFT":
            mods |= MOD_SHIFT
        elif up in ("WIN", "META", "SUPER"):
            mods |= MOD_WIN
        elif len(up) == 1 and ("A" <= up <= "Z" or "0" <= up <= "9"):
            vk = ord(up)
        elif up.startswith("F") and up[1:].isdigit():
            fn = int(up[1:])
            if 1 <= fn <= 12:
                vk = 0x6F + fn  # VK_F1 = 0x70
        elif up in _SPECIAL_VK:
            vk = _SPECIAL_VK[up]
        else:
            return None

    if mods == 0 or vk == 0:
        return None
    return (mods | MOD_NOREPEAT, vk)


def register_custom_hotkey(hwnd: int, hotkey_id: int, hotkey_str: str, fallback: str) -> bool:
    """Register a system-wide hotkey from string, falling back to default if invalid."""
    parsed = parse_hotkey_string(hotkey_str) or parse_hotkey_string(fallback)
    if parsed is None:
        return False
    mods, vk = parsed
    try:
        user32 = ctypes.windll.user32
        return bool(user32.RegisterHotKey(wintypes.HWND(hwnd), hotkey_id, mods, vk))
    except Exception:
        return False


def register_global_hotkey(hwnd: int, hotkey: str = "Alt+Space") -> bool:
    """Register system-wide hotkey to toggle AURA (default Alt+Space)."""
    return register_custom_hotkey(hwnd, HOTKEY_ID_TOGGLE, hotkey, "Alt+Space")


def register_translate_hotkey(hwnd: int, hotkey: str = "Alt+Shift+T") -> bool:
    """Register system-wide hotkey for frozen-screen OCR translation (default Alt+Shift+T)."""
    return register_custom_hotkey(hwnd, HOTKEY_ID_TRANSLATE, hotkey, "Alt+Shift+T")


def register_clipboard_hotkey(hwnd: int, hotkey: str = "Alt+V") -> bool:
    """Register system-wide hotkey for AURA Clipboard History (default Alt+V)."""
    return register_custom_hotkey(hwnd, HOTKEY_ID_CLIPBOARD, hotkey, "Alt+V")


def register_live_translate_hotkey(hwnd: int, hotkey: str = "Alt+T") -> bool:
    """Register system-wide hotkey for Live OCR Overlay (default Alt+T)."""
    return register_custom_hotkey(hwnd, HOTKEY_ID_LIVE_TRANSLATE, hotkey, "Alt+T")


def unregister_global_hotkey(hwnd: int) -> None:
    try:
        ctypes.windll.user32.UnregisterHotKey(wintypes.HWND(hwnd), HOTKEY_ID_TOGGLE)
        ctypes.windll.user32.UnregisterHotKey(wintypes.HWND(hwnd), HOTKEY_ID_TRANSLATE)
        ctypes.windll.user32.UnregisterHotKey(wintypes.HWND(hwnd), HOTKEY_ID_CLIPBOARD)
        ctypes.windll.user32.UnregisterHotKey(wintypes.HWND(hwnd), HOTKEY_ID_LIVE_TRANSLATE)
    except Exception:
        pass


def set_window_click_through(hwnd: int, enabled: bool) -> None:
    """Toggle WS_EX_TRANSPARENT so mouse clicks pass straight through to the game underneath."""
    try:
        user32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        get_ex = user32.GetWindowLongPtrW if hasattr(user32, "GetWindowLongPtrW") else user32.GetWindowLongW
        set_ex = user32.SetWindowLongPtrW if hasattr(user32, "SetWindowLongPtrW") else user32.SetWindowLongW
        get_ex.restype = ctypes.c_ssize_t
        get_ex.argtypes = [wintypes.HWND, ctypes.c_int]
        set_ex.restype = ctypes.c_ssize_t
        set_ex.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]

        ex = get_ex(wintypes.HWND(hwnd), GWL_EXSTYLE)
        if enabled:
            new_ex = ex | WS_EX_LAYERED | WS_EX_TRANSPARENT
        else:
            new_ex = ex & ~WS_EX_TRANSPARENT
        if new_ex != ex:
            set_ex(wintypes.HWND(hwnd), GWL_EXSTYLE, new_ex)
    except Exception:
        pass


def set_window_exclude_from_capture(hwnd: int, exclude: bool = True) -> None:
    """Exclude overlay from screen capture (Windows 10 2004+/11 WDA_EXCLUDEFROMCAPTURE) so live OCR never reads itself."""
    try:
        WDA_NONE = 0x00000000
        WDA_EXCLUDEFROMCAPTURE = 0x00000011
        ctypes.windll.user32.SetWindowDisplayAffinity(
            wintypes.HWND(hwnd),
            WDA_EXCLUDEFROMCAPTURE if exclude else WDA_NONE,
        )
    except Exception:
        pass


def set_window_topmost(hwnd: int, topmost: bool) -> None:
    """Toggle WS_EX_TOPMOST via Win32 SetWindowPos without recreating the HWND (keeps hotkeys & glass intact)."""
    try:
        user32 = ctypes.windll.user32
        HWND_TOPMOST = wintypes.HWND(-1)
        HWND_NOTOPMOST = wintypes.HWND(-2)
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_NOACTIVATE = 0x0010
        user32.SetWindowPos(
            wintypes.HWND(hwnd),
            HWND_TOPMOST if topmost else HWND_NOTOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
        )
    except Exception:
        pass


def set_window_no_activate(hwnd: int) -> None:
    """Ensure a floating window never steals focus when shown or clicked (WS_EX_NOACTIVATE)."""
    try:
        user32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        WS_EX_NOACTIVATE = 0x08000000
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_NOZORDER = 0x0004
        SWP_NOACTIVATE = 0x0010
        SWP_FRAMECHANGED = 0x0020

        get_ex = user32.GetWindowLongPtrW if hasattr(user32, "GetWindowLongPtrW") else user32.GetWindowLongW
        set_ex = user32.SetWindowLongPtrW if hasattr(user32, "SetWindowLongPtrW") else user32.SetWindowLongW
        get_ex.restype = ctypes.c_ssize_t
        get_ex.argtypes = [wintypes.HWND, ctypes.c_int]
        set_ex.restype = ctypes.c_ssize_t
        set_ex.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]

        ex = get_ex(wintypes.HWND(hwnd), GWL_EXSTYLE)
        new_ex = ex | WS_EX_NOACTIVATE
        if new_ex != ex:
            set_ex(wintypes.HWND(hwnd), GWL_EXSTYLE, new_ex)
            user32.SetWindowPos(
                wintypes.HWND(hwnd),
                0,
                0,
                0,
                0,
                0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
            )
    except Exception:
        pass


def force_foreground_window(hwnd: int) -> None:
    """Reliably bring our overlay window to the foreground so keyboard input works immediately."""
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        fg_hwnd = user32.GetForegroundWindow()
        fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
        cur_tid = kernel32.GetCurrentThreadId()
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
        try:
            user32.BringWindowToTop(wintypes.HWND(hwnd))
            user32.SetForegroundWindow(wintypes.HWND(hwnd))
        finally:
            if attached:
                user32.AttachThreadInput(cur_tid, fg_tid, False)
    except Exception:
        pass
