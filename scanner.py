import json
import os
import re
import shutil
import uuid
import winreg
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from storage import (
    AppItem,
    COVERS_DIR,
    ICONS_DIR,
    create_item_from_path,
    ensure_dirs,
    extract_dominant_color,
    extract_icon_for_file,
    guess_category,
)

# Skip junk shortcuts in Start Menu / Desktop
SKIP_NAME_KEYWORDS = (
    "uninstall",
    "удалить",
    "удаление",
    "деинстал",
    "readme",
    "license",
    "лиценз",
    "manual",
    "help",
    "справка",
    "documentation",
    "документац",
    "website",
    "сайт",
    "support",
    "поддержк",
    "report bug",
    "crash",
    "redistributable",
    "updater",
    "setup",
    "install",
    "установ",
    "python ",
    "idle (",
    "module docs",
    "developer command",
    "x64 native",
    "x86 native",
    "powershell",
    "command prompt",
    "командная строка",
    "windows defender",
    "администр",
    "диспетчер",
    "панель управления",
    "выполнить",
    "проводник",
    "экранная",
    "лупа",
    "диктор",
    "speech",
    "onedrive",
)

# Priority / well-known apps we always want to recognize cleanly
KNOWN_APPS: Dict[str, str] = {
    "discord": "apps",
    "steam": "games",
    "epic games": "games",
    "riot client": "games",
    "battle.net": "games",
    "ubisoft connect": "games",
    "ea": "games",
    "gog galaxy": "games",
    "rockstar games": "games",
    "roblox": "games",
    "minecraft": "games",
    "telegram": "apps",
    "spotify": "apps",
    "obs studio": "apps",
    "vlc": "apps",
    "google chrome": "apps",
    "yandex": "apps",
    "opera": "apps",
    "firefox": "apps",
    "visual studio code": "apps",
    "blender": "apps",
    "photoshop": "apps",
}

STEAM_SKIP_APPIDS = {
    "228980",  # Steamworks Common Redistributables
    "1070560",  # Steam Linux Runtime
    "1391110",  # Steam Linux Runtime - Soldier
    "1628350",  # Steam Linux Runtime - Sniper
    "1493710",  # Proton Experimental
}


def _get_steam_path() -> Optional[Path]:
    for reg_root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for subkey in (r"Software\Valve\Steam", r"Software\WOW6432Node\Valve\Steam"):
            try:
                with winreg.OpenKey(reg_root, subkey) as key:
                    for val_name in ("SteamPath", "InstallPath"):
                        try:
                            val, _ = winreg.QueryValueEx(key, val_name)
                            p = Path(val)
                            if p.exists():
                                return p
                        except FileNotFoundError:
                            continue
            except OSError:
                continue

    for fallback in (
        Path(r"C:\Program Files (x86)\Steam"),
        Path(r"C:\Program Files\Steam"),
    ):
        if fallback.exists():
            return fallback
    return None


def _get_steam_library_folders(steam_path: Path) -> List[Path]:
    folders: List[Path] = [steam_path]
    vdf = steam_path / "steamapps" / "libraryfolders.vdf"
    if vdf.exists():
        try:
            text = vdf.read_text(encoding="utf-8", errors="ignore")
            for match in re.finditer(r'"path"\s+"([^"]+)"', text):
                raw = match.group(1).replace("\\\\", "\\")
                p = Path(raw)
                if p.exists() and p not in folders:
                    folders.append(p)
        except Exception:
            pass
    return folders


def _find_steam_cover(steam_path: Path, appid: str) -> Optional[Path]:
    cache = steam_path / "appcache" / "librarycache"
    if not cache.exists():
        return None

    # Newer Steam layout: librarycache/<appid>/library_600x900.jpg or library_capsule.jpg
    app_dir = cache / appid
    candidates: List[Path] = []
    if app_dir.is_dir():
        for name in (
            "library_600x900.jpg",
            "library_capsule.jpg",
            "header.jpg",
            "library_hero.jpg",
        ):
            candidates.append(app_dir / name)
        # Also check any hashed subfolder or jpg inside app_dir
        for f in app_dir.rglob("*.jpg"):
            if "600x900" in f.name or "capsule" in f.name or "header" in f.name:
                candidates.append(f)

    # Classic Steam layout: librarycache/<appid>_library_600x900.jpg
    for suffix in (
        f"{appid}_library_600x900.jpg",
        f"{appid}_header.jpg",
        f"{appid}_library_hero.jpg",
        f"{appid}_icon.jpg",
    ):
        candidates.append(cache / suffix)

    for c in candidates:
        if c.exists() and c.is_file():
            return c
    return None


