from __future__ import annotations

import ctypes
from ctypes import wintypes
import datetime
import json
import os
import re
import subprocess
import threading
import winreg
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set, Tuple

import psutil

from i18n import tr
from storage import DATA_DIR, ensure_dirs

MODE_NORMAL = "normal"
MODE_GAMING = "gaming"
MODE_SUPER_GAMING = "super_gaming"

ALL_MODES = (MODE_NORMAL, MODE_GAMING, MODE_SUPER_GAMING)

MODE_LABELS: Dict[str, str] = {
    MODE_NORMAL: "Normal",
    MODE_GAMING: "Gaming",
    MODE_SUPER_GAMING: "Super Gaming",
}


def get_mode_label(mode: str) -> str:
    return tr(f"mode.{mode}") if mode in ALL_MODES else tr("mode.normal")

# Windows Power Plan GUIDs
GUID_BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"
GUID_HIGH_PERFORMANCE = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
GUID_ULTIMATE_PERFORMANCE = "e9a42b02-d5df-448d-aa00-03f14749eb61"

# Target process groups (lowercase for case-insensitive matching)
BROWSER_PROCESSES: Set[str] = {
    "chrome.exe",
    "msedge.exe",
    "browser.exe",
    "opera.exe",
    "firefox.exe",
    "brave.exe",
}

TORRENT_PROCESSES: Set[str] = {
    "qbittorrent.exe",
    "utorrent.exe",
    "transmission-qt.exe",
}

MESSENGER_PROCESSES: Set[str] = {
    "telegram.exe",
    "whatsapp.exe",
    "viber.exe",
    "skype.exe",
}

ROBLOX_PROCESSES: Set[str] = {
    "robloxplayerbeta.exe",
    "robloxplayerlauncher.exe",
    "robloxstudiobeta.exe",
    "roblox.exe",
    "robloxcrashhandler.exe",
}

CONFIG_FILE = DATA_DIR / "modes_config.json"
LOG_FILE = DATA_DIR / "modes.log"

WM_CLOSE = 0x0010
_GUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
_DETACHED_PROCESS = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
_CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)


def _log(message: str) -> None:
    try:
        ensure_dirs()
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(f"[{ts}] {message}\n")
    except Exception:
        pass


