from __future__ import annotations

import colorsys
from dataclasses import asdict, dataclass, field
import re
from typing import Dict, List, Optional, Tuple

from themes import ThemeSpec


DEFAULT_STYLE_ID = "glass"

_RGBA_RE = re.compile(
    r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([0-9]*\.?[0-9]+)\s*)?\)",
    re.IGNORECASE,
)

COLOR_GRADING_PRESETS: Dict[str, Dict[str, int]] = {
    "neutral": {
        "grade_brightness": 0,
        "grade_contrast": 0,
        "grade_saturation": 0,
        "grade_hue": 0,
        "grade_temperature": 0,
        "grade_tint": 0,
        "grade_gamma": 100,
    },
    "cinematic_warm": {
        "grade_brightness": -2,
        "grade_contrast": 14,
        "grade_saturation": -10,
        "grade_hue": 0,
        "grade_temperature": 22,
        "grade_tint": 4,
        "grade_gamma": 96,
    },
    "arctic_cool": {
        "grade_brightness": 4,
        "grade_contrast": 10,
        "grade_saturation": -14,
        "grade_hue": -6,
        "grade_temperature": -26,
        "grade_tint": -4,
        "grade_gamma": 104,
    },
    "cyber_vivid": {
        "grade_brightness": 2,
        "grade_contrast": 20,
        "grade_saturation": 42,
        "grade_hue": 14,
        "grade_temperature": -8,
        "grade_tint": 14,
        "grade_gamma": 98,
    },
    "noir_bw": {
        "grade_brightness": 0,
        "grade_contrast": 26,
        "grade_saturation": -100,
        "grade_hue": 0,
        "grade_temperature": 0,
        "grade_tint": 0,
        "grade_gamma": 95,
    },
    "soft_pastel": {
        "grade_brightness": 10,
        "grade_contrast": -14,
        "grade_saturation": -22,
        "grade_hue": 4,
        "grade_temperature": 8,
        "grade_tint": 8,
        "grade_gamma": 112,
    },
    "oled_punch": {
        "grade_brightness": -8,
        "grade_contrast": 28,
        "grade_saturation": 22,
        "grade_hue": 0,
        "grade_temperature": -4,
        "grade_tint": 0,
        "grade_gamma": 88,
    },
    "retro_sepia": {
        "grade_brightness": 2,
        "grade_contrast": 6,
        "grade_saturation": -48,
        "grade_hue": -12,
        "grade_temperature": 32,
        "grade_tint": -6,
        "grade_gamma": 102,
    },
}

CARD_LAYOUT_MODES = ("auto", "poster", "compact", "tactile", "minimal_icon", "banner")
ICON_SHAPES = ("rounded", "squircle", "circle", "square", "hexagon", "diamond")
ICON_FRAMES = ("none", "glass", "solid", "accent_ring", "shadow_only")
ICON_EFFECTS = ("original", "vibrant", "soft", "mono_gray", "accent_duotone")
BACKDROP_MODES = ("auto", "acrylic", "translucent", "solid", "gradient", "wallpaper")
BG_PATTERNS = ("auto", "none", "dots", "grid", "diagonal", "scanlines", "hex")
BG_IMAGE_FITS = ("cover", "contain", "tile")
FONT_WEIGHTS = ("light", "normal", "medium", "semibold", "bold")
INSTANT_OPEN_MODES = ("auto", "on", "off")
WINDOW_POSITIONS = ("center", "top", "bottom")

_CARD_LAYOUT_DEFAULT_SIZES: Dict[str, Tuple[int, int, int, int]] = {
    "poster": (192, 232, 18, 18),
    "compact": (242, 70, 12, 10),
    "tactile": (186, 198, 16, 16),
    "minimal_icon": (138, 152, 14, 14),
    "banner": (280, 126, 14, 14),
}


def _clamp_int(val, lo: int, hi: int, default: int) -> int:
    try:
        return max(lo, min(hi, int(round(float(val)))))
    except (TypeError, ValueError):
        return default


def _clamp_float(val, lo: float, hi: float, default: float) -> float:
    try:
        return max(lo, min(hi, float(val)))
    except (TypeError, ValueError):
        return default


def _norm_hex_or_empty(val) -> str:
    s = str(val or "").strip()
    if not s:
        return ""
    s2 = s.lstrip("#")
    if len(s2) == 3 and all(ch in "0123456789abcdefABCDEF" for ch in s2):
        s2 = "".join(ch * 2 for ch in s2)
    if len(s2) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in s2):
        return f"#{s2.lower()}"
    return ""


