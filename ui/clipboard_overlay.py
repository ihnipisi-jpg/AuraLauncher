import ctypes
import time
from ctypes import wintypes
from pathlib import Path
from typing import List, Optional

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from clipboard_manager import ClipboardEntry, ClipboardManager, MAX_CLIPBOARD_ITEMS
from i18n import format_rel_time as _format_rel_time, tr
from launcher_styles import get_base_style_id, get_launcher_style, resolve_style_palette
from process_tracker import focus_window
from themes import ThemeSpec, get_theme
from ui.media_fx import parse_qcolor
from ui.widgets import AuraLogoWidget, CLOCK_144, GlassButton, SmoothScrollArea, _damp
from ui.win_glass import apply_window_backdrop, force_foreground_window

user32 = ctypes.windll.user32


def _send_ctrl_v() -> None:
    """Simulate Ctrl+V cleanly so the chosen clipboard entry pastes into the previous app."""
    VK_CONTROL = 0x11
    VK_V = 0x56
    KEYEVENTF_KEYUP = 0x0002
    try:
        user32.keybd_event(VK_CONTROL, 0, 0, 0)
        user32.keybd_event(VK_V, 0, 0, 0)
        user32.keybd_event(VK_V, 0, KEYEVENTF_KEYUP, 0)
        user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
    except Exception:
        pass