def scan_steam_games() -> List[AppItem]:
    """Scan installed Steam games with official covers from local Steam librarycache."""
    ensure_dirs()
    steam_path = _get_steam_path()
    if not steam_path:
        return []

    found: List[AppItem] = []
    seen_ids: Set[str] = set()

    for lib in _get_steam_library_folders(steam_path):
        steamapps = lib / "steamapps"
        if not steamapps.exists():
            continue
        for acf in steamapps.glob("appmanifest_*.acf"):
            try:
                content = acf.read_text(encoding="utf-8", errors="ignore")
                m_id = re.search(r'"appid"\s+"(\d+)"', content)
                m_name = re.search(r'"name"\s+"([^"]+)"', content)
                if not m_id or not m_name:
                    continue
                appid = m_id.group(1)
                name = m_name.group(1).strip()
                if appid in STEAM_SKIP_APPIDS or appid in seen_ids:
                    continue
                if any(bad in name.lower() for bad in ("proton ", "steamworks", "steam linux runtime", "soundtrack")):
                    continue
                seen_ids.add(appid)

                item_id = uuid.uuid4().hex[:10]
                cover_path_str = ""
                accent = "#6366f1"

                cover_src = _find_steam_cover(steam_path, appid)
                if cover_src:
                    dst = COVERS_DIR / f"{item_id}{cover_src.suffix.lower() or '.jpg'}"
                    shutil.copy2(cover_src, dst)
                    cover_path_str = str(dst)
                    accent = extract_dominant_color(cover_path_str)

                # Also extract Steam icon as fallback
                icon_path_str = ""
                steam_exe = steam_path / "steam.exe"
                if not cover_path_str and steam_exe.exists():
                    icon_path_str, accent = extract_icon_for_file(str(steam_exe), item_id)

                found.append(
                    AppItem(
                        id=item_id,
                        name=name,
                        path=f"steam://rungameid/{appid}",
                        category="games",
                        icon_path=icon_path_str,
                        cover_path=cover_path_str,
                        accent_color=accent,
                    )
                )
            except Exception:
                continue

    return found


def scan_epic_games() -> List[AppItem]:
    """Scan installed Epic Games from local manifests."""
    manifests_dir = Path(r"C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests")
    if not manifests_dir.exists():
        return []

    found: List[AppItem] = []
    for mf in manifests_dir.glob("*.item"):
        try:
            data = json.loads(mf.read_text(encoding="utf-8", errors="ignore"))
            name = data.get("DisplayName", "").strip()
            install_loc = data.get("InstallLocation", "")
            launch_exe = data.get("LaunchExecutable", "")
            if not name or not install_loc or not launch_exe:
                continue
            exe_path = Path(install_loc) / launch_exe
            if not exe_path.exists():
                continue
            item = create_item_from_path(str(exe_path), category="games")
            item.name = name
            found.append(item)
        except Exception:
            continue
    return found


def _parse_url_file(url_file: Path) -> Tuple[str, str]:
    """Parse a Windows .url shortcut (often created by Steam/Epic) for URL and IconFile."""
    url = ""
    icon_file = ""
    try:
        for line in url_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            low = line.strip().lower()
            if low.startswith("url="):
                url = line.strip()[4:].strip()
            elif low.startswith("iconfile="):
                icon_file = line.strip()[9:].strip()
    except Exception:
        pass
    return url, icon_file


def scan_direct_core_apps() -> List[AppItem]:
    """Directly locate Discord, Steam, and other popular apps even without Desktop shortcuts."""
    found: List[AppItem] = []

    # 1. Steam
    steam_path = _get_steam_path()
    if steam_path and (steam_path / "steam.exe").exists():
        item = create_item_from_path(str(steam_path / "steam.exe"), category="games")
        item.name = "Steam"
        found.append(item)

    # 2. Discord
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    discord_update = local_app / "Discord" / "Update.exe"
    if discord_update.exists():
        # Find newest app-* folder to grab the real Discord.exe icon!
        app_dirs = sorted(
            (local_app / "Discord").glob("app-*"),
            reverse=True,
        )
        icon_source = discord_update
        for d in app_dirs:
            candidate = d / "Discord.exe"
            if candidate.exists():
                icon_source = candidate
                break

        item_id = uuid.uuid4().hex[:10]
        icon_path, accent = extract_icon_for_file(str(icon_source), item_id)
        found.append(
            AppItem(
                id=item_id,
                name="Discord",
                path=str(discord_update),
                args="--processStart Discord.exe",
                category="apps",
                icon_path=icon_path,
                accent_color=accent,
            )
        )

    return found