@dataclass
class CustomizationConfig:
    # --- Custom Colors ---
    color_window_bg: str = ""
    color_window_bg_bot: str = ""
    color_surface: str = ""
    color_accent: str = ""
    color_accent2: str = ""
    color_border: str = ""
    color_text: str = ""
    color_text_muted: str = ""
    auto_contrast: bool = True

    # --- Color Grading ---
    grade_brightness: int = 0  # -50..50
    grade_contrast: int = 0  # -50..50
    grade_saturation: int = 0  # -100..100
    grade_hue: int = 0  # -180..180
    grade_temperature: int = 0  # -50..50
    grade_tint: int = 0  # -50..50
    grade_gamma: int = 100  # 60..160
    grade_apply_to_media: bool = False

    # --- Typography ---
    font_family: str = "Segoe UI"
    font_scale: int = 100  # 80..135 (%)
    font_weight: str = "semibold"  # light|normal|medium|semibold|bold
    letter_spacing: int = 0  # -10..40 (tenths of px)
    uppercase_titles: bool = False
    mono_meta: bool = False

    # --- Icons & Cards ---
    card_layout_mode: str = "auto"
    icon_shape: str = "rounded"
    icon_scale: int = 100  # 65..135
    icon_corner_radius: int = 20  # 0..50 (%)
    icon_frame: str = "glass"
    icon_effect: str = "original"
    show_cover_art: bool = True
    show_blurred_backdrop: bool = True
    card_show_title: bool = True
    card_show_subtitle: bool = True
    card_show_launch_count: bool = True
    card_show_running_badge: bool = True
    card_show_play_button: bool = True
    card_show_favorite_star: bool = True

    # --- Backdrop & Geometry ---
    backdrop_mode: str = "auto"
    window_opacity: int = 50  # 15..100
    bg_gradient_angle: int = 135  # 0..360
    bg_pattern: str = "auto"
    bg_pattern_opacity: int = 35  # 0..100
    bg_pattern_spacing: int = 18  # 10..40
    bg_image_path: str = ""
    bg_image_opacity: int = 55  # 10..100
    bg_image_blur: int = 6  # 0..30
    bg_image_dim: int = 35  # 0..85
    bg_image_fit: str = "cover"
    window_radius: int = -1  # -1=auto, 0..32
    card_radius: int = -1  # -1=auto, 0..32
    control_radius: int = -1  # -1=auto, 0..20
    border_width: float = -1.0  # -1=auto, 0.0..3.5
    border_opacity: int = 100  # 0..100
    card_width: int = 0  # 0=auto, 120..340
    card_height: int = 0  # 0=auto, 56..300
    grid_h_spacing: int = -1  # -1=auto, 4..36
    grid_v_spacing: int = -1  # -1=auto, 4..36
    window_padding: int = 24  # 10..44
    window_width: int = 1100  # 760..1680
    window_height: int = 720  # 520..1050
    window_position: str = "center"

    # --- Motion & Chrome ---
    instant_open: str = "auto"
    anim_speed: int = 100  # 40..220 (%)
    enable_stagger: bool = True
    enable_3d_tilt: bool = True
    tilt_intensity: int = 100  # 0..180
    enable_card_glare: bool = True
    enable_spotlight_border: bool = True
    enable_ambient_glow: bool = True
    ambient_glow_intensity: int = 100  # 0..180
    enable_bg_blobs: bool = True
    enable_search_glow: bool = True
    hover_lift: int = 100  # 0..180
    show_logo: bool = True
    show_style_button: bool = True
    show_lang_button: bool = True
    show_theme_button: bool = True
    show_sys_widget: bool = True
    show_clock: bool = True
    show_kb_layout: bool = True
    show_power_btn: bool = True
    show_filter_tabs: bool = True
    show_count_label: bool = True

    @classmethod
    def from_dict(cls, data: Optional[dict]) -> "CustomizationConfig":
        if not isinstance(data, dict):
            return cls()
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        filtered = {k: v for k, v in data.items() if k in valid}
        obj = cls(**filtered)

        obj.color_window_bg = _norm_hex_or_empty(obj.color_window_bg)
        obj.color_window_bg_bot = _norm_hex_or_empty(obj.color_window_bg_bot)
        obj.color_surface = _norm_hex_or_empty(obj.color_surface)
        obj.color_accent = _norm_hex_or_empty(obj.color_accent)
        obj.color_accent2 = _norm_hex_or_empty(obj.color_accent2)
        obj.color_border = _norm_hex_or_empty(obj.color_border)
        obj.color_text = _norm_hex_or_empty(obj.color_text)
        obj.color_text_muted = _norm_hex_or_empty(obj.color_text_muted)
        obj.auto_contrast = bool(obj.auto_contrast)

        obj.grade_brightness = _clamp_int(obj.grade_brightness, -50, 50, 0)
        obj.grade_contrast = _clamp_int(obj.grade_contrast, -50, 50, 0)
        obj.grade_saturation = _clamp_int(obj.grade_saturation, -100, 100, 0)
        obj.grade_hue = _clamp_int(obj.grade_hue, -180, 180, 0)
        obj.grade_temperature = _clamp_int(obj.grade_temperature, -50, 50, 0)
        obj.grade_tint = _clamp_int(obj.grade_tint, -50, 50, 0)
        obj.grade_gamma = _clamp_int(obj.grade_gamma, 60, 160, 100)
        obj.grade_apply_to_media = bool(obj.grade_apply_to_media)

        fam = str(obj.font_family or "Segoe UI").strip()
        obj.font_family = fam if fam else "Segoe UI"
        obj.font_scale = _clamp_int(obj.font_scale, 80, 135, 100)
        if obj.font_weight not in FONT_WEIGHTS:
            obj.font_weight = "semibold"
        obj.letter_spacing = _clamp_int(obj.letter_spacing, -10, 40, 0)
        obj.uppercase_titles = bool(obj.uppercase_titles)
        obj.mono_meta = bool(obj.mono_meta)

        if obj.card_layout_mode not in CARD_LAYOUT_MODES:
            obj.card_layout_mode = "auto"
        if obj.icon_shape not in ICON_SHAPES:
            obj.icon_shape = "rounded"
        obj.icon_scale = _clamp_int(obj.icon_scale, 65, 135, 100)
        obj.icon_corner_radius = _clamp_int(obj.icon_corner_radius, 0, 50, 20)
        if obj.icon_frame not in ICON_FRAMES:
            obj.icon_frame = "glass"
        if obj.icon_effect not in ICON_EFFECTS:
            obj.icon_effect = "original"
        obj.show_cover_art = bool(obj.show_cover_art)
        obj.show_blurred_backdrop = bool(obj.show_blurred_backdrop)
        obj.card_show_title = bool(obj.card_show_title)
        obj.card_show_subtitle = bool(obj.card_show_subtitle)
        obj.card_show_launch_count = bool(obj.card_show_launch_count)
        obj.card_show_running_badge = bool(obj.card_show_running_badge)
        obj.card_show_play_button = bool(obj.card_show_play_button)
        obj.card_show_favorite_star = bool(obj.card_show_favorite_star)

        if obj.backdrop_mode not in BACKDROP_MODES:
            obj.backdrop_mode = "auto"
        obj.window_opacity = _clamp_int(obj.window_opacity, 15, 100, 50)
        obj.bg_gradient_angle = _clamp_int(obj.bg_gradient_angle, 0, 360, 135)
        if obj.bg_pattern not in BG_PATTERNS:
            obj.bg_pattern = "auto"
        obj.bg_pattern_opacity = _clamp_int(obj.bg_pattern_opacity, 0, 100, 35)
        obj.bg_pattern_spacing = _clamp_int(obj.bg_pattern_spacing, 10, 40, 18)
        obj.bg_image_path = str(obj.bg_image_path or "").strip()
        obj.bg_image_opacity = _clamp_int(obj.bg_image_opacity, 10, 100, 55)
        obj.bg_image_blur = _clamp_int(obj.bg_image_blur, 0, 30, 6)
        obj.bg_image_dim = _clamp_int(obj.bg_image_dim, 0, 85, 35)
        if obj.bg_image_fit not in BG_IMAGE_FITS:
            obj.bg_image_fit = "cover"

        wr = _clamp_int(obj.window_radius, -1, 32, -1)
        obj.window_radius = -1 if wr < 0 else wr
        cr = _clamp_int(obj.card_radius, -1, 32, -1)
        obj.card_radius = -1 if cr < 0 else cr
        ctr = _clamp_int(obj.control_radius, -1, 20, -1)
        obj.control_radius = -1 if ctr < 0 else ctr
        bw = _clamp_float(obj.border_width, -1.0, 3.5, -1.0)
        obj.border_width = -1.0 if bw < 0.0 else round(bw, 2)
        obj.border_opacity = _clamp_int(obj.border_opacity, 0, 100, 100)

        cw = _clamp_int(obj.card_width, 0, 340, 0)
        obj.card_width = 0 if cw == 0 else max(120, cw)
        ch = _clamp_int(obj.card_height, 0, 300, 0)
        obj.card_height = 0 if ch == 0 else max(56, ch)
        gh = _clamp_int(obj.grid_h_spacing, -1, 36, -1)
        obj.grid_h_spacing = -1 if gh < 0 else max(4, gh)
        gv = _clamp_int(obj.grid_v_spacing, -1, 36, -1)
        obj.grid_v_spacing = -1 if gv < 0 else max(4, gv)
        obj.window_padding = _clamp_int(obj.window_padding, 10, 44, 24)
        obj.window_width = _clamp_int(obj.window_width, 760, 1680, 1100)
        obj.window_height = _clamp_int(obj.window_height, 520, 1050, 720)
        if obj.window_position not in WINDOW_POSITIONS:
            obj.window_position = "center"

        if obj.instant_open not in INSTANT_OPEN_MODES:
            obj.instant_open = "auto"
        obj.anim_speed = _clamp_int(obj.anim_speed, 40, 220, 100)
        obj.enable_stagger = bool(obj.enable_stagger)
        obj.enable_3d_tilt = bool(obj.enable_3d_tilt)
        obj.tilt_intensity = _clamp_int(obj.tilt_intensity, 0, 180, 100)
        obj.enable_card_glare = bool(obj.enable_card_glare)
        obj.enable_spotlight_border = bool(obj.enable_spotlight_border)
        obj.enable_ambient_glow = bool(obj.enable_ambient_glow)
        obj.ambient_glow_intensity = _clamp_int(obj.ambient_glow_intensity, 0, 180, 100)
        obj.enable_bg_blobs = bool(obj.enable_bg_blobs)
        obj.enable_search_glow = bool(obj.enable_search_glow)
        obj.hover_lift = _clamp_int(obj.hover_lift, 0, 180, 100)
        obj.show_logo = bool(obj.show_logo)
        obj.show_style_button = bool(obj.show_style_button)
        obj.show_lang_button = bool(obj.show_lang_button)
        obj.show_theme_button = bool(obj.show_theme_button)
        obj.show_sys_widget = bool(obj.show_sys_widget)
        obj.show_clock = bool(obj.show_clock)
        obj.show_kb_layout = bool(obj.show_kb_layout)
        obj.show_power_btn = bool(obj.show_power_btn)
        obj.show_filter_tabs = bool(obj.show_filter_tabs)
        obj.show_count_label = bool(obj.show_count_label)
        return obj

    def to_dict(self) -> dict:
        return asdict(self)

    def clone(self) -> "CustomizationConfig":
        return CustomizationConfig.from_dict(self.to_dict())

    def is_grading_neutral(self) -> bool:
        return (
            self.grade_brightness == 0
            and self.grade_contrast == 0
            and self.grade_saturation == 0
            and self.grade_hue == 0
            and self.grade_temperature == 0
            and self.grade_tint == 0
            and self.grade_gamma == 100
        )

    def grade_signature(self) -> tuple:
        return (
            self.grade_brightness,
            self.grade_contrast,
            self.grade_saturation,
            self.grade_hue,
            self.grade_temperature,
            self.grade_tint,
            self.grade_gamma,
        )

    def typography_signature(self) -> tuple:
        return (
            self.font_family,
            self.font_scale,
            self.font_weight,
            self.letter_spacing,
            self.uppercase_titles,
            self.mono_meta,
        )

    def layout_signature(self) -> tuple:
        return (
            self.card_layout_mode,
            self.card_width,
            self.card_height,
            self.grid_h_spacing,
            self.grid_v_spacing,
            self.window_padding,
        )