class _ClipboardItemCard(QWidget):
    """Frosted-glass card for a single clipboard entry."""

    selected_for_paste = pyqtSignal(ClipboardEntry)
    pin_toggled = pyqtSignal(str)
    delete_clicked = pyqtSignal(str)
    pin_to_screen_clicked = pyqtSignal(ClipboardEntry)

    def __init__(
        self,
        entry: ClipboardEntry,
        slot_num: int,
        selected: bool = False,
        theme: Optional[ThemeSpec] = None,
        ui_style: str = "glass",
        parent=None,
    ):
        super().__init__(parent)
        self.entry = entry
        self._slot_num = slot_num
        self._selected = selected
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._ui_style: str = get_base_style_id(ui_style)
        self._hover = 0.0
        self._hover_target = 0.0
        self._thumb: Optional[QPixmap] = None

        self._pin_rect = QRectF()
        self._del_rect = QRectF()
        self._pin_overlay_rect = QRectF()
        self._pin_overlay_hover = False

        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setMouseTracking(True)

        if entry.kind == "image" and entry.image_path and Path(entry.image_path).exists():
            pm = QPixmap(entry.image_path)
            if not pm.isNull():
                self._thumb = pm
            self.setFixedHeight(104)
        else:
            lines = [ln.strip() for ln in entry.text.strip().splitlines() if ln.strip()]
            self.setFixedHeight(84 if len(lines) >= 2 or len(entry.text.strip()) > 48 else 64)

    def set_selected(self, selected: bool) -> None:
        if self._selected != selected:
            self._selected = selected
            self.update()

    def set_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        self.update()

    def set_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self.update()

    def _step(self, dt: float) -> bool:
        self._hover = _damp(self._hover, self._hover_target, 18.0, dt)
        if abs(self._hover - self._hover_target) < 0.004:
            self._hover = self._hover_target
            self.update()
            return False
        self.update()
        return True

    def enterEvent(self, event) -> None:
        self._hover_target = 1.0
        CLOCK_144.add(self._step)
        super().enterEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self.entry.kind == "image" and not self._pin_overlay_rect.isNull():
            hov = self._pin_overlay_rect.contains(event.position())
            if hov != self._pin_overlay_hover:
                self._pin_overlay_hover = hov
                self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover_target = 0.0
        if self._pin_overlay_hover:
            self._pin_overlay_hover = False
        CLOCK_144.add(self._step)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pt = event.position()
            if self._del_rect.contains(pt):
                self.delete_clicked.emit(self.entry.id)
                return
            if self._pin_rect.contains(pt):
                self.pin_toggled.emit(self.entry.id)
                return
            if self.entry.kind == "image" and self._pin_overlay_rect.contains(pt):
                self.pin_to_screen_clicked.emit(self.entry)
                return
            self.selected_for_paste.emit(self.entry)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        sid = self._ui_style
        t = self._theme
        pal = resolve_style_palette(sid, t)
        accent_q = parse_qcolor(t.swatch if sid == "glass" else pal.accent)
        ring_q = parse_qcolor(t.accent if sid == "glass" else pal.accent)

        if sid == "tactile":
            rect = QRectF(1.5, 1.5, self.width() - 5.5, self.height() - 6.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(parse_qcolor(pal.ink_shadow))
            p.drawRoundedRect(rect.translated(2.5, 2.8), 8.0, 8.0)
            p.setBrush(parse_qcolor(pal.surface_hover if (self._selected or self._hover > 0.2) else pal.surface_bg))
            p.drawRoundedRect(rect, 8.0, 8.0)
            card_r = 8.0
        elif sid == "obsidian":
            rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(parse_qcolor(pal.surface_selected if self._selected else (pal.surface_hover if self._hover > 0.2 else pal.surface_bg)))
            p.drawRoundedRect(rect, 6.0, 6.0)
            if self._selected:
                p.setBrush(ring_q)
                p.drawRect(QRectF(rect.left() + 1.0, rect.top() + 9.0, 2.5, rect.height() - 18.0))
            card_r = 6.0
        else:
            rect = QRectF(1.5, 1.5, self.width() - 3.0, self.height() - 3.0)
            if t.is_light:
                bg_alpha = int(175 + self._hover * 35 + (25 if self._selected else 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, min(245, bg_alpha)))
            else:
                bg_alpha = int(28 + self._hover * 20 + (18 if self._selected else 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 255, 255, bg_alpha))
            p.drawRoundedRect(rect, 14, 14)
            card_r = 14.0

        # Slot number badge (1..9 shortcut hint)
        badge_rect = QRectF(rect.left() + 10, rect.top() + 10, 22, 22)
        badge_r = 4.0 if sid != "glass" else 7.0
        if sid == "glass":
            p.setBrush(QColor(accent_q.red(), accent_q.green(), accent_q.blue(), 200 if self._selected else 115))
            p.setPen(Qt.PenStyle.NoPen)
            p.setFont(QFont("Segoe UI Variable", 8, QFont.Weight.DemiBold))
            p.drawRoundedRect(badge_rect, badge_r, badge_r)
            p.setPen(QColor(255, 255, 255, 245))
        else:
            p.setBrush(ring_q if self._selected else parse_qcolor(pal.recessed_bg))
            p.setPen(QPen(parse_qcolor(pal.border), 1.0))
            p.drawRoundedRect(badge_rect, badge_r, badge_r)
            p.setPen(parse_qcolor(pal.text_on_accent if self._selected else pal.text_primary))
            p.setFont(QFont("Cascadia Mono", 8, QFont.Weight.Bold) if sid == "tactile" else QFont("Segoe UI Variable", 8, QFont.Weight.DemiBold))
        p.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, str(self._slot_num))

        # Action buttons (Pin + Delete) at top-right
        self._del_rect = QRectF(rect.right() - 30, rect.top() + 8, 22, 22)
        self._pin_rect = QRectF(rect.right() - 56, rect.top() + 8, 22, 22)

        if self.entry.pinned or self._hover > 0.05:
            p.save()
            p.setOpacity(1.0 if self.entry.pinned else self._hover)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(15, 23, 42, 22) if t.is_light else QColor(255, 255, 255, 28))
            p.drawRoundedRect(self._pin_rect, 7, 7)
            p.setPen(QColor("#d97706" if t.is_light else "#fde047") if self.entry.pinned else (QColor(51, 65, 85, 210) if t.is_light else QColor(226, 232, 240, 210)))
            p.setFont(QFont("Segoe UI Symbol", 10))
            p.drawText(self._pin_rect, Qt.AlignmentFlag.AlignCenter, "★" if self.entry.pinned else "☆")
            p.restore()

        if self._hover > 0.05:
            p.save()
            p.setOpacity(self._hover)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(239, 68, 68, 165))
            p.drawRoundedRect(self._del_rect, 7, 7)
            p.setPen(QColor(255, 255, 255, 240))
            p.setFont(QFont("Segoe UI Variable", 9, QFont.Weight.DemiBold))
            p.drawText(self._del_rect, Qt.AlignmentFlag.AlignCenter, "✕")
            p.restore()

        # Content area
        content_left = rect.left() + 42
        content_right = rect.right() - 62
        content_w = max(40.0, content_right - content_left)
        txt_primary = parse_qcolor(pal.text_primary)
        txt_muted = parse_qcolor(pal.text_muted)

        if self.entry.kind == "image" and self._thumb is not None:
            thumb_rect = QRectF(content_left, rect.top() + 10, 112, rect.height() - 20)
            clip = QPainterPath()
            clip.addRoundedRect(thumb_rect, 9, 9)
            p.save()
            p.setClipPath(clip)
            scaled = self._thumb.scaled(
                int(thumb_rect.width()),
                int(thumb_rect.height()),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            sx = (scaled.width() - int(thumb_rect.width())) // 2
            sy = (scaled.height() - int(thumb_rect.height())) // 2
            p.drawPixmap(thumb_rect.toRect(), scaled, scaled.rect().adjusted(sx, sy, -sx, -sy))
            p.restore()

            info_x = thumb_rect.right() + 12
            p.setPen(txt_primary)
            p.setFont(QFont("Segoe UI Variable", 10, QFont.Weight.DemiBold))
            p.drawText(QRectF(info_x, rect.top() + 12, rect.right() - info_x - 62, 22), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, tr("clip.image"))
            p.setPen(txt_muted)
            p.setFont(QFont("Segoe UI Variable", 8))
            p.drawText(
                QRectF(info_x, rect.top() + 34, rect.right() - info_x - 10, 18),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                f"{self.entry.image_size}  •  {_format_rel_time(self.entry.timestamp)}",
            )

            # Bonus button: "Pin on top"
            btn_font = QFont("Segoe UI Variable", 8, QFont.Weight.DemiBold)
            p.setFont(btn_font)
            btn_label = tr("pin.clip_btn")
            fm_btn = QFontMetrics(btn_font)
            btn_w = min(max(120.0, fm_btn.horizontalAdvance(btn_label) + 22.0), max(120.0, rect.right() - info_x - 12.0))
            self._pin_overlay_rect = QRectF(info_x, rect.bottom() - 34.0, btn_w, 24.0)
            p.setPen(
                QPen(
                    QColor(ring_q.red(), ring_q.green(), ring_q.blue(), 220 if self._pin_overlay_hover else 140),
                    1.0,
                )
            )
            p.setBrush(
                QColor(accent_q.red(), accent_q.green(), accent_q.blue(), 95 if self._pin_overlay_hover else 42)
            )
            p.drawRoundedRect(self._pin_overlay_rect, 8.0, 8.0)
            p.setPen(txt_primary)
            p.drawText(self._pin_overlay_rect, Qt.AlignmentFlag.AlignCenter, btn_label)
        else:
            text_font = QFont("Segoe UI Variable", 10)
            p.setFont(text_font)
            p.setPen(txt_primary)
            fm = QFontMetrics(text_font)

            raw_lines = [ln.strip() for ln in self.entry.text.strip().splitlines() if ln.strip()]
            display_lines = raw_lines[:2]
            if len(display_lines) == 1 and fm.horizontalAdvance(display_lines[0]) > content_w:
                s = display_lines[0]
                cut = max(1, int(len(s) * (content_w / max(1, fm.horizontalAdvance(s)))))
                display_lines = [s[:cut], s[cut:].strip()]

            y_cursor = rect.top() + 10
            for ln in display_lines[:2]:
                elided = fm.elidedText(ln, Qt.TextElideMode.ElideRight, int(content_w))
                p.drawText(QRectF(content_left, y_cursor, content_w, 20), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)
                y_cursor += 20

            # Timestamp footer
            p.setPen(txt_muted)
            p.setFont(QFont("Segoe UI Variable", 8))
            chars_info = tr("clip.chars", n=len(self.entry.text))
            p.drawText(
                QRectF(content_left, rect.bottom() - 22, content_w, 18),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                f"{_format_rel_time(self.entry.timestamp)}  •  {chars_info}",
            )

        # Border / active focus ring
        if sid == "tactile":
            p.setPen(QPen(ring_q if self._selected else parse_qcolor(pal.border), 2.0 if self._selected else 1.4))
        elif sid == "obsidian":
            p.setPen(QPen(ring_q if self._selected else parse_qcolor(pal.border_hover if self._hover > 0.2 else pal.border), 1.3 if self._selected else 1.0))
        elif self._selected:
            p.setPen(QPen(QColor(ring_q.red(), ring_q.green(), ring_q.blue(), 235), 2.0))
        elif t.is_light:
            p.setPen(QPen(QColor(15, 23, 42, int(34 + self._hover * 48)), 1.1))
        else:
            p.setPen(QPen(QColor(255, 255, 255, int(38 + self._hover * 52)), 1.1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, card_r, card_r)


class ClipboardOverlay(QWidget):
    """AURA frosted-glass clipboard history overlay (up to 15 copies, Alt + V)."""

    pin_image_requested = pyqtSignal(str)

    def __init__(self, manager: ClipboardManager):
        super().__init__(None)
        self.manager = manager
        self._theme: ThemeSpec = get_theme("violet")
        self._ui_style: str = "glass"
        self._glass_applied = False
        self._prev_hwnd: int = 0
        self._cards: List[_ClipboardItemCard] = []
        self._selected_index: int = 0
        self._alpha = 0.0
        self._alpha_target = 0.0
        self._hiding = False

        self.setWindowTitle(tr("clip.win_title"))
        self.resize(450, 560)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self._build_ui()
        self.manager.history_changed.connect(self._refresh_list)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        # Header
        top = QHBoxLayout()
        top.setSpacing(8)
        self.logo_mark = AuraLogoWidget(size=22, theme=self._theme, glow=True, parent=self)
        self.title_lbl = QLabel(tr("clip.title"))
        self.count_lbl = QLabel(f"0 / {MAX_CLIPBOARD_ITEMS}")
        self.btn_clear = GlassButton(tr("clip.clear"), radius=10, font_size=9, pad_x=11, pad_y=5)
        self.btn_clear.setToolTip(tr("clip.clear_tt"))
        self.btn_clear.clicked.connect(self.manager.clear_unpinned)

        top.addWidget(self.logo_mark)
        top.addWidget(self.title_lbl)
        top.addWidget(self.count_lbl)
        top.addStretch()
        top.addWidget(self.btn_clear)
        layout.addLayout(top)

        # Live Search
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(tr("clip.search_ph"))
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._refresh_list)
        self.search_input.installEventFilter(self)
        layout.addWidget(self.search_input)

        # Scrollable list
        self.scroll = SmoothScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.list_host = QWidget()
        self.list_host.setStyleSheet("background: transparent;")
        self.list_layout = QVBoxLayout(self.list_host)
        self.list_layout.setContentsMargins(0, 0, 4, 0)
        self.list_layout.setSpacing(8)
        self.list_layout.addStretch()
        self.scroll.setWidget(self.list_host)
        layout.addWidget(self.scroll, 1)

        # Footer hint
        self.hint_lbl = QLabel(tr("clip.hint"))
        self.hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.hint_lbl)

        self.apply_theme(self._theme)

    def apply_language(self) -> None:
        self.setWindowTitle(tr("clip.win_title"))
        self.title_lbl.setText(tr("clip.title"))
        self.btn_clear.setText(tr("clip.clear"))
        self.btn_clear.setToolTip(tr("clip.clear_tt"))
        self.search_input.setPlaceholderText(tr("clip.search_ph"))
        self.hint_lbl.setText(tr("clip.hint"))
        self._refresh_list()

    def apply_ui_style(self, style_id: str) -> None:
        self._ui_style = get_launcher_style(style_id).id
        self.apply_theme(self._theme)

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        t = theme
        sid = self._ui_style
        pal = resolve_style_palette(sid, t)
        self.logo_mark.set_ui_style(sid)
        self.logo_mark.apply_theme(t)
        self.title_lbl.setStyleSheet(
            f'color: {pal.text_primary}; font-family: "Segoe UI Variable", "Segoe UI"; font-size: 13px; font-weight: 700; letter-spacing: 2px;'
        )
        self.count_lbl.setStyleSheet(
            f'color: {pal.accent}; font-family: "Segoe UI Variable", "Segoe UI"; font-size: 11px; font-weight: 600;'
        )
        self.btn_clear.apply_theme(t)
        self.btn_clear.set_ui_style(sid)
        self.btn_clear.set_light_mode(pal.is_light)
        inp_r = 6 if sid == "obsidian" else (8 if sid == "tactile" else 13)
        inp_bw = "1.5px" if sid == "tactile" else "1px"
        self.search_input.setStyleSheet(
            f"""
            QLineEdit {{
                background-color: {pal.input_bg};
                border: {inp_bw} solid {pal.input_border};
                border-radius: {inp_r}px;
                padding: 8px 14px;
                color: {pal.text_primary};
                font-family: "Segoe UI Variable", "Segoe UI";
                font-size: 12px;
            }}
            QLineEdit:focus {{
                background-color: {pal.input_focus_bg};
                border: {inp_bw} solid {pal.input_focus_border};
            }}
            """
        )
        self.scroll.setStyleSheet(
            f"""
            QScrollArea {{ background: transparent; }}
            QScrollBar:vertical {{
                background: {pal.sb_bg};
                width: 10px;
                margin: 2px;
                border-radius: 5px;
            }}
            QScrollBar::handle:vertical {{
                background: {pal.sb_handle};
                border-radius: 5px;
                min-height: 40px;
            }}
            QScrollBar::handle:vertical:hover {{
                background: {pal.sb_hover};
            }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical,
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                background: transparent;
                height: 0px;
            }}
            """
        )
        self.hint_lbl.setStyleSheet(
            f'color: {pal.text_muted}; font-family: "Segoe UI Variable", "Segoe UI"; font-size: 10px;'
        )
        for card in self._cards:
            card.set_ui_style(sid)
            card.set_theme(t)
        if self._glass_applied:
            apply_window_backdrop(int(self.winId()), sid, t)
        self.update()

    def _step_fade(self, dt: float) -> bool:
        speed = 22.0 if self._alpha_target > 0.5 else 26.0
        self._alpha = _damp(self._alpha, self._alpha_target, speed, dt)
        if abs(self._alpha - self._alpha_target) < 0.01:
            self._alpha = self._alpha_target
            self.setWindowOpacity(self._alpha)
            if self._hiding and self._alpha <= 0.01:
                self._hiding = False
                self.hide()
            return False
        self.setWindowOpacity(self._alpha)
        return True

    def toggle(self) -> None:
        if self.isVisible() and not self._hiding and self._alpha_target > 0.5:
            self.hide_overlay()
        else:
            self.show_overlay()

    def show_overlay(self) -> None:
        # Remember the currently focused window so we can paste directly into it!
        self._prev_hwnd = int(user32.GetForegroundWindow())
        self._hiding = False

        self.search_input.blockSignals(True)
        self.search_input.clear()
        self.search_input.blockSignals(False)
        self._refresh_list()

        # Position cleanly on active screen (near cursor, clamped inside screen bounds)
        cursor = QCursor.pos()
        screen = QApplication.screenAt(cursor) or QApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            x = max(avail.left() + 16, min(avail.right() - self.width() - 16, cursor.x() - self.width() // 2))
            y = max(avail.top() + 16, min(avail.bottom() - self.height() - 16, cursor.y() - 60))
            self.move(x, y)

        if get_launcher_style(self._ui_style).instant_open:
            self._alpha = 1.0
            self._alpha_target = 1.0
            self.setWindowOpacity(1.0)
            self.show()
            self.raise_()
            self.activateWindow()
            force_foreground_window(int(self.winId()))
            self.search_input.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
            return

        self._alpha = 0.0
        self._alpha_target = 1.0
        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self.activateWindow()
        force_foreground_window(int(self.winId()))
        self.search_input.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        CLOCK_144.add(self._step_fade)

    def hide_overlay(self) -> None:
        if not self.isVisible() or self._hiding:
            return
        if get_launcher_style(self._ui_style).instant_open:
            self._alpha = 0.0
            self._alpha_target = 0.0
            self._hiding = False
            self.hide()
            return
        self._hiding = True
        self._alpha_target = 0.0
        CLOCK_144.add(self._step_fade)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._glass_applied:
            self._glass_applied = True
            apply_window_backdrop(int(self.winId()), self._ui_style, self._theme)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange:
            if not self.isActiveWindow() and self.isVisible() and not self._hiding:
                self.hide_overlay()

    def _refresh_list(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        self._cards.clear()

        q = self.search_input.text().strip().lower()
        entries = self.manager.entries
        self.count_lbl.setText(f"{len(entries)} / {MAX_CLIPBOARD_ITEMS}")

        filtered: List[ClipboardEntry] = []
        for e in entries:
            if not q:
                filtered.append(e)
            elif e.kind == "text" and q in e.text.lower():
                filtered.append(e)
            elif e.kind == "image" and any(k in q for k in ("image", "img", "screen", "изобр", "скрин")):
                filtered.append(e)

        if not filtered:
            pal = resolve_style_palette(self._ui_style, self._theme)
            empty = QLabel(tr("clip.empty"))
            empty.setWordWrap(True)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet(
                f'color: {pal.text_muted}; font-family: "Segoe UI Variable", "Segoe UI"; font-size: 13px; padding: 48px 16px;'
            )
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch()
            self._selected_index = -1
            return

        for idx, entry in enumerate(filtered):
            card = _ClipboardItemCard(
                entry,
                slot_num=idx + 1,
                selected=(idx == 0),
                theme=self._theme,
                ui_style=self._ui_style,
                parent=self.list_host,
            )
            card.selected_for_paste.connect(self._paste_entry)
            card.pin_toggled.connect(self.manager.toggle_pin)
            card.delete_clicked.connect(self.manager.remove)
            card.pin_to_screen_clicked.connect(self._pin_entry_to_screen)
            self.list_layout.addWidget(card)
            self._cards.append(card)
        self.list_layout.addStretch()
        self._selected_index = 0

    def _pin_entry_to_screen(self, entry: ClipboardEntry) -> None:
        if entry.kind != "image" or not entry.image_path:
            return
        self.hide()
        self._hiding = False
        self._alpha = 0.0
        self.pin_image_requested.emit(entry.image_path)

    def _set_selected(self, idx: int) -> None:
        if not self._cards:
            return
        idx = max(0, min(len(self._cards) - 1, idx))
        if 0 <= self._selected_index < len(self._cards):
            self._cards[self._selected_index].set_selected(False)
        self._selected_index = idx
        card = self._cards[idx]
        card.set_selected(True)
        self.scroll.ensureWidgetVisible(card, 16, 16)

    def _paste_entry(self, entry: ClipboardEntry) -> None:
        if not self.manager.put_on_clipboard(entry):
            return
        prev_hwnd = self._prev_hwnd
        self.hide()
        self._hiding = False
        self._alpha = 0.0

        def _do_paste():
            if prev_hwnd:
                focus_window(prev_hwnd)
            QTimer.singleShot(45, _send_ctrl_v)

        QTimer.singleShot(30, _do_paste)

    def _handle_key(self, key: int) -> bool:
        if key == Qt.Key.Key_Escape:
            self.hide_overlay()
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if 0 <= self._selected_index < len(self._cards):
                self._paste_entry(self._cards[self._selected_index].entry)
            return True
        if key == Qt.Key.Key_Down:
            self._set_selected(self._selected_index + 1)
            return True
        if key == Qt.Key.Key_Up:
            self._set_selected(self._selected_index - 1)
            return True
        if key == Qt.Key.Key_Delete and not self.search_input.text():
            if 0 <= self._selected_index < len(self._cards):
                self.manager.remove(self._cards[self._selected_index].entry.id)
            return True
        # Quick 1-9 paste when search box is empty
        if not self.search_input.text() and Qt.Key.Key_1 <= key <= Qt.Key.Key_9:
            slot = key - Qt.Key.Key_1
            if 0 <= slot < len(self._cards):
                self._paste_entry(self._cards[slot].entry)
                return True
        return False

    def eventFilter(self, obj, event) -> bool:
        if obj is self.search_input and event.type() == QEvent.Type.KeyPress:
            if self._handle_key(event.key()):
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event) -> None:
        if self._handle_key(event.key()):
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        sid = self._ui_style
        t = self._theme
        if sid == "obsidian":
            pal = resolve_style_palette("obsidian", t)
            rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
            clip = QPainterPath()
            clip.addRoundedRect(rect, 6, 6)
            p.setClipPath(clip)
            grad = QLinearGradient(0, 0, 0, self.height())
            grad.setColorAt(0.0, parse_qcolor(pal.window_bg))
            grad.setColorAt(1.0, parse_qcolor(pal.window_bg_bot))
            p.fillRect(rect, grad)
            p.fillRect(QRectF(0, 0, self.width(), 54), parse_qcolor(pal.header_bg))
            p.setPen(QPen(parse_qcolor(pal.divider), 1.0))
            p.drawLine(QPointF(0, 54), QPointF(self.width(), 54))
            p.setClipping(False)
            p.setPen(QPen(parse_qcolor(pal.border), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect, 6, 6)
            return

        if sid == "tactile":
            pal = resolve_style_palette("tactile", t)
            rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
            clip = QPainterPath()
            clip.addRoundedRect(rect, 10, 10)
            p.setClipPath(clip)
            grad = QLinearGradient(0, 0, 0, self.height())
            grad.setColorAt(0.0, parse_qcolor(pal.window_bg))
            grad.setColorAt(1.0, parse_qcolor(pal.window_bg_bot))
            p.fillRect(rect, grad)
            p.fillRect(QRectF(0, 0, self.width(), 56), parse_qcolor(pal.header_bg))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(parse_qcolor(pal.dot_color))
            y = 70
            while y < self.height() - 8:
                x = 16
                while x < self.width() - 8:
                    p.drawEllipse(QPointF(float(x), float(y)), 0.95, 0.95)
                    x += 16
                y += 16
            p.setPen(QPen(parse_qcolor(pal.divider), 1.5))
            p.drawLine(QPointF(0, 56), QPointF(self.width(), 56))
            p.setClipping(False)
            p.setPen(QPen(parse_qcolor(pal.border), 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect, 10, 10)
            return

        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 16, 16)
        p.setClipPath(clip)

        alpha_top = 225 if t.is_light else 88
        alpha_bot = 238 if t.is_light else 118
        base_grad = QLinearGradient(0, 0, 0, self.height())
        base_grad.setColorAt(0.0, QColor(*t.bg_top, alpha_top))
        base_grad.setColorAt(1.0, QColor(*t.bg_bot, alpha_bot))
        p.fillRect(rect, base_grad)

        blob = QRadialGradient(QPointF(self.width() * 0.15, self.height() * 0.1), self.width() * 0.65)
        blob.setColorAt(0.0, QColor(*t.blob1, 24 if t.is_light else 36))
        blob.setColorAt(1.0, QColor(*t.blob1, 0))
        p.fillRect(rect, blob)

        p.setClipping(False)
        p.setPen(QPen(QColor(*t.border_rgba), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, 16, 16)