def discover_steam_path() -> str:
    """Locate steam.exe via Windows Registry or standard installation directories."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            for value_name, append_exe in (("SteamExe", False), ("SteamPath", True)):
                try:
                    raw, _ = winreg.QueryValueEx(key, value_name)
                    if raw:
                        candidate = Path(str(raw).replace("/", "\\"))
                        if append_exe:
                            candidate = candidate / "steam.exe"
                        if candidate.is_file():
                            return str(candidate)
                except OSError:
                    continue
    except OSError:
        pass

    for fallback in (
        Path(r"C:\Program Files (x86)\Steam\steam.exe"),
        Path(r"C:\Program Files\Steam\steam.exe"),
    ):
        try:
            if fallback.is_file():
                return str(fallback)
        except OSError:
            continue

    return r"C:\Program Files (x86)\Steam\steam.exe"


def discover_discord_launch() -> Tuple[str, List[str]]:
    """Locate Discord Update.exe (preferred) or Discord.exe in %LocalAppData%."""
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    if local_app_data:
        discord_dir = Path(local_app_data) / "Discord"
        update_exe = discord_dir / "Update.exe"
        try:
            if update_exe.is_file():
                return str(update_exe), ["--processStart", "Discord.exe"]
        except OSError:
            pass

        try:
            if discord_dir.is_dir():
                app_dirs = sorted(
                    (p for p in discord_dir.glob("app-*") if p.is_dir()),
                    reverse=True,
                )
                for app_dir in app_dirs:
                    exe = app_dir / "Discord.exe"
                    if exe.is_file():
                        return str(exe), []
        except OSError:
            pass

        return str(update_exe), ["--processStart", "Discord.exe"]

    return "", ["--processStart", "Discord.exe"]


def load_modes_config() -> dict:
    """Load modes_config.json and auto-populate Steam/Discord paths if missing."""
    ensure_dirs()
    data: dict = {}
    if CONFIG_FILE.exists():
        try:
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data = raw
        except Exception as exc:
            _log(f"Failed to read modes_config.json: {exc}")

    changed = False
    if not data.get("steam_path") or not Path(str(data["steam_path"])).is_file():
        discovered_steam = discover_steam_path()
        if data.get("steam_path") != discovered_steam:
            data["steam_path"] = discovered_steam
            changed = True

    if not data.get("discord_path") or not Path(str(data["discord_path"])).is_file():
        discord_exe, discord_args = discover_discord_launch()
        if data.get("discord_path") != discord_exe:
            data["discord_path"] = discord_exe
            changed = True
        if "discord_args" not in data or not isinstance(data.get("discord_args"), list):
            data["discord_args"] = discord_args
            changed = True
    elif not isinstance(data.get("discord_args"), list):
        data["discord_args"] = ["--processStart", "Discord.exe"]
        changed = True

    if "ultimate_power_guid" not in data:
        data["ultimate_power_guid"] = ""
        changed = True

    if data.get("last_mode") not in ALL_MODES:
        data["last_mode"] = MODE_NORMAL
        changed = True

    if changed or not CONFIG_FILE.exists():
        save_modes_config(data)

    return data


def save_modes_config(config: dict) -> None:
    try:
        ensure_dirs()
        CONFIG_FILE.write_text(
            json.dumps(config, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as exc:
        _log(f"Failed to save modes_config.json: {exc}")


def _run_powercfg(args: List[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["powercfg", *args],
        capture_output=True,
        text=True,
        timeout=10,
        creationflags=_CREATE_NO_WINDOW,
    )


def _set_power_plan_balanced() -> bool:
    try:
        res = _run_powercfg(["/setactive", GUID_BALANCED])
        if res.returncode == 0:
            _log("Power plan set to Balanced.")
            return True
        _log(f"Failed to set Balanced power plan: {res.stderr.strip() or res.stdout.strip()}")
    except Exception as exc:
        _log(f"Error setting Balanced power plan: {exc}")
    return False


def _find_existing_ultimate_guid() -> Optional[str]:
    """Search `powercfg /list` for an existing Ultimate Performance scheme GUID."""
    try:
        res = _run_powercfg(["/list"])
        if res.returncode != 0:
            return None
        for line in res.stdout.splitlines():
            low = line.lower()
            if (
                "ultimate performance" in low
                or "максимальная производительность" in low
                or GUID_ULTIMATE_PERFORMANCE in low
            ):
                match = _GUID_RE.search(line)
                if match:
                    return match.group(0)
    except Exception as exc:
        _log(f"Error listing power plans: {exc}")
    return None


def _set_power_plan_ultimate(config: dict) -> str:
    """
    Activate Ultimate Performance power plan:
    1) Try canonical GUID directly.
    2) Try cached / already-unlocked Ultimate Performance GUID.
    3) Unlock via `powercfg -duplicatescheme e9a42b02-d5df-448d-aa00-03f14749eb61` and activate.
    4) Fall back to High Performance (`8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c`).
    """
    try:
        res = _run_powercfg(["/setactive", GUID_ULTIMATE_PERFORMANCE])
        if res.returncode == 0:
            _log("Power plan set to Ultimate Performance (direct GUID).")
            return tr("power.ultimate")
    except Exception as exc:
        _log(f"Direct Ultimate Performance activation failed: {exc}")

    # Check cached or already-listed Ultimate Performance scheme
    candidates: List[str] = []
    cached_guid = str(config.get("ultimate_power_guid") or "").strip()
    if cached_guid:
        candidates.append(cached_guid)
    listed_guid = _find_existing_ultimate_guid()
    if listed_guid and listed_guid not in candidates:
        candidates.append(listed_guid)

    for guid in candidates:
        try:
            res = _run_powercfg(["/setactive", guid])
            if res.returncode == 0:
                if config.get("ultimate_power_guid") != guid:
                    config["ultimate_power_guid"] = guid
                    save_modes_config(config)
                _log(f"Power plan set to Ultimate Performance ({guid}).")
                return tr("power.ultimate")
        except Exception as exc:
            _log(f"Failed activating Ultimate Performance ({guid}): {exc}")

    # Attempt to unlock Ultimate Performance scheme via duplicatescheme
    try:
        dup = _run_powercfg(["-duplicatescheme", GUID_ULTIMATE_PERFORMANCE])
        if dup.returncode == 0:
            match = _GUID_RE.search(dup.stdout)
            if match:
                new_guid = match.group(0)
                act = _run_powercfg(["/setactive", new_guid])
                if act.returncode == 0:
                    config["ultimate_power_guid"] = new_guid
                    save_modes_config(config)
                    _log(f"Unlocked & activated Ultimate Performance ({new_guid}).")
                    return tr("power.ultimate")
        else:
            _log(f"duplicatescheme failed: {dup.stderr.strip() or dup.stdout.strip()}")
    except Exception as exc:
        _log(f"Error unlocking Ultimate Performance: {exc}")

    # Fallback to High Performance
    try:
        res = _run_powercfg(["/setactive", GUID_HIGH_PERFORMANCE])
        if res.returncode == 0:
            _log("Fallback power plan set to High Performance.")
            return tr("power.high")
        _log(f"High Performance fallback failed: {res.stderr.strip() or res.stdout.strip()}")
    except Exception as exc:
        _log(f"Error setting High Performance fallback: {exc}")

    return tr("power.unchanged")


def _send_wm_close_to_pids(target_pids: Set[int]) -> Set[int]:
    """Send WM_CLOSE to all top-level windows belonging to target_pids. Returns PIDs signaled."""
    signaled_pids: Set[int] = set()
    if not target_pids:
        return signaled_pids

    try:
        user32 = ctypes.windll.user32
        EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _callback(hwnd: int, _lparam: int) -> bool:
            try:
                pid = wintypes.DWORD(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value in target_pids:
                    user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                    signaled_pids.add(pid.value)
            except Exception:
                pass
            return True

        cb = EnumWindowsProc(_callback)
        user32.EnumWindows(cb, 0)
    except Exception as exc:
        _log(f"WM_CLOSE enumeration error: {exc}")

    return signaled_pids


def _find_matching_processes(target_names: Set[str]) -> List[psutil.Process]:
    matched: List[psutil.Process] = []
    try:
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                name = (proc.info.get("name") or "").lower()
                if name in target_names:
                    matched.append(proc)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
    except Exception as exc:
        _log(f"Process iteration error: {exc}")
    return matched


def _close_processes_gracefully(target_names: Set[str], wait_seconds: float = 3.0) -> int:
    """
    Gracefully close processes matching target_names:
    1) Send WM_CLOSE to all top-level windows of matching processes so browsers save sessions/tabs.
    2) Wait up to `wait_seconds` (default 3s) for clean exit.
    3) Terminate and then kill any stubborn leftovers.
    """
    procs = _find_matching_processes(target_names)
    if not procs:
        return 0

    target_pids = {p.pid for p in procs}
    signaled_pids = _send_wm_close_to_pids(target_pids)
    _log(
        f"Graceful close requested for {len(procs)} proc(s); "
        f"WM_CLOSE sent to {len(signaled_pids)} PID(s)."
    )

    # Wait up to wait_seconds for graceful shutdown
    try:
        _gone, alive = psutil.wait_procs(procs, timeout=wait_seconds)
    except Exception:
        alive = [p for p in procs if p.is_running()]

    # Re-check for any surviving processes matching target_names
    still_running = _find_matching_processes(target_names)
    alive_by_pid = {p.pid: p for p in alive}
    for p in still_running:
        alive_by_pid.setdefault(p.pid, p)
    leftovers = list(alive_by_pid.values())

    if leftovers:
        _log(f"Terminating {len(leftovers)} leftover process(es) after graceful wait.")
        for proc in leftovers:
            try:
                proc.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
                continue

        try:
            _gone2, stubborn = psutil.wait_procs(leftovers, timeout=0.8)
        except Exception:
            stubborn = []

        for proc in stubborn:
            try:
                proc.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
                continue

    return len(procs)


def _is_process_running(names: Set[str]) -> bool:
    try:
        for proc in psutil.process_iter(["name"]):
            try:
                if (proc.info.get("name") or "").lower() in names:
                    return True
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
    except Exception:
        pass
    return False


def _launch_app_if_not_running(
    exe_path: str,
    args: List[str],
    check_names: Set[str],
    label: str,
) -> bool:
    if _is_process_running(check_names):
        _log(f"{label} is already running; skipping launch.")
        return False

    if not exe_path:
        _log(f"{label} path is empty; cannot launch.")
        return False

    path_obj = Path(exe_path)
    if not path_obj.is_file():
        _log(f"{label} executable not found at: {exe_path}")
        return False

    try:
        subprocess.Popen(
            [str(path_obj), *args],
            cwd=str(path_obj.parent),
            creationflags=_DETACHED_PROCESS | _CREATE_NEW_PROCESS_GROUP,
            close_fds=True,
        )
        _log(f"Launched {label}: {exe_path} {' '.join(args)}".strip())
        return True
    except Exception as exc:
        _log(f"Failed to launch {label}: {exc}")
        return False


class ModeSwitcher:
    """Thread-safe controller for Normal, Gaming, and Super Gaming system modes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.config: dict = load_modes_config()
        self._current_mode: str = self.config.get("last_mode", MODE_NORMAL)
        if self._current_mode not in ALL_MODES:
            self._current_mode = MODE_NORMAL

    @property
    def current_mode(self) -> str:
        return self._current_mode

    def switch_mode_async(
        self,
        mode: str,
        on_done: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        """Switch to `mode` in a background daemon thread so UI/tray never blocks."""
        if mode not in ALL_MODES:
            return
        self._current_mode = mode

        def _worker() -> None:
            with self._lock:
                status = self._apply_mode_sync(mode)
                self.config["last_mode"] = mode
                save_modes_config(self.config)
            if on_done is not None:
                try:
                    on_done(mode, status)
                except Exception:
                    pass

        threading.Thread(
            target=_worker,
            name=f"AuraModeSwitch-{mode}",
            daemon=True,
        ).start()

    def _apply_mode_sync(self, mode: str) -> str:
        _log(f"=== Switching mode to: {mode} ===")
        # Reload config on each switch so manual edits to modes_config.json take effect immediately
        self.config = load_modes_config()

        if mode == MODE_NORMAL:
            _set_power_plan_balanced()
            return tr("mode.normal.status")

        if mode == MODE_GAMING:
            _set_power_plan_balanced()
            _close_processes_gracefully(BROWSER_PROCESSES, wait_seconds=3.0)
            self._launch_gaming_apps()
            return tr("mode.gaming.status")

        if mode == MODE_SUPER_GAMING:
            plan_name = _set_power_plan_ultimate(self.config)
            targets = BROWSER_PROCESSES | TORRENT_PROCESSES | MESSENGER_PROCESSES | ROBLOX_PROCESSES
            _close_processes_gracefully(targets, wait_seconds=3.0)
            self._launch_gaming_apps()
            return tr("mode.super_gaming.status", plan=plan_name)

        return ""

    def _launch_gaming_apps(self) -> None:
        steam_path = str(self.config.get("steam_path") or "")
        discord_path = str(self.config.get("discord_path") or "")
        discord_args = list(self.config.get("discord_args") or [])

        _launch_app_if_not_running(
            steam_path,
            [],
            {"steam.exe"},
            "Steam",
        )
        _launch_app_if_not_running(
            discord_path,
            discord_args,
            {"discord.exe"},
            "Discord",
        )
