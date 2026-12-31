import math
import re
from typing import Optional

from PyQt6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QConicalGradient,
    QCursor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)
from PyQt6.QtWidgets import QHBoxLayout, QLineEdit, QWidget

from launcher_styles import get_active_customization, get_base_style_id, get_ui_font_css, resolve_style_palette
from themes import ThemeSpec, get_theme
from ui.media_fx import parse_qcolor
from ui.widgets import CLOCK_144, _damp


_RGBA_RE = re.compile(
    r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([0-9]*\.?[0-9]+)\s*)?\)",
    re.IGNORECASE,
)


def _parse_css_color(value: str, fallback: QColor) -> QColor:
    """Parse hex or CSS rgb()/rgba() strings from ThemeSpec into a QColor."""
    if not value:
        return QColor(fallback)
    s = value.strip()
    m = _RGBA_RE.fullmatch(s)
    if m:
        r = max(0, min(255, int(m.group(1))))
        g = max(0, min(255, int(m.group(2))))
        b = max(0, min(255, int(m.group(3))))
        if m.group(4) is None:
            a = 255
        else:
            raw_a = float(m.group(4))
            a = int(round(raw_a * 255.0)) if raw_a <= 1.0 else int(round(raw_a))
            a = max(0, min(255, a))
        return QColor(r, g, b, a)
    c = QColor(s)
    return c if c.isValid() else QColor(fallback)


def _lerp_color(c1: QColor, c2: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        int(round(c1.red() + (c2.red() - c1.red()) * t)),
        int(round(c1.green() + (c2.green() - c1.green()) * t)),
        int(round(c1.blue() + (c2.blue() - c1.blue()) * t)),
        int(round(c1.alpha() + (c2.alpha() - c1.alpha()) * t)),
    )