@dataclass
class CustomStylePreset:
    id: str
    name: str
    badge: str = "Custom"
    description: str = ""
    base_style: str = "glass"
    theme_id: str = "keep"
    config: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict) -> Optional["CustomStylePreset"]:
        if not isinstance(data, dict):
            return None
        sid = str(data.get("id") or "").strip()
        name = str(data.get("name") or "").strip()
        if not sid or not name or sid in LAUNCHER_STYLES:
            return None
        base = str(data.get("base_style") or DEFAULT_STYLE_ID).strip()
        if base not in LAUNCHER_STYLES:
            base = DEFAULT_STYLE_ID
        badge = str(data.get("badge") or "Custom").strip() or "Custom"
        desc = str(data.get("description") or "").strip()
        theme_id = str(data.get("theme_id") or "keep").strip() or "keep"
        cfg = CustomizationConfig.from_dict(data.get("config") or {}).to_dict()
        return cls(
            id=sid,
            name=name,
            badge=badge,
            description=desc,
            base_style=base,
            theme_id=theme_id,
            config=cfg,
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "badge": self.badge,
            "description": self.description,
            "base_style": self.base_style,
            "theme_id": self.theme_id,
            "config": dict(self.config),
        }


@dataclass(frozen=True)
class LauncherStyleSpec:
    id: str
    uses_acrylic: bool
    card_w: int
    card_h: int
    grid_h_spacing: int
    grid_v_spacing: int
    window_radius: int
    dwm_corner_pref: int  # 1 = DONOTROUND, 2 = DWMWCP_ROUND, 3 = DWMWCP_ROUNDSMALL
    dwm_dark_mode: Optional[bool]  # None = follow active ThemeSpec
    instant_open: bool
    stagger_ms: int
    fast_stagger_ms: int
    accent_hex: str


@dataclass(frozen=True)
class StylePalette:
    style_id: str
    theme_id: str
    is_light: bool
    uses_acrylic: bool
    dwm_corner_pref: int
    dwm_dark_mode: bool

    window_bg: str
    window_bg_bot: str
    header_bg: str

    surface_bg: str
    surface_hover: str
    surface_selected: str
    recessed_bg: str
    dot_color: str

    border: str
    border_hover: str
    divider: str
    ink_shadow: str

    border_width: float
    window_radius: int
    card_radius: int
    ctrl_radius: int

    text_primary: str
    text_muted: str
    text_on_accent: str

    accent: str
    accent_hover: str
    accent_soft: str
    accent2: str

    input_bg: str
    input_focus_bg: str
    input_border: str
    input_focus_border: str

    btn_bg: str
    btn_hover: str
    btn_active: str
    btn_border: str

    sb_bg: str
    sb_handle: str
    sb_hover: str
    sb_press: str

    # Extended v0.9.8 fields (defaulted for full backward compatibility)
    base_style_id: str = "glass"
    font_family: str = "Segoe UI Variable"
    font_scale: float = 1.0
    font_weight: int = 400
    letter_spacing: float = 0.0
    mono_meta: bool = False
    uppercase_titles: bool = False
    backdrop_mode: str = "acrylic"
    border_opacity: float = 1.0
    acrylic_tint_abgr: int = 0x461E1410


STYLES_LIST: List[LauncherStyleSpec] = [
    LauncherStyleSpec(
        id="glass",
        uses_acrylic=True,
        card_w=192,
        card_h=232,
        grid_h_spacing=18,
        grid_v_spacing=18,
        window_radius=8,
        dwm_corner_pref=2,
        dwm_dark_mode=None,
        instant_open=False,
        stagger_ms=22,
        fast_stagger_ms=14,
        accent_hex="#818cf8",
    ),
    LauncherStyleSpec(
        id="obsidian",
        uses_acrylic=False,
        card_w=242,
        card_h=70,
        grid_h_spacing=12,
        grid_v_spacing=10,
        window_radius=4,
        dwm_corner_pref=3,
        dwm_dark_mode=True,
        instant_open=True,
        stagger_ms=0,
        fast_stagger_ms=0,
        accent_hex="#fafafa",
    ),
    LauncherStyleSpec(
        id="tactile",
        uses_acrylic=False,
        card_w=186,
        card_h=198,
        grid_h_spacing=16,
        grid_v_spacing=16,
        window_radius=10,
        dwm_corner_pref=2,
        dwm_dark_mode=False,
        instant_open=False,
        stagger_ms=8,
        fast_stagger_ms=5,
        accent_hex="#ff4f17",
    ),
]

LAUNCHER_STYLES: Dict[str, LauncherStyleSpec] = {s.id: s for s in STYLES_LIST}

_TACTILE_ACCENTS: Dict[str, str] = {
    "violet": "#6366f1",
    "ocean": "#0284c7",
    "emerald": "#059669",
    "crimson": "#e11d48",
    "sunset": "#ff4f17",
    "sakura": "#db2777",
    "cyber": "#a21caf",
    "gold": "#ca8a04",
    "white": "#ff4f17",
    "black": "#ff4f17",
}

# --- Runtime active customization & custom style registry ---
_ACTIVE_CUSTOMIZATION: CustomizationConfig = CustomizationConfig()
_CUSTOM_STYLES_LIST: List[CustomStylePreset] = []
_CUSTOM_STYLES: Dict[str, CustomStylePreset] = {}


def get_active_customization() -> CustomizationConfig:
    return _ACTIVE_CUSTOMIZATION


def set_active_customization(cfg: CustomizationConfig) -> None:
    global _ACTIVE_CUSTOMIZATION
    _ACTIVE_CUSTOMIZATION = cfg.clone()


def set_custom_styles(items: List[dict]) -> None:
    global _CUSTOM_STYLES_LIST, _CUSTOM_STYLES
    new_list: List[CustomStylePreset] = []
    new_map: Dict[str, CustomStylePreset] = {}
    for raw in items or []:
        preset = CustomStylePreset.from_dict(raw)
        if preset is not None and preset.id not in new_map:
            new_list.append(preset)
            new_map[preset.id] = preset
    _CUSTOM_STYLES_LIST = new_list
    _CUSTOM_STYLES = new_map


def get_custom_styles() -> List[CustomStylePreset]:
    return list(_CUSTOM_STYLES_LIST)


def get_custom_style(style_id: str) -> Optional[CustomStylePreset]:
    return _CUSTOM_STYLES.get(style_id)


def is_custom_style(style_id: str) -> bool:
    return style_id in _CUSTOM_STYLES


def get_base_style_id(style_id: str) -> str:
    if style_id in LAUNCHER_STYLES:
        return style_id
    preset = _CUSTOM_STYLES.get(style_id)
    if preset is not None and preset.base_style in LAUNCHER_STYLES:
        return preset.base_style
    return DEFAULT_STYLE_ID


def get_style_display_name(style_id: str) -> str:
    preset = _CUSTOM_STYLES.get(style_id)
    if preset is not None:
        return preset.name
    from i18n import tr

    base_id = get_base_style_id(style_id)
    return tr(f"style.{base_id}.name")


def resolve_card_layout_mode(style_id: str, custom: Optional[CustomizationConfig] = None) -> str:
    cfg = custom if custom is not None else _ACTIVE_CUSTOMIZATION
    if cfg.card_layout_mode in ("poster", "compact", "tactile", "minimal_icon", "banner"):
        return cfg.card_layout_mode
    base = get_base_style_id(style_id)
    if base == "obsidian":
        return "compact"
    if base == "tactile":
        return "tactile"
    return "poster"


# --- Pure-Python Color Utilities & Grading Engine ---
def _hex_to_rgb(value: str, fallback: Tuple[int, int, int] = (129, 140, 248)) -> Tuple[int, int, int]:
    s = (value or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return fallback


def _rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    r = max(0, min(255, int(round(rgb[0]))))
    g = max(0, min(255, int(round(rgb[1]))))
    b = max(0, min(255, int(round(rgb[2]))))
    return f"#{r:02x}{g:02x}{b:02x}"


def _mix(c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float) -> Tuple[int, int, int]:
    t = max(0.0, min(1.0, float(t)))
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
    )


def _luminance(rgb: Tuple[int, int, int]) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def _contrast_text(hex_color: str) -> str:
    return "#09090b" if _luminance(_hex_to_rgb(hex_color)) > 158 else "#ffffff"


def _rgba_css(rgb: Tuple[int, int, int], alpha: float) -> str:
    a = max(0.0, min(1.0, float(alpha)))
    return f"rgba({int(rgb[0])}, {int(rgb[1])}, {int(rgb[2])}, {a:.3f})"


