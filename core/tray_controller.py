from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable, Optional, Tuple

from PIL import Image, ImageDraw
import pystray

from core.mode_switcher import (
    MODE_GAMING,
    MODE_NORMAL,
    MODE_SUPER_GAMING,
    ModeSwitcher,
)
from i18n import tr

# Legacy mode indicator colors (primary RGB, highlight RGB)
_MODE_COLORS = {
    MODE_NORMAL: ((59, 130, 246), (147, 197, 253)),       # Blue — Обычный
    MODE_GAMING: ((34, 197, 94), (134, 239, 172)),        # Green — Игровой
    MODE_SUPER_GAMING: ((239, 68, 68), (251, 146, 60)),   # Red/Orange — Суперигровой
}


def _hex_to_rgb_pair(hex_color: str) -> Tuple[Tuple[int, int, int], Tuple[int, int, int]]:
    s = (hex_color or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            r = int(s[0:2], 16)
            g = int(s[2:4], 16)
            b = int(s[4:6], 16)
            hr = min(255, int(r + (255 - r) * 0.45))
            hg = min(255, int(g + (255 - g) * 0.45))
            hb = min(255, int(b + (255 - b) * 0.45))
            return ((r, g, b), (hr, hg, hb))
        except ValueError:
            pass
    return _MODE_COLORS[MODE_NORMAL]


def build_tray_icon_image(mode_or_color: str, base_icon_path: Optional[Path] = None) -> Image.Image:
    """
    Build a 64x64 RGBA tray icon with a crisp mode-colored status indicator.
    Accepts either a `#RRGGBB` hex color or a legacy mode ID.
    Uses 2x supersampling (128x128 -> 64x64) for clean anti-aliased edges in Windows tray.
    """
    size = 128
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    if (mode_or_color or "").startswith("#"):
        primary, highlight = _hex_to_rgb_pair(mode_or_color)
    else:
        primary, highlight = _MODE_COLORS.get(mode_or_color, _MODE_COLORS[MODE_NORMAL])

    loaded_base: Optional[Image.Image] = None
    if base_icon_path is not None and base_icon_path.exists():
        try:
            with Image.open(base_icon_path) as img:
                loaded_base = img.convert("RGBA").resize(
                    (size - 16, size - 16), Image.Resampling.LANCZOS
                )
        except Exception:
            loaded_base = None

    draw = ImageDraw.Draw(canvas)

    if loaded_base is not None:
        canvas.alpha_composite(loaded_base, (8, 8))
    else:
        draw.rounded_rectangle(
            (6, 6, size - 6, size - 6),
            radius=28,
            fill=(20, 24, 38, 255),
            outline=(*primary, 230),
            width=6,
        )
        draw.polygon(
            [(64, 24), (96, 86), (64, 72), (32, 86)],
            fill=(248, 250, 252, 240),
        )

    cx, cy = 96, 96
    outer_r = 30
    inner_r = 22
    draw.ellipse(
        (cx - outer_r, cy - outer_r, cx + outer_r, cy + outer_r),
        fill=(15, 20, 32, 255),
    )
    draw.ellipse(
        (cx - inner_r, cy - inner_r, cx + inner_r, cy + inner_r),
        fill=(*primary, 255),
    )
    draw.ellipse(
        (cx - 11, cy - 13, cx - 1, cy - 3),
        fill=(*highlight, 220),
    )

    return canvas.resize((64, 64), Image.Resampling.LANCZOS)


class AuraTrayController:
    """
    Background Windows system tray controller built with pystray + Pillow.
    Runs pystray in a dedicated daemon thread so PyQt6's event loop stays responsive.
    """

    def __init__(
        self,
        mode_switcher: ModeSwitcher,
        base_icon_path: Optional[Path],
        on_open_modes_popup: Callable[[], None],
        on_quit_launcher: Callable[[], None],
        on_mode_switched: Optional[Callable[[str, str], None]] = None,
        on_open_modes_editor: Optional[Callable[[], None]] = None,
    ) -> None:
        self._mode_switcher = mode_switcher
        self._base_icon_path = base_icon_path
        self._on_open_modes_popup = on_open_modes_popup
        self._on_quit = on_quit_launcher
        self._on_mode_switched = on_mode_switched
        self._on_open_modes_editor = on_open_modes_editor
        self._icon: Optional[pystray.Icon] = None
        self._thread: Optional[threading.Thread] = None
        self._stopped = False

    def _build_tooltip(self, mode_id: str) -> str:
        prof = self._mode_switcher.get_mode(mode_id) or self._mode_switcher.get_current_profile()
        return f"AURA Launcher — {prof.display_name()}"

    def _color_for_mode(self, mode_id: str) -> str:
        prof = self._mode_switcher.get_mode(mode_id) or self._mode_switcher.get_current_profile()
        return prof.color

    def refresh_modes(self) -> None:
        icon = self._icon
        if icon is None or self._stopped:
            return
        try:
            current = self._mode_switcher.current_mode
            icon.menu = self._build_menu()
            icon.icon = build_tray_icon_image(self._color_for_mode(current), self._base_icon_path)
            icon.title = self._build_tooltip(current)
            icon.update_menu()
        except Exception:
            pass

    def refresh_language(self) -> None:
        self.refresh_modes()

    def select_mode(self, mode_id: str) -> None:
        def _after_switch(applied_mode: str, status: str) -> None:
            if self._on_mode_switched is not None:
                try:
                    self._on_mode_switched(applied_mode, status)
                except Exception:
                    pass

        self._mode_switcher.switch_mode_async(mode_id, on_done=_after_switch)
        self._refresh_icon_and_menu(mode_id)

    def _refresh_icon_and_menu(self, mode_id: str) -> None:
        icon = self._icon
        if icon is None or self._stopped:
            return
        try:
            icon.icon = build_tray_icon_image(self._color_for_mode(mode_id), self._base_icon_path)
            icon.title = self._build_tooltip(mode_id)
            icon.update_menu()
        except Exception:
            pass

    def _handle_open_modes_popup(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        try:
            self._on_open_modes_popup()
        except Exception:
            pass

    def _handle_open_modes_editor(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        if self._on_open_modes_editor is not None:
            try:
                self._on_open_modes_editor()
            except Exception:
                pass

    def _handle_quit(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        try:
            self._on_quit()
        except Exception:
            pass

    def _make_mode_action(self, mode_id: str) -> Callable[[pystray.Icon, pystray.MenuItem], None]:
        def _action(_icon: pystray.Icon, _item: pystray.MenuItem) -> None:
            self.select_mode(mode_id)
        return _action

    def _make_mode_checked(self, mode_id: str) -> Callable[[pystray.MenuItem], bool]:
        def _checked(_item: pystray.MenuItem) -> bool:
            return self._mode_switcher.current_mode == mode_id
        return _checked

    def _build_menu(self) -> pystray.Menu:
        modes = self._mode_switcher.get_modes()
        submenu_items = [
            pystray.MenuItem(
                m.display_name(),
                self._make_mode_action(m.id),
                checked=self._make_mode_checked(m.id),
                radio=True,
            )
            for m in modes
        ]
        if self._on_open_modes_editor is not None:
            submenu_items.append(pystray.Menu.SEPARATOR)
            submenu_items.append(
                pystray.MenuItem(tr("tray.edit_modes"), self._handle_open_modes_editor)
            )

        modes_submenu = pystray.Menu(*submenu_items)

        return pystray.Menu(
            pystray.MenuItem(
                tr("tray.modes_panel"),
                self._handle_open_modes_popup,
                default=True,
                visible=False,
            ),
            pystray.MenuItem(tr("tray.modes"), modes_submenu),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(tr("tray.quit"), self._handle_quit),
        )

    def start(self) -> None:
        if self._icon is not None:
            return
        self._stopped = False
        current = self._mode_switcher.current_mode
        image = build_tray_icon_image(self._color_for_mode(current), self._base_icon_path)
        self._icon = pystray.Icon(
            name="AuraLauncher",
            icon=image,
            title=self._build_tooltip(current),
            menu=self._build_menu(),
        )
        self._thread = threading.Thread(
            target=self._icon.run,
            name="AuraTrayThread",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stopped = True
        icon = self._icon
        self._icon = None
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass
