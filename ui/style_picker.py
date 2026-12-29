from __future__ import annotations

from typing import List, Optional

from PyQt6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from i18n import tr
from launcher_styles import STYLES_LIST, get_launcher_style, resolve_style_palette
from themes import ThemeSpec, get_theme
from ui.widgets import CLOCK_144, GlassButton, _damp
from ui.win_glass import force_foreground_window, set_window_topmost


class StyleSwitcherButton(QPushButton):
    """Prominent top-bar button opening the visual Launcher Style Picker dialog."""

    def __init__(
        self,
        theme: Optional[ThemeSpec] = None,
        ui_style: str = "glass",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._ui_style: str = ui_style
        self._hover = 0.0
        self._hover_target = 0.0
        self._press = 0.0
        self._press_target = 0.0
        self._font = QFont("Segoe UI Variable", 10, QFont.Weight.DemiBold)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFlat(True)
        self.setFixedHeight(38)
        self.apply_language()

    def apply_language(self) -> None:
        label = tr("btn.style.label")
        self.setText(label)
        self.setToolTip(tr("btn.style.tooltip"))
        fm = QFontMetrics(self._font)
        w = max(92, fm.horizontalAdvance(label) + 54)
        self.setFixedWidth(w)
        self.update()

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        self.update()

    def set_ui_style(self, style_id: str) -> None:
        if self._ui_style != style_id:
            self._ui_style = style_id
            self.update()

    def sizeHint(self) -> QSize:
        return QSize(self.width(), 38)

    def _step(self, dt: float) -> bool:
        self._hover = _damp(self._hover, self._hover_target, 20.0, dt)
        self._press = _damp(self._press, self._press_target, 30.0, dt)
        done = (
            abs(self._hover - self._hover_target) < 0.004
            and abs(self._press - self._press_target) < 0.004
        )
        if done:
            self._hover = self._hover_target
            self._press = self._press_target
        self.update()
        return not done

    def enterEvent(self, event) -> None:
        self._hover_target = 1.0
        CLOCK_144.add(self._step)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover_target = 0.0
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

    def _draw_layout_glyph(self, p: QPainter, x: float, cy: float, color: QColor) -> None:
        # Mini 3-pane visual layout icon
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        # Tall left pane
        p.drawRoundedRect(QRectF(x, cy - 6.5, 5.5, 13.0), 1.4, 1.4)
        # Two stacked right panes
        p.drawRoundedRect(QRectF(x + 7.2, cy - 6.5, 6.2, 5.6), 1.4, 1.4)
        p.drawRoundedRect(QRectF(x + 7.2, cy + 0.9, 6.2, 5.6), 1.4, 1.4)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        label = self.text()
        pal = resolve_style_palette(self._ui_style, self._theme)
        dot_color = QColor(pal.accent)

        if self._ui_style == "obsidian":
            scale = 1.0 - self._press * 0.02
            p.translate(self.width() * 0.5, self.height() * 0.5)
            p.scale(scale, scale)
            p.translate(-self.width() * 0.5, -self.height() * 0.5)
            rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
            bg = QColor(pal.btn_hover) if self._hover > 0.25 else QColor(pal.btn_bg)
            border = QColor(pal.accent) if self._hover > 0.35 else QColor(pal.btn_border)
            p.setBrush(bg)
            p.setPen(QPen(border, 1.15))
            p.drawRoundedRect(rect, 6.0, 6.0)
            self._draw_layout_glyph(p, 13.0, rect.center().y(), QColor(pal.accent))
            p.setFont(self._font)
            p.setPen(QColor(pal.text_primary))
            p.drawText(
                QRectF(31.0, 0.0, self.width() - 50.0, self.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                label,
            )
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(dot_color)
            p.drawEllipse(QPointF(self.width() - 13.5, rect.center().y()), 3.4, 3.4)
            return

        if self._ui_style == "tactile":
            pressed = self._press > 0.35
            dx = 1.5 if pressed else 0.0
            dy = 2.0 if pressed else 0.0
            face = QRectF(1.0 + dx, 1.0 + dy, self.width() - 3.5, self.height() - 4.0)
            if not pressed:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(pal.ink_shadow))
                p.drawRoundedRect(face.translated(0.0, 2.5), 8.0, 8.0)
            bg = QColor(pal.accent_hover if self._hover > 0.25 else pal.accent)
            fg = QColor(pal.text_on_accent)
            p.setBrush(bg)
            p.setPen(QPen(QColor(pal.border), 1.6))
            p.drawRoundedRect(face, 8.0, 8.0)
            self._draw_layout_glyph(p, face.left() + 12.0, face.center().y(), fg)
            p.setFont(self._font)
            p.setPen(fg)
            p.drawText(
                QRectF(face.left() + 30.0, face.top(), face.width() - 46.0, face.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                label,
            )
            p.setPen(QPen(QColor(pal.border), 1.0))
            p.setBrush(QColor(pal.surface_bg))
            p.drawEllipse(QPointF(face.right() - 12.5, face.center().y()), 3.4, 3.4)
            return

        # Default: AURA Glass luminous pill button
        scale = 1.0 - self._press * 0.04
        p.translate(self.width() * 0.5, self.height() * 0.5)
        p.scale(scale, scale)
        p.translate(-self.width() * 0.5, -self.height() * 0.5)

        t = self._theme
        accent = QColor(t.accent)
        swatch2 = QColor(t.swatch2)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if t.is_light:
            grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(32 + self._hover * 34)))
            grad.setColorAt(1.0, QColor(255, 255, 255, int(195 + self._hover * 38)))
            rim_col = QColor(accent.red(), accent.green(), accent.blue(), int(130 + self._hover * 85))
            fg = QColor("#0f172a")
            glyph_col = accent
        else:
            grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(68 + self._hover * 44)))
            grad.setColorAt(1.0, QColor(swatch2.red(), swatch2.green(), swatch2.blue(), int(42 + self._hover * 32)))
            rim_col = QColor(accent.red(), accent.green(), accent.blue(), int(145 + self._hover * 85))
            fg = QColor("#ffffff")
            glyph_col = QColor("#ffffff")

        p.setBrush(QBrush(grad))
        p.setPen(QPen(rim_col, 1.25))
        p.drawRoundedRect(rect, 14.0, 14.0)

        self._draw_layout_glyph(p, 13.0, rect.center().y(), glyph_col)
        p.setFont(self._font)
        p.setPen(fg)
        p.drawText(
            QRectF(31.0, 0.0, self.width() - 50.0, self.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            label,
        )
        p.setPen(QPen(QColor(255, 255, 255, 160), 0.9))
        p.setBrush(dot_color)
        p.drawEllipse(QPointF(self.width() - 13.5, rect.center().y()), 3.5, 3.5)


class _StylePreviewCanvas(QWidget):
    """Detailed miniature vector preview showing how each launcher style looks in the active theme."""

    def __init__(self, style_id: str, theme: Optional[ThemeSpec] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._style_id = style_id
        self._theme: ThemeSpec = theme or get_theme("violet")
        self.setFixedSize(244, 154)

    def set_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        clip = QPainterPath()
        clip.addRoundedRect(outer, 10.0, 10.0)
        p.setClipPath(clip)

        if self._style_id == "glass":
            self._paint_glass_preview(p, outer)
        elif self._style_id == "obsidian":
            self._paint_obsidian_preview(p, outer)
        else:
            self._paint_tactile_preview(p, outer)

        p.setClipping(False)
        p.setBrush(Qt.BrushStyle.NoBrush)
        pal = resolve_style_palette(self._style_id, self._theme)
        border = QColor(pal.border) if self._style_id != "glass" else QColor(255, 255, 255, 32)
        p.setPen(QPen(border, 1.0))
        p.drawRoundedRect(outer, 10.0, 10.0)

    def _paint_glass_preview(self, p: QPainter, outer: QRectF) -> None:
        t = self._theme
        acc = QColor(t.accent)
        sw2 = QColor(t.swatch2)
        bg = QLinearGradient(outer.topLeft(), outer.bottomRight())
        bg.setColorAt(0.0, QColor(*t.bg_top))
        bg.setColorAt(1.0, QColor(*t.bg_bot))
        p.fillRect(outer, bg)

        b1 = QRadialGradient(QPointF(42, 28), 96)
        b1.setColorAt(0.0, QColor(*t.blob1, 175))
        b1.setColorAt(1.0, QColor(*t.blob1, 0))
        p.fillRect(outer, b1)

        b2 = QRadialGradient(QPointF(212, 128), 92)
        b2.setColorAt(0.0, QColor(*t.blob2, 150))
        b2.setColorAt(1.0, QColor(*t.blob2, 0))
        p.fillRect(outer, b2)

        win = outer.adjusted(12, 12, -12, -12)
        p.setBrush(QColor(*t.bg_top, 210 if t.is_light else 168))
        p.setPen(QPen(QColor(*t.border_rgba), 1.0))
        p.drawRoundedRect(win, 7.0, 7.0)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.text_primary))
        p.drawRoundedRect(QRectF(win.left() + 8, win.top() + 10, 22, 5.5), 2.5, 2.5)

        sr = QRectF(win.left() + 36, win.top() + 7, 134, 12)
        p.setBrush(QColor(255, 255, 255, 160 if t.is_light else 32))
        p.setPen(QPen(acc, 1.0))
        p.drawRoundedRect(sr, 6.0, 6.0)

        p.setPen(Qt.PenStyle.NoPen)
        for i in range(3):
            bx = win.right() - 16 - i * 13
            p.setBrush(QColor(15, 23, 42, 34) if t.is_light else QColor(255, 255, 255, 45))
            p.drawEllipse(QPointF(bx, win.top() + 13), 4.5, 4.5)

        tab_rail = QRectF(win.left() + 8, win.top() + 25, 118, 10)
        p.setBrush(QColor(15, 23, 42, 20) if t.is_light else QColor(255, 255, 255, 24))
        p.drawRoundedRect(tab_rail, 5.0, 5.0)
        p.setBrush(QColor(acc.red(), acc.green(), acc.blue(), 195))
        p.drawRoundedRect(QRectF(tab_rail.left() + 2, tab_rail.top() + 1.5, 28, 7), 3.5, 3.5)

        card_palettes = [
            (t.swatch, t.swatch2),
            ("#ec4899", "#8b5cf6"),
            ("#10b981", "#22d3ee"),
            ("#f59e0b", "#ef4444"),
            ("#3b82f6", t.accent),
            (t.accent, sw2.name()),
        ]
        cw, ch = 62.0, 41.0
        gx, gy = 9.0, 7.0
        ox = win.left() + 8.0
        oy = win.top() + 41.0
        for idx, (c1, c2) in enumerate(card_palettes):
            col = idx % 3
            row = idx // 3
            cr = QRectF(ox + col * (cw + gx), oy + row * (ch + gy), cw, ch)
            cg = QLinearGradient(cr.topLeft(), cr.bottomRight())
            if t.is_light:
                cg.setColorAt(0.0, QColor(255, 255, 255, 220))
                cg.setColorAt(1.0, QColor(226, 232, 240, 210))
            else:
                cg.setColorAt(0.0, QColor(255, 255, 255, 36))
                cg.setColorAt(1.0, QColor(15, 23, 42, 110))
            p.setBrush(QBrush(cg))
            p.setPen(QPen(acc if idx == 0 else QColor(*t.border_rgba), 1.0 if idx == 0 else 0.7))
            p.drawRoundedRect(cr, 6.0, 6.0)

            ig = QRadialGradient(QPointF(cr.center().x(), cr.top() + 15), 22)
            col1 = QColor(c1)
            col1.setAlpha(155)
            col2 = QColor(c2)
            col2.setAlpha(0)
            ig.setColorAt(0.0, col1)
            ig.setColorAt(1.0, col2)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ig)
            p.drawRoundedRect(cr.adjusted(1, 1, -1, -12), 5.0, 5.0)

            p.setBrush(QColor(c1))
            p.drawRoundedRect(QRectF(cr.center().x() - 7, cr.top() + 7, 14, 14), 4.0, 4.0)
            if idx == 0:
                p.setBrush(acc)
                p.drawEllipse(QPointF(cr.right() - 8, cr.bottom() - 16), 4.0, 4.0)
            p.setBrush(QColor(15, 23, 42, 140) if t.is_light else QColor(255, 255, 255, 170))
            p.drawRoundedRect(QRectF(cr.left() + 6, cr.bottom() - 8, 30, 2.8), 1.2, 1.2)

    def _paint_obsidian_preview(self, p: QPainter, outer: QRectF) -> None:
        pal = resolve_style_palette("obsidian", self._theme)
        p.fillRect(outer, QColor(pal.recessed_bg))

        win = outer.adjusted(11, 11, -11, -11)
        p.setBrush(QColor(pal.window_bg))
        p.setPen(QPen(QColor(pal.border_hover), 1.0))
        p.drawRoundedRect(win, 3.0, 3.0)

        hdr = QRectF(win.left() + 1, win.top() + 1, win.width() - 2, 23)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal.header_bg))
        p.drawRect(hdr)
        p.setPen(QPen(QColor(pal.divider), 1.0))
        p.drawLine(QPointF(win.left(), hdr.bottom()), QPointF(win.right(), hdr.bottom()))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal.text_primary))
        p.drawRect(QRectF(win.left() + 8, win.top() + 10, 20, 4.5))

        sr = QRectF(win.left() + 34, win.top() + 6.5, 138, 11.5)
        p.setBrush(QColor(pal.input_bg))
        p.setPen(QPen(QColor(pal.input_border), 0.8))
        p.drawRoundedRect(sr, 2.5, 2.5)

        p.setPen(Qt.PenStyle.NoPen)
        for i in range(3):
            bx = win.right() - 15 - i * 12
            p.setBrush(QColor(pal.btn_bg))
            p.drawRoundedRect(QRectF(bx - 4, win.top() + 8, 8.5, 8.5), 2.0, 2.0)

        tx = win.left() + 9
        ty = hdr.bottom() + 9
        for i, tw in enumerate((22, 26, 22, 28)):
            p.setBrush(QColor(pal.text_primary) if i == 0 else QColor(pal.text_muted))
            p.drawRect(QRectF(tx, ty, tw, 3.0))
            if i == 0:
                p.setBrush(QColor(pal.accent))
                p.drawRect(QRectF(tx, ty + 5.5, tw, 1.8))
            tx += tw + 9

        icon_cols = (pal.accent, "#a855f7", "#22c55e", "#f97316", "#ec4899", "#6366f1", "#eab308", "#94a3b8")
        tw, th = 98.0, 17.5
        gx, gy = 7.0, 5.0
        ox = win.left() + 9.0
        oy = hdr.bottom() + 21.0
        for idx, ic in enumerate(icon_cols):
            col = idx % 2
            row = idx // 2
            tr_rect = QRectF(ox + col * (tw + gx), oy + row * (th + gy), tw, th)
            is_sel = idx == 0
            p.setBrush(QColor(pal.surface_selected if is_sel else pal.surface_bg))
            p.setPen(QPen(QColor(pal.accent if is_sel else pal.border), 0.9))
            p.drawRoundedRect(tr_rect, 2.5, 2.5)
            if is_sel:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(pal.accent))
                p.drawRect(QRectF(tr_rect.left() + 0.6, tr_rect.top() + 3.0, 1.8, tr_rect.height() - 6.0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(ic))
            p.drawRoundedRect(QRectF(tr_rect.left() + 5, tr_rect.top() + 3.2, 11, 11), 2.0, 2.0)
            p.setBrush(QColor(pal.text_primary))
            p.drawRect(QRectF(tr_rect.left() + 20, tr_rect.top() + 4.5, 42 - (idx % 3) * 6, 3.0))
            p.setBrush(QColor(pal.text_muted))
            p.drawRect(QRectF(tr_rect.left() + 20, tr_rect.top() + 10.2, 24, 2.2))
            if idx == 0 or idx == 3:
                p.setBrush(QColor("#22c55e"))
                p.drawEllipse(QPointF(tr_rect.right() - 7.0, tr_rect.center().y()), 2.0, 2.0)

    def _paint_tactile_preview(self, p: QPainter, outer: QRectF) -> None:
        pal = resolve_style_palette("tactile", self._theme)
        p.fillRect(outer, QColor(pal.recessed_bg))

        win = outer.adjusted(10, 10, -14, -14)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal.ink_shadow))
        p.drawRoundedRect(win.translated(3.5, 3.5), 6.0, 6.0)

        p.setBrush(QColor(pal.window_bg))
        p.setPen(QPen(QColor(pal.border), 1.3))
        p.drawRoundedRect(win, 6.0, 6.0)

        hdr = QRectF(win.left() + 1, win.top() + 1, win.width() - 2, 24)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal.header_bg))
        p.drawRoundedRect(hdr, 5.0, 5.0)
        p.setPen(QPen(QColor(pal.border), 1.2))
        p.drawLine(QPointF(win.left(), hdr.bottom()), QPointF(win.right(), hdr.bottom()))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal.dot_color))
        dx = win.left() + 10
        while dx < win.right() - 4:
            dy = hdr.bottom() + 8
            while dy < win.bottom() - 4:
                p.drawEllipse(QPointF(dx, dy), 0.7, 0.7)
                dy += 9
            dx += 9

        p.setBrush(QColor(pal.text_primary))
        p.drawRect(QRectF(win.left() + 8, win.top() + 10, 20, 5.0))
        sr = QRectF(win.left() + 34, win.top() + 6.5, 118, 12)
        p.setBrush(QColor(pal.input_bg))
        p.setPen(QPen(QColor(pal.border), 1.0))
        p.drawRoundedRect(sr, 3.5, 3.5)

        p.setBrush(QColor(pal.accent))
        p.drawRoundedRect(QRectF(win.right() - 60, win.top() + 6.5, 22, 12), 3.0, 3.0)
        p.setBrush(QColor(pal.surface_bg))
        for i in range(2):
            p.drawRoundedRect(QRectF(win.right() - 32 + i * 13, win.top() + 6.5, 10, 12), 3.0, 3.0)

        rail = QRectF(win.left() + 8, hdr.bottom() + 5, 112, 10)
        p.setBrush(QColor(pal.recessed_bg))
        p.setPen(QPen(QColor(pal.border), 0.9))
        p.drawRoundedRect(rail, 3.5, 3.5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#18181b" if pal.is_light else pal.surface_hover))
        p.drawRoundedRect(QRectF(rail.left() + 1.5, rail.top() + 1.5, 28, 7), 2.5, 2.5)
        p.setBrush(QColor(pal.accent))
        p.drawEllipse(QPointF(rail.left() + 5.5, rail.center().y()), 1.4, 1.4)

        accent_cols = (pal.accent, "#2563eb", "#16a34a", pal.text_primary, "#d97706", "#7c3aed")
        cw, ch = 60.0, 41.0
        gx, gy = 9.0, 8.0
        ox = win.left() + 9.0
        oy = hdr.bottom() + 20.0
        for idx, ic in enumerate(accent_cols):
            col = idx % 3
            row = idx // 3
            cr = QRectF(ox + col * (cw + gx), oy + row * (ch + gy), cw, ch)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal.ink_shadow))
            p.drawRoundedRect(cr.translated(2.0, 2.2), 4.0, 4.0)

            p.setBrush(QColor(pal.surface_hover if idx == 0 else pal.surface_bg))
            p.setPen(QPen(QColor(pal.accent if idx == 0 else pal.border), 1.2 if idx == 0 else 0.9))
            p.drawRoundedRect(cr, 4.0, 4.0)

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#16a34a") if idx == 2 else (QColor(pal.accent) if idx == 0 else QColor(pal.dot_color)))
            p.drawEllipse(QPointF(cr.left() + 5.5, cr.top() + 5.0), 1.6, 1.6)
            bay = QRectF(cr.left() + 4.5, cr.top() + 9.5, cr.width() - 9.0, 19.0)
            p.setBrush(QColor(pal.recessed_bg))
            p.setPen(QPen(QColor(pal.border), 0.7))
            p.drawRoundedRect(bay, 2.0, 2.0)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(ic))
            p.drawRoundedRect(QRectF(bay.center().x() - 5.5, bay.center().y() - 5.5, 11, 11), 2.5, 2.5)
            p.setBrush(QColor(pal.text_primary))
            p.drawRect(QRectF(cr.left() + 5, cr.bottom() - 8, 28, 2.8))


