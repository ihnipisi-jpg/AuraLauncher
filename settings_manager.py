import json
from dataclasses import asdict, dataclass, field
from typing import Dict, List

from ai_assistant import GEMINI_MODELS
from i18n import GOOGLE_TRANSLATE_LANGUAGES, SUPPORTED_UI_LANGUAGES
from launcher_styles import (
    DEFAULT_STYLE_ID,
    LAUNCHER_STYLES,
    CustomStylePreset,
    CustomizationConfig,
    is_custom_style,
    set_active_customization,
    set_custom_styles,
)
from storage import DATA_DIR, ensure_dirs
from themes import THEMES, is_custom_theme, set_custom_themes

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
    # --- v0.9.8 Deep Customization Persistence ---
    customization: dict = field(default_factory=dict)
    custom_styles: List[dict] = field(default_factory=list)
    custom_themes: List[dict] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict) -> "AuraSettings":
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid}
        has_custom_key = "customization" in data and isinstance(data.get("customization"), dict)
        obj = cls(**filtered)
        if obj.ui_language not in SUPPORTED_UI_LANGUAGES:
            obj.ui_language = "en"
        if obj.default_tab not in {"favorites", "all", "games", "apps", "files"}:
            obj.default_tab = "favorites"
        if obj.translate_target_lang not in TRANSLATE_LANGUAGES:
            obj.translate_target_lang = "en"
        if obj.ai_model not in GEMINI_MODELS:
            obj.ai_model = "gemini-3.5-flash-lite"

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

        # 1. Sanitize & register custom color themes BEFORE validating obj.theme
        clean_themes: List[dict] = []
        if isinstance(obj.custom_themes, list):
            seen_t = set()
            for item in obj.custom_themes:
                if isinstance(item, dict):
                    tid = str(item.get("id") or "").strip()
                    name = str(item.get("name") or "").strip()
                    if tid and name and tid not in THEMES and tid not in seen_t:
                        seen_t.add(tid)
                        clean_themes.append(dict(item))
        obj.custom_themes = clean_themes
        set_custom_themes(obj.custom_themes)
        if obj.theme not in THEMES and not is_custom_theme(obj.theme):
            obj.theme = "violet"

        # 2. Sanitize & register custom styles BEFORE validating obj.ui_style
        clean_styles: List[dict] = []
        if isinstance(obj.custom_styles, list):
            seen_s = set()
            for item in obj.custom_styles:
                preset = CustomStylePreset.from_dict(item)
                if preset is not None and preset.id not in seen_s:
                    seen_s.add(preset.id)
                    clean_styles.append(preset.to_dict())
        obj.custom_styles = clean_styles
        set_custom_styles(obj.custom_styles)
        if obj.ui_style not in LAUNCHER_STYLES and not is_custom_style(obj.ui_style):
            obj.ui_style = DEFAULT_STYLE_ID

        # 3. Sanitize customization config & sync window_opacity <-> glass_opacity
        raw_cust = dict(obj.customization) if isinstance(obj.customization, dict) else {}
        if not has_custom_key or "window_opacity" not in raw_cust:
            raw_cust["window_opacity"] = obj.glass_opacity
        cust_cfg = CustomizationConfig.from_dict(raw_cust)
        obj.customization = cust_cfg.to_dict()
        obj.glass_opacity = max(20, min(100, cust_cfg.window_opacity))
        set_active_customization(cust_cfg)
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