def compute_acrylic_tint_abgr(rgb: Tuple[int, int, int], opacity_pct: int, is_light: bool) -> int:
    op = max(15, min(100, int(opacity_pct)))
    if is_light:
        alpha = int(round(48 + op * 1.45))
    else:
        alpha = int(round(20 + op * 1.15))
    alpha = max(12, min(220, alpha))
    r = max(0, min(255, int(rgb[0])))
    g = max(0, min(255, int(rgb[1])))
    b = max(0, min(255, int(rgb[2])))
    return (alpha << 24) | (b << 16) | (g << 8) | r


def apply_color_grading_rgb(
    rgb: Tuple[int, int, int],
    cfg: CustomizationConfig,
) -> Tuple[int, int, int]:
    """Apply temperature, tint, brightness, contrast, gamma, hue shift and saturation to an RGB triple."""
    if cfg.is_grading_neutral():
        return (int(rgb[0]), int(rgb[1]), int(rgb[2]))

    r = max(0.0, min(1.0, float(rgb[0]) / 255.0))
    g = max(0.0, min(1.0, float(rgb[1]) / 255.0))
    b = max(0.0, min(1.0, float(rgb[2]) / 255.0))

    # Temperature (warm orange <-> cool blue) & Tint (magenta <-> green)
    if cfg.grade_temperature != 0:
        t = cfg.grade_temperature / 100.0
        r += t * 0.24
        g += t * 0.04
        b -= t * 0.24
    if cfg.grade_tint != 0:
        tn = cfg.grade_tint / 100.0
        r += tn * 0.14
        g -= tn * 0.18
        b += tn * 0.14

    # Brightness
    if cfg.grade_brightness != 0:
        br = cfg.grade_brightness / 100.0
        r += br * 0.55
        g += br * 0.55
        b += br * 0.55

    # Contrast around midpoint 0.5
    if cfg.grade_contrast != 0:
        c = cfg.grade_contrast / 50.0
        factor = (1.0 + c) if c >= 0 else max(0.2, 1.0 + c * 0.8)
        r = (r - 0.5) * factor + 0.5
        g = (g - 0.5) * factor + 0.5
        b = (b - 0.5) * factor + 0.5

    r = max(0.0, min(1.0, r))
    g = max(0.0, min(1.0, g))
    b = max(0.0, min(1.0, b))

    # Gamma (60..160 -> 0.60..1.60; higher gamma brightens midtones)
    if cfg.grade_gamma != 100:
        inv_gamma = 100.0 / max(60.0, float(cfg.grade_gamma))
        r = r ** inv_gamma
        g = g ** inv_gamma
        b = b ** inv_gamma

    # Hue shift & Saturation in HLS space
    if cfg.grade_hue != 0 or cfg.grade_saturation != 0:
        h, l, s = colorsys.rgb_to_hls(r, g, b)
        if cfg.grade_hue != 0:
            h = (h + cfg.grade_hue / 360.0) % 1.0
        if cfg.grade_saturation != 0:
            sat_factor = max(0.0, 1.0 + cfg.grade_saturation / 100.0)
            s = max(0.0, min(1.0, s * sat_factor))
        r, g, b = colorsys.hls_to_rgb(h, l, s)

    return (
        max(0, min(255, int(round(r * 255.0)))),
        max(0, min(255, int(round(g * 255.0)))),
        max(0, min(255, int(round(b * 255.0)))),
    )


def apply_color_grading_css(color_str: str, cfg: CustomizationConfig) -> str:
    """Apply color grading to any #rgb/#rrggbb or rgb()/rgba() CSS color string while preserving alpha."""
    if not color_str or cfg.is_grading_neutral():
        return color_str
    s = color_str.strip()
    m = _RGBA_RE.fullmatch(s)
    if m:
        r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
        nr, ng, nb = apply_color_grading_rgb((r, g, b), cfg)
        a_str = m.group(4)
        if a_str is None:
            return f"rgb({nr}, {ng}, {nb})"
        return f"rgba({nr}, {ng}, {nb}, {a_str})"
    if s.startswith("#"):
        rgb = _hex_to_rgb(s, fallback=(-1, -1, -1))
        if rgb[0] >= 0:
            return _rgb_to_hex(apply_color_grading_rgb(rgb, cfg))
    return color_str


def generate_harmonious_palette(accent_hex: str, is_light: bool = False) -> Dict[str, str]:
    """Generate a cohesive 8-color customization palette from a single accent color."""
    ar, ag, ab = _hex_to_rgb(accent_hex, (129, 140, 248))
    h, _l, s = colorsys.rgb_to_hls(ar / 255.0, ag / 255.0, ab / 255.0)
    sat = max(0.32, min(0.95, s))
    h2 = (h + 0.11) % 1.0  # analogous secondary accent
    r2, g2, b2 = colorsys.hls_to_rgb(h2, 0.62 if not is_light else 0.46, sat)
    acc2 = _rgb_to_hex((int(r2 * 255), int(g2 * 255), int(b2 * 255)))
    acc_norm = _rgb_to_hex((ar, ag, ab))

    if is_light:
        bg_t = colorsys.hls_to_rgb(h, 0.96, min(0.35, sat * 0.45))
        bg_b = colorsys.hls_to_rgb(h, 0.91, min(0.32, sat * 0.45))
        surf = colorsys.hls_to_rgb(h, 0.99, min(0.18, sat * 0.25))
        bd = colorsys.hls_to_rgb(h, 0.80, min(0.32, sat * 0.42))
        txt_m = colorsys.hls_to_rgb(h, 0.38, min(0.22, sat * 0.35))
        return {
            "color_window_bg": _rgb_to_hex((bg_t[0] * 255, bg_t[1] * 255, bg_t[2] * 255)),
            "color_window_bg_bot": _rgb_to_hex((bg_b[0] * 255, bg_b[1] * 255, bg_b[2] * 255)),
            "color_surface": _rgb_to_hex((surf[0] * 255, surf[1] * 255, surf[2] * 255)),
            "color_accent": acc_norm,
            "color_accent2": acc2,
            "color_border": _rgb_to_hex((bd[0] * 255, bd[1] * 255, bd[2] * 255)),
            "color_text": "#0f172a",
            "color_text_muted": _rgb_to_hex((txt_m[0] * 255, txt_m[1] * 255, txt_m[2] * 255)),
        }

    bg_t = colorsys.hls_to_rgb(h, 0.11, min(0.42, sat * 0.55))
    bg_b = colorsys.hls_to_rgb(h, 0.065, min(0.45, sat * 0.60))
    surf = colorsys.hls_to_rgb(h, 0.155, min(0.36, sat * 0.48))
    bd = colorsys.hls_to_rgb(h, 0.30, min(0.38, sat * 0.50))
    txt_m = colorsys.hls_to_rgb(h, 0.72, min(0.20, sat * 0.28))
    return {
        "color_window_bg": _rgb_to_hex((bg_t[0] * 255, bg_t[1] * 255, bg_t[2] * 255)),
        "color_window_bg_bot": _rgb_to_hex((bg_b[0] * 255, bg_b[1] * 255, bg_b[2] * 255)),
        "color_surface": _rgb_to_hex((surf[0] * 255, surf[1] * 255, surf[2] * 255)),
        "color_accent": acc_norm,
        "color_accent2": acc2,
        "color_border": _rgb_to_hex((bd[0] * 255, bd[1] * 255, bd[2] * 255)),
        "color_text": "#f8fafc",
        "color_text_muted": _rgb_to_hex((txt_m[0] * 255, txt_m[1] * 255, txt_m[2] * 255)),
    }


# --- Pure-Python Typography Helpers ---
def get_ui_font_css(custom: Optional[CustomizationConfig] = None, mono: bool = False) -> str:
    cfg = custom if custom is not None else _ACTIVE_CUSTOMIZATION
    if mono:
        return '"Cascadia Mono", "Consolas", "Courier New", monospace'
    fam = (cfg.font_family or "Segoe UI").replace('"', "").strip()
    if not fam or fam == "Segoe UI":
        return '"Segoe UI", "Segoe UI Variable", "Segoe UI Emoji"'
    return f'"{fam}", "Segoe UI", "Segoe UI Variable", "Segoe UI Emoji"'


def scale_font_pt(base_pt: float, custom: Optional[CustomizationConfig] = None) -> float:
    cfg = custom if custom is not None else _ACTIVE_CUSTOMIZATION
    return max(6.0, round(float(base_pt) * (cfg.font_scale / 100.0), 1))


def scale_font_px(base_px: float, custom: Optional[CustomizationConfig] = None) -> int:
    cfg = custom if custom is not None else _ACTIVE_CUSTOMIZATION
    return max(8, int(round(float(base_px) * (cfg.font_scale / 100.0))))


