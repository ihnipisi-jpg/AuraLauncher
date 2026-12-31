from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class ThemeSpec:
    id: str
    name: str
    swatch: str
    swatch2: str
    is_light: bool
    bg_top: Tuple[int, int, int]
    bg_bot: Tuple[int, int, int]
    blob1: Tuple[int, int, int]
    blob2: Tuple[int, int, int]
    accent: str
    border_rgba: Tuple[int, int, int, int]
    text_primary: str
    text_muted: str
    input_bg: str
    input_focus_bg: str
    input_border: str
    input_focus_border: str
    acrylic_tint_abgr: int


THEMES_LIST: List[ThemeSpec] = [
    # --- 3 стандартные темы ---
    ThemeSpec(
        id="violet",
        name="Фиолетовый",
        swatch="#818cf8",
        swatch2="#38bdf8",
        is_light=False,
        bg_top=(22, 26, 38),
        bg_bot=(14, 17, 26),
        blob1=(129, 140, 248),
        blob2=(56, 189, 248),
        accent="#a5b4fc",
        border_rgba=(255, 255, 255, 62),
        text_primary="#ffffff",
        text_muted="rgba(226, 232, 240, 0.88)",
        input_bg="rgba(255, 255, 255, 0.12)",
        input_focus_bg="rgba(255, 255, 255, 0.19)",
        input_border="rgba(255, 255, 255, 0.28)",
        input_focus_border="rgba(255, 255, 255, 0.58)",
        acrylic_tint_abgr=0x461E1410,
    ),
    ThemeSpec(
        id="black",
        name="Чёрный",
        swatch="#18181b",
        swatch2="#71717a",
        is_light=False,
        bg_top=(10, 10, 13),
        bg_bot=(4, 4, 6),
        blob1=(161, 161, 170),
        blob2=(82, 82, 91),
        accent="#e4e4e7",
        border_rgba=(255, 255, 255, 52),
        text_primary="#fafafa",
        text_muted="rgba(212, 212, 216, 0.85)",
        input_bg="rgba(255, 255, 255, 0.08)",
        input_focus_bg="rgba(255, 255, 255, 0.14)",
        input_border="rgba(255, 255, 255, 0.22)",
        input_focus_border="rgba(255, 255, 255, 0.50)",
        acrylic_tint_abgr=0x66060608,
    ),
    ThemeSpec(
        id="white",
        name="Белый",
        swatch="#f8fafc",
        swatch2="#93c5fd",
        is_light=True,
        bg_top=(246, 249, 253),
        bg_bot=(228, 235, 245),
        blob1=(99, 102, 241),
        blob2=(56, 189, 248),
        accent="#4f46e5",
        border_rgba=(15, 23, 42, 48),
        text_primary="#0f172a",
        text_muted="rgba(51, 65, 85, 0.88)",
        input_bg="rgba(255, 255, 255, 0.72)",
        input_focus_bg="rgba(255, 255, 255, 0.92)",
        input_border="rgba(15, 23, 42, 0.18)",
        input_focus_border="rgba(79, 70, 229, 0.65)",
        acrylic_tint_abgr=0x60F5F0EB,
    ),
    # --- 7 дополнительных тем ---
    ThemeSpec(
        id="ocean",
        name="Океан",
        swatch="#0ea5e9",
        swatch2="#22d3ee",
        is_light=False,
        bg_top=(11, 29, 46),
        bg_bot=(7, 19, 31),
        blob1=(56, 189, 248),
        blob2=(34, 211, 238),
        accent="#38bdf8",
        border_rgba=(125, 211, 252, 70),
        text_primary="#f0f9ff",
        text_muted="rgba(186, 230, 253, 0.86)",
        input_bg="rgba(56, 189, 248, 0.12)",
        input_focus_bg="rgba(56, 189, 248, 0.20)",
        input_border="rgba(125, 211, 252, 0.30)",
        input_focus_border="rgba(125, 211, 252, 0.68)",
        acrylic_tint_abgr=0x462E1D0B,
    ),
    ThemeSpec(
        id="emerald",
        name="Изумруд",
        swatch="#10b981",
        swatch2="#34d399",
        is_light=False,
        bg_top=(9, 30, 25),
        bg_bot=(6, 19, 16),
        blob1=(52, 211, 153),
        blob2=(16, 185, 129),
        accent="#34d399",
        border_rgba=(110, 231, 183, 68),
        text_primary="#ecfdf5",
        text_muted="rgba(167, 243, 208, 0.85)",
        input_bg="rgba(52, 211, 153, 0.11)",
        input_focus_bg="rgba(52, 211, 153, 0.19)",
        input_border="rgba(110, 231, 183, 0.28)",
        input_focus_border="rgba(110, 231, 183, 0.65)",
        acrylic_tint_abgr=0x46191E09,
    ),
    ThemeSpec(
        id="crimson",
        name="Рубин",
        swatch="#f43f5e",
        swatch2="#fb7185",
        is_light=False,
        bg_top=(38, 13, 20),
        bg_bot=(22, 7, 12),
        blob1=(244, 63, 94),
        blob2=(251, 113, 133),
        accent="#fb7185",
        border_rgba=(253, 164, 175, 68),
        text_primary="#fff1f2",
        text_muted="rgba(254, 205, 211, 0.85)",
        input_bg="rgba(244, 63, 94, 0.12)",
        input_focus_bg="rgba(244, 63, 94, 0.20)",
        input_border="rgba(253, 164, 175, 0.30)",
        input_focus_border="rgba(253, 164, 175, 0.65)",
        acrylic_tint_abgr=0x46140D26,
    ),
    ThemeSpec(
        id="sunset",
        name="Закат",
        swatch="#f97316",
        swatch2="#fbbf24",
        is_light=False,
        bg_top=(38, 22, 12),
        bg_bot=(22, 13, 7),
        blob1=(251, 146, 60),
        blob2=(245, 158, 11),
        accent="#fb923c",
        border_rgba=(253, 186, 116, 68),
        text_primary="#fff7ed",
        text_muted="rgba(254, 215, 170, 0.85)",
        input_bg="rgba(251, 146, 60, 0.12)",
        input_focus_bg="rgba(251, 146, 60, 0.20)",
        input_border="rgba(253, 186, 116, 0.30)",
        input_focus_border="rgba(253, 186, 116, 0.65)",
        acrylic_tint_abgr=0x460C1626,
    ),
    ThemeSpec(
        id="sakura",
        name="Сакура",
        swatch="#f472b6",
        swatch2="#c084fc",
        is_light=False,
        bg_top=(36, 18, 33),
        bg_bot=(21, 10, 19),
        blob1=(244, 114, 182),
        blob2=(192, 132, 252),
        accent="#f472b6",
        border_rgba=(249, 168, 212, 68),
        text_primary="#fdf2f8",
        text_muted="rgba(251, 207, 232, 0.86)",
        input_bg="rgba(244, 114, 182, 0.12)",
        input_focus_bg="rgba(244, 114, 182, 0.20)",
        input_border="rgba(249, 168, 212, 0.30)",
        input_focus_border="rgba(249, 168, 212, 0.65)",
        acrylic_tint_abgr=0x46211224,
    ),
    ThemeSpec(
        id="cyber",
        name="Киберпанк",
        swatch="#e879f9",
        swatch2="#22d3ee",
        is_light=False,
        bg_top=(22, 12, 38),
        bg_bot=(11, 7, 22),
        blob1=(232, 121, 249),
        blob2=(34, 211, 238),
        accent="#e879f9",
        border_rgba=(240, 171, 252, 72),
        text_primary="#fdf4ff",
        text_muted="rgba(245, 208, 254, 0.85)",
        input_bg="rgba(232, 121, 249, 0.12)",
        input_focus_bg="rgba(232, 121, 249, 0.20)",
        input_border="rgba(240, 171, 252, 0.32)",
        input_focus_border="rgba(34, 211, 238, 0.72)",
        acrylic_tint_abgr=0x46260C16,
    ),
    ThemeSpec(
        id="gold",
        name="Золото",
        swatch="#eab308",
        swatch2="#fde047",
        is_light=False,
        bg_top=(30, 26, 16),
        bg_bot=(18, 15, 9),
        blob1=(250, 204, 21),
        blob2=(217, 119, 6),
        accent="#facc15",
        border_rgba=(253, 224, 71, 66),
        text_primary="#fefce8",
        text_muted="rgba(254, 240, 138, 0.84)",
        input_bg="rgba(250, 204, 21, 0.11)",
        input_focus_bg="rgba(250, 204, 21, 0.18)",
        input_border="rgba(253, 224, 71, 0.28)",
        input_focus_border="rgba(253, 224, 71, 0.65)",
        acrylic_tint_abgr=0x46101A1E,
    ),
]

