from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from themes import ThemeSpec


DEFAULT_STYLE_ID = "glass"


@dataclass(frozen=True)
class LauncherStyleSpec:
    id: str
    uses_acrylic: bool
    card_w: int
    card_h: int
    grid_h_spacing: int
    grid_v_spacing: int
    window_radius: int
    dwm_corner_pref: int  # 2 = DWMWCP_ROUND, 3 = DWMWCP_ROUNDSMALL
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


def get_launcher_style(style_id: str) -> LauncherStyleSpec:
    return LAUNCHER_STYLES.get(style_id, LAUNCHER_STYLES[DEFAULT_STYLE_ID])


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


def resolve_style_palette(style_id: str, theme: ThemeSpec) -> StylePalette:
    """Resolve a complete, high-contrast StylePalette for any (ui_style, ThemeSpec) pair."""
    sid = get_launcher_style(style_id).id
    bg_top = theme.bg_top
    bg_bot = theme.bg_bot
    sw_rgb = _hex_to_rgb(theme.swatch)
    acc_rgb = _hex_to_rgb(theme.accent)
    sw2_rgb = _hex_to_rgb(theme.swatch2)

    if sid == "obsidian":
        if theme.id == "white":
            acc_hex = "#4f46e5"
            acc_r = _hex_to_rgb(acc_hex)
            return StylePalette(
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
            )
        if theme.id == "black":
            return StylePalette(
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
            )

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
        return StylePalette(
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
        )

    if sid == "tactile":
        if theme.id == "black":
            acc_hex = "#ff4f17"
            return StylePalette(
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
            )
        if theme.id == "white":
            acc_hex = "#ff4f17"
            return StylePalette(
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
            )

        acc_hex = _TACTILE_ACCENTS.get(theme.id, theme.swatch)
        tac_acc = _hex_to_rgb(acc_hex)
        acc_hov = _rgb_to_hex(_mix(tac_acc, (0, 0, 0), 0.14))
        win_bg = _mix((236, 232, 224), sw_rgb, 0.12)
        win_bot = _mix((228, 223, 213), sw_rgb, 0.15)
        hdr_bg = _mix((246, 243, 236), sw_rgb, 0.08)
        surf_bg = _mix((252, 250, 246), sw_rgb, 0.04)
        rec_bg = _mix((224, 219, 209), sw_rgb, 0.14)
        dot_c = _mix((196, 190, 178), sw_rgb, 0.22)
        return StylePalette(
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
        )

    # Default: AURA Glass (mapped directly from ThemeSpec)
    is_light = theme.is_light
    acc_hex = theme.accent
    acc_hov = _rgb_to_hex(_mix(acc_rgb, (255, 255, 255) if not is_light else (0, 0, 0), 0.16))
    return StylePalette(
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
    )
