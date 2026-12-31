from __future__ import annotations

import math
from typing import Dict, List, Optional

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.mode_switcher import (
    MODE_NORMAL,
    POWER_HIGH,
    POWER_ULTIMATE,
    ModeProfile,
    build_default_modes,
)
from i18n import tr
from launcher_styles import get_base_style_id, get_launcher_style, get_ui_font_css, resolve_style_palette
from themes import ThemeSpec, get_theme
from ui.media_fx import parse_qcolor
from ui.widgets import AuraLogoWidget, CLOCK_144, GlassButton, _damp
from ui.win_glass import apply_window_backdrop, force_foreground_window


class _ModeRowButton(QPushButton):
    def __init__(
        self,
        mode_id: str,
        title: str,
        subtitle: str,
        dot_color: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.mode_id = mode_id
        self.dot_color = dot_color
        self._active = False
        self._theme: ThemeSpec = get_theme("violet")
        self._ui_style: str = "glass"
        self._light = False

        self._hover = 0.0
        self._hover_target = 0.0
        self._press = 0.0
        self._press_target = 0.0
        self._pulse_phase = 0.0

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(54)
        self.setFlat(True)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(36, 8, 12, 8)
        layout.setSpacing(10)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)

        self._title_lbl = QLabel(title)
        self._title_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._title_lbl.setStyleSheet("background: transparent;")
        self._sub_lbl = QLabel(subtitle)
        self._sub_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._sub_lbl.setStyleSheet("background: transparent;")

        text_col.addWidget(self._title_lbl)
        text_col.addWidget(self._sub_lbl)
        layout.addLayout(text_col, 1)

        self._check_lbl = QLabel("✓")
        self._check_lbl.setFixedWidth(18)
        self._check_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._check_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._check_lbl.setStyleSheet(
            f"color: {dot_color}; font-size: 14px; font-weight: 700; background: transparent;"
        )
        layout.addWidget(self._check_lbl)

        self._refresh_style()

    def set_texts(self, title: str, subtitle: str) -> None:
        self._title_lbl.setText(title)
        self._sub_lbl.setText(subtitle)

    def set_active(self, active: bool) -> None:
        self._active = active
        self._check_lbl.setVisible(active)
        if active and self.isVisible():
            CLOCK_144.add(self._step)
        self.update()

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        pal = resolve_style_palette(self._ui_style, theme)
        self._light = pal.is_light
        self._refresh_style()
        self.update()

    def apply_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self.apply_theme(self._theme)

    def set_light_mode(self, light: bool) -> None:
        self._light = light
        self._refresh_style()
        self.update()

    def _refresh_style(self) -> None:
        pal = resolve_style_palette(self._ui_style, self._theme)
        title_c = pal.text_primary
        sub_c = pal.text_muted
        elided_sub = self._sub_lbl.fontMetrics().elidedText(
            self._sub_lbl.text(),
            Qt.TextElideMode.ElideRight,
            max(120, self.width() - 88),
        )
        if elided_sub != self._sub_lbl.text():
            self._sub_lbl.setToolTip(self._sub_lbl.text())
        font_css = get_ui_font_css()
        self._title_lbl.setStyleSheet(
            f"color: {title_c}; font-family: {font_css}; "
            f"font-size: 13px; font-weight: 600; background: transparent;"
        )
        self._sub_lbl.setStyleSheet(
            f"color: {sub_c}; font-family: {font_css}; "
            f"font-size: 11px; background: transparent;"
        )

    def _step(self, dt: float) -> bool:
        self._hover = _damp(self._hover, self._hover_target, 18.0, dt)
        self._press = _damp(self._press, self._press_target, 28.0, dt)
        pulsing = self._active and self.isVisible()
        if pulsing:
            self._pulse_phase = (self._pulse_phase + dt * 2.8) % math.tau

        done = (
            not pulsing
            and abs(self._hover - self._hover_target) < 0.004
            and abs(self._press - self._press_target) < 0.004
        )
        if done:
            self._hover = self._hover_target
            self._press = self._press_target
        self.update()
        return not done

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._active:
            CLOCK_144.add(self._step)

    def hideEvent(self, event) -> None:
        CLOCK_144.remove(self._step)
        super().hideEvent(event)

    def enterEvent(self, event) -> None:
        self._hover_target = 1.0
        CLOCK_144.add(self._step)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover_target = 0.0
        self._press_target = 0.0
        CLOCK_144.add(self._step)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_target = 1.0
            CLOCK_144.add(self._step)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._press_target = 0.0
        CLOCK_144.add(self._step)
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        scale = 1.0 - self._press * 0.03
        p.translate(self.width() * 0.5, self.height() * 0.5)
        p.scale(scale, scale)
        p.translate(-self.width() * 0.5, -self.height() * 0.5)

        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        dot_q = QColor(self.dot_color)
        if self._ui_style == "obsidian":
            pal = resolve_style_palette("obsidian", self._theme)
            bg = parse_qcolor(pal.surface_selected if self._active else (pal.surface_hover if self._hover > 0.2 else pal.surface_bg))
            bd = dot_q if self._active else parse_qcolor(pal.border_hover if self._hover > 0.2 else pal.border)
            p.setPen(QPen(bd, 1.2 if self._active else 1.0))
            p.setBrush(bg)
            p.drawRoundedRect(rect, 6.0, 6.0)
            if self._active:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(dot_q)
                p.drawRect(QRectF(rect.left() + 1.0, rect.top() + 8.0, 2.5, rect.height() - 16.0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(dot_q)
            p.drawEllipse(QPointF(19.0, self.height() * 0.5), 4.6, 4.6)
            return

        if self._ui_style == "tactile":
            pal = resolve_style_palette("tactile", self._theme)
            pressed = self._press > 0.35
            dx = 1.5 if pressed else 0.0
            dy = 2.0 if pressed else 0.0
            face = QRectF(1.0 + dx, 1.0 + dy, self.width() - 4.0, self.height() - 4.5)
            if not pressed:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(parse_qcolor(pal.ink_shadow))
                p.drawRoundedRect(face.translated(2.0, 2.5), 8.0, 8.0)
            bg = parse_qcolor(pal.surface_hover if (self._active or self._hover > 0.2) else pal.surface_bg)
            bd = dot_q if self._active else parse_qcolor(pal.border)
            p.setPen(QPen(bd, 2.0 if self._active else 1.4))
            p.setBrush(bg)
            p.drawRoundedRect(face, 8.0, 8.0)
            p.setPen(QPen(parse_qcolor(pal.border), 0.9))
            p.setBrush(dot_q)
            p.drawEllipse(QPointF(19.0 + dx, self.height() * 0.5 + dy), 4.6, 4.6)
            return

        theme_accent = QColor(self._theme.accent)

        if self._light:
            bg_a = int(10 + self._hover * 18 + (16 if self._active else 0))
            bg_col = QColor(15, 23, 42, bg_a)
            border_col = QColor(
                dot_q.red(), dot_q.green(), dot_q.blue(),
                int(195 if self._active else 28 + self._hover * 130),
            )
        else:
            bg_a = int(10 + self._hover * 22 + (22 if self._active else 0))
            bg_col = QColor(255, 255, 255, bg_a)
            border_col = QColor(
                dot_q.red(), dot_q.green(), dot_q.blue(),
                int(215 if self._active else 26 + self._hover * 145),
            )

        p.setPen(QPen(border_col, 1.25 if self._active else 1.0))
        p.setBrush(bg_col)
        p.drawRoundedRect(rect, 12.0, 12.0)

        if self._hover > 0.01:
            tint = QLinearGradient(rect.topLeft(), rect.bottomRight())
            tint.setColorAt(0.0, QColor(theme_accent.red(), theme_accent.green(), theme_accent.blue(), int(28 * self._hover)))
            tint.setColorAt(1.0, QColor(dot_q.red(), dot_q.green(), dot_q.blue(), int(18 * self._hover)))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tint)
            p.drawRoundedRect(rect, 12.0, 12.0)

        dot_c = QPointF(19.0, self.height() * 0.5)
        if self._active:
            pulse = 0.5 + 0.5 * math.sin(self._pulse_phase)
            halo_r = 6.5 + pulse * 4.5
            halo = QRadialGradient(dot_c, halo_r)
            halo.setColorAt(0.0, QColor(dot_q.red(), dot_q.green(), dot_q.blue(), int(155 * (1.0 - pulse * 0.35))))
            halo.setColorAt(1.0, QColor(dot_q.red(), dot_q.green(), dot_q.blue(), 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(halo)
            p.drawEllipse(dot_c, halo_r, halo_r)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dot_q)
        p.drawEllipse(dot_c, 4.6, 4.6)


class ModeCornerPopup(QWidget):
    """Compact glass popup in the bottom-right corner for quick mode switching."""

    mode_selected = pyqtSignal(str)
    edit_modes_requested = pyqtSignal()

    def __init__(
        self,
        theme: Optional[ThemeSpec] = None,
        modes: Optional[List[ModeProfile]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._ui_style: str = "glass"
        self._glass_applied = False
        self._buttons: Dict[str, _ModeRowButton] = {}
        self._modes: List[ModeProfile] = list(modes) if modes is not None else build_default_modes()
        self._active_mode_id: str = self._modes[0].id if self._modes else MODE_NORMAL
        self._open_anim = 0.0
        self._target_pos = QPoint()

        self.setWindowTitle(tr("mode.popup_title"))
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(346)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setContentsMargins(4, 0, 2, 2)
        header.setSpacing(8)
        self._logo = AuraLogoWidget(size=18, theme=self._theme, glow=False, parent=self)
        header.addWidget(self._logo)
        self._header_lbl = QLabel(tr("mode.popup_header"))
        header.addWidget(self._header_lbl)
        header.addStretch()

        self._edit_btn = GlassButton("⚙", radius=8, font_size=11, pad_x=0, pad_y=0)
        self._edit_btn.setFixedSize(26, 26)
        self._edit_btn.setToolTip(tr("mode.edit_tt"))
        self._edit_btn.clicked.connect(self._on_edit_clicked)
        header.addWidget(self._edit_btn)
        layout.addLayout(header)

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        self._list_host = QWidget()
        self._list_host.setStyleSheet("background: transparent;")
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(8)
        self._scroll.setWidget(self._list_host)
        layout.addWidget(self._scroll)

        self.set_modes(self._modes, self._active_mode_id)
        self.apply_theme(self._theme)

    def _on_edit_clicked(self) -> None:
        self.hide()
        self.edit_modes_requested.emit()

    def _on_pick(self, mode_id: str) -> None:
        self.set_active_mode(mode_id)
        self.mode_selected.emit(mode_id)
        self.hide()

    def set_modes(self, modes: List[ModeProfile], active_mode_id: Optional[str] = None) -> None:
        self._modes = [m.clone() for m in modes] if modes else build_default_modes()
        if active_mode_id is not None:
            self._active_mode_id = active_mode_id
        elif self._modes and not any(m.id == self._active_mode_id for m in self._modes):
            self._active_mode_id = self._modes[0].id

        while self._list_layout.count():
            child = self._list_layout.takeAt(0)
            if child and child.widget():
                child.widget().deleteLater()
        self._buttons.clear()

        for prof in self._modes:
            btn = _ModeRowButton(
                prof.id,
                prof.display_name(),
                prof.auto_subtitle(),
                prof.color,
                self._list_host,
            )
            btn.apply_ui_style(self._ui_style)
            btn.apply_theme(self._theme)
            btn.set_active(prof.id == self._active_mode_id)
            btn.clicked.connect(lambda _checked=False, m=prof.id: self._on_pick(m))
            self._list_layout.addWidget(btn)
            self._buttons[prof.id] = btn

        count = len(self._modes)
        desired_h = min(330, max(54, count * 54 + max(0, count - 1) * 8))
        self._scroll.setFixedHeight(desired_h)
        self.adjustSize()

    def apply_language(self) -> None:
        self.setWindowTitle(tr("mode.popup_title"))
        self._header_lbl.setText(tr("mode.popup_header"))
        self._edit_btn.setToolTip(tr("mode.edit_tt"))
        for prof in self._modes:
            btn = self._buttons.get(prof.id)
            if btn is not None:
                btn.set_texts(prof.display_name(), prof.auto_subtitle())

    def set_active_mode(self, mode_id: str) -> None:
        self._active_mode_id = mode_id
        for mid, btn in self._buttons.items():
            btn.set_active(mid == mode_id)

    def apply_ui_style(self, style_id: str) -> None:
        self._ui_style = get_launcher_style(style_id).id
        self.apply_theme(self._theme)

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        pal = resolve_style_palette(self._ui_style, theme)
        self._logo.set_ui_style(self._ui_style)
        self._logo.apply_theme(theme)
        self._edit_btn.apply_theme(theme)
        self._edit_btn.set_ui_style(self._ui_style)
        self._edit_btn.set_light_mode(pal.is_light)
        self._header_lbl.setStyleSheet(
            f'color: {pal.text_primary}; font-family: "Segoe UI Variable", "Segoe UI"; '
            f"font-size: 13px; font-weight: 700; letter-spacing: 0.4px; background: transparent;"
        )
        for btn in self._buttons.values():
            btn.apply_ui_style(self._ui_style)
            btn.apply_theme(theme)
        if self._glass_applied:
            apply_window_backdrop(int(self.winId()), self._ui_style, self._theme)
        self.update()

    def _position_bottom_right(self) -> QPoint:
        screen = QApplication.primaryScreen()
        if not screen:
            return QPoint(0, 0)
        avail = screen.availableGeometry()
        margin = 12
        x = avail.right() - self.width() - margin
        y = avail.bottom() - self.height() - margin
        return QPoint(x, y)

    def _step_open(self, dt: float) -> bool:
        self._open_anim = _damp(self._open_anim, 1.0, 18.0, dt)
        done = abs(1.0 - self._open_anim) < 0.008
        if done:
            self._open_anim = 1.0
        self.setWindowOpacity(self._open_anim)
        offset_y = int(round((1.0 - self._open_anim) * 14.0))
        self.move(self._target_pos.x(), self._target_pos.y() + offset_y)
        return not done

    def toggle_popup(self, current_mode: str) -> None:
        if self.isVisible():
            self.hide()
            return
        self.set_active_mode(current_mode)
        self.adjustSize()
        self._target_pos = self._position_bottom_right()
        if get_launcher_style(self._ui_style).instant_open:
            self._open_anim = 1.0
            self.setWindowOpacity(1.0)
            self.move(self._target_pos)
            self.show()
            self.raise_()
            self.activateWindow()
            force_foreground_window(int(self.winId()))
            return
        self._open_anim = 0.0
        self.setWindowOpacity(0.0)
        self.move(self._target_pos.x(), self._target_pos.y() + 14)
        self.show()
        self.raise_()
        self.activateWindow()
        force_foreground_window(int(self.winId()))
        CLOCK_144.add(self._step_open)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._glass_applied:
            self._glass_applied = True
            apply_window_backdrop(int(self.winId()), self._ui_style, self._theme)

    def hideEvent(self, event) -> None:
        CLOCK_144.remove(self._step_open)
        super().hideEvent(event)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and not self.isActiveWindow():
            self.hide()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        t = self._theme
        if self._ui_style == "obsidian":
            pal = resolve_style_palette("obsidian", t)
            rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
            p.setPen(QPen(parse_qcolor(pal.border), 1.0))
            p.setBrush(parse_qcolor(pal.window_bg))
            p.drawRoundedRect(rect, 6, 6)
            return

        if self._ui_style == "tactile":
            pal = resolve_style_palette("tactile", t)
            rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
            p.setPen(QPen(parse_qcolor(pal.border), 2.0))
            p.setBrush(parse_qcolor(pal.window_bg))
            p.drawRoundedRect(rect, 10, 10)
            return

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        radius = 12

        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)
        p.setClipPath(clip)

        alpha_top = 232 if t.is_light else 210
        alpha_bot = 242 if t.is_light else 230
        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.0, QColor(*t.bg_top, alpha_top))
        grad.setColorAt(1.0, QColor(*t.bg_bot, alpha_bot))
        p.fillRect(rect, grad)

        p.setClipping(False)
        p.setPen(QPen(QColor(*t.border_rgba), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, radius, radius)


class ModeSwitchHudToast(QWidget):
    """Floating bottom-right HUD toast confirming PC mode switches with themed glass and animated icon."""

    def __init__(self, theme: Optional[ThemeSpec] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._ui_style: str = "glass"
        self._glass_applied = False
        self._mode_id = MODE_NORMAL
        self._title = tr("mode.hud_title", title=tr("mode.normal"))
        self._subtitle = tr("mode.normal.sub")
        self._dot_color = QColor("#3b82f6")
        self._glyph = "●"
        self._should_pulse = False

        self._anim = 0.0
        self._anim_target = 0.0
        self._pulse_phase = 0.0
        self._base_pos = QPoint()

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(316, 76)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._begin_hide)

    def apply_ui_style(self, style_id: str) -> None:
        self._ui_style = get_launcher_style(style_id).id
        if self._glass_applied and self.isVisible():
            apply_window_backdrop(int(self.winId()), self._ui_style, self._theme)
        self.update()

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        if self._glass_applied and self.isVisible():
            apply_window_backdrop(int(self.winId()), self._ui_style, self._theme)
        self.update()

    def _compute_anchor(self) -> QPoint:
        screen = QApplication.primaryScreen()
        if not screen:
            return QPoint(0, 0)
        avail = screen.availableGeometry()
        return QPoint(avail.right() - self.width() - 16, avail.bottom() - self.height() - 16)

    def show_mode(self, profile: ModeProfile, status_text: str = "") -> None:
        self._mode_id = profile.id
        self._title = tr("mode.hud_title", title=profile.display_name())
        self._subtitle = status_text.strip() or profile.auto_subtitle()
        self._dot_color = QColor(profile.color)
        self._glyph = profile.icon or "●"
        self._should_pulse = bool(
            profile.close_processes
            or profile.launch_apps
            or profile.power_plan in (POWER_HIGH, POWER_ULTIMATE)
        )

        self._base_pos = self._compute_anchor()
        if not self.isVisible():
            self._anim = 0.0
            self.setWindowOpacity(0.0)
            self.move(self._base_pos.x() + 28, self._base_pos.y())
            self.show()
            if not self._glass_applied:
                self._glass_applied = True
                apply_window_backdrop(int(self.winId()), self._ui_style, self._theme)
        self.raise_()
        self._anim_target = 1.0
        self._pulse_phase = 0.0
        self._hide_timer.start(2800)
        CLOCK_144.add(self._step)
        self.update()

    def _begin_hide(self) -> None:
        self._anim_target = 0.0
        CLOCK_144.add(self._step)

    def _step(self, dt: float) -> bool:
        speed = 15.0 if self._anim_target > 0.5 else 12.0
        self._anim = _damp(self._anim, self._anim_target, speed, dt)
        self._pulse_phase = (self._pulse_phase + dt * (5.0 if self._should_pulse else 3.2)) % math.tau

        self.setWindowOpacity(max(0.0, min(1.0, self._anim)))
        offset_x = int(round((1.0 - self._anim) * 28.0))
        self.move(self._base_pos.x() + offset_x, self._base_pos.y())
        self.update()

        if self._anim_target < 0.5 and self._anim <= 0.015:
            self._anim = 0.0
            self.hide()
            return False
        if not self.isVisible():
            return False
        return True

    def hideEvent(self, event) -> None:
        self._hide_timer.stop()
        CLOCK_144.remove(self._step)
        super().hideEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self._theme
        pal = resolve_style_palette(self._ui_style, t)
        accent = parse_qcolor(pal.accent)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

        if self._ui_style == "obsidian":
            p.setBrush(parse_qcolor(pal.surface_bg))
            p.setPen(QPen(parse_qcolor(pal.border_hover), 1.0))
            p.drawRoundedRect(rect, 6.0, 6.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._dot_color)
            p.drawRect(QRectF(rect.left() + 1.0, rect.top() + 8.0, 3.0, rect.height() - 16.0))
        elif self._ui_style == "tactile":
            p.setBrush(parse_qcolor(pal.surface_bg))
            p.setPen(QPen(parse_qcolor(pal.border), 2.0))
            p.drawRoundedRect(rect, 9.0, 9.0)
        else:
            grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
            if t.is_light:
                grad.setColorAt(0.0, QColor(*t.bg_top, 236))
                grad.setColorAt(1.0, QColor(*t.bg_bot, 244))
            else:
                grad.setColorAt(0.0, QColor(*t.bg_top, 222))
                grad.setColorAt(1.0, QColor(*t.bg_bot, 236))
            p.setBrush(grad)
            border_grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            border_grad.setColorAt(0.0, QColor(self._dot_color.red(), self._dot_color.green(), self._dot_color.blue(), 220))
            border_grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 135))
            p.setPen(QPen(QBrush(border_grad), 1.4))
            p.drawRoundedRect(rect, 14.0, 14.0)

        icon_c = QPointF(36.0, self.height() * 0.5)
        pulse = 0.5 + 0.5 * math.sin(self._pulse_phase)
        if self._should_pulse:
            ring_r = 16.0 + pulse * 8.0
            p.setPen(QPen(QColor(self._dot_color.red(), self._dot_color.green(), self._dot_color.blue(), int(165 * (1.0 - pulse * 0.65))), 1.8))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(icon_c, ring_r, ring_r)

        glow = QRadialGradient(icon_c, 22.0)
        glow.setColorAt(0.0, QColor(self._dot_color.red(), self._dot_color.green(), self._dot_color.blue(), 120))
        glow.setColorAt(1.0, QColor(self._dot_color.red(), self._dot_color.green(), self._dot_color.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(icon_c, 22.0, 22.0)

        p.setBrush(QColor(self._dot_color.red(), self._dot_color.green(), self._dot_color.blue(), 230))
        p.drawEllipse(icon_c, 13.0, 13.0)

        p.setPen(QColor(255, 255, 255, 248))
        p.setFont(QFont("Segoe UI Emoji", 10, QFont.Weight.Bold))
        p.drawText(QRectF(icon_c.x() - 13, icon_c.y() - 13, 26, 26), Qt.AlignmentFlag.AlignCenter, self._glyph)

        p.setPen(parse_qcolor(pal.text_primary))
        p.setFont(QFont("Segoe UI Variable", 12, QFont.Weight.DemiBold))
        p.drawText(
            QRectF(66.0, 15.0, self.width() - 80.0, 24.0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self._title,
        )

        p.setPen(parse_qcolor(pal.text_muted))
        p.setFont(QFont("Segoe UI Variable", 9))
        elided_sub = p.fontMetrics().elidedText(self._subtitle, Qt.TextElideMode.ElideRight, self.width() - 80)
        p.drawText(
            QRectF(66.0, 39.0, self.width() - 80.0, 20.0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            elided_sub,
        )