THEMES: Dict[str, ThemeSpec] = {t.id: t for t in THEMES_LIST}

_CUSTOM_THEMES_LIST: List[ThemeSpec] = []
_CUSTOM_THEMES: Dict[str, ThemeSpec] = {}


def _hex_to_rgb_safe(value: str, fallback: Tuple[int, int, int] = (22, 26, 38)) -> Tuple[int, int, int]:
    s = (value or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        return fallback
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return fallback


def _rgb_to_hex_safe(rgb: Tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(
        max(0, min(255, int(round(rgb[0])))),
        max(0, min(255, int(round(rgb[1])))),
        max(0, min(255, int(round(rgb[2])))),
    )


def _mix_rgb(c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float) -> Tuple[int, int, int]:
    t = max(0.0, min(1.0, float(t)))
    return (
        int(round(c1[0] + (c2[0] - c1[0]) * t)),
        int(round(c1[1] + (c2[1] - c1[1]) * t)),
        int(round(c1[2] + (c2[2] - c1[2]) * t)),
    )


def _lum(rgb: Tuple[int, int, int]) -> float:
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def build_custom_theme_spec(data: dict) -> Optional[ThemeSpec]:
    """Construct a safe, complete ThemeSpec from a user-defined theme dict."""
    if not isinstance(data, dict):
        return None
    tid = str(data.get("id") or "").strip()
    name = str(data.get("name") or "").strip()
    if not tid or not name or tid in THEMES:
        return None

    bg_top_hex = str(data.get("bg_top") or "#161a26")
    bg_bot_hex = str(data.get("bg_bot") or "#0e111a")
    acc_hex = str(data.get("accent") or "#818cf8")
    acc2_hex = str(data.get("accent2") or "#38bdf8")

    bg_top = _hex_to_rgb_safe(bg_top_hex, (22, 26, 38))
    bg_bot = _hex_to_rgb_safe(bg_bot_hex, (14, 17, 26))
    acc_rgb = _hex_to_rgb_safe(acc_hex, (129, 140, 248))
    acc2_rgb = _hex_to_rgb_safe(acc2_hex, (56, 189, 248))

    is_light_raw = data.get("is_light")
    is_light = bool(is_light_raw) if isinstance(is_light_raw, bool) else (_lum(bg_top) > 150.0)

    txt_raw = str(data.get("text_primary") or "").strip()
    if txt_raw:
        text_primary = _rgb_to_hex_safe(_hex_to_rgb_safe(txt_raw, (15, 23, 42) if is_light else (255, 255, 255)))
    else:
        text_primary = "#0f172a" if is_light else "#f8fafc"

    text_muted = "rgba(51, 65, 85, 0.88)" if is_light else "rgba(226, 232, 240, 0.86)"

    bd_raw = str(data.get("border_hex") or "").strip()
    if bd_raw:
        br, bg_c, bb = _hex_to_rgb_safe(bd_raw, acc_rgb)
        border_rgba = (br, bg_c, bb, 54 if is_light else 72)
    else:
        br, bg_c, bb = (15, 23, 42) if is_light else _mix_rgb((255, 255, 255), acc_rgb, 0.35)
        border_rgba = (br, bg_c, bb, 48 if is_light else 64)

    tint_alpha = 0x60 if is_light else 0x46
    acrylic_tint_abgr = (tint_alpha << 24) | (bg_top[2] << 16) | (bg_top[1] << 8) | bg_top[0]

    acc_norm = _rgb_to_hex_safe(acc_rgb)
    acc2_norm = _rgb_to_hex_safe(acc2_rgb)
    if is_light:
        input_bg = "rgba(255, 255, 255, 0.72)"
        input_focus_bg = "rgba(255, 255, 255, 0.92)"
        input_border = "rgba(15, 23, 42, 0.18)"
        input_focus_border = f"rgba({acc_rgb[0]}, {acc_rgb[1]}, {acc_rgb[2]}, 0.70)"
    else:
        input_bg = f"rgba({acc_rgb[0]}, {acc_rgb[1]}, {acc_rgb[2]}, 0.12)"
        input_focus_bg = f"rgba({acc_rgb[0]}, {acc_rgb[1]}, {acc_rgb[2]}, 0.20)"
        input_border = f"rgba({acc_rgb[0]}, {acc_rgb[1]}, {acc_rgb[2]}, 0.30)"
        input_focus_border = f"rgba({acc_rgb[0]}, {acc_rgb[1]}, {acc_rgb[2]}, 0.70)"

    return ThemeSpec(
        id=tid,
        name=name,
        swatch=acc_norm,
        swatch2=acc2_norm,
        is_light=is_light,
        bg_top=bg_top,
        bg_bot=bg_bot,
        blob1=acc_rgb,
        blob2=acc2_rgb,
        accent=acc_norm,
        border_rgba=border_rgba,
        text_primary=text_primary,
        text_muted=text_muted,
        input_bg=input_bg,
        input_focus_bg=input_focus_bg,
        input_border=input_border,
        input_focus_border=input_focus_border,
        acrylic_tint_abgr=acrylic_tint_abgr,
    )


def set_custom_themes(items: List[dict]) -> None:
    global _CUSTOM_THEMES_LIST, _CUSTOM_THEMES
    new_list: List[ThemeSpec] = []
    new_map: Dict[str, ThemeSpec] = {}
    for raw in items or []:
        spec = build_custom_theme_spec(raw)
        if spec is not None and spec.id not in new_map:
            new_list.append(spec)
            new_map[spec.id] = spec
    _CUSTOM_THEMES_LIST = new_list
    _CUSTOM_THEMES = new_map


def get_custom_themes() -> List[ThemeSpec]:
    return list(_CUSTOM_THEMES_LIST)


def get_all_themes() -> List[ThemeSpec]:
    return list(THEMES_LIST) + list(_CUSTOM_THEMES_LIST)


def is_custom_theme(theme_id: str) -> bool:
    return theme_id in _CUSTOM_THEMES


def get_theme(theme_id: str) -> ThemeSpec:
    if theme_id in THEMES:
        return THEMES[theme_id]
    if theme_id in _CUSTOM_THEMES:
        return _CUSTOM_THEMES[theme_id]
    return THEMES["violet"]


def get_theme_display_name(theme_id: str) -> str:
    if theme_id in _CUSTOM_THEMES:
        return _CUSTOM_THEMES[theme_id].name
    from i18n import tr

    return tr(f"theme.{theme_id}")