def scan_shortcuts() -> List[AppItem]:
    """Scan Desktop and Start Menu shortcuts for Discord, Steam, games, and popular apps."""
    user_profile = Path(os.environ.get("USERPROFILE", ""))
    appdata = Path(os.environ.get("APPDATA", ""))
    programdata = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData"))
    public = Path(os.environ.get("PUBLIC", r"C:\Users\Public"))

    desktop_dirs = [
        user_profile / "Desktop",
        user_profile / "OneDrive" / "Desktop",
        public / "Desktop",
    ]
    start_menu_dirs = [
        appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        programdata / "Microsoft" / "Windows" / "Start Menu" / "Programs",
    ]

    found: List[AppItem] = []
    seen_names: Set[str] = set()

    def _process_shortcut(f: Path, from_desktop: bool) -> None:
        name = f.stem.strip()
        low = name.lower()
        if not name or low in seen_names:
            return
        if any(bad in low for bad in SKIP_NAME_KEYWORDS):
            return

        # For Start Menu, include known apps/games or obvious game shortcuts so we don't flood with system tools
        matched_known = None
        for k, cat in KNOWN_APPS.items():
            if k in low:
                matched_known = cat
                break

        if not from_desktop and matched_known is None:
            # Also include if parent folder is a game publisher / launcher
            parent_low = str(f.parent).lower()
            if guess_category(parent_low, name) != "games":
                return

        if f.suffix.lower() == ".url":
            url, icon_file = _parse_url_file(f)
            if not url:
                return
            item_id = uuid.uuid4().hex[:10]
            icon_src = icon_file if (icon_file and Path(icon_file).exists()) else str(f)
            icon_path, accent = extract_icon_for_file(icon_src, item_id)
            cat = matched_known or ("games" if url.startswith(("steam://", "com.epicgames.launcher://", "uplay://")) else guess_category(url, name))
            found.append(
                AppItem(
                    id=item_id,
                    name=name,
                    path=url,
                    category=cat,
                    icon_path=icon_path,
                    accent_color=accent,
                )
            )
            seen_names.add(low)
        else:
            cat = matched_known or guess_category(str(f), name)
            item = create_item_from_path(str(f), category=cat)
            found.append(item)
            seen_names.add(low)

    # 1. Desktop shortcuts (all non-junk apps & games on user's desktop)
    for d in desktop_dirs:
        if not d.exists():
            continue
        for f in d.iterdir():
            if f.is_file() and f.suffix.lower() in {".lnk", ".url", ".exe"}:
                _process_shortcut(f, from_desktop=True)

    # 2. Start Menu (known apps like Discord, Steam, Telegram, Spotify, browsers, games)
    for d in start_menu_dirs:
        if not d.exists():
            continue
        for f in d.rglob("*"):
            if f.is_file() and f.suffix.lower() in {".lnk", ".url"}:
                _process_shortcut(f, from_desktop=False)

    return found


def scan_all_apps(existing_items: List[AppItem]) -> List[AppItem]:
    """Run full auto-discovery (Steam games, Epic games, Discord, Steam, Desktop & Start Menu)
    and return only new items not already in existing_items."""
    existing_names = {i.name.strip().lower() for i in existing_items}
    existing_paths = {i.path.strip().lower() for i in existing_items}

    candidates: List[AppItem] = []
    # Order matters: Steam games (with official covers!) & core apps first
    candidates.extend(scan_steam_games())
    candidates.extend(scan_epic_games())
    candidates.extend(scan_direct_core_apps())
    candidates.extend(scan_shortcuts())

    new_items: List[AppItem] = []
    for item in candidates:
        n_key = item.name.strip().lower()
        p_key = item.path.strip().lower()
        if n_key in existing_names or p_key in existing_paths:
            continue
        existing_names.add(n_key)
        existing_paths.add(p_key)
        new_items.append(item)

    return new_items
