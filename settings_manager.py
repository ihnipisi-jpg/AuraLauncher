import json
from dataclasses import asdict, dataclass
from typing import Dict

from ai_assistant import GEMINI_MODELS
from i18n import GOOGLE_TRANSLATE_LANGUAGES, SUPPORTED_UI_LANGUAGES
from launcher_styles import DEFAULT_STYLE_ID, LAUNCHER_STYLES
from storage import DATA_DIR, ensure_dirs
from themes import THEMES

SETTINGS_FILE = DATA_DIR / "settings.json"

TRANSLATE_LANGUAGES: Dict[str, str] = GOOGLE_TRANSLATE_LANGUAGES


@dataclass
class AuraSettings:
    ui_language: str = "en"  # "en" | "ru"
    default_tab: str = "favorites"  # "favorites" | "all" | "games" | "apps" | "files"
    close_on_focus_loss: bool = True
    show_tray_notifications: bool = True
    glass_opacity: int = 50  # 20..100 (%)
    translate_target_lang: str = "en"
    clipboard_max_items: int = 15
    ai_enabled: bool = True
    ai_api_key: str = ""
    ai_model: str = "gemini-3.5-flash-lite"
    theme: str = "violet"
    ui_style: str = DEFAULT_STYLE_ID
    hotkey_toggle: str = "Alt+Space"
    hotkey_translate: str = "Alt+Shift+T"
    hotkey_live_translate: str = "Alt+T"
    hotkey_clipboard: str = "Alt+V"

    @classmethod
    def from_dict(cls, data: dict) -> "AuraSettings":
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid}
        obj = cls(**filtered)
        if obj.ui_language not in SUPPORTED_UI_LANGUAGES:
            obj.ui_language = "en"
        if obj.default_tab not in {"favorites", "all", "games", "apps", "files"}:
            obj.default_tab = "favorites"
        if obj.translate_target_lang not in TRANSLATE_LANGUAGES:
            obj.translate_target_lang = "en"
        if obj.ai_model not in GEMINI_MODELS:
            obj.ai_model = "gemini-3.5-flash-lite"
        if obj.theme not in THEMES:
            obj.theme = "violet"
        if obj.ui_style not in LAUNCHER_STYLES:
            obj.ui_style = DEFAULT_STYLE_ID
        obj.glass_opacity = max(20, min(100, int(obj.glass_opacity)))
        obj.clipboard_max_items = max(5, min(50, int(obj.clipboard_max_items)))
        obj.close_on_focus_loss = bool(obj.close_on_focus_loss)
        obj.show_tray_notifications = bool(obj.show_tray_notifications)
        obj.ai_enabled = bool(obj.ai_enabled)
        obj.ai_api_key = str(obj.ai_api_key or "").strip()
        obj.hotkey_toggle = str(obj.hotkey_toggle or "Alt+Space").strip() or "Alt+Space"
        obj.hotkey_translate = str(obj.hotkey_translate or "Alt+Shift+T").strip() or "Alt+Shift+T"
        obj.hotkey_live_translate = str(obj.hotkey_live_translate or "Alt+T").strip() or "Alt+T"
        obj.hotkey_clipboard = str(obj.hotkey_clipboard or "Alt+V").strip() or "Alt+V"
        return obj


def load_settings() -> AuraSettings:
    ensure_dirs()
    if not SETTINGS_FILE.exists():
        return AuraSettings()
    try:
        raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return AuraSettings.from_dict(raw)
    except Exception:
        pass
    return AuraSettings()


def save_settings(settings: AuraSettings) -> None:
    ensure_dirs()
    SETTINGS_FILE.write_text(
        json.dumps(asdict(settings), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