class _StyleOptionCard(QWidget):
    """Selectable card containing a live miniature preview, title, description, and tags."""

    clicked = pyqtSignal(str)
    double_clicked = pyqtSignal(str)

    def __init__(self, style_id: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.style_id = style_id
        self._selected = False
        self._host_style = "glass"
        self._theme: ThemeSpec = get_theme("violet")
        self._hover = 0.0
        self._hover_target = 0.0

        self.setFixedSize(268, 338)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setMouseTracking(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 14)
        layout.setSpacing(8)

        self._preview = _StylePreviewCanvas(style_id, self)
        layout.addWidget(self._preview, 0, Qt.AlignmentFlag.AlignCenter)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        self._title_lbl = QLabel(tr(f"style.{style_id}.name"))
        self._title_lbl.setFont(QFont("Segoe UI Variable", 12, QFont.Weight.DemiBold))
        title_row.addWidget(self._title_lbl)
        title_row.addStretch()

        self._badge_lbl = QLabel(tr(f"style.{style_id}.badge"))
        self._badge_lbl.setFont(QFont("Segoe UI Variable", 8, QFont.Weight.DemiBold))
        title_row.addWidget(self._badge_lbl)
        layout.addLayout(title_row)

        self._desc_lbl = QLabel(tr(f"style.{style_id}.desc"))
        self._desc_lbl.setWordWrap(True)
        self._desc_lbl.setFont(QFont("Segoe UI Variable", 9))
        self._desc_lbl.setMinimumHeight(54)
        self._desc_lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self._desc_lbl)

        self._tags_lbl = QLabel(tr(f"style.{style_id}.tags"))
        self._tags_lbl.setFont(QFont("Segoe UI Variable", 8, QFont.Weight.Medium))
        layout.addWidget(self._tags_lbl)

        layout.addStretch()

        self._status_lbl = QLabel("")
        self._status_lbl.setFont(QFont("Segoe UI Variable", 9, QFont.Weight.DemiBold))
        self._status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._status_lbl.setFixedHeight(26)
        layout.addWidget(self._status_lbl)

        self._refresh_text_styles()

    def set_state(self, selected: bool, host_style: str, theme: ThemeSpec) -> None:
        self._selected = selected
        self._host_style = host_style
        self._theme = theme
        self._preview.set_theme(theme)
        self._refresh_text_styles()
        self.update()

    def _refresh_text_styles(self) -> None:
        host_pal = resolve_style_palette(self._host_style, self._theme)
        card_pal = resolve_style_palette(self.style_id, self._theme)
        is_light_host = host_pal.is_light

        self._title_lbl.setStyleSheet(f"color: {host_pal.text_primary}; background: transparent;")
        self._desc_lbl.setStyleSheet(f"color: {host_pal.text_muted}; background: transparent;")
        self._tags_lbl.setStyleSheet(f"color: {host_pal.text_muted}; background: transparent;")

        badge_bg = card_pal.accent_soft
        badge_fg = card_pal.accent
        if is_light_host and QColor(badge_fg).lightness() > 210:
            badge_fg = host_pal.text_primary
        self._badge_lbl.setStyleSheet(
            f"color: {badge_fg}; background: {badge_bg}; border: 1px solid {badge_fg}; "
            f"border-radius: 6px; padding: 2px 7px;"
        )

        if self._selected:
            st_bg = host_pal.accent
            st_fg = host_pal.text_on_accent
            st_bd = host_pal.border if self._host_style == "tactile" else host_pal.accent
            self._status_lbl.setText(tr("style_dlg.active_badge"))
            self._status_lbl.setStyleSheet(
                f"color: {st_fg}; background: {st_bg}; border: 1px solid {st_bd}; border-radius: 6px;"
            )
        else:
            self._status_lbl.setText(tr("style_dlg.select_hint"))
            self._status_lbl.setStyleSheet(
                f"color: {host_pal.text_muted}; background: {host_pal.recessed_bg}; "
                f"border: 1px solid {host_pal.border}; border-radius: 6px;"
            )

    def _step(self, dt: float) -> bool:
        self._hover = _damp(self._hover, self._hover_target, 20.0, dt)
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

    def leaveEvent(self, event) -> None:
        self._hover_target = 0.0
        CLOCK_144.add(self._step)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.style_id)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.double_clicked.emit(self.style_id)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(2.0, 2.0, self.width() - 4.0, self.height() - 4.0)
        if self._host_style == "tactile":
            pal = resolve_style_palette("tactile", self._theme)
            if self._selected or self._hover > 0.15:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(pal.ink_shadow))
                p.drawRoundedRect(rect.translated(2.5, 2.5), 11.0, 11.0)
            bg = QColor(pal.surface_hover if (self._selected or self._hover > 0.2) else pal.surface_bg)
            border = QColor(pal.accent if self._selected else pal.border)
            p.setBrush(bg)
            p.setPen(QPen(border, 2.2 if self._selected else 1.4))
            p.drawRoundedRect(rect, 11.0, 11.0)
            return

        if self._host_style == "obsidian":
            pal = resolve_style_palette("obsidian", self._theme)
            bg = QColor(pal.surface_selected if self._selected else (pal.surface_hover if self._hover > 0.2 else pal.surface_bg))
            border = QColor(pal.accent if self._selected else (pal.border_hover if self._hover > 0.2 else pal.border))
            p.setBrush(bg)
            p.setPen(QPen(border, 1.5 if self._selected else 1.0))
            p.drawRoundedRect(rect, 8.0, 8.0)
            return

        # Glass host
        t = self._theme
        accent = QColor(t.accent)
        if t.is_light:
            bg = QColor(255, 255, 255, int(195 + self._hover * 35 + (25 if self._selected else 0)))
            border = accent if self._selected else QColor(15, 23, 42, int(38 + self._hover * 55))
        else:
            bg = QColor(255, 255, 255, int(18 + self._hover * 14 + (18 if self._selected else 0)))
            border = accent if self._selected else QColor(255, 255, 255, int(44 + self._hover * 60))
        p.setBrush(bg)
        p.setPen(QPen(border, 2.0 if self._selected else 1.1))
        p.drawRoundedRect(rect, 14.0, 14.0)


