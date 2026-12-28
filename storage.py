import ctypes
import json
import os
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, dataclass, field
from i18n import tr
from pathlib import Path
from typing import List, Optional, Tuple

from PIL import Image
from PyQt6.QtCore import QFileInfo, QSize
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QFileIconProvider

if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
ICONS_DIR = DATA_DIR / "icons"
COVERS_DIR = DATA_DIR / "covers"
APPS_FILE = DATA_DIR / "apps.json"

SUPPORTED_EXTENSIONS = {".exe", ".lnk", ".url", ".bat", ".cmd", ".msi"}
APP_EXTENSIONS = {".exe", ".lnk", ".url", ".msi"}


@dataclass
class AppItem:
    id: str
    name: str
    path: str
    category: str = "apps"  # "games" | "apps" | "files"
    favorite: bool = False
    args: str = ""
    icon_path: str = ""
    cover_path: str = ""
    accent_color: str = "#6366f1"
    launch_count: int = 0
    last_launched: float = 0.0

    @classmethod
    def from_dict(cls, data: dict) -> "AppItem":
        valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid_fields}
        return cls(**filtered)


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    COVERS_DIR.mkdir(parents=True, exist_ok=True)


def extract_dominant_color(image_path: str, fallback: str = "#6366f1") -> str:
    """Extract a pleasant vibrant accent color from an icon or cover image."""
    try:
        img = Image.open(image_path).convert("RGBA")
        img.thumbnail((48, 48))
        pixels = list(img.getdata())
        r_sum = g_sum = b_sum = weight_sum = 0.0
        for r, g, b, a in pixels:
            if a < 100:
                continue
            max_c = max(r, g, b)
            min_c = min(r, g, b)
            sat = (max_c - min_c) / 255.0
            lum = (max_c + min_c) / 510.0
            # Prefer colorful, mid-brightness pixels
            if lum < 0.12 or lum > 0.92:
                continue
            weight = 0.2 + sat * 2.5
            r_sum += r * weight
            g_sum += g * weight
            b_sum += b * weight
            weight_sum += weight

        if weight_sum <= 0:
            return fallback

        r = int(min(255, max(40, r_sum / weight_sum)))
        g = int(min(255, max(40, g_sum / weight_sum)))
        b = int(min(255, max(40, b_sum / weight_sum)))
        return f"#{r:02x}{g:02x}{b:02x}"
    except Exception:
        return fallback


def _resolve_lnk_icon_source(lnk_path: str) -> str:
    """Resolve a .lnk shortcut's IconLocation or TargetPath so we extract the clean icon
    directly from the .exe/.ico WITHOUT the Windows shortcut arrow overlay."""
    try:
        # Use PowerShell WScript.Shell to read IconLocation & TargetPath reliably
        escaped = lnk_path.replace("'", "''")
        ps = (
            f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{escaped}');"
            "Write-Output $s.IconLocation; Write-Output $s.TargetPath"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
        for raw in lines:
            # IconLocation looks like "C:\path\app.exe,0" or ",0"
            candidate = raw.split(",")[0].strip().strip('"')
            if candidate:
                expanded = os.path.expandvars(candidate)
                if Path(expanded).exists() and Path(expanded).is_file():
                    return expanded
    except Exception:
        pass
    return lnk_path


def _trim_and_save_square_png(img: Image.Image, out_path: Path, size: int = 256) -> None:
    """Trim transparent padding around an icon and fit cleanly into a square PNG."""
    rgba = img.convert("RGBA")
    bbox = rgba.getbbox()
    if bbox:
        rgba = rgba.crop(bbox)
    w, h = rgba.size
    if w <= 0 or h <= 0:
        return
    scale = min(size / w, size / h)
    nw, nh = max(1, int(round(w * scale))), max(1, int(round(h * scale)))
    resized = rgba.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.paste(resized, ((size - nw) // 2, (size - nh) // 2), resized)
    canvas.save(str(out_path), "PNG")


def extract_icon_for_file(file_path: str, item_id: str) -> Tuple[str, str]:
    """Extract a crisp, arrow-free HD icon PNG for an .exe, .ico, or .lnk file."""
    ensure_dirs()
    out_path = ICONS_DIR / f"{item_id}.png"
    try:
        source_path = file_path
        if Path(file_path).suffix.lower() == ".lnk":
            source_path = _resolve_lnk_icon_source(file_path)

        # If the icon source is directly an image/.ico file, load highest-res frame with Pillow
        src_p = Path(source_path)
        if src_p.is_file() and src_p.suffix.lower() in {".ico", ".png", ".jpg", ".jpeg", ".webp"}:
            try:
                img = Image.open(source_path)
                _trim_and_save_square_png(img, out_path, size=256)
                accent = extract_dominant_color(str(out_path))
                return str(out_path), accent
            except Exception:
                pass

        # Otherwise extract from the resolved .exe (no shortcut arrow!) via Qt's provider
        provider = QFileIconProvider()
        icon = provider.icon(QFileInfo(source_path))
        pixmap: QPixmap = icon.pixmap(QSize(256, 256))
        if not pixmap.isNull():
            tmp_path = ICONS_DIR / f"{item_id}_raw.png"
            pixmap.save(str(tmp_path), "PNG")
            try:
                img = Image.open(tmp_path)
                _trim_and_save_square_png(img, out_path, size=256)
            finally:
                if tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)
            accent = extract_dominant_color(str(out_path))
            return str(out_path), accent
    except Exception:
        pass
    return "", "#6366f1"


def guess_category(file_path: str, name: str) -> str:
    if "://" not in file_path:
        p = Path(file_path)
        if p.is_dir() or p.suffix.lower() not in APP_EXTENSIONS:
            return "files"

    lower = f"{file_path} {name}".lower()
    game_hints = (
        "steam",
        "epic games",
        "ubisoft",
        "riot games",
        "battle.net",
        "gog galaxy",
        "xboxgames",
        "games",
        "ea games",
        "origin",
        "rockstar",
        "minecraft",
        "roblox",
        "cyberpunk",
        "witcher",
        "dota",
        "cs2",
        "valorant",
        "genshin",
    )
    if any(hint in lower for hint in game_hints):
        return "games"
    return "apps"


def create_item_from_path(file_path: str, category: Optional[str] = None) -> AppItem:
    p = Path(file_path)
    item_id = uuid.uuid4().hex[:10]
    if p.is_dir():
        name = p.name
    elif p.suffix.lower() in APP_EXTENSIONS:
        name = p.stem
    else:
        name = p.name
    icon_path, accent = extract_icon_for_file(str(p), item_id)
    cat = category or guess_category(str(p), name)
    return AppItem(
        id=item_id,
        name=name,
        path=str(p),
        category=cat,
        icon_path=icon_path,
        accent_color=accent,
    )


class AppStorage:
    def __init__(self) -> None:
        ensure_dirs()
        self.items: List[AppItem] = []
        self.load()

    def load(self) -> None:
        if not APPS_FILE.exists():
            self.items = []
            return
        try:
            raw = json.loads(APPS_FILE.read_text(encoding="utf-8"))
            self.items = [AppItem.from_dict(entry) for entry in raw]
        except Exception:
            self.items = []

    def save(self) -> None:
        ensure_dirs()
        data = [asdict(item) for item in self.items]
        APPS_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def add(self, item: AppItem) -> None:
        self.items.append(item)
        self.save()

    def update(self, updated: AppItem) -> None:
        for idx, item in enumerate(self.items):
            if item.id == updated.id:
                self.items[idx] = updated
                break
        self.save()

    def remove(self, item_id: str) -> None:
        self.items = [item for item in self.items if item.id != item_id]
        self.save()

    def launch(self, item: AppItem) -> Tuple[bool, str]:
        # Support URI schemes like steam://rungameid/730, com.epicgames.launcher://, etc.
        if "://" in item.path:
            try:
                os.startfile(item.path)
                item.launch_count += 1
                item.last_launched = time.time()
                self.save()
                return True, tr("launch.starting", name=item.name)
            except Exception as exc:
                return False, tr("launch.failed", exc=exc)

        target = Path(item.path)
        if not target.exists():
            return False, tr("launch.not_found", path=item.path)

        try:
            args_str = item.args.strip() or None
            work_dir = str(target if target.is_dir() else target.parent)
            res = ctypes.windll.shell32.ShellExecuteW(
                None,
                "open",
                str(target),
                args_str,
                work_dir,
                1,  # SW_SHOWNORMAL
            )
            if int(res) <= 32:
                if args_str:
                    subprocess.Popen(
                        [str(target)] + args_str.split(),
                        cwd=work_dir,
                        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
                    )
                else:
                    os.startfile(str(target))
            item.launch_count += 1
            item.last_launched = time.time()
            self.save()
            return True, tr("launch.starting", name=item.name)
        except Exception as exc:
            return False, tr("launch.failed", exc=exc)
