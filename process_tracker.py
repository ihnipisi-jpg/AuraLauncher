import ctypes
import json
import os
import subprocess
import sys
import threading
import winreg
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from i18n import tr
from storage import AppItem, DATA_DIR, _resolve_lnk_icon_source, ensure_dirs

_EXE_CACHE_FILE = DATA_DIR / "exe_cache.json"

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
shell32 = ctypes.windll.shell32

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001
WM_CLOSE = 0x0010
SW_RESTORE = 9
SW_SHOW = 5


@dataclass
class RunningWindowInfo:
    hwnd: int
    pid: int
    exe_name: str  # lowercase basename, e.g. "discord.exe"
    exe_path: str
    title: str


def _get_process_image_path(pid: int) -> str:
    h_proc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h_proc:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(len(buf))
        if kernel32.QueryFullProcessImageNameW(h_proc, 0, buf, ctypes.byref(size)):
            return buf.value
    except Exception:
        pass
    finally:
        kernel32.CloseHandle(h_proc)
    return ""


def get_running_windows() -> List[RunningWindowInfo]:
    """Enumerate visible top-level Windows with their PID, exe name, and title."""
    results: List[RunningWindowInfo] = []
    my_pid = os.getpid()

    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == 0 or pid.value == my_pid:
            return True

        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title:
            return True

        exe_path = _get_process_image_path(pid.value)
        exe_name = Path(exe_path).name.lower() if exe_path else ""
        results.append(
            RunningWindowInfo(
                hwnd=int(hwnd),
                pid=int(pid.value),
                exe_name=exe_name,
                exe_path=exe_path,
                title=title,
            )
        )
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return results


# Cache resolved target exe names for .lnk items (persisted to disk, never blocks UI!)
_EXE_HINT_CACHE: Dict[str, str] = {}
_EXE_CACHE_LOADED = False
_WARMING_IN_PROGRESS = False


