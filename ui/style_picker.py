from __future__ import annotations

import math
from typing import Optional

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import QPushButton, QWidget

from i18n import tr
from launcher_styles import (
    CustomizationConfig,
    get_active_customization,
    get_base_style_id,
    get_style_display_name,
    resolve_card_layout_mode,
    resolve_effective_theme,
    resolve_style_palette,
)
from themes import ThemeSpec, get_theme
from ui.media_fx import build_icon_clip_path, make_ui_font, paint_background_pattern, parse_qcolor
from ui.widgets import CLOCK_144, _damp


class StyleSwitcherButton(QPushButton):
    """Prominent top-bar button opening the AURA Customization Studio."""

    def __init__(
        self,
        theme: Optional[ThemeSpec] = None,
        ui_style: str = "glass",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._ui_style_id: str = ui_style
        self._ui_style: str = get_base_style_id(ui_style)
        self._hover = 0.0
        self._hover_target = 0.0
        self._press = 0.0
        self._press_target = 0.0
        self._font = make_ui_font(10, demibold=True)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFlat(True)
        self.setFixedHeight(38)
        self.apply_language()

    def apply_language(self) -> None:
        label = tr("btn.style.label")
        self.setText(label)
        style_name = get_style_display_name(self._ui_style_id)
        self.setToolTip(f"{tr('btn.style.tooltip')}  •  {style_name}")
        self._font = make_ui_font(10, demibold=True)
        fm = QFontMetrics(self._font)
        w = max(92, fm.horizontalAdvance(label) + 54)
        self.setFixedWidth(w)
        self.update()

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        self.update()

    def set_ui_style(self, style_id: str) -> None:
        self._ui_style_id = style_id
        self._ui_style = get_base_style_id(style_id)
        self.apply_language()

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
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(x, cy - 6.5, 5.5, 13.0), 1.4, 1.4)
        p.drawRoundedRect(QRectF(x + 7.2, cy - 6.5, 6.2, 5.6), 1.4, 1.4)
        p.drawRoundedRect(QRectF(x + 7.2, cy + 0.9, 6.2, 5.6), 1.4, 1.4)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        label = self.text()
        pal = resolve_style_palette(self._ui_style_id, self._theme)
        r = float(pal.ctrl_radius)
        dot_color = parse_qcolor(pal.accent)
        self._font = make_ui_font(10, demibold=True)

        if self._ui_style == "obsidian":
            scale = 1.0 - self._press * 0.02
            p.translate(self.width() * 0.5, self.height() * 0.5)
            p.scale(scale, scale)
            p.translate(-self.width() * 0.5, -self.height() * 0.5)
            rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
            bg = parse_qcolor(pal.btn_hover) if self._hover > 0.25 else parse_qcolor(pal.btn_bg)
            border = parse_qcolor(pal.accent) if self._hover > 0.35 else parse_qcolor(pal.btn_border)
            p.setBrush(bg)
            p.setPen(QPen(border, 1.15))
            p.drawRoundedRect(rect, min(14.0, r), min(14.0, r))
            self._draw_layout_glyph(p, 13.0, rect.center().y(), parse_qcolor(pal.accent))
            p.setFont(self._font)
            p.setPen(parse_qcolor(pal.text_primary))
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
                p.setBrush(parse_qcolor(pal.ink_shadow))
                p.drawRoundedRect(face.translated(0.0, 2.5), min(14.0, r), min(14.0, r))
            bg = parse_qcolor(pal.accent_hover if self._hover > 0.25 else pal.accent)
            fg = parse_qcolor(pal.text_on_accent)
            p.setBrush(bg)
            p.setPen(QPen(parse_qcolor(pal.border), 1.6))
            p.drawRoundedRect(face, min(14.0, r), min(14.0, r))
            self._draw_layout_glyph(p, face.left() + 12.0, face.center().y(), fg)
            p.setFont(self._font)
            p.setPen(fg)
            p.drawText(
                QRectF(face.left() + 30.0, face.top(), face.width() - 46.0, face.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                label,
            )
            p.setPen(QPen(parse_qcolor(pal.border), 1.0))
            p.setBrush(parse_qcolor(pal.surface_bg))
            p.drawEllipse(QPointF(face.right() - 12.5, face.center().y()), 3.4, 3.4)
            return

        # Default: AURA Glass luminous pill button
        scale = 1.0 - self._press * 0.04
        p.translate(self.width() * 0.5, self.height() * 0.5)
        p.scale(scale, scale)
        p.translate(-self.width() * 0.5, -self.height() * 0.5)

        t = self._theme
        accent = parse_qcolor(pal.accent)
        swatch2 = parse_qcolor(pal.accent2)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

        grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if t.is_light:
            grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(32 + self._hover * 34)))
            grad.setColorAt(1.0, QColor(255, 255, 255, int(195 + self._hover * 38)))
            rim_col = QColor(accent.red(), accent.green(), accent.blue(), int(130 + self._hover * 85))
            fg = parse_qcolor(pal.text_primary)
            glyph_col = accent
        else:
            grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(68 + self._hover * 44)))
            grad.setColorAt(1.0, QColor(swatch2.red(), swatch2.green(), swatch2.blue(), int(42 + self._hover * 32)))
            rim_col = QColor(accent.red(), accent.green(), accent.blue(), int(145 + self._hover * 85))
            fg = parse_qcolor(pal.text_primary)
            glyph_col = fg

        p.setBrush(QBrush(grad))
        p.setPen(QPen(rim_col, 1.25))
        p.drawRoundedRect(rect, min(18.0, r), min(18.0, r))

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
    """Faithful miniature vector preview reflecting style, theme, custom colors, grading, pattern, layout & icon shape."""

    def __init__(
        self,
        style_id: str,
        theme: Optional[ThemeSpec] = None,
        custom: Optional[CustomizationConfig] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._style_id = style_id
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._custom: Optional[CustomizationConfig] = custom
        self.setFixedSize(244, 154)

    def set_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        self.update()

    def set_state(self, style_id: str, theme: ThemeSpec, custom: Optional[CustomizationConfig] = None) -> None:
        self._style_id = style_id
        self._theme = theme
        self._custom = custom
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        clip = QPainterPath()
        clip.addRoundedRect(outer, 10.0, 10.0)
        p.setClipPath(clip)

        cfg = self._custom if self._custom is not None else CustomizationConfig()
        base_sid = get_base_style_id(self._style_id)
        eff_theme = resolve_effective_theme(self._theme, cfg)
        pal = resolve_style_palette(self._style_id, self._theme, cfg)
        layout_mode = resolve_card_layout_mode(self._style_id, cfg)

        # Outer canvas backdrop
        p.fillRect(outer, parse_qcolor(pal.recessed_bg))

        # Mini window rectangle
        win = outer.adjusted(10, 10, -10, -10)
        win_r = max(0.0, min(14.0, float(pal.window_radius) * 0.65))
        if base_sid == "tactile":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(parse_qcolor(pal.ink_shadow))
            p.drawRoundedRect(win.translated(3.0, 3.0), win_r, win_r)

        win_clip = QPainterPath()
        win_clip.addRoundedRect(win, win_r, win_r)
        p.save()
        p.setClipPath(win_clip, Qt.ClipOperation.IntersectClip)

        # Window background fill (gradient angle aware)
        if pal.backdrop_mode == "gradient" or base_sid == "glass":
            ang = math.radians(cfg.bg_gradient_angle)
            dx = math.cos(ang) * win.width() * 0.5
            dy = math.sin(ang) * win.height() * 0.5
            c = win.center()
            bg = QLinearGradient(c.x() - dx, c.y() - dy, c.x() + dx, c.y() + dy)
            bg.setColorAt(0.0, parse_qcolor(pal.window_bg))
            bg.setColorAt(1.0, parse_qcolor(pal.window_bg_bot))
            p.fillRect(win, bg)
        else:
            p.fillRect(win, parse_qcolor(pal.window_bg))

        # Subtle blobs for glass or acrylic
        if (base_sid == "glass" or pal.backdrop_mode == "acrylic") and cfg.enable_bg_blobs:
            b1 = QRadialGradient(QPointF(win.left() + 30, win.top() + 20), 86)
            b1.setColorAt(0.0, QColor(*eff_theme.blob1, 145))
            b1.setColorAt(1.0, QColor(*eff_theme.blob1, 0))
            p.fillRect(win, b1)
            b2 = QRadialGradient(QPointF(win.right() - 28, win.bottom() - 22), 82)
            b2.setColorAt(0.0, QColor(*eff_theme.blob2, 120))
            b2.setColorAt(1.0, QColor(*eff_theme.blob2, 0))
            p.fillRect(win, b2)

        # Wallpaper tint indicator
        if pal.backdrop_mode == "wallpaper" and cfg.bg_image_path:
            wg = QLinearGradient(win.topLeft(), win.bottomRight())
            acc = parse_qcolor(pal.accent)
            acc2 = parse_qcolor(pal.accent2)
            wg.setColorAt(0.0, QColor(acc.red(), acc.green(), acc.blue(), 110))
            wg.setColorAt(1.0, QColor(acc2.red(), acc2.green(), acc2.blue(), 95))
            p.fillRect(win, wg)

        # Header bar
        hdr = QRectF(win.left(), win.top(), win.width(), 24)
        if base_sid in ("obsidian", "tactile"):
            p.fillRect(hdr, parse_qcolor(pal.header_bg))
            p.setPen(QPen(parse_qcolor(pal.divider), 1.0))
            p.drawLine(QPointF(win.left(), hdr.bottom()), QPointF(win.right(), hdr.bottom()))

        # Background pattern
        eff_pat = cfg.bg_pattern if cfg.bg_pattern != "auto" else ("dots" if base_sid == "tactile" else "none")
        if eff_pat != "none":
            paint_background_pattern(
                p,
                QRectF(win.left(), hdr.bottom(), win.width(), win.height() - hdr.height()),
                eff_pat,
                parse_qcolor(pal.dot_color),
                cfg.bg_pattern_opacity if cfg.bg_pattern != "auto" else 65,
                max(8, cfg.bg_pattern_spacing // 2),
            )

        # Top chrome bar
        p.setPen(Qt.PenStyle.NoPen)
        if cfg.show_logo:
            p.setBrush(parse_qcolor(pal.text_primary))
            p.drawRoundedRect(QRectF(win.left() + 8, win.top() + 9, 20, 5), 2.0, 2.0)
        sr_x = win.left() + (34 if cfg.show_logo else 8)
        sr = QRectF(sr_x, win.top() + 6, win.right() - sr_x - 36, 12)
        p.setBrush(parse_qcolor(pal.input_bg))
        p.setPen(QPen(parse_qcolor(pal.accent if cfg.enable_search_glow else pal.input_border), 1.0))
        p.drawRoundedRect(sr, min(6.0, pal.ctrl_radius * 0.5), min(6.0, pal.ctrl_radius * 0.5))

        p.setPen(Qt.PenStyle.NoPen)
        for i in range(2):
            bx = win.right() - 12 - i * 11
            p.setBrush(parse_qcolor(pal.accent if i == 1 else pal.btn_bg))
            p.drawEllipse(QPointF(bx, win.top() + 12), 3.6, 3.6)

        # Filter tabs rail
        oy = hdr.bottom() + 6
        if cfg.show_filter_tabs:
            p.setBrush(parse_qcolor(pal.recessed_bg))
            p.drawRoundedRect(QRectF(win.left() + 8, oy, 102, 9), 4.0, 4.0)
            p.setBrush(parse_qcolor(pal.accent))
            p.drawRoundedRect(QRectF(win.left() + 9.5, oy + 1.5, 26, 6), 3.0, 3.0)
            oy += 14

        # Cards grid matching the chosen layout mode & icon shape!
        cols_pal = [pal.accent, pal.accent2, "#10b981", "#f59e0b", "#ec4899", "#3b82f6"]
        card_r = max(0.0, min(9.0, float(pal.card_radius) * 0.48))
        area_w = win.width() - 16.0
        area_h = win.bottom() - oy - 8.0
        ox = win.left() + 8.0

        def _draw_mini_icon(ir: QRectF, col_hex: str) -> None:
            cp = build_icon_clip_path(ir, cfg.icon_shape, cfg.icon_corner_radius)
            p.save()
            p.setClipPath(cp, Qt.ClipOperation.IntersectClip)
            p.fillRect(ir, QColor(col_hex))
            p.restore()
            if cfg.icon_frame == "accent_ring":
                p.setPen(QPen(QColor(col_hex), 1.2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(cp)

        if layout_mode == "compact":
            cw, ch, gx, gy = (area_w - 6.0) / 2.0, 17.5, 6.0, 5.0
            for idx, ic in enumerate(cols_pal):
                c, r_i = idx % 2, idx // 2
                cr = QRectF(ox + c * (cw + gx), oy + r_i * (ch + gy), cw, ch)
                if cr.bottom() > win.bottom() - 4:
                    break
                p.setBrush(parse_qcolor(pal.surface_selected if idx == 0 else pal.surface_bg))
                p.setPen(QPen(parse_qcolor(pal.accent if idx == 0 else pal.border), 0.9))
                p.drawRoundedRect(cr, card_r, card_r)
                _draw_mini_icon(QRectF(cr.left() + 4, cr.top() + 3, 11.5, 11.5), ic)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(parse_qcolor(pal.text_primary))
                p.drawRect(QRectF(cr.left() + 19, cr.top() + 4.5, cw * 0.44, 2.8))
                p.setBrush(parse_qcolor(pal.text_muted))
                p.drawRect(QRectF(cr.left() + 19, cr.top() + 10.0, cw * 0.28, 2.2))
        elif layout_mode == "banner":
            cw, ch, gx, gy = (area_w - 6.0) / 2.0, 32.0, 6.0, 6.0
            for idx, ic in enumerate(cols_pal[:4]):
                c, r_i = idx % 2, idx // 2
                cr = QRectF(ox + c * (cw + gx), oy + r_i * (ch + gy), cw, ch)
                p.setBrush(parse_qcolor(pal.surface_bg))
                p.setPen(QPen(parse_qcolor(pal.accent if idx == 0 else pal.border), 0.9))
                p.drawRoundedRect(cr, card_r, card_r)
                _draw_mini_icon(QRectF(cr.left() + 6, cr.center().y() - 9, 18, 18), ic)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(parse_qcolor(pal.text_primary))
                p.drawRect(QRectF(cr.left() + 29, cr.center().y() - 5, cw - 38, 3.2))
                p.setBrush(parse_qcolor(pal.text_muted))
                p.drawRect(QRectF(cr.left() + 29, cr.center().y() + 2, cw * 0.35, 2.4))
        elif layout_mode == "minimal_icon":
            cw, ch, gx, gy = (area_w - 18.0) / 4.0, (area_h - 6.0) / 2.0, 6.0, 6.0
            for idx, ic in enumerate(cols_pal + ["#6366f1", "#22d3ee"]):
                c, r_i = idx % 4, idx // 4
                cr = QRectF(ox + c * (cw + gx), oy + r_i * (ch + gy), cw, ch)
                isz = min(cw - 14.0, ch - 14.0)
                _draw_mini_icon(QRectF(cr.center().x() - isz * 0.5, cr.top() + 3, isz, isz), ic)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(parse_qcolor(pal.text_primary))
                p.drawRoundedRect(QRectF(cr.center().x() - 12, cr.bottom() - 7, 24, 2.8), 1.0, 1.0)
        else:
            # Poster or Tactile 3x2 grid
            cw, ch, gx, gy = (area_w - 14.0) / 3.0, max(28.0, (area_h - 7.0) / 2.0), 7.0, 7.0
            for idx, ic in enumerate(cols_pal):
                c, r_i = idx % 3, idx // 3
                cr = QRectF(ox + c * (cw + gx), oy + r_i * (ch + gy), cw, ch)
                if layout_mode == "tactile":
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(parse_qcolor(pal.ink_shadow))
                    p.drawRoundedRect(cr.translated(1.8, 2.0), card_r, card_r)
                p.setBrush(parse_qcolor(pal.surface_hover if idx == 0 else pal.surface_bg))
                p.setPen(QPen(parse_qcolor(pal.accent if idx == 0 else pal.border), 1.0 if idx == 0 else 0.7))
                p.drawRoundedRect(cr, card_r, card_r)
                isz = min(15.0, ch * 0.42)
                _draw_mini_icon(QRectF(cr.center().x() - isz * 0.5, cr.top() + 6.5, isz, isz), ic)
                if cfg.card_show_title:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(parse_qcolor(pal.text_primary))
                    p.drawRoundedRect(QRectF(cr.left() + 6, cr.bottom() - 8, 28, 2.8), 1.2, 1.2)

        p.restore()
        # Window border
        bd = parse_qcolor(pal.border)
        bd.setAlpha(int(round(bd.alpha() * pal.border_opacity)))
        if pal.border_width > 0.05:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(bd, max(0.7, min(2.4, pal.border_width))))
            p.drawRoundedRect(win, win_r, win_r)

        p.setClipping(False)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 34), 1.0))
        p.drawRoundedRect(outer, 10.0, 10.0)


def StylePickerDialog(
    current_style: str,
    theme: Optional[ThemeSpec] = None,
    parent: Optional[QWidget] = None,
    *,
    customization: Optional[CustomizationConfig] = None,
    custom_styles: Optional[list] = None,
    custom_themes: Optional[list] = None,
    initial_tab: str = "styles",
):
    """Backward-compatible entry point returning the full CustomizationStudioDialog."""
    from ui.customization_studio import CustomizationStudioDialog

    t_id = theme.id if theme is not None else "violet"
    cfg = customization if customization is not None else get_active_customization()
    return CustomizationStudioDialog(
        current_style=current_style,
        current_theme=t_id,
        customization=cfg,
        custom_styles=list(custom_styles or []),
        custom_themes=list(custom_themes or []),
        initial_tab=initial_tab,
        parent=parent,
    )