class StylePickerDialog(QDialog):
    """Modal visual style switcher with miniature previews and live preview behind the window."""

    style_previewed = pyqtSignal(str)

    def __init__(
        self,
        current_style: str,
        theme: Optional[ThemeSpec] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._original_style = get_launcher_style(current_style).id
        self._selected_style = self._original_style
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._cards: List[_StyleOptionCard] = []

        self.setWindowTitle(tr("style_dlg.title"))
        self.setFixedSize(874, 492)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        self._container = QWidget(self)
        self._container.setObjectName("styleDlgContainer")
        outer.addWidget(self._container)

        main = QVBoxLayout(self._container)
        main.setContentsMargins(24, 20, 24, 20)
        main.setSpacing(14)

        # Header
        hdr = QVBoxLayout()
        hdr.setSpacing(3)
        self._title_lbl = QLabel(tr("style_dlg.title"))
        self._title_lbl.setFont(QFont("Segoe UI Variable", 16, QFont.Weight.DemiBold))
        self._sub_lbl = QLabel(tr("style_dlg.subtitle"))
        self._sub_lbl.setFont(QFont("Segoe UI Variable", 10))
        hdr.addWidget(self._title_lbl)
        hdr.addWidget(self._sub_lbl)
        main.addLayout(hdr)

        # 3 side-by-side preview cards
        cards_row = QHBoxLayout()
        cards_row.setSpacing(12)
        for spec in STYLES_LIST:
            card = _StyleOptionCard(spec.id, self._container)
            card.clicked.connect(self._on_card_clicked)
            card.double_clicked.connect(self._on_card_double_clicked)
            cards_row.addWidget(card)
            self._cards.append(card)
        main.addLayout(cards_row)

        # Footer
        footer = QHBoxLayout()
        footer.setSpacing(10)
        self._hint_lbl = QLabel(tr("style_dlg.hint"))
        self._hint_lbl.setFont(QFont("Segoe UI Variable", 9))
        footer.addWidget(self._hint_lbl)
        footer.addStretch()

        self._btn_cancel = GlassButton(tr("style_dlg.cancel"), radius=11, font_size=10, pad_x=16, pad_y=8)
        self._btn_cancel.clicked.connect(self._cancel_and_revert)
        self._btn_apply = GlassButton(
            tr("style_dlg.apply"),
            accent=QColor("#6366f1"),
            radius=11,
            font_size=10,
            bold=True,
            pad_x=20,
            pad_y=8,
        )
        self._btn_apply.clicked.connect(self.accept)
        footer.addWidget(self._btn_cancel)
        footer.addWidget(self._btn_apply)
        main.addLayout(footer)

        self._refresh_visuals()

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(180)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def selected_style(self) -> str:
        return self._selected_style

    def _on_card_clicked(self, style_id: str) -> None:
        if self._selected_style == style_id:
            return
        self._selected_style = style_id
        self._refresh_visuals()
        self.style_previewed.emit(style_id)

    def _on_card_double_clicked(self, style_id: str) -> None:
        self._selected_style = style_id
        self._refresh_visuals()
        self.style_previewed.emit(style_id)
        self.accept()

    def _cancel_and_revert(self) -> None:
        if self._selected_style != self._original_style:
            self.style_previewed.emit(self._original_style)
        self.reject()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._cancel_and_revert()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.accept()
            event.accept()
            return
        super().keyPressEvent(event)

    def _refresh_visuals(self) -> None:
        host = self._selected_style
        t = self._theme
        pal = resolve_style_palette(host, t)

        if host == "glass":
            br, bg, bb = t.bg_top
            alpha = 248 if t.is_light else 242
            bg_css = f"rgba({br}, {bg}, {bb}, {alpha})"
            bd_css = t.accent
            bd_w = "1.2px"
            r = 20
            accent = QColor(t.swatch if not t.is_light else "#4f46e5")
        else:
            bg_css = pal.window_bg
            bd_css = pal.border
            bd_w = "2px" if host == "tactile" else "1px"
            r = 12 if host == "tactile" else 8
            accent = QColor(pal.accent)

        self._container.setStyleSheet(
            f"#styleDlgContainer {{ background-color: {bg_css}; border: {bd_w} solid {bd_css}; border-radius: {r}px; }}"
        )
        self._title_lbl.setStyleSheet(f"color: {pal.text_primary}; background: transparent;")
        self._sub_lbl.setStyleSheet(f"color: {pal.text_muted}; background: transparent;")
        self._hint_lbl.setStyleSheet(f"color: {pal.text_muted}; background: transparent;")

        self._btn_cancel.apply_theme(t)
        self._btn_cancel.set_ui_style(host)
        self._btn_cancel.set_light_mode(pal.is_light)
        self._btn_apply.apply_theme(t)
        self._btn_apply.set_ui_style(host)
        self._btn_apply.set_accent(accent)

        for card in self._cards:
            card.set_state(card.style_id == self._selected_style, host, t)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        parent = self.parentWidget()
        screen = QApplication.screenAt(parent.frameGeometry().center()) if (parent and parent.isVisible()) else QApplication.primaryScreen()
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