def _load_exe_cache() -> None:
    global _EXE_CACHE_LOADED
    if _EXE_CACHE_LOADED:
        return
    _EXE_CACHE_LOADED = True
    try:
        if _EXE_CACHE_FILE.exists():
            data = json.loads(_EXE_CACHE_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _EXE_HINT_CACHE.update({str(k): str(v) for k, v in data.items()})
    except Exception:
        pass


def _save_exe_cache() -> None:
    try:
        ensure_dirs()
        _EXE_CACHE_FILE.write_text(json.dumps(_EXE_HINT_CACHE, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _warm_lnk_cache_async(items: List[AppItem]) -> None:
    """Resolve all uncached .lnk targets in a single fast background PowerShell call."""
    global _WARMING_IN_PROGRESS
    if _WARMING_IN_PROGRESS:
        return
    pending = [
        it for it in items
        if it.id not in _EXE_HINT_CACHE
        and "://" not in it.path
        and Path(it.path).suffix.lower() == ".lnk"
    ]
    if not pending:
        return
    _WARMING_IN_PROGRESS = True

    def _worker() -> None:
        global _WARMING_IN_PROGRESS
        try:
            # Resolve all .lnk files in ONE single PowerShell invocation (~200ms total!)
            lines = ["$sh = New-Object -ComObject WScript.Shell"]
            for it in pending:
                esc_id = it.id.replace("'", "''")
                esc_path = it.path.replace("'", "''")
                lines.append(
                    f"try {{ $t = $sh.CreateShortcut('{esc_path}').TargetPath; Write-Output ('{esc_id}|' + $t) }} catch {{}}"
                )
            ps = "; ".join(lines)
            res = subprocess.run(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            for ln in res.stdout.splitlines():
                if "|" in ln:
                    iid, target = ln.split("|", 1)
                    target = target.strip()
                    exe = Path(target).name.lower() if target and Path(target).suffix.lower() == ".exe" else ""
                    _EXE_HINT_CACHE[iid.strip()] = exe
            for it in pending:
                _EXE_HINT_CACHE.setdefault(it.id, "")
            _save_exe_cache()
        except Exception:
            pass
        finally:
            _WARMING_IN_PROGRESS = False

    threading.Thread(target=_worker, daemon=True).start()


def _expected_exe_name(item: AppItem) -> str:
    _load_exe_cache()
    if item.id in _EXE_HINT_CACHE:
        return _EXE_HINT_CACHE[item.id]

    exe = ""
    if "--processstart" in item.args.lower():
        parts = item.args.split()
        for idx, tok in enumerate(parts):
            if tok.lower() == "--processstart" and idx + 1 < len(parts):
                exe = Path(parts[idx + 1]).name.lower()
                break

    if not exe and "://" not in item.path:
        p = Path(item.path)
        if p.suffix.lower() == ".exe":
            exe = p.name.lower()

    if exe or "://" in item.path or Path(item.path).suffix.lower() != ".lnk":
        _EXE_HINT_CACHE[item.id] = exe
    return exe


def match_running_items(items: List[AppItem]) -> Dict[str, RunningWindowInfo]:
    """Return mapping of item.id -> RunningWindowInfo (instant, never blocks UI)."""
    _load_exe_cache()
    _warm_lnk_cache_async(items)
    windows = get_running_windows()
    matched: Dict[str, RunningWindowInfo] = {}

    for item in items:
        expected_exe = _expected_exe_name(item)
        name_low = item.name.strip().lower()

        best_win: Optional[RunningWindowInfo] = None
        for w in windows:
            if expected_exe and w.exe_name == expected_exe:
                # Avoid matching Chrome profile shortcuts to unrelated windows if possible
                best_win = w
                break

        if best_win is None and len(name_low) >= 3:
            # Fallback match by window title (great for Steam games launched via steam://)
            for w in windows:
                t_low = w.title.lower()
                if name_low == t_low or (len(name_low) >= 4 and name_low in t_low):
                    # Don't accidentally match browser tabs or Explorer windows to games
                    if w.exe_name in {"explorer.exe", "chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "yandex.exe"} and name_low not in w.exe_name:
                        continue
                    best_win = w
                    break

        if best_win is not None:
            matched[item.id] = best_win

    return matched


def focus_window(hwnd: int) -> bool:
    """Restore if minimized and bring a running application window to the foreground."""
    try:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        else:
            user32.ShowWindow(hwnd, SW_SHOW)

        fg_hwnd = user32.GetForegroundWindow()
        fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None)
        cur_tid = kernel32.GetCurrentThreadId()
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
        try:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(cur_tid, fg_tid, False)
        return True
    except Exception:
        return False


def launch_as_admin(item: AppItem) -> Tuple[bool, str]:
    """Launch an application elevated via Windows UAC ('runas')."""
    if "://" in item.path:
        try:
            os.startfile(item.path)
            return True, tr("launch.starting", name=item.name)
        except Exception as exc:
            return False, tr("launch.error", exc=exc)

    target = item.path
    if Path(target).suffix.lower() == ".lnk":
        resolved = _resolve_lnk_icon_source(target)
        if Path(resolved).exists():
            target = resolved

    if not Path(target).exists():
        return False, tr("launch.not_found", path=target)

    try:
        ret = shell32.ShellExecuteW(
            None,
            "runas",
            str(target),
            item.args or None,
            str(Path(target).parent),
            1,
        )
        if ret > 32:
            return True, tr("launch.admin_ok", name=item.name)
        return False, tr("launch.admin_cancel")
    except Exception as exc:
        return False, tr("launch.error", exc=exc)


def open_file_location(item: AppItem) -> None:
    """Open Windows Explorer selecting the executable or shortcut."""
    if "://" in item.path:
        return
    target = item.path
    if Path(target).suffix.lower() == ".lnk":
        resolved = _resolve_lnk_icon_source(target)
        if Path(resolved).exists():
            target = resolved
    p = Path(target)
    if p.exists():
        subprocess.Popen(["explorer", "/select,", str(p)])
    elif p.parent.exists():
        os.startfile(str(p.parent))


def terminate_process(pid: int) -> bool:
    """Close a running process directly via Win32 TerminateProcess (no external taskkill spawn)."""
    try:
        h_proc = kernel32.OpenProcess(PROCESS_TERMINATE, False, int(pid))
        if not h_proc:
            return False
        try:
            return bool(kernel32.TerminateProcess(h_proc, 1))
        finally:
            kernel32.CloseHandle(h_proc)
    except Exception:
        return False


def get_keyboard_layout_code() -> str:
    """Return current Windows keyboard layout label ('RU', 'EN', etc.)."""
    try:
        fg_hwnd = user32.GetForegroundWindow()
        tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
        hkl = user32.GetKeyboardLayout(tid)
        lang_id = hkl & 0xFFFF
        primary = lang_id & 0x3FF
        lang_map = {
            0x19: "RU",
            0x09: "EN",
            0x22: "UK",
            0x07: "DE",
            0x0C: "FR",
            0x0A: "ES",
        }
        return lang_map.get(primary, "EN")
    except Exception:
        return "EN"


def power_sleep() -> None:
    ctypes.windll.powrprof.SetSuspendState(False, True, False)


def power_restart() -> None:
    subprocess.Popen(["shutdown", "/r", "/t", "0"], creationflags=subprocess.CREATE_NO_WINDOW)


def power_shutdown() -> None:
    subprocess.Popen(["shutdown", "/s", "/t", "0"], creationflags=subprocess.CREATE_NO_WINDOW)


_AUTOSTART_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_AUTOSTART_VALUE_NAME = "AuraLauncher"
_AUTOSTART_LNK_NAME = "AURA Launcher.lnk"


def _startup_lnk_path() -> Path:
    appdata = os.environ.get("APPDATA", "")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / _AUTOSTART_LNK_NAME


def _autostart_target_and_args() -> Tuple[str, str]:
    if getattr(sys, "frozen", False):
        return str(Path(sys.executable).resolve()), ""
    main_py = Path(__file__).resolve().parent / "main.py"
    pyw = Path(sys.executable).with_name("pythonw.exe")
    exe = pyw if pyw.exists() else Path(sys.executable)
    return str(exe.resolve()), f'"{main_py}"'


def _remove_legacy_reg_autostart() -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _AUTOSTART_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            try:
                winreg.DeleteValue(key, _AUTOSTART_VALUE_NAME)
            except FileNotFoundError:
                pass
    except OSError:
        pass


def is_autostart_enabled() -> bool:
    if _startup_lnk_path().exists():
        return True
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _AUTOSTART_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, _AUTOSTART_VALUE_NAME)
            return bool(val and str(val).strip())
    except (FileNotFoundError, OSError):
        return False


def set_autostart(enabled: bool) -> bool:
    lnk = _startup_lnk_path()
    # Always clean legacy HKCU\...\Run entry to avoid antivirus false positives
    _remove_legacy_reg_autostart()
    try:
        if not enabled:
            if lnk.exists():
                lnk.unlink()
            return True

        lnk.parent.mkdir(parents=True, exist_ok=True)
        target, args = _autostart_target_and_args()
        workdir = str(Path(target).parent)

        def _ps_esc(s: str) -> str:
            return s.replace("'", "''")

        ps = (
            "$ws = New-Object -ComObject WScript.Shell; "
            f"$s = $ws.CreateShortcut('{_ps_esc(str(lnk))}'); "
            f"$s.TargetPath = '{_ps_esc(target)}'; "
            f"$s.Arguments = '{_ps_esc(args)}'; "
            f"$s.WorkingDirectory = '{_ps_esc(workdir)}'; "
            f"$s.IconLocation = '{_ps_esc(target)},0'; "
            "$s.Save()"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=10,
        )
        return res.returncode == 0 and lnk.exists()
    except Exception:
        return False