def get_font_weight_int(custom: Optional[CustomizationConfig] = None, role: str = "normal") -> int:
    cfg = custom if custom is not None else _ACTIVE_CUSTOMIZATION
    table = {
        "light": {"light": 300, "normal": 300, "medium": 400, "demibold": 500, "bold": 600},
        "normal": {"light": 300, "normal": 400, "medium": 500, "demibold": 600, "bold": 700},
        # Windows Qt6 maps weight 500 down to thin Regular (400), so medium/semibold promote to crisp 600
        "medium": {"light": 400, "normal": 600, "medium": 600, "demibold": 700, "bold": 700},
        "semibold": {"light": 400, "normal": 600, "medium": 600, "demibold": 700, "bold": 700},
        "bold": {"light": 600, "normal": 700, "medium": 700, "demibold": 800, "bold": 800},
    }
    row = table.get(cfg.font_weight, table["semibold"])
    return row.get(role, row["normal"])


def _resolve_dwm_corner_pref(window_radius: int) -> int:
    if window_radius <= 0:
        return 1  # DWMWCP_DONOTROUND
    if window_radius <= 6:
        return 3  # DWMWCP_ROUNDSMALL
    return 2  # DWMWCP_ROUND


def _resolve_effective_backdrop_mode(base_sid: str, cfg: CustomizationConfig) -> str:
    if cfg.backdrop_mode != "auto":
        return cfg.backdrop_mode
    return "acrylic" if base_sid == "glass" else "solid"


def get_launcher_style(style_id: str, custom: Optional[CustomizationConfig] = None) -> LauncherStyleSpec:
    cfg = custom if custom is not None else _ACTIVE_CUSTOMIZATION
    base_sid = get_base_style_id(style_id)
    base = LAUNCHER_STYLES[base_sid]

    layout_mode = resolve_card_layout_mode(style_id, cfg)
    lw, lh, lhg, lvg = _CARD_LAYOUT_DEFAULT_SIZES.get(
        layout_mode, (base.card_w, base.card_h, base.grid_h_spacing, base.grid_v_spacing)
    )
    card_w = cfg.card_width if cfg.card_width > 0 else lw
    card_h = cfg.card_height if cfg.card_height > 0 else lh
    gh = cfg.grid_h_spacing if cfg.grid_h_spacing >= 0 else lhg
    gv = cfg.grid_v_spacing if cfg.grid_v_spacing >= 0 else lvg

    win_r = cfg.window_radius if cfg.window_radius >= 0 else base.window_radius
    dwm_cp = _resolve_dwm_corner_pref(win_r)
    backdrop = _resolve_effective_backdrop_mode(base_sid, cfg)
    uses_acrylic = backdrop == "acrylic"

    if cfg.instant_open == "on":
        instant = True
    elif cfg.instant_open == "off":
        instant = False
    else:
        instant = base.instant_open

    if instant or not cfg.enable_stagger:
        stagger_ms = 0
        fast_stagger_ms = 0
    else:
        speed_scale = max(0.4, min(2.2, cfg.anim_speed / 100.0))
        base_s = base.stagger_ms if base.stagger_ms > 0 else 16
        base_fs = base.fast_stagger_ms if base.fast_stagger_ms > 0 else 10
        stagger_ms = max(2, int(round(base_s / speed_scale)))
        fast_stagger_ms = max(2, int(round(base_fs / speed_scale)))

    accent_hex = cfg.color_accent if cfg.color_accent else base.accent_hex

    return LauncherStyleSpec(
        id=base_sid,
        uses_acrylic=uses_acrylic,
        card_w=card_w,
        card_h=card_h,
        grid_h_spacing=gh,
        grid_v_spacing=gv,
        window_radius=win_r,
        dwm_corner_pref=dwm_cp,
        dwm_dark_mode=base.dwm_dark_mode,
        instant_open=instant,
        stagger_ms=stagger_ms,
        fast_stagger_ms=fast_stagger_ms,
        accent_hex=accent_hex,
    )


def resolve_effective_theme(theme: ThemeSpec, custom: Optional[CustomizationConfig] = None) -> ThemeSpec:
    """Apply custom color overrides and color grading to a ThemeSpec."""
    cfg = custom if custom is not None else _ACTIVE_CUSTOMIZATION
    has_override = any(
        (
            cfg.color_window_bg,
            cfg.color_window_bg_bot,
            cfg.color_accent,
            cfg.color_accent2,
            cfg.color_border,
            cfg.color_text,
            cfg.color_text_muted,
        )
    )
    if not has_override and cfg.is_grading_neutral() and cfg.window_opacity == 50:
        return theme

    bg_top = _hex_to_rgb(cfg.color_window_bg, theme.bg_top) if cfg.color_window_bg else theme.bg_top
    bg_bot = _hex_to_rgb(cfg.color_window_bg_bot, theme.bg_bot) if cfg.color_window_bg_bot else theme.bg_bot
    swatch_rgb = _hex_to_rgb(cfg.color_accent, _hex_to_rgb(theme.swatch)) if cfg.color_accent else _hex_to_rgb(theme.swatch)
    acc_rgb = _hex_to_rgb(cfg.color_accent, _hex_to_rgb(theme.accent)) if cfg.color_accent else _hex_to_rgb(theme.accent)
    sw2_rgb = _hex_to_rgb(cfg.color_accent2, _hex_to_rgb(theme.swatch2)) if cfg.color_accent2 else _hex_to_rgb(theme.swatch2)
    blob1 = _hex_to_rgb(cfg.color_accent, theme.blob1) if cfg.color_accent else theme.blob1
    blob2 = _hex_to_rgb(cfg.color_accent2, theme.blob2) if cfg.color_accent2 else theme.blob2

    bg_top = apply_color_grading_rgb(bg_top, cfg)
    bg_bot = apply_color_grading_rgb(bg_bot, cfg)
    swatch_rgb = apply_color_grading_rgb(swatch_rgb, cfg)
    acc_rgb = apply_color_grading_rgb(acc_rgb, cfg)
    sw2_rgb = apply_color_grading_rgb(sw2_rgb, cfg)
    blob1 = apply_color_grading_rgb(blob1, cfg)
    blob2 = apply_color_grading_rgb(blob2, cfg)

    is_light = (_luminance(bg_top) > 152.0) if cfg.auto_contrast else theme.is_light

    if cfg.color_border:
        bd_rgb = apply_color_grading_rgb(_hex_to_rgb(cfg.color_border, theme.border_rgba[:3]), cfg)
        bd_rgba = (bd_rgb[0], bd_rgb[1], bd_rgb[2], max(0, min(255, int(round(theme.border_rgba[3] * (cfg.border_opacity / 100.0))))))
    else:
        bd_rgb = apply_color_grading_rgb(theme.border_rgba[:3], cfg)
        bd_rgba = (bd_rgb[0], bd_rgb[1], bd_rgb[2], max(0, min(255, int(round(theme.border_rgba[3] * (cfg.border_opacity / 100.0))))))

    if cfg.color_text:
        text_primary = apply_color_grading_css(cfg.color_text, cfg)
    elif cfg.auto_contrast and is_light != theme.is_light:
        text_primary = "#0f172a" if is_light else "#f8fafc"
    else:
        text_primary = apply_color_grading_css(theme.text_primary, cfg)

    if cfg.color_text_muted:
        text_muted = apply_color_grading_css(cfg.color_text_muted, cfg)
    elif cfg.auto_contrast and is_light != theme.is_light:
        text_muted = "rgba(51, 65, 85, 0.88)" if is_light else "rgba(226, 232, 240, 0.86)"
    else:
        text_muted = apply_color_grading_css(theme.text_muted, cfg)

    if is_light:
        input_bg = "rgba(255, 255, 255, 0.72)"
        input_focus_bg = "rgba(255, 255, 255, 0.92)"
        input_border = _rgba_css(bd_rgba[:3], 0.24)
        input_focus_border = _rgba_css(acc_rgb, 0.72)
    else:
        input_bg = _rgba_css(acc_rgb, 0.12)
        input_focus_bg = _rgba_css(acc_rgb, 0.20)
        input_border = _rgba_css(bd_rgba[:3], 0.28)
        input_focus_border = _rgba_css(acc_rgb, 0.70)

    tint_abgr = compute_acrylic_tint_abgr(bg_top, cfg.window_opacity, is_light)

    return ThemeSpec(
        id=theme.id,
        name=theme.name,
        swatch=_rgb_to_hex(swatch_rgb),
        swatch2=_rgb_to_hex(sw2_rgb),
        is_light=is_light,
        bg_top=bg_top,
        bg_bot=bg_bot,
        blob1=blob1,
        blob2=blob2,
        accent=_rgb_to_hex(acc_rgb),
        border_rgba=bd_rgba,
        text_primary=text_primary,
        text_muted=text_muted,
        input_bg=apply_color_grading_css(theme.input_bg if not has_override else input_bg, cfg),
        input_focus_bg=apply_color_grading_css(theme.input_focus_bg if not has_override else input_focus_bg, cfg),
        input_border=apply_color_grading_css(theme.input_border if not has_override else input_border, cfg),
        input_focus_border=apply_color_grading_css(theme.input_focus_border if not has_override else input_focus_border, cfg),
        acrylic_tint_abgr=tint_abgr,
    )


