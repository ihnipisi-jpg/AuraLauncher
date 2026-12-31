from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Callable, Dict, List, Optional, Tuple
import uuid

from PyQt6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontDatabase,
    QLinearGradient,
    QPainter,
    QPen,
)
from PyQt6.QtWidgets import (
    QApplication,
    QColorDialog,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from i18n import tr
from launcher_styles import (
    COLOR_GRADING_PRESETS,
    STYLES_LIST,
    CustomStylePreset,
    CustomizationConfig,
    generate_harmonious_palette,
    get_base_style_id,
    get_style_display_name,
    get_ui_font_css,
    resolve_effective_theme,
    resolve_style_palette,
)
from storage import AppItem
from themes import (
    THEMES_LIST,
    ThemeSpec,
    build_custom_theme_spec,
    get_all_themes,
    get_theme,
    get_theme_display_name,
    is_custom_theme,
    set_custom_themes,
)
from ui.flow_layout import FlowLayout
from ui.media_fx import make_ui_font, parse_qcolor
from ui.style_picker import _StylePreviewCanvas
from ui.widgets import AppCard, GlassButton, GlassCheckBox, SmoothScrollArea
from ui.win_glass import force_foreground_window, set_window_topmost


_QUICK_FONTS = [
    "Segoe UI",
    "Segoe UI Semibold",
    "Segoe UI Variable",
    "Inter",
    "Roboto",
    "Montserrat",
    "JetBrains Mono",
    "Cascadia Code",
    "Cascadia Mono",
    "Consolas",
    "Arial",
    "Verdana",
    "Georgia",
]


def _asset_path(relative: str) -> str:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    p = base / relative
    return str(p) if p.exists() else ""


class _HueBarWidget(QWidget):
    """Thin rainbow hue spectrum reference bar rendered under the Hue Shift slider."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(6)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0.0, 1.0, self.width(), self.height() - 2.0)
        g = QLinearGradient(r.left(), 0, r.right(), 0)
        for i in range(7):
            hue = int((i * 60) % 360)
            g.setColorAt(i / 6.0, QColor.fromHsl(hue, 210, 138))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(r, 2.5, 2.5)


class _ColorSwatchButton(QPushButton):
    def __init__(self, hex_color: str = "", parent=None):
        super().__init__(parent)
        self._hex = hex_color
        self.setFixedSize(28, 24)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFlat(True)

    def set_color(self, hex_color: str) -> None:
        self._hex = hex_color or ""
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        if self._hex and QColor(self._hex).isValid():
            p.setBrush(QColor(self._hex))
            p.setPen(QPen(QColor(255, 255, 255, 135), 1.2))
            p.drawRoundedRect(rect, 5.0, 5.0)
        else:
            p.setBrush(QColor(128, 128, 128, 55))
            p.setPen(QPen(QColor(200, 200, 200, 110), 1.0, Qt.PenStyle.DashLine))
            p.drawRoundedRect(rect, 5.0, 5.0)
            p.setPen(QColor(220, 220, 220, 180))
            p.drawLine(QPointF(rect.left() + 5, rect.bottom() - 5), QPointF(rect.right() - 5, rect.top() + 5))


class _SaveStyleMetaDialog(QDialog):
    """Minimal frameless dialog to save or edit metadata of a custom style preset."""

    def __init__(
        self,
        title: str,
        theme: ThemeSpec,
        style_id: str,
        *,
        name: str = "",
        badge: str = "Custom",
        description: str = "",
        base_style: str = "glass",
        lock_theme: bool = True,
        show_lock_theme: bool = True,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setFixedWidth(380)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        pal = resolve_style_palette(style_id, theme)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        box = QWidget(self)
        box.setObjectName("metaDlgBox")
        outer.addWidget(box)

        lay = QVBoxLayout(box)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)

        ttl = QLabel(title)
        ttl.setStyleSheet(f"color: {pal.text_primary}; font-size: 15px; font-weight: 700; background: transparent;")
        lay.addWidget(ttl)

        lay.addWidget(QLabel(tr("studio.style_name_lbl")))
        self.name_edit = QLineEdit(name)
        self.name_edit.setPlaceholderText(tr("studio.style_name_ph"))
        lay.addWidget(self.name_edit)

        lay.addWidget(QLabel(tr("studio.style_badge_lbl")))
        self.badge_edit = QLineEdit(badge)
        self.badge_edit.setPlaceholderText(tr("studio.style_badge_ph"))
        lay.addWidget(self.badge_edit)

        lay.addWidget(QLabel(tr("studio.style_desc_lbl")))
        self.desc_edit = QLineEdit(description)
        lay.addWidget(self.desc_edit)

        lay.addWidget(QLabel(tr("studio.style_base_lbl")))
        self.base_combo = QComboBox()
        for sid in ("glass", "obsidian", "tactile"):
            self.base_combo.addItem(tr(f"style.{sid}.name"), sid)
        idx = self.base_combo.findData(get_base_style_id(base_style))
        if idx >= 0:
            self.base_combo.setCurrentIndex(idx)
        lay.addWidget(self.base_combo)

        self.lock_theme_cb = GlassCheckBox(tr("studio.style_lock_theme"), theme, ui_style=style_id)
        self.lock_theme_cb.setChecked(lock_theme)
        self.lock_theme_cb.setVisible(show_lock_theme)
        lay.addWidget(self.lock_theme_cb)

        btns = QHBoxLayout()
        btns.addStretch()
        b_cancel = GlassButton(tr("studio.cancel"), radius=9, font_size=9, pad_x=14, pad_y=6)
        b_cancel.apply_theme(theme)
        b_cancel.set_ui_style(style_id)
        b_cancel.set_light_mode(pal.is_light)
        b_cancel.clicked.connect(self.reject)
        b_save = GlassButton(tr("studio.save_btn"), accent=parse_qcolor(pal.accent), radius=9, font_size=9, bold=True, pad_x=18, pad_y=6)
        b_save.apply_theme(theme)
        b_save.set_ui_style(style_id)
        b_save.clicked.connect(self._accept_checked)
        btns.addWidget(b_cancel)
        btns.addWidget(b_save)
        lay.addLayout(btns)

        font_css = get_ui_font_css()
        self.setStyleSheet(
            f"""
            #metaDlgBox {{
                background: {pal.window_bg};
                border: 1.5px solid {pal.accent};
                border-radius: 14px;
            }}
            QLabel {{ color: {pal.text_muted}; font-family: {font_css}; font-size: 11px; }}
            QLineEdit, QComboBox {{
                background: {pal.input_bg};
                border: 1px solid {pal.input_border};
                border-radius: 8px;
                padding: 6px 10px;
                color: {pal.text_primary};
                font-family: {font_css};
                font-size: 12px;
            }}
            QComboBox QAbstractItemView {{
                background: {pal.surface_bg};
                color: {pal.text_primary};
                selection-background-color: {pal.accent};
                selection-color: {pal.text_on_accent};
            }}
            """
        )

    def _accept_checked(self) -> None:
        if not self.name_edit.text().strip():
            self.name_edit.setFocus()
            return
        self.accept()

    def values(self) -> dict:
        return {
            "name": self.name_edit.text().strip(),
            "badge": self.badge_edit.text().strip() or "Custom",
            "description": self.desc_edit.text().strip(),
            "base_style": self.base_combo.currentData() or "glass",
            "lock_theme": self.lock_theme_cb.isChecked(),
        }


class _SaveThemeDialog(QDialog):
    """Minimal frameless dialog to name a new custom color theme."""

    def __init__(self, theme: ThemeSpec, style_id: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle(tr("studio.save_theme_title"))
        self.setFixedWidth(340)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        pal = resolve_style_palette(style_id, theme)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        box = QWidget(self)
        box.setObjectName("saveThemeBox")
        outer.addWidget(box)

        lay = QVBoxLayout(box)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)

        ttl = QLabel(tr("studio.save_theme_title"))
        ttl.setStyleSheet(f"color: {pal.text_primary}; font-size: 14px; font-weight: 700;")
        lay.addWidget(ttl)

        lay.addWidget(QLabel(tr("studio.theme_name_lbl")))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText(tr("studio.theme_name_ph"))
        lay.addWidget(self.name_edit)

        btns = QHBoxLayout()
        btns.addStretch()
        b_cancel = GlassButton(tr("studio.cancel"), radius=9, font_size=9, pad_x=12, pad_y=6)
        b_cancel.apply_theme(theme)
        b_cancel.set_ui_style(style_id)
        b_cancel.set_light_mode(pal.is_light)
        b_cancel.clicked.connect(self.reject)
        b_save = GlassButton(tr("studio.save_btn"), accent=parse_qcolor(pal.accent), radius=9, font_size=9, bold=True, pad_x=16, pad_y=6)
        b_save.apply_theme(theme)
        b_save.set_ui_style(style_id)
        b_save.clicked.connect(self._ok)
        btns.addWidget(b_cancel)
        btns.addWidget(b_save)
        lay.addLayout(btns)

        font_css = get_ui_font_css()
        self.setStyleSheet(
            f"""
            #saveThemeBox {{
                background: {pal.window_bg};
                border: 1.5px solid {pal.accent};
                border-radius: 14px;
            }}
            QLabel {{ color: {pal.text_muted}; font-family: {font_css}; font-size: 11px; }}
            QLineEdit {{
                background: {pal.input_bg};
                border: 1px solid {pal.input_border};
                border-radius: 8px;
                padding: 6px 10px;
                color: {pal.text_primary};
                font-size: 12px;
            }}
            """
        )

    def _ok(self) -> None:
        if not self.name_edit.text().strip():
            self.name_edit.setFocus()
            return
        self.accept()

    def theme_name(self) -> str:
        return self.name_edit.text().strip()


class CustomizationStudioDialog(QDialog):
    """Deep interactive customization studio with 7 tabs, live preview, custom styles, themes & color grading."""

    preview_changed = pyqtSignal(str, str, dict)  # (style_id, theme_id, custom_dict)
    custom_styles_updated = pyqtSignal(list)
    custom_themes_updated = pyqtSignal(list)

    _TAB_KEYS = ("styles", "colors", "grading", "typography", "icons", "layout", "effects")

    def __init__(
        self,
        current_style: str,
        current_theme: str,
        customization: CustomizationConfig,
        custom_styles: Optional[List[dict]] = None,
        custom_themes: Optional[List[dict]] = None,
        initial_tab: str = "styles",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._orig_style_id = current_style
        self._orig_theme_id = current_theme
        self._orig_cfg = customization.clone()
        self._orig_custom_styles = [dict(x) for x in (custom_styles or [])]
        self._orig_custom_themes = [dict(x) for x in (custom_themes or [])]

        self._style_id = current_style
        self._theme_id = current_theme
        self._cfg = customization.clone()
        self._custom_styles: List[dict] = [dict(x) for x in (custom_styles or [])]
        self._custom_themes: List[dict] = [dict(x) for x in (custom_themes or [])]
        self._suppress_emit = False
        self._peeking = False
        self._gen_accent = self._cfg.color_accent or get_theme(self._theme_id).swatch
        self._gen_light = False

        # Control bindings for clean sync after preset switches/resets
        self._nav_buttons: Dict[str, QPushButton] = {}
        self._sliders: Dict[str, Tuple[QSlider, QLabel, Callable[[int], str]]] = {}
        self._checkboxes: Dict[str, GlassCheckBox] = {}
        self._chip_groups: Dict[str, List[Tuple[str, QPushButton]]] = {}
        self._color_rows: Dict[str, Tuple[_ColorSwatchButton, QLineEdit]] = {}
        self._section_labels: List[QLabel] = []
        self._styled_buttons: List[GlassButton] = []

        self.setWindowTitle(tr("studio.title"))
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        if screen is not None:
            av = screen.availableGeometry()
            w = max(880, min(1090, av.width() - 32))
            h = max(540, min(706, av.height() - 36))
        else:
            w, h = 1040, 680
        self.resize(w, h)

        self._emit_timer = QTimer(self)
        self._emit_timer.setSingleShot(True)
        self._emit_timer.setInterval(35)
        self._emit_timer.timeout.connect(self._flush_preview_emit)

        self._build_ui()
        self._sync_all_controls_from_cfg()
        self._rebuild_styles_page()
        self._rebuild_themes_swatches()
        self._refresh_chrome_and_preview()

        start_idx = self._TAB_KEYS.index(initial_tab) if initial_tab in self._TAB_KEYS else 0
        self._switch_tab(start_idx)

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(180)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    # --- Public result getters ---
    def selected_style(self) -> str:
        return self._style_id

    def selected_theme(self) -> str:
        return self._theme_id

    def get_customization(self) -> CustomizationConfig:
        return self._cfg.clone()

    def get_custom_styles(self) -> List[dict]:
        return [dict(x) for x in self._custom_styles]

    def get_custom_themes(self) -> List[dict]:
        return [dict(x) for x in self._custom_themes]

    # --- UI construction ---
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self._container = QWidget(self)
        self._container.setObjectName("studioContainer")
        outer.addWidget(self._container)

        root = QVBoxLayout(self._container)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        hdr_col = QVBoxLayout()
        hdr_col.setSpacing(2)
        self._title_lbl = QLabel(tr("studio.title"))
        self._sub_lbl = QLabel(tr("studio.subtitle"))
        hdr_col.addWidget(self._title_lbl)
        hdr_col.addWidget(self._sub_lbl)
        hdr.addLayout(hdr_col, 1)

        self._active_badge = QLabel("")
        self._active_badge.setObjectName("studioBadge")
        hdr.addWidget(self._active_badge)

        self._btn_peek = GlassButton(tr("studio.peek"), radius=9, font_size=9, bold=True, pad_x=12, pad_y=6)
        self._btn_peek.setCheckable(True)
        self._btn_peek.setToolTip(tr("studio.peek_tt"))
        self._btn_peek.toggled.connect(self._toggle_peek)
        hdr.addWidget(self._btn_peek)
        self._styled_buttons.append(self._btn_peek)

        root.addLayout(hdr)

        # 3-Column Body
        body = QHBoxLayout()
        body.setSpacing(12)

        # Left Navigation Rail
        nav_frame = QFrame(self._container)
        nav_frame.setObjectName("studioNav")
        nav_frame.setFixedWidth(182)
        nav_lay = QVBoxLayout(nav_frame)
        nav_lay.setContentsMargins(8, 8, 8, 8)
        nav_lay.setSpacing(4)
        for idx, key in enumerate(self._TAB_KEYS):
            btn = QPushButton(tr(f"studio.nav.{key}"), nav_frame)
            btn.setObjectName("studioNavBtn")
            btn.setCheckable(True)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.setFixedHeight(36)
            btn.clicked.connect(lambda _c=False, i=idx: self._switch_tab(i))
            self._nav_buttons[key] = btn
            nav_lay.addWidget(btn)
        nav_lay.addStretch()
        body.addWidget(nav_frame)

        # Center Stacked Pages
        self._stack = QStackedWidget(self._container)
        self._stack.addWidget(self._build_styles_page())
        self._stack.addWidget(self._build_colors_page())
        self._stack.addWidget(self._build_grading_page())
        self._stack.addWidget(self._build_typography_page())
        self._stack.addWidget(self._build_icons_page())
        self._stack.addWidget(self._build_layout_page())
        self._stack.addWidget(self._build_effects_page())
        body.addWidget(self._stack, 1)

        # Right Live Preview Column
        prev_frame = QFrame(self._container)
        prev_frame.setObjectName("studioPreviewPane")
        prev_frame.setFixedWidth(286)
        prev_lay = QVBoxLayout(prev_frame)
        prev_lay.setContentsMargins(14, 12, 14, 12)
        prev_lay.setSpacing(10)

        self._prev_title = QLabel(tr("studio.live_preview"))
        self._prev_title.setObjectName("studioSectionLbl")
        prev_lay.addWidget(self._prev_title)

        self._mini_preview = _StylePreviewCanvas(self._style_id, get_theme(self._theme_id), self._cfg, prev_frame)
        self._mini_preview.setFixedSize(256, 162)
        prev_lay.addWidget(self._mini_preview, 0, Qt.AlignmentFlag.AlignCenter)

        self._sample_wrap = QFrame(prev_frame)
        self._sample_wrap.setObjectName("studioSampleWrap")
        sw_lay = QVBoxLayout(self._sample_wrap)
        sw_lay.setContentsMargins(10, 12, 10, 12)
        sw_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sample_item = AppItem(
            id="__studio_sample__",
            name=tr("studio.sample_app"),
            path="aura://studio",
            category="games",
            icon_path=_asset_path("assets/aura.ico"),
            favorite=True,
            launch_count=12,
            accent_color=get_theme(self._theme_id).swatch,
        )
        self._sample_card = AppCard(
            sample_item,
            self._sample_wrap,
            is_running=True,
            selected=True,
            theme=get_theme(self._theme_id),
            ui_style=self._style_id,
            card_index=1,
            custom_override=self._cfg,
        )
        self._sample_card.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        sw_lay.addWidget(self._sample_card, 0, Qt.AlignmentFlag.AlignCenter)
        prev_lay.addWidget(self._sample_wrap, 1)

        self._summary_lbl = QLabel("")
        self._summary_lbl.setWordWrap(True)
        self._summary_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        prev_lay.addWidget(self._summary_lbl)

        body.addWidget(prev_frame)
        root.addLayout(body, 1)

        # Footer
        footer = QHBoxLayout()
        footer.setSpacing(8)
        self._hint_lbl = QLabel(tr("studio.hint"))
        footer.addWidget(self._hint_lbl, 1)

        self._btn_reset = GlassButton(tr("studio.reset_all"), radius=10, font_size=9, pad_x=14, pad_y=7)
        self._btn_reset.clicked.connect(self._reset_all_tweaks)
        self._btn_cancel = GlassButton(tr("studio.cancel"), radius=10, font_size=9, pad_x=16, pad_y=7)
        self._btn_cancel.clicked.connect(self._cancel_and_revert)
        self._btn_apply = GlassButton(tr("studio.apply"), accent=QColor("#6366f1"), radius=10, font_size=9, bold=True, pad_x=22, pad_y=7)
        self._btn_apply.clicked.connect(self.accept)
        self._styled_buttons.extend([self._btn_reset, self._btn_cancel, self._btn_apply])

        footer.addWidget(self._btn_reset)
        footer.addWidget(self._btn_cancel)
        footer.addWidget(self._btn_apply)
        root.addLayout(footer)

    # --- Helper widget factories ---
    def _make_scroll_page(self) -> Tuple[SmoothScrollArea, QVBoxLayout]:
        sa = SmoothScrollArea()
        sa.setFrameShape(QFrame.Shape.NoFrame)
        sa.setWidgetResizable(True)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sa.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        inner = QWidget()
        inner.setObjectName("studioClearHost")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(6, 4, 12, 16)
        lay.setSpacing(10)
        sa.setWidget(inner)
        return sa, lay

    def _add_section(self, lay: QVBoxLayout, text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("studioSectionLbl")
        lay.addWidget(lbl)
        self._section_labels.append(lbl)
        return lbl

    def _add_slider_row(
        self,
        lay: QVBoxLayout,
        key: str,
        label: str,
        lo: int,
        hi: int,
        default_val: int,
        fmt_fn: Callable[[int], str],
        on_change: Optional[Callable[[int], None]] = None,
    ) -> QSlider:
        wrap = QVBoxLayout()
        wrap.setSpacing(3)
        top = QHBoxLayout()
        lbl = QLabel(label)
        val_lbl = QLabel(fmt_fn(default_val))
        val_lbl.setMinimumWidth(52)
        val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        val_lbl.setObjectName("studioValLbl")
        btn_rst = QPushButton("↺")
        btn_rst.setObjectName("studioMiniBtn")
        btn_rst.setFixedSize(22, 20)
        btn_rst.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        top.addWidget(lbl, 1)
        top.addWidget(val_lbl)
        top.addWidget(btn_rst)

        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(lo, hi)
        slider.setValue(default_val)

        def _handle(v: int) -> None:
            val_lbl.setText(fmt_fn(v))
            if self._suppress_emit:
                return
            if on_change is not None:
                on_change(v)
            else:
                setattr(self._cfg, key, v)
            self._schedule_preview()

        slider.valueChanged.connect(_handle)
        btn_rst.clicked.connect(lambda: slider.setValue(default_val))
        wrap.addLayout(top)
        wrap.addWidget(slider)
        lay.addLayout(wrap)
        self._sliders[key] = (slider, val_lbl, fmt_fn)
        return slider

    def _add_checkbox(self, lay: QVBoxLayout, key: str, label: str) -> GlassCheckBox:
        cb = GlassCheckBox(label, get_theme(self._theme_id), ui_style=self._style_id)
        cb.setChecked(bool(getattr(self._cfg, key)))

        def _on_t(checked: bool) -> None:
            if self._suppress_emit:
                return
            setattr(self._cfg, key, bool(checked))
            self._schedule_preview()

        cb.toggled.connect(_on_t)
        lay.addWidget(cb)
        self._checkboxes[key] = cb
        return cb

    def _add_chip_group(
        self,
        lay: QVBoxLayout,
        key: str,
        options: List[Tuple[str, str]],
        on_pick: Optional[Callable[[str], None]] = None,
    ) -> None:
        host = QWidget()
        host.setObjectName("studioClearHost")
        fl = FlowLayout(host, margin=0, h_spacing=6, v_spacing=6)
        btns: List[Tuple[str, QPushButton]] = []
        for val, text in options:
            b = QPushButton(text, host)
            b.setObjectName("studioChip")
            b.setCheckable(True)
            b.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            b.setFixedHeight(28)

            def _clicked(_c=False, v=val) -> None:
                if self._suppress_emit:
                    return
                if on_pick is not None:
                    on_pick(v)
                else:
                    setattr(self._cfg, key, v)
                self._sync_chip_group(key, str(getattr(self._cfg, key)) if on_pick is None else v)
                self._schedule_preview()

            b.clicked.connect(_clicked)
            fl.addWidget(b)
            btns.append((val, b))
        lay.addWidget(host)
        self._chip_groups[key] = btns

    def _sync_chip_group(self, key: str, active_val: str) -> None:
        for val, btn in self._chip_groups.get(key, []):
            btn.setChecked(val == active_val)

    # --- Page 0: Styles ---
    def _build_styles_page(self) -> QWidget:
        sa, lay = self._make_scroll_page()
        self._add_section(lay, tr("studio.builtin_styles"))

        self._builtin_host = QWidget()
        self._builtin_host.setObjectName("studioClearHost")
        self._builtin_grid = FlowLayout(self._builtin_host, margin=0, h_spacing=10, v_spacing=10)
        lay.addWidget(self._builtin_host)

        # Toolbar for custom styles
        tb_row = QHBoxLayout()
        tb_row.setSpacing(6)
        self._add_section(lay, tr("studio.my_styles"))
        b_save = GlassButton(tr("studio.save_style"), accent=QColor("#6366f1"), radius=8, font_size=9, bold=True, pad_x=11, pad_y=5)
        b_save.clicked.connect(self._save_current_as_custom_style)
        self._btn_upd_style = GlassButton(tr("studio.update_style"), radius=8, font_size=9, pad_x=10, pad_y=5)
        self._btn_upd_style.clicked.connect(self._update_active_custom_style)
        b_imp = GlassButton(tr("studio.import_style"), radius=8, font_size=9, pad_x=10, pad_y=5)
        b_imp.clicked.connect(self._import_style_json)
        b_exp = GlassButton(tr("studio.export_style"), radius=8, font_size=9, pad_x=10, pad_y=5)
        b_exp.clicked.connect(self._export_style_json)
        b_rst = GlassButton(tr("studio.reset_tweaks"), radius=8, font_size=9, pad_x=10, pad_y=5)
        b_rst.clicked.connect(self._reset_all_tweaks)
        self._styled_buttons.extend([b_save, self._btn_upd_style, b_imp, b_exp, b_rst])
        for b in (b_save, self._btn_upd_style, b_imp, b_exp, b_rst):
            tb_row.addWidget(b)
        tb_row.addStretch()
        lay.addLayout(tb_row)

        self._style_io_status = QLabel("")
        self._style_io_status.setObjectName("studioValLbl")
        self._style_io_status.hide()
        lay.addWidget(self._style_io_status)

        self._custom_styles_host = QWidget()
        self._custom_styles_host.setObjectName("studioClearHost")
        self._custom_styles_grid = FlowLayout(self._custom_styles_host, margin=0, h_spacing=10, v_spacing=10)
        lay.addWidget(self._custom_styles_host)
        lay.addStretch()
        return sa

    def _clear_flow(self, fl: FlowLayout) -> None:
        while fl.count():
            item = fl.takeAt(0)
            w = item.widget() if item else None
            if w is not None:
                w.setParent(None)
                w.deleteLater()

    def _rebuild_styles_page(self) -> None:
        self._clear_flow(self._builtin_grid)
        self._clear_flow(self._custom_styles_grid)
        theme = get_theme(self._theme_id)
        pal = resolve_style_palette(self._style_id, theme, self._cfg)

        for spec in STYLES_LIST:
            card = QFrame(self._builtin_host)
            card.setFixedSize(172, 166)
            is_act = self._style_id == spec.id
            bd = pal.accent if is_act else pal.border
            card.setStyleSheet(
                f"QFrame {{ background: {pal.surface_selected if is_act else pal.surface_bg}; "
                f"border: {'2px' if is_act else '1px'} solid {bd}; border-radius: 10px; }}"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(8, 8, 8, 8)
            cl.setSpacing(5)
            prev = _StylePreviewCanvas(spec.id, theme, CustomizationConfig(), card)
            prev.setFixedSize(156, 98)
            cl.addWidget(prev, 0, Qt.AlignmentFlag.AlignCenter)
            ttl = QLabel(tr(f"style.{spec.id}.name"))
            ttl.setStyleSheet(f"color: {pal.text_primary}; border: none; font-size: 11px; font-weight: 700; background: transparent;")
            cl.addWidget(ttl)
            btn = QPushButton(tr("style_dlg.active_badge") if is_act else tr(f"style.{spec.id}.badge"))
            btn.setObjectName("studioChip")
            btn.setCheckable(True)
            btn.setChecked(is_act)
            btn.setFixedHeight(22)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.clicked.connect(lambda _c=False, sid=spec.id: self._select_builtin_style(sid))
            cl.addWidget(btn)
            self._builtin_grid.addWidget(card)

        self._btn_upd_style.setEnabled(any(x.get("id") == self._style_id for x in self._custom_styles))

        if not self._custom_styles:
            empty = QLabel(tr("studio.my_styles_empty"))
            empty.setWordWrap(True)
            empty.setStyleSheet(f"color: {pal.text_muted}; padding: 10px; font-size: 11px;")
            self._custom_styles_grid.addWidget(empty)
            return

        for raw in self._custom_styles:
            preset = CustomStylePreset.from_dict(raw)
            if preset is None:
                continue
            card = QFrame(self._custom_styles_host)
            card.setFixedSize(172, 188)
            is_act = self._style_id == preset.id
            bd = pal.accent if is_act else pal.border
            card.setStyleSheet(
                f"QFrame {{ background: {pal.surface_selected if is_act else pal.surface_bg}; "
                f"border: {'2px' if is_act else '1px'} solid {bd}; border-radius: 10px; }}"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(8, 8, 8, 8)
            cl.setSpacing(4)
            p_theme = get_theme(preset.theme_id) if (preset.theme_id and preset.theme_id != "keep") else theme
            prev = _StylePreviewCanvas(preset.base_style, p_theme, CustomizationConfig.from_dict(preset.config), card)
            prev.setFixedSize(156, 94)
            cl.addWidget(prev, 0, Qt.AlignmentFlag.AlignCenter)
            ttl = QLabel(preset.name)
            ttl.setStyleSheet(f"color: {pal.text_primary}; border: none; font-size: 11px; font-weight: 700; background: transparent;")
            cl.addWidget(ttl)

            row_act = QHBoxLayout()
            row_act.setSpacing(3)
            b_use = QPushButton("✓" if is_act else "▶")
            b_use.setObjectName("studioChip")
            b_use.setCheckable(True)
            b_use.setChecked(is_act)
            b_use.setFixedHeight(22)
            b_use.clicked.connect(lambda _c=False, p=preset: self._apply_custom_style_preset(p))

            b_ren = QPushButton(tr("studio.rename"))
            b_ren.setObjectName("studioMiniBtn")
            b_ren.setFixedSize(24, 22)
            b_ren.clicked.connect(lambda _c=False, p=preset: self._rename_custom_style(p))

            b_dup = QPushButton(tr("studio.duplicate"))
            b_dup.setObjectName("studioMiniBtn")
            b_dup.setFixedSize(24, 22)
            b_dup.clicked.connect(lambda _c=False, p=preset: self._duplicate_custom_style(p))

            b_del = QPushButton(tr("studio.delete"))
            b_del.setObjectName("studioMiniBtn")
            b_del.setFixedSize(24, 22)
            b_del.clicked.connect(lambda _c=False, sid=preset.id: self._delete_custom_style(sid))

            row_act.addWidget(b_use, 1)
            row_act.addWidget(b_ren)
            row_act.addWidget(b_dup)
            row_act.addWidget(b_del)
            cl.addLayout(row_act)
            self._custom_styles_grid.addWidget(card)

    def _select_builtin_style(self, style_id: str) -> None:
        self._style_id = style_id
        # Reset layout/color overrides cleanly while keeping user's typography if desired
        self._cfg = CustomizationConfig()
        self._sync_all_controls_from_cfg()
        self._rebuild_styles_page()
        self._refresh_chrome_and_preview()
        self._flush_preview_emit()

    def _apply_custom_style_preset(self, preset: CustomStylePreset) -> None:
        self._style_id = preset.id
        self._cfg = CustomizationConfig.from_dict(preset.config)
        if preset.theme_id and preset.theme_id != "keep":
            self._theme_id = preset.theme_id
        self._sync_all_controls_from_cfg()
        self._rebuild_styles_page()
        self._rebuild_themes_swatches()
        self._refresh_chrome_and_preview()
        self._flush_preview_emit()

    def _save_current_as_custom_style(self) -> None:
        dlg = _SaveStyleMetaDialog(
            tr("studio.save_dlg_title"),
            resolve_effective_theme(get_theme(self._theme_id), self._cfg),
            self._style_id,
            base_style=get_base_style_id(self._style_id),
            parent=self,
        )
        if not dlg.exec():
            return
        vals = dlg.values()
        new_id = f"custom_{uuid.uuid4().hex[:8]}"
        preset = CustomStylePreset(
            id=new_id,
            name=vals["name"],
            badge=vals["badge"],
            description=vals["description"],
            base_style=vals["base_style"],
            theme_id=self._theme_id if vals["lock_theme"] else "keep",
            config=self._cfg.to_dict(),
        )
        self._custom_styles.append(preset.to_dict())
        from launcher_styles import set_custom_styles

        set_custom_styles(self._custom_styles)
        self._style_id = new_id
        self.custom_styles_updated.emit(self.get_custom_styles())
        self._rebuild_styles_page()
        self._refresh_chrome_and_preview()
        self._flush_preview_emit()

    def _update_active_custom_style(self) -> None:
        for item in self._custom_styles:
            if item.get("id") == self._style_id:
                item["config"] = self._cfg.to_dict()
                if item.get("theme_id") != "keep":
                    item["theme_id"] = self._theme_id
                from launcher_styles import set_custom_styles

                set_custom_styles(self._custom_styles)
                self.custom_styles_updated.emit(self.get_custom_styles())
                self._rebuild_styles_page()
                self._show_io_status(tr("studio.toast_applied"))
                break

    def _rename_custom_style(self, preset: CustomStylePreset) -> None:
        dlg = _SaveStyleMetaDialog(
            tr("studio.rename_dlg_title"),
            resolve_effective_theme(get_theme(self._theme_id), self._cfg),
            self._style_id,
            name=preset.name,
            badge=preset.badge,
            description=preset.description,
            base_style=preset.base_style,
            lock_theme=preset.theme_id != "keep",
            parent=self,
        )
        if not dlg.exec():
            return
        vals = dlg.values()
        for item in self._custom_styles:
            if item.get("id") == preset.id:
                item["name"] = vals["name"]
                item["badge"] = vals["badge"]
                item["description"] = vals["description"]
                item["base_style"] = vals["base_style"]
                item["theme_id"] = self._theme_id if vals["lock_theme"] else "keep"
                break
        from launcher_styles import set_custom_styles

        set_custom_styles(self._custom_styles)
        self.custom_styles_updated.emit(self.get_custom_styles())
        self._rebuild_styles_page()
        self._refresh_chrome_and_preview()

    def _duplicate_custom_style(self, preset: CustomStylePreset) -> None:
        dup_id = f"custom_{uuid.uuid4().hex[:8]}"
        dup = CustomStylePreset(
            id=dup_id,
            name=f"{preset.name} Copy",
            badge=preset.badge,
            description=preset.description,
            base_style=preset.base_style,
            theme_id=preset.theme_id,
            config=dict(preset.config),
        )
        self._custom_styles.append(dup.to_dict())
        from launcher_styles import set_custom_styles

        set_custom_styles(self._custom_styles)
        self.custom_styles_updated.emit(self.get_custom_styles())
        self._rebuild_styles_page()

    def _delete_custom_style(self, style_id: str) -> None:
        self._custom_styles = [x for x in self._custom_styles if x.get("id") != style_id]
        from launcher_styles import set_custom_styles

        set_custom_styles(self._custom_styles)
        if self._style_id == style_id:
            self._style_id = "glass"
        self.custom_styles_updated.emit(self.get_custom_styles())
        self._rebuild_styles_page()
        self._refresh_chrome_and_preview()
        self._flush_preview_emit()

    def _show_io_status(self, msg: str) -> None:
        self._style_io_status.setText(msg)
        self._style_io_status.show()
        QTimer.singleShot(3500, self._style_io_status.hide)

    def _lower_topmost_for_native(self):
        parent = self.parentWidget()
        set_window_topmost(int(self.winId()), False)
        if parent is not None and parent.isVisible():
            set_window_topmost(int(parent.winId()), False)
        return parent

    def _restore_topmost_after_native(self, parent) -> None:
        if parent is not None and parent.isVisible():
            set_window_topmost(int(parent.winId()), True)
        set_window_topmost(int(self.winId()), True)
        self.raise_()
        self.activateWindow()
        force_foreground_window(int(self.winId()))

    def _export_style_json(self) -> None:
        parent = self._lower_topmost_for_native()
        try:
            default_name = f"aura_style_{get_base_style_id(self._style_id)}.json"
            path, _ = QFileDialog.getSaveFileName(self, tr("studio.export_style"), default_name, "JSON (*.json)")
            if not path:
                return
            bundle = {
                "schema": "aura_style_v1",
                "name": get_style_display_name(self._style_id),
                "base_style": get_base_style_id(self._style_id),
                "theme_id": self._theme_id,
                "custom_theme": next((t for t in self._custom_themes if t.get("id") == self._theme_id), None),
                "config": self._cfg.to_dict(),
            }
            Path(path).write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
            self._show_io_status(tr("studio.export_ok"))
        except Exception as exc:
            self._show_io_status(tr("studio.export_err", exc=exc))
        finally:
            self._restore_topmost_after_native(parent)

    def _import_style_json(self) -> None:
        parent = self._lower_topmost_for_native()
        try:
            path, _ = QFileDialog.getOpenFileName(self, tr("studio.import_style"), "", "JSON (*.json)")
            if not path:
                return
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("Invalid JSON object")
            cfg = CustomizationConfig.from_dict(raw.get("config") or raw)
            name = str(raw.get("name") or Path(path).stem).strip()
            base_s = get_base_style_id(str(raw.get("base_style") or "glass"))
            theme_id = str(raw.get("theme_id") or "keep")
            if isinstance(raw.get("custom_theme"), dict):
                ct = dict(raw["custom_theme"])
                ct["id"] = f"custom_theme_{uuid.uuid4().hex[:8]}"
                if build_custom_theme_spec(ct) is not None:
                    self._custom_themes.append(ct)
                    set_custom_themes(self._custom_themes)
                    theme_id = ct["id"]
                    self.custom_themes_updated.emit(self.get_custom_themes())
            new_id = f"custom_{uuid.uuid4().hex[:8]}"
            preset = CustomStylePreset(
                id=new_id,
                name=name,
                badge="Import",
                base_style=base_s,
                theme_id=theme_id,
                config=cfg.to_dict(),
            )
            self._custom_styles.append(preset.to_dict())
            from launcher_styles import set_custom_styles

            set_custom_styles(self._custom_styles)
            self.custom_styles_updated.emit(self.get_custom_styles())
            self._apply_custom_style_preset(preset)
            self._show_io_status(tr("studio.import_ok", name=name))
        except Exception as exc:
            self._show_io_status(tr("studio.import_err", exc=exc))
        finally:
            self._restore_topmost_after_native(parent)

    # --- Page 1: Colors & Custom Themes ---
    def _build_colors_page(self) -> QWidget:
        sa, lay = self._make_scroll_page()

        self._add_section(lay, tr("studio.themes_sec"))
        self._themes_host = QWidget()
        self._themes_host.setObjectName("studioClearHost")
        self._themes_flow = FlowLayout(self._themes_host, margin=0, h_spacing=6, v_spacing=6)
        lay.addWidget(self._themes_host)

        t_btn_row = QHBoxLayout()
        b_save_theme = GlassButton(tr("studio.save_theme"), radius=8, font_size=9, bold=True, pad_x=11, pad_y=5)
        b_save_theme.clicked.connect(self._save_custom_theme)
        self._styled_buttons.append(b_save_theme)
        t_btn_row.addWidget(b_save_theme)
        t_btn_row.addStretch()
        lay.addLayout(t_btn_row)

        self._add_section(lay, tr("studio.gen_sec"))
        gen_row = QHBoxLayout()
        gen_row.setSpacing(8)
        gen_row.addWidget(QLabel(tr("studio.gen_accent")))
        self._gen_swatch = _ColorSwatchButton(self._gen_accent)
        self._gen_swatch.clicked.connect(self._pick_gen_accent)
        gen_row.addWidget(self._gen_swatch)

        self._gen_mode_dark = QPushButton(tr("studio.gen_dark"))
        self._gen_mode_dark.setObjectName("studioChip")
        self._gen_mode_dark.setCheckable(True)
        self._gen_mode_dark.setChecked(True)
        self._gen_mode_light = QPushButton(tr("studio.gen_light"))
        self._gen_mode_light.setObjectName("studioChip")
        self._gen_mode_light.setCheckable(True)
        self._gen_mode_dark.clicked.connect(lambda: self._set_gen_mode(False))
        self._gen_mode_light.clicked.connect(lambda: self._set_gen_mode(True))
        gen_row.addWidget(self._gen_mode_dark)
        gen_row.addWidget(self._gen_mode_light)

        b_gen = GlassButton(tr("studio.gen_btn"), accent=QColor("#6366f1"), radius=8, font_size=9, bold=True, pad_x=12, pad_y=5)
        b_gen.clicked.connect(self._run_palette_generator)
        self._styled_buttons.append(b_gen)
        gen_row.addWidget(b_gen)
        gen_row.addStretch()
        lay.addLayout(gen_row)

        self._add_section(lay, tr("studio.custom_colors_sec"))
        color_fields = [
            ("color_window_bg", tr("studio.color.window_bg")),
            ("color_window_bg_bot", tr("studio.color.window_bg_bot")),
            ("color_surface", tr("studio.color.surface")),
            ("color_accent", tr("studio.color.accent")),
            ("color_accent2", tr("studio.color.accent2")),
            ("color_border", tr("studio.color.border")),
            ("color_text", tr("studio.color.text")),
            ("color_text_muted", tr("studio.color.text_muted")),
        ]
        for key, label in color_fields:
            row = QHBoxLayout()
            row.setSpacing(8)
            lbl = QLabel(label)
            lbl.setMinimumWidth(160)
            sw = _ColorSwatchButton(getattr(self._cfg, key))
            edit = QLineEdit(getattr(self._cfg, key))
            edit.setPlaceholderText("#RRGGBB")
            edit.setFixedWidth(98)
            rst = QPushButton("↺")
            rst.setObjectName("studioMiniBtn")
            rst.setFixedSize(24, 24)
            rst.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

            sw.clicked.connect(lambda _c=False, k=key: self._pick_color_field(k))
            edit.textEdited.connect(lambda txt, k=key: self._on_color_text_edited(k, txt))
            rst.clicked.connect(lambda _c=False, k=key: self._reset_color_field(k))

            row.addWidget(lbl)
            row.addStretch()
            row.addWidget(sw)
            row.addWidget(edit)
            row.addWidget(rst)
            lay.addLayout(row)
            self._color_rows[key] = (sw, edit)

        self._add_checkbox(lay, "auto_contrast", tr("studio.auto_contrast"))
        b_rst_c = GlassButton(tr("studio.reset_colors"), radius=8, font_size=9, pad_x=12, pad_y=6)
        b_rst_c.clicked.connect(self._reset_custom_colors)
        self._styled_buttons.append(b_rst_c)
        lay.addWidget(b_rst_c, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addStretch()
        return sa

    def _rebuild_themes_swatches(self) -> None:
        self._clear_flow(self._themes_flow)
        for spec in get_all_themes():
            is_act = self._theme_id == spec.id
            wrap = QWidget(self._themes_host)
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.setSpacing(2)
            btn = QPushButton(f"● {get_theme_display_name(spec.id)}", wrap)
            btn.setObjectName("studioChip")
            btn.setCheckable(True)
            btn.setChecked(is_act)
            btn.setFixedHeight(28)
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            sw_c = QColor(spec.swatch)
            sw_lum = 0.299 * sw_c.red() + 0.587 * sw_c.green() + 0.114 * sw_c.blue()
            cur_pal = resolve_style_palette(self._style_id, get_theme(self._theme_id), self._cfg)
            readable = (sw_lum < 140) if cur_pal.is_light else (sw_lum > 95)
            btn.setStyleSheet(f"color: {spec.swatch};" if (not is_act and readable) else "")
            btn.clicked.connect(lambda _c=False, tid=spec.id: self._pick_theme(tid))
            wl.addWidget(btn)
            if is_custom_theme(spec.id):
                d = QPushButton("✕", wrap)
                d.setObjectName("studioMiniBtn")
                d.setFixedSize(20, 28)
                d.clicked.connect(lambda _c=False, tid=spec.id: self._delete_custom_theme(tid))
                wl.addWidget(d)
            self._themes_flow.addWidget(wrap)

    def _pick_theme(self, theme_id: str) -> None:
        self._theme_id = theme_id
        self._rebuild_themes_swatches()
        self._refresh_chrome_and_preview()
        self._schedule_preview()

    def _save_custom_theme(self) -> None:
        eff = resolve_effective_theme(get_theme(self._theme_id), self._cfg)
        dlg = _SaveThemeDialog(eff, self._style_id, parent=self)
        if not dlg.exec():
            return
        name = dlg.theme_name()
        tid = f"custom_theme_{uuid.uuid4().hex[:8]}"
        bg_t = "#{:02x}{:02x}{:02x}".format(*eff.bg_top)
        bg_b = "#{:02x}{:02x}{:02x}".format(*eff.bg_bot)
        bd = "#{:02x}{:02x}{:02x}".format(*eff.border_rgba[:3])
        entry = {
            "id": tid,
            "name": name,
            "bg_top": bg_t,
            "bg_bot": bg_b,
            "accent": eff.accent,
            "accent2": eff.swatch2,
            "is_light": eff.is_light,
            "text_primary": eff.text_primary,
            "border_hex": bd,
        }
        self._custom_themes.append(entry)
        set_custom_themes(self._custom_themes)
        self._theme_id = tid
        self.custom_themes_updated.emit(self.get_custom_themes())
        self._rebuild_themes_swatches()
        self._refresh_chrome_and_preview()
        self._flush_preview_emit()

    def _delete_custom_theme(self, theme_id: str) -> None:
        self._custom_themes = [t for t in self._custom_themes if t.get("id") != theme_id]
        set_custom_themes(self._custom_themes)
        if self._theme_id == theme_id:
            self._theme_id = "violet"
        self.custom_themes_updated.emit(self.get_custom_themes())
        self._rebuild_themes_swatches()
        self._refresh_chrome_and_preview()
        self._flush_preview_emit()

    def _set_gen_mode(self, is_light: bool) -> None:
        self._gen_light = is_light
        self._gen_mode_dark.setChecked(not is_light)
        self._gen_mode_light.setChecked(is_light)

    def _pick_gen_accent(self) -> None:
        parent = self._lower_topmost_for_native()
        try:
            col = QColorDialog.getColor(QColor(self._gen_accent), self, tr("studio.gen_accent"))
            if col.isValid():
                self._gen_accent = col.name().lower()
                self._gen_swatch.set_color(self._gen_accent)
        finally:
            self._restore_topmost_after_native(parent)

    def _run_palette_generator(self) -> None:
        gen = generate_harmonious_palette(self._gen_accent, is_light=self._gen_light)
        for k, v in gen.items():
            setattr(self._cfg, k, v)
        self._sync_all_controls_from_cfg()
        self._schedule_preview()

    def _pick_color_field(self, key: str) -> None:
        parent = self._lower_topmost_for_native()
        try:
            cur = getattr(self._cfg, key) or resolve_style_palette(self._style_id, get_theme(self._theme_id), self._cfg).accent
            col = QColorDialog.getColor(QColor(cur), self, tr(f"studio.color.{key.replace('color_', '')}"))
            if col.isValid():
                hx = col.name().lower()
                setattr(self._cfg, key, hx)
                sw, edit = self._color_rows[key]
                sw.set_color(hx)
                edit.setText(hx)
                self._schedule_preview()
        finally:
            self._restore_topmost_after_native(parent)

    def _on_color_text_edited(self, key: str, text: str) -> None:
        s = text.strip()
        if not s:
            setattr(self._cfg, key, "")
            self._color_rows[key][0].set_color("")
            self._schedule_preview()
            return
        if not s.startswith("#"):
            s = "#" + s
        c = QColor(s)
        if c.isValid() and len(s) in (4, 7):
            hx = c.name().lower()
            setattr(self._cfg, key, hx)
            self._color_rows[key][0].set_color(hx)
            self._schedule_preview()

    def _reset_color_field(self, key: str) -> None:
        setattr(self._cfg, key, "")
        sw, edit = self._color_rows[key]
        sw.set_color("")
        edit.setText("")
        self._schedule_preview()

    def _reset_custom_colors(self) -> None:
        for k in self._color_rows:
            setattr(self._cfg, k, "")
            sw, edit = self._color_rows[k]
            sw.set_color("")
            edit.setText("")
        self._schedule_preview()

    # --- Page 2: Color Grading ---
    def _build_grading_page(self) -> QWidget:
        sa, lay = self._make_scroll_page()
        self._add_section(lay, tr("studio.grading_presets"))
        preset_opts = [(k, tr(f"studio.grade.preset.{k}")) for k in COLOR_GRADING_PRESETS.keys()]
        self._add_chip_group(lay, "_grade_preset", preset_opts, on_pick=self._apply_grade_preset)

        self._add_section(lay, tr("studio.grading_controls"))
        self._add_slider_row(lay, "grade_brightness", tr("studio.grade.brightness"), -50, 50, 0, lambda v: f"{v:+d}")
        self._add_slider_row(lay, "grade_contrast", tr("studio.grade.contrast"), -50, 50, 0, lambda v: f"{v:+d}")
        self._add_slider_row(lay, "grade_saturation", tr("studio.grade.saturation"), -100, 100, 0, lambda v: f"{v:+d}")
        self._add_slider_row(lay, "grade_hue", tr("studio.grade.hue"), -180, 180, 0, lambda v: f"{v:+d}°")
        lay.addWidget(_HueBarWidget())
        self._add_slider_row(lay, "grade_temperature", tr("studio.grade.temperature"), -50, 50, 0, lambda v: f"{v:+d}")
        self._add_slider_row(lay, "grade_tint", tr("studio.grade.tint"), -50, 50, 0, lambda v: f"{v:+d}")
        self._add_slider_row(lay, "grade_gamma", tr("studio.grade.gamma"), 60, 160, 100, lambda v: f"{v / 100.0:.2f}")

        self._add_checkbox(lay, "grade_apply_to_media", tr("studio.grade.apply_media"))
        b_rst = GlassButton(tr("studio.grade.reset"), radius=8, font_size=9, pad_x=12, pad_y=6)
        b_rst.clicked.connect(lambda: self._apply_grade_preset("neutral"))
        self._styled_buttons.append(b_rst)
        lay.addWidget(b_rst, 0, Qt.AlignmentFlag.AlignLeft)
        lay.addStretch()
        return sa

    def _apply_grade_preset(self, preset_id: str) -> None:
        vals = COLOR_GRADING_PRESETS.get(preset_id)
        if not vals:
            return
        for k, v in vals.items():
            setattr(self._cfg, k, v)
        self._sync_all_controls_from_cfg()
        self._sync_chip_group("_grade_preset", preset_id)
        self._schedule_preview()

    # --- Page 3: Typography ---
    def _build_typography_page(self) -> QWidget:
        sa, lay = self._make_scroll_page()
        installed = set(QFontDatabase.families())
        quick = [f for f in _QUICK_FONTS if f in installed] or ["Segoe UI"]

        self._add_section(lay, tr("studio.typo.quick_fonts"))
        self._add_chip_group(
            lay,
            "font_family",
            [(f, f) for f in quick],
            on_pick=self._pick_font_family,
        )

        fam_row = QHBoxLayout()
        fam_row.addWidget(QLabel(tr("studio.typo.family")))
        self._font_combo = QComboBox()
        self._font_combo.setMaxVisibleItems(18)
        for fam in sorted(installed):
            self._font_combo.addItem(fam, fam)
        self._font_combo.activated.connect(self._on_font_combo_activated)
        fam_row.addWidget(self._font_combo, 1)
        lay.addLayout(fam_row)

        self._add_slider_row(lay, "font_scale", tr("studio.typo.scale"), 80, 135, 100, lambda v: f"{v}%")
        self._add_slider_row(lay, "letter_spacing", tr("studio.typo.letter_spacing"), -10, 40, 0, lambda v: f"{v / 10.0:+.1f}px")

        self._add_section(lay, tr("studio.typo.weight"))
        self._add_chip_group(
            lay,
            "font_weight",
            [(w, tr(f"studio.typo.weight.{w}")) for w in ("light", "normal", "medium", "semibold", "bold")],
        )
        self._add_checkbox(lay, "uppercase_titles", tr("studio.typo.uppercase"))
        self._add_checkbox(lay, "mono_meta", tr("studio.typo.mono_meta"))

        self._specimen_box = QFrame()
        self._specimen_box.setObjectName("studioSpecimen")
        sp_lay = QVBoxLayout(self._specimen_box)
        sp_lay.setContentsMargins(14, 12, 14, 12)
        sp_lay.setSpacing(4)
        self._sp_head = QLabel(tr("studio.typo.specimen"))
        self._sp_body = QLabel("The quick brown fox jumps — Быстрый запуск игр и программ")
        self._sp_body.setWordWrap(True)
        self._sp_meta = QLabel(tr("studio.typo.specimen_sub"))
        sp_lay.addWidget(self._sp_head)
        sp_lay.addWidget(self._sp_body)
        sp_lay.addWidget(self._sp_meta)
        lay.addWidget(self._specimen_box)
        lay.addStretch()
        return sa

    def _pick_font_family(self, family: str) -> None:
        self._cfg.font_family = family
        idx = self._font_combo.findData(family)
        if idx >= 0:
            self._font_combo.setCurrentIndex(idx)
        self._sync_chip_group("font_family", family)
        self._schedule_preview()

    def _on_font_combo_activated(self, idx: int) -> None:
        fam = self._font_combo.itemData(idx)
        if fam and not self._suppress_emit:
            self._cfg.font_family = str(fam)
            self._sync_chip_group("font_family", str(fam))
            self._schedule_preview()

    # --- Page 4: Icons & Cards ---
    def _build_icons_page(self) -> QWidget:
        sa, lay = self._make_scroll_page()

        self._add_section(lay, tr("studio.icon.layout_mode"))
        self._add_chip_group(
            lay,
            "card_layout_mode",
            [(k, tr(f"studio.icon.layout.{k}")) for k in ("auto", "poster", "compact", "tactile", "minimal_icon", "banner")],
        )

        self._add_section(lay, tr("studio.icon.shape"))
        self._add_chip_group(
            lay,
            "icon_shape",
            [(k, tr(f"studio.icon.shape.{k}")) for k in ("rounded", "squircle", "circle", "square", "hexagon", "diamond")],
        )

        self._add_section(lay, tr("studio.icon.frame"))
        self._add_chip_group(
            lay,
            "icon_frame",
            [(k, tr(f"studio.icon.frame.{k}")) for k in ("none", "glass", "solid", "accent_ring", "shadow_only")],
        )

        self._add_section(lay, tr("studio.icon.effect"))
        self._add_chip_group(
            lay,
            "icon_effect",
            [(k, tr(f"studio.icon.effect.{k}")) for k in ("original", "vibrant", "soft", "mono_gray", "accent_duotone")],
        )

        self._add_slider_row(lay, "icon_scale", tr("studio.icon.scale"), 65, 135, 100, lambda v: f"{v}%")
        self._add_slider_row(lay, "icon_corner_radius", tr("studio.icon.radius"), 0, 50, 20, lambda v: f"{v}%")

        self._add_section(lay, tr("studio.icon.media_sec"))
        for k, lk in (
            ("show_cover_art", "studio.icon.show_cover"),
            ("show_blurred_backdrop", "studio.icon.show_blurred_bg"),
            ("card_show_title", "studio.icon.show_title"),
            ("card_show_subtitle", "studio.icon.show_subtitle"),
            ("card_show_launch_count", "studio.icon.show_count"),
            ("card_show_running_badge", "studio.icon.show_running"),
            ("card_show_play_button", "studio.icon.show_play"),
            ("card_show_favorite_star", "studio.icon.show_star"),
        ):
            self._add_checkbox(lay, k, tr(lk))
        lay.addStretch()
        return sa

    # --- Page 5: Layout & BG ---
    def _build_layout_page(self) -> QWidget:
        sa, lay = self._make_scroll_page()

        self._add_section(lay, tr("studio.layout.backdrop"))
        self._add_chip_group(
            lay,
            "backdrop_mode",
            [(k, tr(f"studio.layout.bg.{k}")) for k in ("auto", "acrylic", "translucent", "solid", "gradient", "wallpaper")],
        )
        self._add_slider_row(lay, "window_opacity", tr("studio.layout.opacity"), 15, 100, 50, lambda v: f"{v}%")
        self._add_slider_row(lay, "bg_gradient_angle", tr("studio.layout.grad_angle"), 0, 360, 135, lambda v: f"{v}°")

        self._add_section(lay, tr("studio.layout.pattern"))
        self._add_chip_group(
            lay,
            "bg_pattern",
            [(k, tr(f"studio.layout.pat.{k}")) for k in ("auto", "none", "dots", "grid", "diagonal", "scanlines", "hex")],
        )
        self._add_slider_row(lay, "bg_pattern_opacity", tr("studio.layout.pat_opacity"), 0, 100, 35, lambda v: f"{v}%")
        self._add_slider_row(lay, "bg_pattern_spacing", tr("studio.layout.pat_spacing"), 10, 40, 18, lambda v: f"{v}px")

        self._add_section(lay, tr("studio.layout.wallpaper"))
        wp_row = QHBoxLayout()
        self._wp_edit = QLineEdit(self._cfg.bg_image_path)
        self._wp_edit.setPlaceholderText(tr("studio.layout.wp_ph"))
        self._wp_edit.setReadOnly(True)
        b_wp = GlassButton(tr("studio.layout.wp_browse"), radius=8, font_size=9, pad_x=10, pad_y=5)
        b_wp.clicked.connect(self._browse_wallpaper)
        b_wp_clr = GlassButton(tr("studio.layout.wp_clear"), radius=8, font_size=9, pad_x=10, pad_y=5)
        b_wp_clr.clicked.connect(self._clear_wallpaper)
        self._styled_buttons.extend([b_wp, b_wp_clr])
        wp_row.addWidget(self._wp_edit, 1)
        wp_row.addWidget(b_wp)
        wp_row.addWidget(b_wp_clr)
        lay.addLayout(wp_row)
        self._add_chip_group(
            lay,
            "bg_image_fit",
            [(k, tr(f"studio.layout.wp_fit.{k}")) for k in ("cover", "contain", "tile")],
        )
        self._add_slider_row(lay, "bg_image_opacity", tr("studio.layout.wp_opacity"), 10, 100, 55, lambda v: f"{v}%")
        self._add_slider_row(lay, "bg_image_blur", tr("studio.layout.wp_blur"), 0, 30, 6, lambda v: f"{v}px")
        self._add_slider_row(lay, "bg_image_dim", tr("studio.layout.wp_dim"), 0, 85, 35, lambda v: f"{v}%")

        auto_s = tr("studio.auto_val")
        self._add_section(lay, tr("studio.layout.radii_sec"))
        self._add_slider_row(lay, "window_radius", tr("studio.layout.win_radius"), -1, 32, -1, lambda v: auto_s if v < 0 else f"{v}px")
        self._add_slider_row(lay, "card_radius", tr("studio.layout.card_radius"), -1, 32, -1, lambda v: auto_s if v < 0 else f"{v}px")
        self._add_slider_row(lay, "control_radius", tr("studio.layout.ctrl_radius"), -1, 20, -1, lambda v: auto_s if v < 0 else f"{v}px")
        self._add_slider_row(
            lay,
            "border_width",
            tr("studio.layout.border_w"),
            -1,
            35,
            -1,
            lambda v: auto_s if v < 0 else f"{v / 10.0:.1f}px",
            on_change=lambda v: setattr(self._cfg, "border_width", -1.0 if v < 0 else round(v / 10.0, 2)),
        )
        self._add_slider_row(lay, "border_opacity", tr("studio.layout.border_op"), 0, 100, 100, lambda v: f"{v}%")

        self._add_section(lay, tr("studio.layout.grid_sec"))
        self._add_chip_group(
            lay,
            "_density",
            [("auto", tr("studio.layout.density.auto")), ("compact", tr("studio.layout.density.compact")), ("balanced", tr("studio.layout.density.balanced")), ("large", tr("studio.layout.density.large"))],
            on_pick=self._apply_density_preset,
        )
        self._add_slider_row(lay, "card_width", tr("studio.layout.card_w"), 0, 340, 0, lambda v: auto_s if v == 0 else f"{max(120, v)}px")
        self._add_slider_row(lay, "card_height", tr("studio.layout.card_h"), 0, 300, 0, lambda v: auto_s if v == 0 else f"{max(56, v)}px")
        self._add_slider_row(lay, "grid_h_spacing", tr("studio.layout.gap_h"), -1, 36, -1, lambda v: auto_s if v < 0 else f"{max(4, v)}px")
        self._add_slider_row(lay, "grid_v_spacing", tr("studio.layout.gap_v"), -1, 36, -1, lambda v: auto_s if v < 0 else f"{max(4, v)}px")
        self._add_slider_row(lay, "window_padding", tr("studio.layout.padding"), 10, 44, 24, lambda v: f"{v}px")
        self._add_slider_row(lay, "window_width", tr("studio.layout.win_w"), 760, 1680, 1100, lambda v: f"{v}px")
        self._add_slider_row(lay, "window_height", tr("studio.layout.win_h"), 520, 1050, 720, lambda v: f"{v}px")
        self._add_section(lay, tr("studio.layout.position"))
        self._add_chip_group(lay, "window_position", [(k, tr(f"studio.layout.pos.{k}")) for k in ("center", "top", "bottom")])
        lay.addStretch()
        return sa

    def _apply_density_preset(self, preset: str) -> None:
        if preset == "auto":
            self._cfg.card_width = 0
            self._cfg.card_height = 0
            self._cfg.grid_h_spacing = -1
            self._cfg.grid_v_spacing = -1
        elif preset == "compact":
            self._cfg.card_width = 156
            self._cfg.card_height = 186
            self._cfg.grid_h_spacing = 10
            self._cfg.grid_v_spacing = 10
        elif preset == "balanced":
            self._cfg.card_width = 192
            self._cfg.card_height = 232
            self._cfg.grid_h_spacing = 18
            self._cfg.grid_v_spacing = 18
        elif preset == "large":
            self._cfg.card_width = 232
            self._cfg.card_height = 270
            self._cfg.grid_h_spacing = 22
            self._cfg.grid_v_spacing = 22
        self._sync_all_controls_from_cfg()
        self._sync_chip_group("_density", preset)
        self._schedule_preview()

    def _browse_wallpaper(self) -> None:
        parent = self._lower_topmost_for_native()
        try:
            path, _ = QFileDialog.getOpenFileName(
                self,
                tr("studio.layout.wallpaper"),
                "",
                "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
            )
            if path:
                self._cfg.bg_image_path = path
                self._cfg.backdrop_mode = "wallpaper"
                self._wp_edit.setText(path)
                self._sync_chip_group("backdrop_mode", "wallpaper")
                self._schedule_preview()
        finally:
            self._restore_topmost_after_native(parent)

    def _clear_wallpaper(self) -> None:
        self._cfg.bg_image_path = ""
        self._wp_edit.setText("")
        if self._cfg.backdrop_mode == "wallpaper":
            self._cfg.backdrop_mode = "auto"
            self._sync_chip_group("backdrop_mode", "auto")
        self._schedule_preview()

    # --- Page 6: Motion & Chrome ---
    def _build_effects_page(self) -> QWidget:
        sa, lay = self._make_scroll_page()

        self._add_section(lay, tr("studio.fx.open_sec"))
        self._add_chip_group(lay, "instant_open", [(k, tr(f"studio.fx.open.{k}")) for k in ("auto", "on", "off")])
        self._add_slider_row(lay, "anim_speed", tr("studio.fx.speed"), 40, 220, 100, lambda v: f"{v}%")
        self._add_slider_row(lay, "tilt_intensity", tr("studio.fx.tilt_amt"), 0, 180, 100, lambda v: f"{v}%")
        self._add_slider_row(lay, "ambient_glow_intensity", tr("studio.fx.glow_amt"), 0, 180, 100, lambda v: f"{v}%")
        self._add_slider_row(lay, "hover_lift", tr("studio.fx.lift_amt"), 0, 180, 100, lambda v: f"{v}%")

        self._add_section(lay, tr("studio.fx.toggles_sec"))
        for k, lk in (
            ("enable_stagger", "studio.fx.stagger"),
            ("enable_3d_tilt", "studio.fx.tilt"),
            ("enable_card_glare", "studio.fx.glare"),
            ("enable_spotlight_border", "studio.fx.spotlight"),
            ("enable_ambient_glow", "studio.fx.ambient"),
            ("enable_bg_blobs", "studio.fx.blobs"),
            ("enable_search_glow", "studio.fx.search_glow"),
        ):
            self._add_checkbox(lay, k, tr(lk))

        self._add_section(lay, tr("studio.fx.chrome_sec"))
        for k, lk in (
            ("show_logo", "studio.fx.show_logo"),
            ("show_style_button", "studio.fx.show_style_btn"),
            ("show_lang_button", "studio.fx.show_lang_btn"),
            ("show_theme_button", "studio.fx.show_theme_btn"),
            ("show_filter_tabs", "studio.fx.show_tabs"),
            ("show_count_label", "studio.fx.show_count"),
            ("show_sys_widget", "studio.fx.show_sys"),
            ("show_clock", "studio.fx.show_clock"),
            ("show_kb_layout", "studio.fx.show_kb"),
            ("show_power_btn", "studio.fx.show_power"),
        ):
            self._add_checkbox(lay, k, tr(lk))
        lay.addStretch()
        return sa

    # --- Syncing & Preview ---
    def _sync_all_controls_from_cfg(self) -> None:
        self._suppress_emit = True
        try:
            for key, (slider, val_lbl, fmt_fn) in self._sliders.items():
                raw = getattr(self._cfg, key)
                v = -1 if (key == "border_width" and raw < 0) else (int(round(raw * 10)) if key == "border_width" else int(raw))
                slider.setValue(v)
                val_lbl.setText(fmt_fn(v))
            for key, cb in self._checkboxes.items():
                cb.setChecked(bool(getattr(self._cfg, key)))
            for key in self._chip_groups:
                if hasattr(self._cfg, key):
                    self._sync_chip_group(key, str(getattr(self._cfg, key)))
            for key, (sw, edit) in self._color_rows.items():
                val = getattr(self._cfg, key)
                sw.set_color(val)
                edit.setText(val)
            idx = self._font_combo.findData(self._cfg.font_family)
            if idx >= 0:
                self._font_combo.setCurrentIndex(idx)
            self._wp_edit.setText(self._cfg.bg_image_path)
        finally:
            self._suppress_emit = False

    def _switch_tab(self, idx: int) -> None:
        self._stack.setCurrentIndex(idx)
        for i, key in enumerate(self._TAB_KEYS):
            self._nav_buttons[key].setChecked(i == idx)

    def _schedule_preview(self) -> None:
        self._refresh_chrome_and_preview()
        self._emit_timer.start()

    def _flush_preview_emit(self) -> None:
        self.preview_changed.emit(self._style_id, self._theme_id, self._cfg.to_dict())

    def _refresh_chrome_and_preview(self) -> None:
        raw_theme = get_theme(self._theme_id)
        eff_theme = resolve_effective_theme(raw_theme, self._cfg)
        pal = resolve_style_palette(self._style_id, raw_theme, self._cfg)
        base_sid = get_base_style_id(self._style_id)
        font_css = get_ui_font_css(self._cfg)

        self._mini_preview.set_state(self._style_id, raw_theme, self._cfg)
        self._sample_card.apply_theme(eff_theme)
        self._sample_card.set_custom_override(self._cfg)
        self._sample_card.apply_ui_style(self._style_id)

        # Keep sample card scaled nicely inside the 256px preview column
        if self._sample_card.width() > 236:
            self._sample_card.setFixedWidth(236)

        style_name = get_style_display_name(self._style_id)
        theme_name = get_theme_display_name(self._theme_id)
        badge_txt = f"{style_name}  •  {theme_name}"
        if not self._cfg.is_grading_neutral():
            badge_txt += f"  •  {tr('studio.grade.active_badge')}"
        self._active_badge.setText(badge_txt)
        self._summary_lbl.setText(
            f"{self._cfg.font_family}  {self._cfg.font_scale}%  •  "
            f"{tr(f'studio.icon.shape.{self._cfg.icon_shape}')}  •  "
            f"{tr(f'studio.layout.bg.{pal.backdrop_mode}')}"
        )

        # Specimen typography box
        self._sp_head.setFont(make_ui_font(12, bold=True, custom=self._cfg))
        self._sp_body.setFont(make_ui_font(9.5, custom=self._cfg))
        self._sp_meta.setFont(make_ui_font(8.5, mono=self._cfg.mono_meta, custom=self._cfg))
        self._sp_head.setText(tr("studio.typo.specimen").upper() if self._cfg.uppercase_titles else tr("studio.typo.specimen"))

        dlg_bg = pal.window_bg
        dlg_r = max(6, min(22, pal.window_radius))
        bd_w = "2px" if base_sid == "tactile" else "1.2px"
        for b in self._styled_buttons:
            b.apply_theme(eff_theme)
            b.set_ui_style(self._style_id)
            b.set_light_mode(pal.is_light)
        self._btn_apply.set_accent(parse_qcolor(pal.accent))
        for cb in self._checkboxes.values():
            cb._theme = eff_theme
            cb.set_ui_style(self._style_id)

        chip_bg = ("#eef1f6" if pal.is_light else "#1f2330") if base_sid == "glass" else pal.surface_bg
        popup_bg = pal.window_bg
        fw = max(500, pal.font_weight)
        self.setStyleSheet(
            f"""
            #studioContainer {{
                background-color: {dlg_bg};
                border: {bd_w} solid {pal.accent};
                border-radius: {dlg_r}px;
            }}
            #studioClearHost {{
                background: transparent;
                border: none;
            }}
            #studioNav, #studioPreviewPane {{
                background-color: {pal.recessed_bg};
                border: 1px solid {pal.border};
                border-radius: 12px;
            }}
            #studioSampleWrap, #studioSpecimen {{
                background-color: {chip_bg};
                border: 1px solid {pal.border};
                border-radius: 10px;
            }}
            QLabel {{
                color: {pal.text_muted};
                font-family: {font_css};
                font-size: 12px;
                font-weight: {fw};
                background: transparent;
            }}
            #studioSectionLbl {{
                color: {pal.accent};
                font-size: 12px;
                font-weight: 700;
                margin-top: 6px;
            }}
            #studioValLbl {{
                color: {pal.text_primary};
                font-size: 12px;
                font-weight: 700;
            }}
            #studioBadge {{
                color: {pal.text_primary};
                background-color: {chip_bg};
                border: 1px solid {pal.border};
                border-radius: 8px;
                padding: 4px 10px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton#studioNavBtn {{
                background-color: transparent;
                border: 1px solid transparent;
                border-radius: 8px;
                color: {pal.text_muted};
                font-family: {font_css};
                font-size: 13px;
                font-weight: {fw};
                text-align: left;
                padding-left: 10px;
            }}
            QPushButton#studioNavBtn:hover {{
                background-color: {pal.surface_hover};
                color: {pal.text_primary};
            }}
            QPushButton#studioNavBtn:checked {{
                background-color: {pal.accent};
                color: {pal.text_on_accent};
                font-weight: 700;
            }}
            QPushButton#studioChip {{
                background-color: {chip_bg};
                border: 1px solid {pal.border};
                border-radius: 7px;
                color: {pal.text_primary};
                font-family: {font_css};
                font-size: 12px;
                font-weight: {fw};
                padding: 2px 11px;
            }}
            QPushButton#studioChip:hover {{
                border-color: {pal.accent};
            }}
            QPushButton#studioChip:checked {{
                background-color: {pal.accent};
                border-color: {pal.accent};
                color: {pal.text_on_accent};
                font-weight: 700;
            }}
            QPushButton#studioMiniBtn {{
                background-color: {chip_bg};
                border: 1px solid {pal.border};
                border-radius: 6px;
                color: {pal.text_muted};
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton#studioMiniBtn:hover {{
                color: {pal.text_primary};
                border-color: {pal.accent};
            }}
            QLineEdit, QComboBox {{
                background-color: {chip_bg};
                border: 1px solid {pal.input_border};
                border-radius: 7px;
                padding: 4px 8px;
                color: {pal.text_primary};
                font-family: {font_css};
                font-size: 12px;
                font-weight: {fw};
            }}
            QComboBox QAbstractItemView {{
                background-color: {popup_bg};
                color: {pal.text_primary};
                selection-background-color: {pal.accent};
                selection-color: {pal.text_on_accent};
                border: 1px solid {pal.border};
                outline: 0;
            }}
            QSlider::groove:horizontal {{
                height: 5px;
                background: {pal.divider};
                border-radius: 3px;
            }}
            QSlider::sub-page:horizontal {{
                background: {pal.accent};
                border-radius: 3px;
            }}
            QSlider::handle:horizontal {{
                width: 14px;
                height: 14px;
                margin: -5px 0;
                border-radius: 7px;
                background: {pal.text_primary};
                border: 1.5px solid {pal.accent};
            }}
            """
        )
        self._title_lbl.setStyleSheet(f"color: {pal.text_primary}; font-size: 16px; font-weight: 700; font-family: {font_css};")
        self._sub_lbl.setStyleSheet(f"color: {pal.text_muted}; font-size: 12px; font-weight: {fw}; font-family: {font_css};")
        self._sp_head.setStyleSheet(f"color: {pal.text_primary}; background: transparent;")
        self._sp_body.setStyleSheet(f"color: {pal.text_primary}; background: transparent;")
        self._sp_meta.setStyleSheet(f"color: {pal.text_muted}; background: transparent;")

    def _toggle_peek(self, checked: bool) -> None:
        self._peeking = checked
        self.setWindowOpacity(0.22 if checked else 1.0)

    def _reset_all_tweaks(self) -> None:
        self._cfg = CustomizationConfig()
        self._sync_all_controls_from_cfg()
        self._refresh_chrome_and_preview()
        self._flush_preview_emit()

    def _cancel_and_revert(self) -> None:
        from launcher_styles import set_custom_styles

        set_custom_themes(self._orig_custom_themes)
        set_custom_styles(self._orig_custom_styles)
        self._custom_themes = [dict(x) for x in self._orig_custom_themes]
        self._custom_styles = [dict(x) for x in self._orig_custom_styles]
        self.custom_themes_updated.emit(self.get_custom_themes())
        self.custom_styles_updated.emit(self.get_custom_styles())
        self.preview_changed.emit(self._orig_style_id, self._orig_theme_id, self._orig_cfg.to_dict())
        self.reject()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._cancel_and_revert()
            event.accept()
            return
        super().keyPressEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        parent = self.parentWidget()
        screen = (
            QApplication.screenAt(parent.frameGeometry().center())
            if (parent and parent.isVisible())
            else QApplication.primaryScreen()
        )
        if parent is not None and parent.isVisible():
            pg = parent.frameGeometry()
            x = pg.x() + (pg.width() - self.width()) // 2
            y = pg.y() + (pg.height() - self.height()) // 2
        elif screen is not None:
            av = screen.availableGeometry()
            x = av.x() + (av.width() - self.width()) // 2
            y = av.y() + (av.height() - self.height()) // 2
        else:
            x, y = self.x(), self.y()
        if screen is not None:
            av = screen.availableGeometry()
            x = max(av.left() + 8, min(av.right() - self.width() - 8, x))
            y = max(av.top() + 8, min(av.bottom() - self.height() - 8, y))
        self.move(x, y)

        set_window_topmost(int(self.winId()), True)
        self.raise_()
        self.activateWindow()
        force_foreground_window(int(self.winId()))
        self.setWindowOpacity(0.0)
        self._fade_anim.stop()
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.start()
