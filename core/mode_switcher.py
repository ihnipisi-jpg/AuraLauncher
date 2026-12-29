from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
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

# Built-in mode IDs (kept for backward compatibility)
MODE_NORMAL = "normal"
MODE_GAMING = "gaming"
MODE_SUPER_GAMING = "super_gaming"

ALL_MODES = (MODE_NORMAL, MODE_GAMING, MODE_SUPER_GAMING)

MODE_LABELS: Dict[str, str] = {
    MODE_NORMAL: "Normal",
    MODE_GAMING: "Gaming",
    MODE_SUPER_GAMING: "Super Gaming",
}

# Power plan options
POWER_UNCHANGED = "unchanged"
POWER_BALANCED = "balanced"
POWER_HIGH = "high"
POWER_ULTIMATE = "ultimate"
VALID_POWER_PLANS = (POWER_UNCHANGED, POWER_BALANCED, POWER_HIGH, POWER_ULTIMATE)

# Palette for mode customization
MODE_COLOR_PALETTE: Tuple[str, ...] = (
    "#3b82f6",
    "#22c55e",
    "#ef4444",
    "#a855f7",
    "#f59e0b",
    "#06b6d4",
    "#ec4899",
    "#64748b",
)

MODE_ICON_PALETTE: Tuple[str, ...] = (
    "●",
    "▶",
    "⚡",
    "🎮",
    "💼",
    "🎬",
    "🌙",
    "🔥",
)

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

# Critical system processes that must NEVER be closed by any mode
PROTECTED_SYSTEM_PROCESSES: Set[str] = {
    "system",
    "system idle process",
    "registry",
    "memory compression",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "winlogon.exe",
    "dwm.exe",
    "explorer.exe",
    "sihost.exe",
    "fontdrvhost.exe",
    "ctfmon.exe",
    "taskmgr.exe",
    "searchhost.exe",
    "startmenuexperiencehost.exe",
    "shellexperiencehost.exe",
    "runtimebroker.exe",
    "auralauncher.exe",
    "aurallauncher.exe",
}

# Friendly display names for popular apps
FRIENDLY_PROCESS_NAMES: Dict[str, str] = {
    "chrome.exe": "Google Chrome",
    "msedge.exe": "Microsoft Edge",
    "browser.exe": "Yandex Browser",
    "opera.exe": "Opera",
    "firefox.exe": "Mozilla Firefox",
    "brave.exe": "Brave",
    "qbittorrent.exe": "qBittorrent",
    "utorrent.exe": "uTorrent",
    "transmission-qt.exe": "Transmission",
    "telegram.exe": "Telegram",
    "whatsapp.exe": "WhatsApp",
    "viber.exe": "Viber",
    "skype.exe": "Skype",
    "discord.exe": "Discord",
    "steam.exe": "Steam",
    "robloxplayerbeta.exe": "Roblox Player",
    "robloxplayerlauncher.exe": "Roblox Launcher",
    "robloxstudiobeta.exe": "Roblox Studio",
    "roblox.exe": "Roblox",
    "robloxcrashhandler.exe": "Roblox Crash Handler",
    "obs64.exe": "OBS Studio",
    "spotify.exe": "Spotify",
    "code.exe": "VS Code",
    "epicgameslauncher.exe": "Epic Games Launcher",
    "vlc.exe": "VLC Player",
    "winrar.exe": "WinRAR",
    "notepad.exe": "Notepad",
}