def _apply_custom_overrides_and_grading(
    pal: StylePalette,
    base_sid: str,
    cfg: CustomizationConfig,
) -> StylePalette:
    """Layer explicit custom color overrides, color grading, geometry, typography and backdrop onto a StylePalette."""
    window_bg = cfg.color_window_bg or pal.window_bg
    window_bg_bot = cfg.color_window_bg_bot or pal.window_bg_bot
    win_rgb = _hex_to_rgb(window_bg, (22, 26, 38))
    is_light = (_luminance(win_rgb) > 152.0) if (cfg.auto_contrast and cfg.color_window_bg) else pal.is_light

    header_bg = pal.header_bg
    if cfg.color_window_bg:
        if base_sid == "obsidian":
            header_bg = _rgb_to_hex(_mix(win_rgb, (255, 255, 255) if not is_light else (0, 0, 0), 0.04))
        elif base_sid == "tactile":
            header_bg = _rgb_to_hex(_mix(win_rgb, (255, 255, 255), 0.14 if is_light else 0.06))

    surface_bg = pal.surface_bg
    surface_hover = pal.surface_hover
    surface_selected = pal.surface_selected
    recessed_bg = pal.recessed_bg
    btn_bg = pal.btn_bg
    btn_hover = pal.btn_hover
    btn_active = pal.btn_active
    input_bg = pal.input_bg
    input_focus_bg = pal.input_focus_bg
    if cfg.color_surface:
        s_rgb = _hex_to_rgb(cfg.color_surface)
        surface_bg = _rgb_to_hex(s_rgb) if base_sid != "glass" else _rgba_css(s_rgb, 0.72 if is_light else 0.36)
        hov_rgb = _mix(s_rgb, (255, 255, 255) if not is_light else (0, 0, 0), 0.08)
        surface_hover = _rgb_to_hex(hov_rgb) if base_sid != "glass" else _rgba_css(hov_rgb, 0.86 if is_light else 0.48)
        btn_bg = surface_bg
        btn_hover = surface_hover
        recessed_bg = _rgb_to_hex(_mix(s_rgb, (0, 0, 0) if not is_light else (15, 23, 42), 0.16 if not is_light else 0.06))
        input_bg = surface_bg
        input_focus_bg = surface_hover

    accent = cfg.color_accent or pal.accent
    accent2 = cfg.color_accent2 or pal.accent2
    acc_rgb = _hex_to_rgb(accent)
    accent_hover = _rgb_to_hex(_mix(acc_rgb, (255, 255, 255) if not is_light else (0, 0, 0), 0.15)) if cfg.color_accent else pal.accent_hover
    accent_soft = _rgba_css(acc_rgb, 0.18 if is_light else 0.22) if cfg.color_accent else pal.accent_soft
    if cfg.color_accent:
        surface_selected = _rgb_to_hex(_mix(_hex_to_rgb(surface_bg, win_rgb), acc_rgb, 0.18)) if base_sid != "glass" else _rgba_css(acc_rgb, 0.22)
        btn_active = surface_selected

    border = cfg.color_border or pal.border
    border_hover = _rgb_to_hex(_mix(_hex_to_rgb(border), acc_rgb, 0.55)) if cfg.color_border else pal.border_hover
    divider = _rgba_css(_hex_to_rgb(border), 0.55) if cfg.color_border else pal.divider
    input_border = border if cfg.color_border else pal.input_border
    input_focus_border = accent if cfg.color_accent else pal.input_focus_border
    btn_border = border if cfg.color_border else pal.btn_border

    text_primary = cfg.color_text or pal.text_primary
    text_muted = cfg.color_text_muted or pal.text_muted
    if cfg.auto_contrast and cfg.color_window_bg and not cfg.color_text:
        text_primary = "#0f172a" if is_light else "#f8fafc"
    if cfg.auto_contrast and cfg.color_window_bg and not cfg.color_text_muted:
        text_muted = "#475569" if is_light else "#a1a1aa"

    # Apply color grading to EVERY color field
    if not cfg.is_grading_neutral():
        window_bg = apply_color_grading_css(window_bg, cfg)
        window_bg_bot = apply_color_grading_css(window_bg_bot, cfg)
        header_bg = apply_color_grading_css(header_bg, cfg)
        surface_bg = apply_color_grading_css(surface_bg, cfg)
        surface_hover = apply_color_grading_css(surface_hover, cfg)
        surface_selected = apply_color_grading_css(surface_selected, cfg)
        recessed_bg = apply_color_grading_css(recessed_bg, cfg)
        dot_color = apply_color_grading_css(pal.dot_color, cfg)
        border = apply_color_grading_css(border, cfg)
        border_hover = apply_color_grading_css(border_hover, cfg)
        divider = apply_color_grading_css(divider, cfg)
        ink_shadow = apply_color_grading_css(pal.ink_shadow, cfg)
        text_primary = apply_color_grading_css(text_primary, cfg)
        text_muted = apply_color_grading_css(text_muted, cfg)
        accent = apply_color_grading_css(accent, cfg)
        accent_hover = apply_color_grading_css(accent_hover, cfg)
        accent_soft = apply_color_grading_css(accent_soft, cfg)
        accent2 = apply_color_grading_css(accent2, cfg)
        input_bg = apply_color_grading_css(input_bg, cfg)
        input_focus_bg = apply_color_grading_css(input_focus_bg, cfg)
        input_border = apply_color_grading_css(input_border, cfg)
        input_focus_border = apply_color_grading_css(input_focus_border, cfg)
        btn_bg = apply_color_grading_css(btn_bg, cfg)
        btn_hover = apply_color_grading_css(btn_hover, cfg)
        btn_active = apply_color_grading_css(btn_active, cfg)
        btn_border = apply_color_grading_css(btn_border, cfg)
        sb_bg = apply_color_grading_css(pal.sb_bg, cfg)
        sb_handle = apply_color_grading_css(pal.sb_handle, cfg)
        sb_hover = apply_color_grading_css(pal.sb_hover, cfg)
        sb_press = apply_color_grading_css(pal.sb_press, cfg)
        if cfg.auto_contrast:
            is_light = _luminance(_hex_to_rgb(window_bg, (22, 26, 38))) > 152.0
    else:
        dot_color = pal.dot_color
        ink_shadow = pal.ink_shadow
        sb_bg = pal.sb_bg
        sb_handle = pal.sb_handle
        sb_hover = pal.sb_hover
        sb_press = pal.sb_press

    text_on_accent = _contrast_text(accent) if cfg.auto_contrast else pal.text_on_accent

    win_r = cfg.window_radius if cfg.window_radius >= 0 else pal.window_radius
    card_r = cfg.card_radius if cfg.card_radius >= 0 else pal.card_radius
    ctrl_r = cfg.control_radius if cfg.control_radius >= 0 else pal.ctrl_radius
    bd_w = cfg.border_width if cfg.border_width >= 0.0 else pal.border_width
    bd_op = max(0.0, min(1.0, cfg.border_opacity / 100.0))

    backdrop = _resolve_effective_backdrop_mode(base_sid, cfg)
    uses_acrylic = backdrop == "acrylic"
    dwm_cp = _resolve_dwm_corner_pref(win_r)
    dwm_dark = not is_light
    tint_abgr = compute_acrylic_tint_abgr(_hex_to_rgb(window_bg, (22, 26, 38)), cfg.window_opacity, is_light)

    return StylePalette(
        style_id=pal.style_id,
        theme_id=pal.theme_id,
        is_light=is_light,
        uses_acrylic=uses_acrylic,
        dwm_corner_pref=dwm_cp,
        dwm_dark_mode=dwm_dark,
        window_bg=window_bg,
        window_bg_bot=window_bg_bot,
        header_bg=header_bg,
        surface_bg=surface_bg,
        surface_hover=surface_hover,
        surface_selected=surface_selected,
        recessed_bg=recessed_bg,
        dot_color=dot_color,
        border=border,
        border_hover=border_hover,
        divider=divider,
        ink_shadow=ink_shadow,
        border_width=bd_w,
        window_radius=win_r,
        card_radius=card_r,
        ctrl_radius=ctrl_r,
        text_primary=text_primary,
        text_muted=text_muted,
        text_on_accent=text_on_accent,
        accent=accent,
        accent_hover=accent_hover,
        accent_soft=accent_soft,
        accent2=accent2,
        input_bg=input_bg,
        input_focus_bg=input_focus_bg,
        input_border=input_border,
        input_focus_border=input_focus_border,
        btn_bg=btn_bg,
        btn_hover=btn_hover,
        btn_active=btn_active,
        btn_border=btn_border,
        sb_bg=sb_bg,
        sb_handle=sb_handle,
        sb_hover=sb_hover,
        sb_press=sb_press,
        base_style_id=base_sid,
        font_family=cfg.font_family,
        font_scale=cfg.font_scale / 100.0,
        font_weight=get_font_weight_int(cfg, "normal"),
        letter_spacing=cfg.letter_spacing / 10.0,
        mono_meta=cfg.mono_meta,
        uppercase_titles=cfg.uppercase_titles,
        backdrop_mode=backdrop,
        border_opacity=bd_op,
        acrylic_tint_abgr=tint_abgr,
    )