class GlowingSearchInput(QWidget):
    """Theme-aware search input with an Apple Intelligence / Raycast style flowing gradient border.

    Animates smoothly at 144 FPS whenever focused or containing text, and detaches
    completely from CLOCK_144 when unfocused and empty (0% idle CPU).
    """

    textChanged = pyqtSignal(str)
    returnPressed = pyqtSignal()

    _RADIUS = 16.0
    _OUTER_PAD = 2.5

    def __init__(self, theme: Optional[ThemeSpec] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._ui_style: str = "glass"
        self._focused: bool = False
        self._has_text: bool = False
        self._glow: float = 0.0
        self._glow_target: float = 0.0
        self._phase: float = 0.0

        self._bg_idle = QColor(255, 255, 255, 30)
        self._bg_focus = QColor(255, 255, 255, 48)
        self._border_idle = QColor(255, 255, 255, 72)
        self._border_focus = QColor(255, 255, 255, 148)
        self._grad_c1 = QColor("#818cf8")
        self._grad_c2 = QColor("#a5b4fc")
        self._grad_c3 = QColor("#38bdf8")
        self._grad_hi = QColor("#ffffff")

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(QCursor(Qt.CursorShape.IBeamCursor))
        self.setFixedHeight(40)

        self._edit = QLineEdit(self)
        self._edit.setFrame(False)
        f = QFont("Segoe UI Variable", 10)
        f.setPixelSize(13)
        self._edit.setFont(f)
        self._edit.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._edit.installEventFilter(self)
        self._edit.textChanged.connect(self._on_inner_text_changed)
        self._edit.returnPressed.connect(self.returnPressed.emit)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 4, 12, 4)
        layout.setSpacing(0)
        layout.addWidget(self._edit, 1)

        self.setFocusProxy(self._edit)
        self.apply_theme(self._theme)

    @property
    def line_edit(self) -> QLineEdit:
        return self._edit

    def sizeHint(self) -> QSize:
        return QSize(320, 40)

    # --- Style & Theme ---
    def set_ui_style(self, style_id: str) -> None:
        base_sid = get_base_style_id(style_id)
        if self._ui_style == base_sid:
            return
        self._ui_style = base_sid
        if base_sid != "glass":
            CLOCK_144.remove(self._step)
            self._glow = 1.0 if (self._focused or self._has_text) else 0.0
            self._glow_target = self._glow
        else:
            self._update_glow_target()
        self._refresh_edit_stylesheet()
        self.update()

    def _refresh_edit_stylesheet(self) -> None:
        theme = self._theme
        if self._ui_style in ("obsidian", "tactile"):
            pal = resolve_style_palette(self._ui_style, theme)
            ph = parse_qcolor(pal.text_muted)
            ph.setAlpha(185)
            sel = parse_qcolor(pal.accent)
            sel.setAlpha(72 if pal.is_light else 90)
            ph_css = f"rgba({ph.red()}, {ph.green()}, {ph.blue()}, {ph.alpha()})"
            sel_css = f"rgba({sel.red()}, {sel.green()}, {sel.blue()}, {sel.alpha()})"
            fw = "500" if self._ui_style == "tactile" else "400"
            self._edit.setStyleSheet(
                f"""
                QLineEdit {{
                    background: transparent;
                    border: none;
                    padding: 0px;
                    color: {pal.text_primary};
                    font-family: {get_ui_font_css()};
                    font-size: 13px;
                    font-weight: {fw};
                    selection-background-color: {sel_css};
                    selection-color: {pal.text_primary};
                    placeholder-text-color: {ph_css};
                }}
                """
            )
            return

        placeholder_col = (
            "rgba(51, 65, 85, 0.58)" if theme.is_light else "rgba(226, 232, 240, 0.52)"
        )
        accent = QColor(theme.accent)
        sel_bg = QColor(accent)
        sel_bg.setAlpha(115 if theme.is_light else 135)
        sel_bg_css = f"rgba({sel_bg.red()}, {sel_bg.green()}, {sel_bg.blue()}, {sel_bg.alpha()})"

        self._edit.setStyleSheet(
            f"""
            QLineEdit {{
                background: transparent;
                border: none;
                padding: 0px;
                color: {theme.text_primary};
                font-family: {get_ui_font_css()};
                font-size: 13px;
                selection-background-color: {sel_bg_css};
                selection-color: {theme.text_primary};
                placeholder-text-color: {placeholder_col};
            }}
            """
        )

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        self._bg_idle = _parse_css_color(theme.input_bg, QColor(255, 255, 255, 30))
        self._bg_focus = _parse_css_color(theme.input_focus_bg, QColor(255, 255, 255, 48))
        self._border_idle = _parse_css_color(theme.input_border, QColor(255, 255, 255, 72))
        self._border_focus = _parse_css_color(theme.input_focus_border, QColor(255, 255, 255, 148))

        accent = QColor(theme.accent)
        sw1 = QColor(theme.swatch)
        sw2 = QColor(theme.swatch2)

        # Ensure dark monochrome or very light swatches still produce a vibrant flowing halo
        if theme.is_light:
            self._grad_c1 = accent
            self._grad_c2 = sw2 if sw2.lightness() < 215 else accent.lighter(120)
            self._grad_c3 = accent.darker(115)
            self._grad_hi = _lerp_color(accent, QColor("#ffffff"), 0.55)
        else:
            self._grad_c1 = sw1 if sw1.lightness() > 55 else accent
            self._grad_c2 = accent
            self._grad_c3 = sw2 if sw2.lightness() > 60 else accent.lighter(115)
            self._grad_hi = _lerp_color(accent, QColor("#ffffff"), 0.65)

        self._refresh_edit_stylesheet()
        self.update()

    # --- Proxy API (drop-in replacement for QLineEdit) ---
    def text(self) -> str:
        return self._edit.text()

    def setText(self, text: str) -> None:
        self._edit.setText(text)
        self._sync_text_state(self._edit.text())

    def clear(self) -> None:
        self._edit.clear()
        self._sync_text_state("")

    def setPlaceholderText(self, text: str) -> None:
        self._edit.setPlaceholderText(text)

    def placeholderText(self) -> str:
        return self._edit.placeholderText()

    def setClearButtonEnabled(self, enable: bool) -> None:
        self._edit.setClearButtonEnabled(enable)

    def isClearButtonEnabled(self) -> bool:
        return self._edit.isClearButtonEnabled()

    def cursorPosition(self) -> int:
        return self._edit.cursorPosition()

    def setCursorPosition(self, pos: int) -> None:
        self._edit.setCursorPosition(pos)

    def selectAll(self) -> None:
        self._edit.selectAll()

    def blockSignals(self, block: bool) -> bool:
        prev = super().blockSignals(block)
        self._edit.blockSignals(block)
        return prev

    def setFocus(self, *args) -> None:
        self._edit.setFocus(*args)

    def hasFocus(self) -> bool:
        return self._edit.hasFocus() or super().hasFocus()

    def installEventFilter(self, filterObj) -> None:
        super().installEventFilter(filterObj)
        if filterObj is not None and filterObj is not self:
            self._edit.installEventFilter(filterObj)

    def removeEventFilter(self, filterObj) -> None:
        super().removeEventFilter(filterObj)
        if filterObj is not None and filterObj is not self:
            self._edit.removeEventFilter(filterObj)

    # --- Animation & Lifecycle ---
    def _sync_text_state(self, text: str) -> None:
        self._has_text = bool(text)
        self._update_glow_target()

    def _on_inner_text_changed(self, text: str) -> None:
        self._sync_text_state(text)
        self.textChanged.emit(text)

    def _update_glow_target(self) -> None:
        active = self._focused or self._has_text
        self._glow_target = 1.0 if active else 0.0
        if self._ui_style != "glass" or not get_active_customization().enable_search_glow:
            self._glow = self._glow_target
            CLOCK_144.remove(self._step)
            self.update()
            return
        if self.isVisible() and (active or self._glow > 0.004):
            CLOCK_144.add(self._step)

    def _step(self, dt: float) -> bool:
        if not self.isVisible():
            return False

        speed = 11.5 if self._glow_target > self._glow else 9.0
        self._glow = _damp(self._glow, self._glow_target, speed, dt)

        if self._glow > 0.004 or self._glow_target > 0.5:
            # Smooth continuous angular flow (~1 full revolution every ~4.3s)
            self._phase = (self._phase + dt * 1.45) % (2.0 * math.pi)

        if self._glow_target <= 0.001 and self._glow < 0.004:
            self._glow = 0.0
            self.update()
            return False

        self.update()
        return True

    def eventFilter(self, obj, event) -> bool:
        if obj is self._edit:
            et = event.type()
            if et == QEvent.Type.FocusIn:
                self._focused = True
                self._update_glow_target()
            elif et == QEvent.Type.FocusOut:
                self._focused = False
                self._update_glow_target()
        return super().eventFilter(obj, event)

    def mousePressEvent(self, event) -> None:
        self._edit.setFocus(Qt.FocusReason.MouseFocusReason)
        super().mousePressEvent(event)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._has_text = bool(self._edit.text())
        self._focused = self._edit.hasFocus()
        self._update_glow_target()

    def hideEvent(self, event) -> None:
        CLOCK_144.remove(self._step)
        self._focused = False
        if not self._has_text:
            self._glow = 0.0
            self._glow_target = 0.0
        super().hideEvent(event)

    # --- Custom 144 FPS Flowing Glow Paint ---
    def _build_flow_gradient(self, center: QPointF, alpha_scale: float) -> QConicalGradient:
        angle_deg = math.degrees(self._phase) % 360.0
        grad = QConicalGradient(center, -angle_deg)

        def _with_alpha(col: QColor, base_a: int) -> QColor:
            c = QColor(col)
            c.setAlpha(max(0, min(255, int(round(base_a * alpha_scale)))))
            return c

        a_main = 230 if not self._theme.is_light else 215
        a_hi = 250 if not self._theme.is_light else 235

        grad.setColorAt(0.00, _with_alpha(self._grad_c1, a_main))
        grad.setColorAt(0.22, _with_alpha(self._grad_c2, a_main))
        grad.setColorAt(0.45, _with_alpha(self._grad_hi, a_hi))
        grad.setColorAt(0.68, _with_alpha(self._grad_c3, a_main))
        grad.setColorAt(0.88, _with_alpha(self._grad_c2, a_main))
        grad.setColorAt(1.00, _with_alpha(self._grad_c1, a_main))
        return grad

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self._ui_style == "obsidian":
            pal = resolve_style_palette("obsidian", self._theme)
            rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
            active = self._focused or self._has_text
            bg = parse_qcolor(pal.input_focus_bg if active else pal.input_bg)
            border = parse_qcolor(pal.input_focus_border if active else pal.input_border)
            p.setBrush(bg)
            p.setPen(QPen(border, 1.25 if active else 1.0))
            p.drawRoundedRect(rect, 6.0, 6.0)
            return

        if self._ui_style == "tactile":
            pal = resolve_style_palette("tactile", self._theme)
            rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
            active = self._focused or self._has_text
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(parse_qcolor(pal.input_focus_bg if active else pal.input_bg))
            p.drawRoundedRect(rect, 8.0, 8.0)
            sh = parse_qcolor(pal.ink_shadow)
            sh.setAlpha(28 if pal.is_light else 90)
            p.setPen(QPen(sh, 1.5))
            p.drawLine(QPointF(rect.left() + 8.0, rect.top() + 2.0), QPointF(rect.right() - 8.0, rect.top() + 2.0))
            border = parse_qcolor(pal.input_focus_border if active else pal.input_border)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(border, 2.0 if active else 1.6))
            p.drawRoundedRect(rect, 8.0, 8.0)
            return

        pad = self._OUTER_PAD
        rect = QRectF(pad, pad, self.width() - 2.0 * pad, self.height() - 2.0 * pad)
        if rect.width() <= 2.0 or rect.height() <= 2.0:
            return
        radius = min(self._RADIUS, rect.height() * 0.5)
        g = max(0.0, min(1.0, self._glow))

        # 1. Background fill (interpolates smoothly between idle & focus)
        bg = _lerp_color(self._bg_idle, self._bg_focus, g)
        pill = QPainterPath()
        pill.addRoundedRect(rect, radius, radius)
        p.fillPath(pill, bg)

        # Subtle inner top glass sheen
        sheen_a = int(round((22 if self._theme.is_light else 18) + g * 12))
        sheen = QLinearGradient(rect.topLeft(), QPointF(rect.left(), rect.top() + rect.height() * 0.45))
        sheen.setColorAt(0.0, QColor(255, 255, 255, sheen_a))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillPath(pill, sheen)

        # 2. Resting border (fades out gracefully as the active glow takes over)
        if g < 0.98:
            idle_col = QColor(self._border_idle)
            idle_col.setAlpha(int(round(idle_col.alpha() * (1.0 - g * 0.85))))
            p.setPen(QPen(idle_col, 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect, radius, radius)

        # 3. Flowing Active Glow border + soft halo
        if g > 0.005 and get_active_customization().enable_search_glow:
            center = rect.center()

            # Soft outer bloom (2 delicate layers, stays inside _OUTER_PAD)
            halo_outer = self._build_flow_gradient(center, g * (0.20 if self._theme.is_light else 0.26))
            p.setPen(QPen(halo_outer, 4.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect, radius, radius)

            halo_mid = self._build_flow_gradient(center, g * (0.36 if self._theme.is_light else 0.44))
            p.setPen(QPen(halo_mid, 2.8))
            p.drawRoundedRect(rect, radius, radius)

            # Crisp primary flowing accent border
            border_grad = self._build_flow_gradient(center, g)
            pen = QPen(border_grad, 1.6)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.drawRoundedRect(rect, radius, radius)