# One-click presets for beginners in the Modes Editor
PROCESS_PRESETS: Dict[str, List[Tuple[str, str]]] = {
    "browsers": [
        ("chrome.exe", "Google Chrome"),
        ("msedge.exe", "Microsoft Edge"),
        ("browser.exe", "Yandex Browser"),
        ("opera.exe", "Opera"),
        ("firefox.exe", "Mozilla Firefox"),
        ("brave.exe", "Brave"),
    ],
    "messengers": [
        ("telegram.exe", "Telegram"),
        ("whatsapp.exe", "WhatsApp"),
        ("viber.exe", "Viber"),
        ("skype.exe", "Skype"),
    ],
    "torrents": [
        ("qbittorrent.exe", "qBittorrent"),
        ("utorrent.exe", "uTorrent"),
        ("transmission-qt.exe", "Transmission"),
    ],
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


def normalize_exe_name(raw: str) -> str:
    """Normalize a user-entered process name or file path to lowercase '<name>.exe'."""
    text = (raw or "").strip().strip('"').strip("'")
    if not text:
        return ""
    if "\\" in text or "/" in text:
        text = Path(text).name
    text = text.strip().lower()
    if not text:
        return ""
    if not text.endswith(".exe"):
        text = f"{text}.exe"
    return text


def is_protected_process(exe: str) -> bool:
    return (exe or "").strip().lower() in PROTECTED_SYSTEM_PROCESSES


def friendly_name_for_exe(exe: str) -> str:
    low = (exe or "").strip().lower()
    if low in FRIENDLY_PROCESS_NAMES:
        return FRIENDLY_PROCESS_NAMES[low]
    stem = low[:-4] if low.endswith(".exe") else low
    return stem.replace("_", " ").replace("-", " ").title() or low


def get_mode_label(mode: str) -> str:
    return tr(f"mode.{mode}") if mode in ALL_MODES else tr("mode.normal")


def _log(message: str) -> None:
    try:
        ensure_dirs()
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(f"[{ts}] {message}\n")
    except Exception:
        pass


@dataclass
class ModeProcessEntry:
    exe: str
    name: str = ""

    def __post_init__(self) -> None:
        self.exe = normalize_exe_name(self.exe)
        if not self.name and self.exe:
            self.name = friendly_name_for_exe(self.exe)

    def to_dict(self) -> dict:
        return {"exe": self.exe, "name": self.name}

    @classmethod
    def from_dict(cls, data: dict) -> Optional["ModeProcessEntry"]:
        if isinstance(data, str):
            exe = normalize_exe_name(data)
            return cls(exe=exe) if exe else None
        if not isinstance(data, dict):
            return None
        exe = normalize_exe_name(str(data.get("exe") or ""))
        if not exe:
            return None
        name = str(data.get("name") or "").strip() or friendly_name_for_exe(exe)
        return cls(exe=exe, name=name)


@dataclass
class ModeLaunchEntry:
    name: str
    path: str
    args: List[str] = field(default_factory=list)
    process_name: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "path": self.path,
            "args": list(self.args),
            "process_name": self.process_name,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Optional["ModeLaunchEntry"]:
        if not isinstance(data, dict):
            return None
        path = str(data.get("path") or "").strip()
        if not path:
            return None
        name = str(data.get("name") or "").strip()
        if not name:
            name = Path(path).stem if "://" not in path else path
        raw_args = data.get("args")
        args = [str(a) for a in raw_args] if isinstance(raw_args, list) else []
        proc = str(data.get("process_name") or "").strip().lower()
        return cls(name=name, path=path, args=args, process_name=proc)


@dataclass
class ModeProfile:
    id: str
    name: str
    use_i18n_name: bool = False
    color: str = "#3b82f6"
    icon: str = "●"
    power_plan: str = POWER_BALANCED
    close_processes: List[ModeProcessEntry] = field(default_factory=list)
    launch_apps: List[ModeLaunchEntry] = field(default_factory=list)
    builtin: bool = False

    def display_name(self) -> str:
        if self.use_i18n_name and self.id in ALL_MODES:
            return tr(f"mode.{self.id}")
        return self.name.strip() or (tr(f"mode.{self.id}") if self.id in ALL_MODES else self.id)

    def auto_subtitle(self) -> str:
        parts: List[str] = []
        if self.power_plan == POWER_BALANCED:
            parts.append(tr("power.balanced"))
        elif self.power_plan == POWER_HIGH:
            parts.append(tr("power.high"))
        elif self.power_plan == POWER_ULTIMATE:
            parts.append(tr("power.ultimate"))
        if self.close_processes:
            parts.append(tr("mode.sub.close", n=len(self.close_processes)))
        if self.launch_apps:
            parts.append(tr("mode.sub.launch", n=len(self.launch_apps)))
        if not parts:
            return tr("power.unchanged")
        return " • ".join(parts)

    def clone(self) -> "ModeProfile":
        return ModeProfile(
            id=self.id,
            name=self.name,
            use_i18n_name=self.use_i18n_name,
            color=self.color,
            icon=self.icon,
            power_plan=self.power_plan,
            close_processes=[ModeProcessEntry(e.exe, e.name) for e in self.close_processes],
            launch_apps=[
                ModeLaunchEntry(e.name, e.path, list(e.args), e.process_name)
                for e in self.launch_apps
            ],
            builtin=self.builtin,
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "use_i18n_name": self.use_i18n_name,
            "color": self.color,
            "icon": self.icon,
            "power_plan": self.power_plan,
            "close_processes": [e.to_dict() for e in self.close_processes],
            "launch_apps": [e.to_dict() for e in self.launch_apps],
            "builtin": self.builtin,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Optional["ModeProfile"]:
        if not isinstance(data, dict):
            return None
        mid = str(data.get("id") or "").strip()
        if not mid:
            return None
        name = str(data.get("name") or "").strip() or mid
        use_i18n = bool(data.get("use_i18n_name", False))
        color = str(data.get("color") or "#3b82f6").strip()
        if not re.match(r"^#[0-9a-fA-F]{6}$", color):
            color = "#3b82f6"
        icon = str(data.get("icon") or "●").strip() or "●"
        power_plan = str(data.get("power_plan") or POWER_BALANCED).strip()
        if power_plan not in VALID_POWER_PLANS:
            power_plan = POWER_BALANCED

        close_list: List[ModeProcessEntry] = []
        seen_close: Set[str] = set()
        for raw_p in data.get("close_processes") or []:
            entry = ModeProcessEntry.from_dict(raw_p)
            if entry and entry.exe not in seen_close and not is_protected_process(entry.exe):
                seen_close.add(entry.exe)
                close_list.append(entry)

        launch_list: List[ModeLaunchEntry] = []
        seen_launch: Set[str] = set()
        for raw_l in data.get("launch_apps") or []:
            entry = ModeLaunchEntry.from_dict(raw_l)
            if entry:
                key = entry.path.lower()
                if key not in seen_launch:
                    seen_launch.add(key)
                    launch_list.append(entry)

        return cls(
            id=mid,
            name=name,
            use_i18n_name=use_i18n,
            color=color,
            icon=icon,
            power_plan=power_plan,
            close_processes=close_list,
            launch_apps=launch_list,
            builtin=bool(data.get("builtin", False)),
        )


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


def build_default_modes(
    steam_path: str = "",
    discord_path: str = "",
    discord_args: Optional[List[str]] = None,
) -> List[ModeProfile]:
    """Build the 3 classic built-in AURA modes."""
    if not steam_path:
        steam_path = discover_steam_path()
    if not discord_path:
        discord_path, d_args = discover_discord_launch()
        if discord_args is None:
            discord_args = d_args
    elif discord_args is None:
        discord_args = ["--processStart", "Discord.exe"]

    launch_gaming: List[ModeLaunchEntry] = []
    if steam_path:
        launch_gaming.append(
            ModeLaunchEntry(name="Steam", path=steam_path, args=[], process_name="steam.exe")
        )
    if discord_path:
        launch_gaming.append(
            ModeLaunchEntry(
                name="Discord",
                path=discord_path,
                args=list(discord_args),
                process_name="discord.exe",
            )
        )

    browsers = [ModeProcessEntry(exe, name) for exe, name in PROCESS_PRESETS["browsers"]]
    super_close = (
        [ModeProcessEntry(exe, name) for exe, name in PROCESS_PRESETS["browsers"]]
        + [ModeProcessEntry(exe, name) for exe, name in PROCESS_PRESETS["torrents"]]
        + [ModeProcessEntry(exe, name) for exe, name in PROCESS_PRESETS["messengers"]]
    )

    return [
        ModeProfile(
            id=MODE_NORMAL,
            name="Normal",
            use_i18n_name=True,
            color="#3b82f6",
            icon="●",
            power_plan=POWER_BALANCED,
            close_processes=[],
            launch_apps=[],
            builtin=True,
        ),
        ModeProfile(
            id=MODE_GAMING,
            name="Gaming",
            use_i18n_name=True,
            color="#22c55e",
            icon="▶",
            power_plan=POWER_BALANCED,
            close_processes=browsers,
            launch_apps=[ModeLaunchEntry(e.name, e.path, list(e.args), e.process_name) for e in launch_gaming],
            builtin=True,
        ),
        ModeProfile(
            id=MODE_SUPER_GAMING,
            name="Super Gaming",
            use_i18n_name=True,
            color="#ef4444",
            icon="⚡",
            power_plan=POWER_ULTIMATE,
            close_processes=super_close,
            launch_apps=[ModeLaunchEntry(e.name, e.path, list(e.args), e.process_name) for e in launch_gaming],
            builtin=True,
        ),
    ]


def load_modes_config() -> dict:
    """Load modes_config.json and auto-migrate v1 configs to editable modes list."""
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

    # Load or migrate modes list
    parsed_modes: List[ModeProfile] = []
    raw_modes = data.get("modes")
    if isinstance(raw_modes, list):
        seen_ids: Set[str] = set()
        for raw_m in raw_modes:
            prof = ModeProfile.from_dict(raw_m)
            if prof and prof.id not in seen_ids:
                seen_ids.add(prof.id)
                parsed_modes.append(prof)

    if not parsed_modes:
        parsed_modes = build_default_modes(
            steam_path=str(data.get("steam_path") or ""),
            discord_path=str(data.get("discord_path") or ""),
            discord_args=list(data.get("discord_args") or []),
        )
        data["modes"] = [m.to_dict() for m in parsed_modes]
        changed = True

    valid_ids = {m.id for m in parsed_modes}
    if data.get("last_mode") not in valid_ids:
        data["last_mode"] = parsed_modes[0].id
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


def get_running_user_processes() -> List[Tuple[str, str]]:
    """
    Return a clean sorted list of (friendly_label, exe_lower) for currently running
    user processes (excluding critical Windows system processes and AURA itself).
    Processes with visible top-level windows are prioritized with readable titles.
    """
    pid_titles: Dict[int, str] = {}
    try:
        user32 = ctypes.windll.user32
        EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd: int, _lparam: int) -> bool:
            try:
                if not user32.IsWindowVisible(hwnd):
                    return True
                length = user32.GetWindowTextLengthW(hwnd)
                if length <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.strip()
                if not title:
                    return True
                pid = wintypes.DWORD(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value and pid.value not in pid_titles:
                    pid_titles[pid.value] = title
            except Exception:
                pass
            return True

        cb = EnumWindowsProc(_cb)
        user32.EnumWindows(cb, 0)
    except Exception as exc:
        _log(f"Window enumeration error in get_running_user_processes: {exc}")

    own_pid = os.getpid()
    by_exe: Dict[str, Tuple[bool, str]] = {}  # exe -> (has_window, label)

    try:
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pid = int(proc.info.get("pid") or 0)
                name = (proc.info.get("name") or "").strip()
                exe = name.lower()
                if not exe or not exe.endswith(".exe"):
                    continue
                if pid == own_pid or is_protected_process(exe):
                    continue
                has_win = pid in pid_titles
                if exe in FRIENDLY_PROCESS_NAMES:
                    label = FRIENDLY_PROCESS_NAMES[exe]
                elif has_win:
                    raw_title = pid_titles[pid]
                    short_title = raw_title.split(" - ")[-1].strip() if " - " in raw_title else raw_title
                    label = short_title if 2 <= len(short_title) <= 36 else friendly_name_for_exe(exe)
                else:
                    label = friendly_name_for_exe(exe)

                prev = by_exe.get(exe)
                if prev is None or (has_win and not prev[0]):
                    by_exe[exe] = (has_win, label)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
    except Exception as exc:
        _log(f"Process scan error in get_running_user_processes: {exc}")

    # Sort: visible windowed apps first, then alphabetically by friendly label
    items = [
        (label, exe, has_win)
        for exe, (has_win, label) in by_exe.items()
    ]
    items.sort(key=lambda t: (not t[2], t[0].lower(), t[1]))
    return [(label, exe) for label, exe, _has_win in items]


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


def _set_power_plan_high() -> bool:
    try:
        res = _run_powercfg(["/setactive", GUID_HIGH_PERFORMANCE])
        if res.returncode == 0:
            _log("Power plan set to High Performance.")
            return True
        _log(f"Failed to set High Performance power plan: {res.stderr.strip() or res.stdout.strip()}")
    except Exception as exc:
        _log(f"Error setting High Performance power plan: {exc}")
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

    if _set_power_plan_high():
        return tr("power.high")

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
    safe_targets = {n.lower() for n in target_names if n and not is_protected_process(n)}
    if not safe_targets:
        return []
    own_pid = os.getpid()
    matched: List[psutil.Process] = []
    try:
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                if proc.pid == own_pid:
                    continue
                name = (proc.info.get("name") or "").lower()
                if name in safe_targets:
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

    try:
        _gone, alive = psutil.wait_procs(procs, timeout=wait_seconds)
    except Exception:
        alive = [p for p in procs if p.is_running()]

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


def _launch_entry_if_not_running(entry: ModeLaunchEntry) -> bool:
    raw_path = (entry.path or "").strip()
    if not raw_path:
        _log(f"{entry.name}: path is empty; skipping launch.")
        return False

    check_exe = (entry.process_name or "").strip().lower()
    if not check_exe and "://" not in raw_path:
        check_exe = Path(raw_path).name.lower()

    if check_exe and check_exe.endswith(".exe") and _is_process_running({check_exe}):
        _log(f"{entry.name} ({check_exe}) is already running; skipping launch.")
        return False

    is_uri = "://" in raw_path
    is_shortcut = raw_path.lower().endswith((".lnk", ".url"))
    if is_uri or is_shortcut:
        try:
            os.startfile(raw_path)
            _log(f"Launched {entry.name} via startfile: {raw_path}")
            return True
        except Exception as exc:
            _log(f"Failed to start {entry.name} ({raw_path}): {exc}")
            return False

    path_obj = Path(raw_path)
    if not path_obj.is_file():
        _log(f"{entry.name} executable not found at: {raw_path}")
        return False

    try:
        subprocess.Popen(
            [str(path_obj), *entry.args],
            cwd=str(path_obj.parent),
            creationflags=_DETACHED_PROCESS | _CREATE_NEW_PROCESS_GROUP,
            close_fds=True,
        )
        _log(f"Launched {entry.name}: {raw_path} {' '.join(entry.args)}".strip())
        return True
    except Exception as exc:
        _log(f"Failed to launch {entry.name}: {exc}")
        return False


class ModeSwitcher:
    """Thread-safe controller for customizable PC modes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.config: dict = load_modes_config()
        self._modes: List[ModeProfile] = self._parse_modes_from_config(self.config)
        self._current_mode: str = str(self.config.get("last_mode") or "")
        if not self.get_mode(self._current_mode):
            self._current_mode = self._modes[0].id

    @staticmethod
    def _parse_modes_from_config(config: dict) -> List[ModeProfile]:
        modes: List[ModeProfile] = []
        seen: Set[str] = set()
        for raw_m in config.get("modes") or []:
            prof = ModeProfile.from_dict(raw_m)
            if prof and prof.id not in seen:
                seen.add(prof.id)
                modes.append(prof)
        if not modes:
            modes = build_default_modes(
                steam_path=str(config.get("steam_path") or ""),
                discord_path=str(config.get("discord_path") or ""),
                discord_args=list(config.get("discord_args") or []),
            )
        return modes

    @property
    def current_mode(self) -> str:
        return self._current_mode

    def get_modes(self) -> List[ModeProfile]:
        return [m.clone() for m in self._modes]

    def get_mode(self, mode_id: str) -> Optional[ModeProfile]:
        for m in self._modes:
            if m.id == mode_id:
                return m.clone()
        return None

    def get_current_profile(self) -> ModeProfile:
        prof = self.get_mode(self._current_mode)
        if prof is not None:
            return prof
        return self._modes[0].clone()

    def save_modes(self, modes: List[ModeProfile]) -> None:
        clean = [m.clone() for m in modes if m and m.id]
        if not clean:
            return
        with self._lock:
            self._modes = clean
            if not any(m.id == self._current_mode for m in self._modes):
                self._current_mode = self._modes[0].id
            self.config["modes"] = [m.to_dict() for m in self._modes]
            self.config["last_mode"] = self._current_mode
            save_modes_config(self.config)

    def reset_to_defaults(self) -> List[ModeProfile]:
        defaults = build_default_modes(
            steam_path=str(self.config.get("steam_path") or ""),
            discord_path=str(self.config.get("discord_path") or ""),
            discord_args=list(self.config.get("discord_args") or []),
        )
        self.save_modes(defaults)
        return self.get_modes()

    def switch_mode_async(
        self,
        mode: str,
        on_done: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        """Switch to `mode` in a background daemon thread so UI/tray never blocks."""
        if not self.get_mode(mode):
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

    def _apply_mode_sync(self, mode_id: str) -> str:
        _log(f"=== Switching mode to: {mode_id} ===")
        self.config = load_modes_config()
        self._modes = self._parse_modes_from_config(self.config)
        profile = next((m for m in self._modes if m.id == mode_id), None)
        if profile is None:
            return ""

        details: List[str] = []

        # 1. Power plan
        if profile.power_plan == POWER_BALANCED:
            if _set_power_plan_balanced():
                details.append(tr("power.balanced"))
        elif profile.power_plan == POWER_HIGH:
            if _set_power_plan_high():
                details.append(tr("power.high"))
        elif profile.power_plan == POWER_ULTIMATE:
            plan_name = _set_power_plan_ultimate(self.config)
            if plan_name:
                details.append(plan_name)

        # 2. Close processes gently
        close_names = {e.exe for e in profile.close_processes if e.exe and not is_protected_process(e.exe)}
        if close_names:
            closed_cnt = _close_processes_gracefully(close_names, wait_seconds=3.0)
            if closed_cnt > 0:
                details.append(tr("mode.status.closed", n=closed_cnt))

        # 3. Launch apps if not already running
        launched_cnt = 0
        for entry in profile.launch_apps:
            if _launch_entry_if_not_running(entry):
                launched_cnt += 1
        if launched_cnt > 0:
            details.append(tr("mode.status.launched", n=launched_cnt))

        summary = " • ".join(details) if details else tr("mode.status.applied")
        return tr("mode.status.summary", name=profile.display_name(), details=summary)