def resolve_style_palette(
    style_id: str,
    theme: ThemeSpec,
    custom: Optional[CustomizationConfig] = None,
) -> StylePalette:
    """Resolve a complete, high-contrast StylePalette for any (ui_style, ThemeSpec, CustomizationConfig)."""
    cfg = custom if custom is not None else _ACTIVE_CUSTOMIZATION
    sid = get_base_style_id(style_id)
    bg_top = theme.bg_top
    bg_bot = theme.bg_bot
    sw_rgb = _hex_to_rgb(theme.swatch)
    acc_rgb = _hex_to_rgb(theme.accent)
    sw2_rgb = _hex_to_rgb(theme.swatch2)

    if sid == "obsidian":
        if theme.id == "white":
            acc_hex = "#4f46e5"
            acc_r = _hex_to_rgb(acc_hex)
            base_pal = StylePalette(
                style_id="obsidian",
                theme_id=theme.id,
                is_light=True,
                uses_acrylic=False,
                dwm_corner_pref=3,
                dwm_dark_mode=False,
                window_bg="#f4f5f7",
                window_bg_bot="#eceef2",
                header_bg="#ffffff",
                surface_bg="#ffffff",
                surface_hover="#f8f9fb",
                surface_selected="#eef1f8",
                recessed_bg="#ebedf2",
                dot_color="#cbd5e1",
                border="#d5d9e2",
                border_hover="#94a3b8",
                divider="#dde1ea",
                ink_shadow="#cbd5e1",
                border_width=1.0,
                window_radius=4,
                card_radius=6,
                ctrl_radius=6,
                text_primary="#0f172a",
                text_muted="#64748b",
                text_on_accent="#ffffff",
                accent=acc_hex,
                accent_hover="#4338ca",
                accent_soft=_rgba_css(acc_r, 0.14),
                accent2="#6366f1",
                input_bg="#f8f9fb",
                input_focus_bg="#ffffff",
                input_border="#d5d9e2",
                input_focus_border=acc_hex,
                btn_bg="#ffffff",
                btn_hover="#f1f5f9",
                btn_active="#e2e8f0",
                btn_border="#cbd5e1",
                sb_bg="#ebedf2",
                sb_handle="#c5cbd6",
                sb_hover="#9aa4b5",
                sb_press="#64748b",
                base_style_id="obsidian",
                backdrop_mode="solid",
            )
        elif theme.id == "black":
            base_pal = StylePalette(
                style_id="obsidian",
                theme_id=theme.id,
                is_light=False,
                uses_acrylic=False,
                dwm_corner_pref=3,
                dwm_dark_mode=True,
                window_bg="#09090b",
                window_bg_bot="#070709",
                header_bg="#0e0e12",
                surface_bg="#111115",
                surface_hover="#18181f",
                surface_selected="#1d1d26",
                recessed_bg="#191921",
                dot_color="#2c2c37",
                border="#24242c",
                border_hover="#4a4a58",
                divider="#1e1e24",
                ink_shadow="#000000",
                border_width=1.0,
                window_radius=4,
                card_radius=6,
                ctrl_radius=6,
                text_primary="#fafafa",
                text_muted="#8c8c99",
                text_on_accent="#09090b",
                accent="#fafafa",
                accent_hover="#e4e4e7",
                accent_soft="rgba(255, 255, 255, 0.14)",
                accent2="#a1a1aa",
                input_bg="#111115",
                input_focus_bg="#16161c",
                input_border="#27272f",
                input_focus_border="#e4e4e7",
                btn_bg="#131318",
                btn_hover="#1d1d25",
                btn_active="#252530",
                btn_border="#2a2a33",
                sb_bg="#0d0d11",
                sb_handle="#2a2a33",
                sb_hover="#3f3f4c",
                sb_press="#525260",
                base_style_id="obsidian",
                backdrop_mode="solid",
            )
        else:
            win_bg = _mix((9, 9, 12), bg_top, 0.34)
            win_bot = _mix((6, 6, 9), bg_bot, 0.36)
            hdr_bg = _mix((14, 14, 19), bg_top, 0.42)
            surf_bg = _mix((17, 17, 22), bg_top, 0.38)
            surf_hov = _mix((24, 24, 32), bg_top, 0.48)
            surf_sel = _mix((26, 26, 35), sw_rgb, 0.16)
            rec_bg = _mix((12, 12, 16), bg_top, 0.30)
            bd = _mix((36, 36, 45), acc_rgb, 0.20)
            bd_hov = _mix((76, 76, 92), acc_rgb, 0.46)
            div = _mix((26, 26, 34), acc_rgb, 0.14)
            acc_hex = theme.accent
            acc_hov = _rgb_to_hex(_mix(acc_rgb, (255, 255, 255), 0.18))
            base_pal = StylePalette(
                style_id="obsidian",
                theme_id=theme.id,
                is_light=False,
                uses_acrylic=False,
                dwm_corner_pref=3,
                dwm_dark_mode=True,
                window_bg=_rgb_to_hex(win_bg),
                window_bg_bot=_rgb_to_hex(win_bot),
                header_bg=_rgb_to_hex(hdr_bg),
                surface_bg=_rgb_to_hex(surf_bg),
                surface_hover=_rgb_to_hex(surf_hov),
                surface_selected=_rgb_to_hex(surf_sel),
                recessed_bg=_rgb_to_hex(rec_bg),
                dot_color=_rgb_to_hex(bd_hov),
                border=_rgb_to_hex(bd),
                border_hover=_rgb_to_hex(bd_hov),
                divider=_rgb_to_hex(div),
                ink_shadow="#000000",
                border_width=1.0,
                window_radius=4,
                card_radius=6,
                ctrl_radius=6,
                text_primary="#fafafa",
                text_muted=_rgb_to_hex(_mix((150, 152, 168), acc_rgb, 0.14)),
                text_on_accent=_contrast_text(acc_hex),
                accent=acc_hex,
                accent_hover=acc_hov,
                accent_soft=_rgba_css(acc_rgb, 0.18),
                accent2=theme.swatch2,
                input_bg=_rgb_to_hex(_mix((15, 15, 20), bg_top, 0.36)),
                input_focus_bg=_rgb_to_hex(_mix((21, 21, 28), bg_top, 0.44)),
                input_border=_rgb_to_hex(bd),
                input_focus_border=acc_hex,
                btn_bg=_rgb_to_hex(_mix((19, 19, 25), bg_top, 0.38)),
                btn_hover=_rgb_to_hex(_mix((28, 28, 37), bg_top, 0.50)),
                btn_active=_rgb_to_hex(surf_sel),
                btn_border=_rgb_to_hex(_mix((44, 44, 54), acc_rgb, 0.24)),
                sb_bg=_rgb_to_hex(rec_bg),
                sb_handle=_rgb_to_hex(_mix((48, 48, 60), acc_rgb, 0.24)),
                sb_hover=_rgb_to_hex(_mix((68, 68, 84), acc_rgb, 0.42)),
                sb_press=acc_hex,
                base_style_id="obsidian",
                backdrop_mode="solid",
            )
    elif sid == "tactile":
        if theme.id == "black":
            acc_hex = "#ff4f17"
            base_pal = StylePalette(
                style_id="tactile",
                theme_id=theme.id,
                is_light=False,
                uses_acrylic=False,
                dwm_corner_pref=2,
                dwm_dark_mode=True,
                window_bg="#1d1d21",
                window_bg_bot="#16161a",
                header_bg="#25252b",
                surface_bg="#292930",
                surface_hover="#31313a",
                surface_selected="#343440",
                recessed_bg="#1b1b20",
                dot_color="#3b3b45",
                border="#4a4a57",
                border_hover="#ff4f17",
                divider="#4a4a57",
                ink_shadow="#070709",
                border_width=1.5,
                window_radius=10,
                card_radius=10,
                ctrl_radius=8,
                text_primary="#f4f4f5",
                text_muted="#a1a1aa",
                text_on_accent="#ffffff",
                accent=acc_hex,
                accent_hover="#e6420e",
                accent_soft="rgba(255, 79, 23, 0.22)",
                accent2="#fb923c",
                input_bg="#141418",
                input_focus_bg="#18181d",
                input_border="#4a4a57",
                input_focus_border=acc_hex,
                btn_bg="#292930",
                btn_hover="#35353f",
                btn_active="#f4f4f5",
                btn_border="#4a4a57",
                sb_bg="rgba(255, 255, 255, 0.06)",
                sb_handle="#52525e",
                sb_hover=acc_hex,
                sb_press="#e6420e",
                base_style_id="tactile",
                backdrop_mode="solid",
            )
        elif theme.id == "white":
            acc_hex = "#ff4f17"
            base_pal = StylePalette(
                style_id="tactile",
                theme_id=theme.id,
                is_light=True,
                uses_acrylic=False,
                dwm_corner_pref=2,
                dwm_dark_mode=False,
                window_bg="#eae6dc",
                window_bg_bot="#e2ddd2",
                header_bg="#f4f1e8",
                surface_bg="#faf8f3",
                surface_hover="#ffffff",
                surface_selected="#ffffff",
                recessed_bg="#e4e0d5",
                dot_color="#c5bfb2",
                border="#1c1b18",
                border_hover="#1c1b18",
                divider="#1c1b18",
                ink_shadow="#1c1b18",
                border_width=1.5,
                window_radius=10,
                card_radius=10,
                ctrl_radius=8,
                text_primary="#18181b",
                text_muted="#57534e",
                text_on_accent="#ffffff",
                accent=acc_hex,
                accent_hover="#e6420e",
                accent_soft="rgba(255, 79, 23, 0.16)",
                accent2="#fb923c",
                input_bg="#ffffff",
                input_focus_bg="#ffffff",
                input_border="#1c1b18",
                input_focus_border=acc_hex,
                btn_bg="#faf8f3",
                btn_hover="#ffffff",
                btn_active="#18181b",
                btn_border="#1c1b18",
                sb_bg="rgba(28, 27, 24, 0.08)",
                sb_handle="rgba(28, 27, 24, 0.34)",
                sb_hover="rgba(255, 79, 23, 0.78)",
                sb_press=acc_hex,
                base_style_id="tactile",
                backdrop_mode="solid",
            )
        else:
            acc_hex = _TACTILE_ACCENTS.get(theme.id, theme.swatch)
            tac_acc = _hex_to_rgb(acc_hex)
            acc_hov = _rgb_to_hex(_mix(tac_acc, (0, 0, 0), 0.14))
            win_bg = _mix((236, 232, 224), sw_rgb, 0.12)
            win_bot = _mix((228, 223, 213), sw_rgb, 0.15)
            hdr_bg = _mix((246, 243, 236), sw_rgb, 0.08)
            surf_bg = _mix((252, 250, 246), sw_rgb, 0.04)
            rec_bg = _mix((224, 219, 209), sw_rgb, 0.14)
            dot_c = _mix((196, 190, 178), sw_rgb, 0.22)
            base_pal = StylePalette(
                style_id="tactile",
                theme_id=theme.id,
                is_light=True,
                uses_acrylic=False,
                dwm_corner_pref=2,
                dwm_dark_mode=False,
                window_bg=_rgb_to_hex(win_bg),
                window_bg_bot=_rgb_to_hex(win_bot),
                header_bg=_rgb_to_hex(hdr_bg),
                surface_bg=_rgb_to_hex(surf_bg),
                surface_hover="#ffffff",
                surface_selected="#ffffff",
                recessed_bg=_rgb_to_hex(rec_bg),
                dot_color=_rgb_to_hex(dot_c),
                border="#1c1b18",
                border_hover=acc_hex,
                divider="#1c1b18",
                ink_shadow="#1c1b18",
                border_width=1.5,
                window_radius=10,
                card_radius=10,
                ctrl_radius=8,
                text_primary="#18181b",
                text_muted="#57534e",
                text_on_accent=_contrast_text(acc_hex),
                accent=acc_hex,
                accent_hover=acc_hov,
                accent_soft=_rgba_css(tac_acc, 0.16),
                accent2=theme.swatch2,
                input_bg="#ffffff",
                input_focus_bg="#ffffff",
                input_border="#1c1b18",
                input_focus_border=acc_hex,
                btn_bg=_rgb_to_hex(surf_bg),
                btn_hover="#ffffff",
                btn_active="#18181b",
                btn_border="#1c1b18",
                sb_bg="rgba(28, 27, 24, 0.08)",
                sb_handle="rgba(28, 27, 24, 0.34)",
                sb_hover=_rgba_css(tac_acc, 0.78),
                sb_press=acc_hex,
                base_style_id="tactile",
                backdrop_mode="solid",
            )
    else:
        # Default: AURA Glass (mapped directly from ThemeSpec)
        is_light = theme.is_light
        acc_hex = theme.accent
        acc_hov = _rgb_to_hex(_mix(acc_rgb, (255, 255, 255) if not is_light else (0, 0, 0), 0.16))
        base_pal = StylePalette(
            style_id="glass",
            theme_id=theme.id,
            is_light=is_light,
            uses_acrylic=True,
            dwm_corner_pref=2,
            dwm_dark_mode=not is_light,
            window_bg=_rgb_to_hex(bg_top),
            window_bg_bot=_rgb_to_hex(bg_bot),
            header_bg=_rgba_css(bg_top, 0.0),
            surface_bg="rgba(255, 255, 255, 0.72)" if is_light else "rgba(255, 255, 255, 0.09)",
            surface_hover="rgba(255, 255, 255, 0.90)" if is_light else "rgba(255, 255, 255, 0.15)",
            surface_selected=_rgba_css(acc_rgb, 0.18 if is_light else 0.24),
            recessed_bg="rgba(15, 23, 42, 0.07)" if is_light else "rgba(255, 255, 255, 0.07)",
            dot_color=_rgba_css(acc_rgb, 0.45),
            border=_rgba_css(theme.border_rgba[:3], theme.border_rgba[3] / 255.0),
            border_hover=_rgba_css(acc_rgb, 0.68),
            divider="rgba(15, 23, 42, 0.12)" if is_light else "rgba(255, 255, 255, 0.14)",
            ink_shadow="rgba(15, 23, 42, 0.25)",
            border_width=1.2,
            window_radius=8,
            card_radius=16,
            ctrl_radius=12,
            text_primary=theme.text_primary,
            text_muted=theme.text_muted,
            text_on_accent=_contrast_text(acc_hex),
            accent=acc_hex,
            accent_hover=acc_hov,
            accent_soft=_rgba_css(acc_rgb, 0.20 if is_light else 0.24),
            accent2=_rgb_to_hex(sw2_rgb),
            input_bg=theme.input_bg,
            input_focus_bg=theme.input_focus_bg,
            input_border=theme.input_border,
            input_focus_border=theme.input_focus_border,
            btn_bg="rgba(255, 255, 255, 0.60)" if is_light else "rgba(255, 255, 255, 0.10)",
            btn_hover="rgba(255, 255, 255, 0.85)" if is_light else "rgba(255, 255, 255, 0.18)",
            btn_active="rgba(226, 232, 240, 0.90)" if is_light else "rgba(255, 255, 255, 0.26)",
            btn_border="rgba(15, 23, 42, 0.18)" if is_light else "rgba(255, 255, 255, 0.24)",
            sb_bg="rgba(15, 23, 42, 0.08)" if is_light else "rgba(255, 255, 255, 0.08)",
            sb_handle="rgba(15, 23, 42, 0.28)" if is_light else "rgba(255, 255, 255, 0.45)",
            sb_hover="rgba(15, 23, 42, 0.48)" if is_light else "rgba(255, 255, 255, 0.72)",
            sb_press="rgba(15, 23, 42, 0.65)" if is_light else "rgba(255, 255, 255, 0.90)",
            base_style_id="glass",
            backdrop_mode="acrylic",
            acrylic_tint_abgr=theme.acrylic_tint_abgr,
        )

    return _apply_custom_overrides_and_grading(base_pal, sid, cfg)
