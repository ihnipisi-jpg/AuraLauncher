import math
import os
import sys
import time
import webbrowser
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTime,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QTransform,
)
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ai_assistant import get_gemini_models_localized
from i18n import GOOGLE_TRANSLATE_LANGUAGES, SUPPORTED_UI_LANGUAGES, format_file_count, tr
from launcher_styles import (
    CustomizationConfig,
    get_active_customization,
    get_base_style_id,
    get_launcher_style,
    get_style_display_name,
    get_ui_font_css,
    resolve_card_layout_mode,
    resolve_style_palette,
    scale_font_px,
)
from settings_manager import AuraSettings
from storage import APP_EXTENSIONS, AppItem, DATA_DIR, guess_category
from themes import THEMES_LIST, ThemeSpec, get_all_themes, get_theme, get_theme_display_name
from ui.media_fx import (
    parse_qcolor,
    build_icon_clip_path,
    make_ui_font,
    process_cover_pixmap,
    process_icon_pixmap,
)
from ui.win_glass import force_foreground_window, set_window_topmost


_LOGO_STENCIL_CACHE: Optional[QPixmap] = None
_BLURRED_ICON_CACHE: Dict[Tuple[str, bool], QPixmap] = {}


def _get_blurred_icon_backdrop(icon_path: str, is_light: bool) -> Optional[QPixmap]:
    """Precompute and cache a zoomed-in Gaussian-blurred icon backdrop (Apple Music / Glass Cover style)."""
    key = (icon_path, is_light)
    cached = _BLURRED_ICON_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        from PIL import Image, ImageFilter

        with Image.open(icon_path) as raw:
            img = raw.convert("RGBA")
            # Composite onto a theme-appropriate base so transparent icon edges don't blur into muddy black
            base_col = (242, 246, 252, 255) if is_light else (18, 22, 34, 255)
            canvas = Image.new("RGBA", img.size, base_col)
            canvas.alpha_composite(img)

            # Zoom in slightly (crop central 74%) and scale to card art aspect ratio so colors fill edge-to-edge
            w, h = canvas.size
            cw = max(1, int(w * 0.74))
            ch = max(1, int(h * 0.74))
            left = (w - cw) // 2
            top = (h - ch) // 2
            cropped = canvas.crop((left, top, left + cw, top + ch))
            target_w, target_h = 196, 176
            resized = cropped.resize((target_w, target_h), Image.Resampling.BICUBIC)
            blurred = resized.filter(ImageFilter.GaussianBlur(radius=18))

            rgba = blurred.tobytes("raw", "RGBA")
            qimg = QImage(rgba, target_w, target_h, target_w * 4, QImage.Format.Format_RGBA8888).copy()
            pm = QPixmap.fromImage(qimg)
            if not pm.isNull():
                _BLURRED_ICON_CACHE[key] = pm
                return pm
    except Exception:
        pass
    return None


def _get_logo_stencil() -> QPixmap:
    global _LOGO_STENCIL_CACHE
    if _LOGO_STENCIL_CACHE is None:
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        p = base / "assets" / "logo_mark.png"
        pm = QPixmap(str(p)) if p.exists() else QPixmap()
        _LOGO_STENCIL_CACHE = pm
    return _LOGO_STENCIL_CACHE


def render_themed_logo_pixmap(
    size: int,
    theme: ThemeSpec,
    glow: bool = False,
    ui_style: str = "glass",
) -> QPixmap:
    """Render pure AURA letters (no background/glow) adapted to the active theme and UI style."""
    dpr = 2
    stencil = _get_logo_stencil()
    if stencil.isNull():
        px = max(8, int(size * dpr))
        out = QPixmap(px, px)
        out.fill(Qt.GlobalColor.transparent)
        out.setDevicePixelRatio(dpr)
        return out

    aspect = max(1.0, min(4.2, stencil.width() / max(1, stencil.height())))
    px_h = max(8, int(size * dpr))
    px_w = max(px_h, int(round(px_h * aspect)))
    out = QPixmap(px_w, px_h)
    out.fill(Qt.GlobalColor.transparent)

    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

    scaled = stencil.scaled(
        px_w,
        px_h,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    sx = (px_w - scaled.width()) // 2
    sy = (px_h - scaled.height()) // 2
    p.drawPixmap(sx, sy, scaled)

    # Tint pure letters to match each UI style / theme cleanly (no background fill)
    base_sid = get_base_style_id(ui_style)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    grad = QLinearGradient(0, 0, px_w, 0)
    if base_sid == "obsidian":
        pal = resolve_style_palette(ui_style, theme)
        grad.setColorAt(0.0, parse_qcolor(pal.text_primary))
        grad.setColorAt(1.0, parse_qcolor(pal.accent))
    elif base_sid == "tactile":
        pal = resolve_style_palette(ui_style, theme)
        grad.setColorAt(0.0, parse_qcolor(pal.text_primary))
        grad.setColorAt(1.0, parse_qcolor(pal.text_primary))
    elif theme.is_light:
        grad.setColorAt(0.0, QColor("#0f172a"))
        grad.setColorAt(1.0, QColor(theme.accent))
    elif theme.id == "black":
        grad.setColorAt(0.0, QColor("#ffffff"))
        grad.setColorAt(1.0, QColor("#cbd5e1"))
    else:
        grad.setColorAt(0.0, QColor(theme.text_primary))
        grad.setColorAt(1.0, QColor(theme.accent))
    p.fillRect(0, 0, px_w, px_h, grad)
    p.end()

    out.setDevicePixelRatio(dpr)
    return out


class AuraLogoWidget(QLabel):
    """Theme- and style-aware minimalist AURA logo widget."""

    def __init__(self, size: int = 24, theme: Optional[ThemeSpec] = None, glow: bool = True, parent=None):
        super().__init__(parent)
        self._size = size
        self._glow = glow
        self._ui_style = "glass"
        self._theme: ThemeSpec = theme or get_theme("violet")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("background: transparent;")
        self.apply_theme(self._theme)

    def set_ui_style(self, style_id: str) -> None:
        base_sid = get_base_style_id(style_id)
        if self._ui_style != base_sid:
            self._ui_style = base_sid
            self.apply_theme(self._theme)

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        pm = render_themed_logo_pixmap(self._size, theme, glow=self._glow, ui_style=self._ui_style)
        dpr = pm.devicePixelRatio() or 1.0
        self.setFixedSize(max(self._size, int(round(pm.width() / dpr))), self._size)
        self.setPixmap(pm)


class _FrameClock144:
    """Shared 144 Hz (7ms PreciseTimer) animation clock for silky-smooth UI motion."""

    def __init__(self) -> None:
        self._callbacks: List[Callable[[float], bool]] = []
        self._timer: Optional[QTimer] = None
        self._last_t: float = 0.0

    def _ensure_timer(self) -> None:
        if self._timer is None:
            self._timer = QTimer()
            self._timer.setTimerType(Qt.TimerType.PreciseTimer)
            self._timer.setInterval(7)  # ~144 FPS
            self._timer.timeout.connect(self._tick)

    def add(self, cb: Callable[[float], bool]) -> None:
        self._ensure_timer()
        if cb not in self._callbacks:
            self._callbacks.append(cb)
        if not self._timer.isActive():
            self._last_t = time.perf_counter()
            self._timer.start()

    def remove(self, cb: Callable[[float], bool]) -> None:
        if cb in self._callbacks:
            self._callbacks.remove(cb)
        if not self._callbacks and self._timer and self._timer.isActive():
            self._timer.stop()

    def _tick(self) -> None:
        now = time.perf_counter()
        dt = min(0.05, max(0.001, now - self._last_t))
        self._last_t = now
        keep: List[Callable[[float], bool]] = []
        for cb in list(self._callbacks):
            try:
                if cb(dt):
                    keep.append(cb)
            except RuntimeError:
                pass
        self._callbacks = keep
        if not self._callbacks and self._timer:
            self._timer.stop()


CLOCK_144 = _FrameClock144()


def _damp(current: float, target: float, speed: float, dt: float) -> float:
    """Frame-rate independent exponential smoothing (silky at 144Hz+)."""
    return target + (current - target) * (2.718281828 ** (-speed * dt))


class GlassButton(QPushButton):
    """iOS Glass button driven by 144 FPS exponential spring animations."""

    def __init__(
        self,
        text: str = "",
        parent=None,
        *,
        accent: Optional[QColor] = None,
        radius: int = 14,
        danger: bool = False,
        font_size: int = 13,
        bold: bool = False,
        pad_x: int = 17,
        pad_y: int = 8,
    ):
        super().__init__(text, parent)
        self._accent = accent
        self._radius = radius
        self._danger = danger
        self._pad_x = pad_x
        self._pad_y = pad_y
        self._light_mode = False
        self._ui_style = "glass"
        self._theme: ThemeSpec = get_theme("violet")

        self._hover = 0.0
        self._hover_target = 0.0
        self._press = 0.0
        self._press_target = 0.0
        self._active = 1.0 if self.isChecked() else 0.0
        self._active_target = self._active
        self._extra_scale: float = 1.0
        self._base_font_size = font_size
        self._is_bold = bold

        self.setFont(make_ui_font(font_size, demibold=bold))
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFlat(True)

        self.toggled.connect(self._on_toggled)

    def set_light_mode(self, light: bool) -> None:
        if self._light_mode != light:
            self._light_mode = light
            self.update()

    def set_ui_style(self, style_id: str) -> None:
        base_sid = get_base_style_id(style_id)
        if self._ui_style != base_sid:
            self._ui_style = base_sid
            self.update()

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        self.setFont(make_ui_font(self._base_font_size, demibold=self._is_bold))
        self.update()

    def set_accent(self, accent: Optional[QColor]) -> None:
        self._accent = accent
        self.update()

    def _step(self, dt: float) -> bool:
        self._hover = _damp(self._hover, self._hover_target, 18.0, dt)
        self._press = _damp(self._press, self._press_target, 28.0, dt)
        self._active = _damp(self._active, self._active_target, 16.0, dt)

        done = (
            abs(self._hover - self._hover_target) < 0.003
            and abs(self._press - self._press_target) < 0.003
            and abs(self._active - self._active_target) < 0.003
        )
        if done:
            self._hover = self._hover_target
            self._press = self._press_target
            self._active = self._active_target
        self.update()
        return not done

    def _kick(self) -> None:
        CLOCK_144.add(self._step)

    def sizeHint(self):
        fm = QFontMetrics(self.font())
        w = fm.horizontalAdvance(self.text()) + self._pad_x * 2
        h = fm.height() + self._pad_y * 2
        return super().sizeHint().expandedTo(QRect(0, 0, w, h).size())

    def _on_toggled(self, checked: bool) -> None:
        self._active_target = 1.0 if checked else 0.0
        self._kick()

    def enterEvent(self, event) -> None:
        self._hover_target = 1.0
        self._kick()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover_target = 0.0
        self._kick()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_target = 1.0
            self._kick()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._press_target = 0.0
        self._kick()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        if self._ui_style == "obsidian":
            pal = resolve_style_palette("obsidian", self._theme)
            cust_r = get_active_customization().control_radius
            r = float(cust_r) if cust_r >= 0 else min(6.0, float(self._radius))
            scale = (1.0 - self._press * 0.02) * self._extra_scale
            p.translate(self.width() / 2, self.height() / 2)
            p.scale(scale, scale)
            p.translate(-self.width() / 2, -self.height() / 2)
            rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

            if self._accent is not None:
                bg = self._accent.lighter(110) if self._hover > 0.35 else QColor(self._accent)
                border = bg
                lum = 0.299 * bg.red() + 0.587 * bg.green() + 0.114 * bg.blue()
                text_col = QColor("#09090b") if lum > 158 else QColor("#ffffff")
            elif self._danger:
                if self._hover > 0.25:
                    bg = QColor("#dc2626")
                    border = QColor("#ef4444")
                    text_col = QColor("#ffffff")
                else:
                    bg = QColor("#fee2e2") if pal.is_light else QColor("#181215")
                    border = QColor("#fca5a5") if pal.is_light else QColor("#3f272d")
                    text_col = QColor("#991b1b") if pal.is_light else QColor("#fca5a5")
            else:
                if self._active > 0.5:
                    bg = parse_qcolor(pal.btn_active)
                    border = parse_qcolor(pal.accent)
                elif self._hover > 0.2:
                    bg = parse_qcolor(pal.btn_hover)
                    border = parse_qcolor(pal.border_hover)
                else:
                    bg = parse_qcolor(pal.btn_bg)
                    border = parse_qcolor(pal.btn_border)
                text_col = parse_qcolor(pal.text_primary)

            p.setBrush(bg)
            p.setPen(QPen(border, 1.0))
            p.drawRoundedRect(rect, r, r)
            p.setPen(text_col)
            p.setFont(self.font())
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())
            return

        if self._ui_style == "tactile":
            pal = resolve_style_palette("tactile", self._theme)
            cust_r = get_active_customization().control_radius
            r = float(cust_r) if cust_r >= 0 else min(8.0, float(self._radius))
            pressed = self._press > 0.35
            shadow_off = 0.0 if pressed else 2.5
            dx = 1.5 if pressed else 0.0
            dy = 2.0 if pressed else 0.0
            face = QRectF(1.0 + dx, 1.0 + dy, self.width() - 3.5, self.height() - 4.0)

            if not pressed:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(parse_qcolor(pal.ink_shadow))
                p.drawRoundedRect(face.translated(0.0, shadow_off), r, r)

            if self._accent is not None:
                bg = self._accent.darker(110) if self._hover > 0.35 else QColor(self._accent)
                border = parse_qcolor(pal.border)
                lum = 0.299 * bg.red() + 0.587 * bg.green() + 0.114 * bg.blue()
                text_col = QColor("#09090b") if lum > 165 else QColor("#ffffff")
            elif self._danger:
                if self._hover > 0.25:
                    bg = QColor("#dc2626")
                    text_col = QColor("#ffffff")
                else:
                    bg = QColor("#fee2e2") if pal.is_light else QColor("#351b1e")
                    text_col = QColor("#991b1b") if pal.is_light else QColor("#fca5a5")
                border = parse_qcolor(pal.border)
            elif self._active > 0.5:
                bg = parse_qcolor(pal.btn_active)
                border = parse_qcolor(pal.border)
                text_col = QColor("#faf8f3") if pal.is_light else QColor("#18181b")
            else:
                bg = parse_qcolor(pal.btn_hover) if self._hover > 0.25 else parse_qcolor(pal.btn_bg)
                border = parse_qcolor(pal.border)
                text_col = parse_qcolor(pal.text_primary)

            p.setBrush(bg)
            p.setPen(QPen(border, 1.5))
            p.drawRoundedRect(face, r, r)
            p.setPen(text_col)
            p.setFont(self.font())
            p.drawText(face, Qt.AlignmentFlag.AlignCenter, self.text())
            return

        # Subtle tactile spring scale on press (+ optional bounce hook for subclasses)
        scale = (1.0 - self._press * 0.045) * self._extra_scale
        p.translate(self.width() / 2, self.height() / 2)
        p.scale(scale, scale)
        p.translate(-self.width() / 2, -self.height() / 2)

        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

        # Base translucent glass fill
        if self._accent is not None:
            r, g, b = self._accent.red(), self._accent.green(), self._accent.blue()
            a_top = int(148 + self._hover * 52)
            a_bot = int(115 + self._hover * 45)
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            grad.setColorAt(0.0, QColor(min(255, r + 28), min(255, g + 28), min(255, b + 28), a_top))
            grad.setColorAt(1.0, QColor(r, g, b, a_bot))
        elif self._danger:
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            r = int(255 * (1 - self._hover) + 239 * self._hover)
            g = int(255 * (1 - self._hover) + 68 * self._hover)
            b = int(255 * (1 - self._hover) + 68 * self._hover)
            a = int(28 + self._hover * 170)
            grad.setColorAt(0.0, QColor(r, g, b, a))
            grad.setColorAt(1.0, QColor(r, g, b, int(a * 0.8)))
        else:
            if self._light_mode:
                alpha_top = int(150 + self._hover * 55 + self._active * 45)
                alpha_bot = int(110 + self._hover * 45 + self._active * 45)
                grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
                grad.setColorAt(0.0, QColor(255, 255, 255, min(255, alpha_top)))
                grad.setColorAt(1.0, QColor(226, 232, 240, min(255, alpha_bot)))
            else:
                alpha_top = int(28 + self._hover * 26 + self._active * 48)
                alpha_bot = int(14 + self._hover * 18 + self._active * 28)
                grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
                grad.setColorAt(0.0, QColor(255, 255, 255, alpha_top))
                grad.setColorAt(1.0, QColor(255, 255, 255, alpha_bot))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawRoundedRect(rect, self._radius, self._radius)

        # Specular glass rim
        rim = QLinearGradient(rect.topLeft(), rect.bottomRight())
        if self._light_mode and self._accent is None:
            rim_top_a = int(55 + self._hover * 55 + self._active * 80)
            rim_bot_a = int(32 + self._hover * 35 + self._active * 55)
            rim.setColorAt(0.0, QColor(15, 23, 42, min(255, rim_top_a)))
            rim.setColorAt(1.0, QColor(15, 23, 42, min(255, rim_bot_a)))
        else:
            rim_top_a = int(95 + self._hover * 65 + self._active * 75)
            rim_bot_a = int(38 + self._hover * 35 + self._active * 45)
            rim.setColorAt(0.0, QColor(255, 255, 255, min(255, rim_top_a)))
            rim.setColorAt(0.5, QColor(255, 255, 255, min(255, int(rim_top_a * 0.4))))
            rim.setColorAt(1.0, QColor(255, 255, 255, min(255, rim_bot_a)))
        p.setPen(QPen(QBrush(rim), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, self._radius, self._radius)

        # Text (ensure dark text on bright accents in glass mode)
        text_alpha = int(225 + max(self._hover, self._active) * 30)
        if self._accent is not None:
            lum = 0.299 * self._accent.red() + 0.587 * self._accent.green() + 0.114 * self._accent.blue()
            p.setPen(QColor(9, 9, 11, min(255, text_alpha)) if lum > 158 else QColor(255, 255, 255, min(255, text_alpha)))
        elif self._light_mode and not self._danger:
            p.setPen(QColor(15, 23, 42, min(255, text_alpha)))
        else:
            p.setPen(QColor(255, 255, 255, min(255, text_alpha)))
        p.setFont(self.font())
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.text())


class FilterTabBar(QWidget):
    """Segmented filter bar with a silky 144 FPS sliding pill (shared layout animation)."""

    category_changed = pyqtSignal(str)

    def __init__(
        self,
        tabs: List[Tuple[str, str]],
        theme: Optional[ThemeSpec] = None,
        parent=None,
    ):
        super().__init__(parent)
        self._tabs = list(tabs)
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._ui_style: str = "glass"
        self._active_key: str = tabs[0][0] if tabs else "all"
        self._hovered_key: Optional[str] = None
        self._pressed_key: Optional[str] = None

        self._tab_rects: Dict[str, QRectF] = {}
        self._hover_vals: Dict[str, float] = {k: 0.0 for k, _ in self._tabs}
        self._press_vals: Dict[str, float] = {k: 0.0 for k, _ in self._tabs}

        # Sliding pill spring state (x, width + velocity for subtle tactile settle)
        self._pill_x: float = 0.0
        self._pill_w: float = 0.0
        self._pill_vx: float = 0.0
        self._pill_vw: float = 0.0
        self._pill_initialized: bool = False

        self._font = QFont("Segoe UI Variable", 10)
        self._font.setWeight(QFont.Weight.Medium)
        self._active_font = QFont("Segoe UI Variable", 10)
        self._active_font.setWeight(QFont.Weight.DemiBold)

        self.setMouseTracking(True)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFixedHeight(38)
        self._recompute_layout()

    def _recompute_layout(self) -> None:
        fm = QFontMetrics(self._active_font)
        pad_outer = 4.0
        gap = 4.0
        pad_x = 16.0
        x = pad_outer
        h = float(self.height() - pad_outer * 2)
        self._tab_rects.clear()
        for key, label in self._tabs:
            w = float(fm.horizontalAdvance(label)) + pad_x * 2
            self._tab_rects[key] = QRectF(x, pad_outer, w, h)
            x += w + gap
        total_w = int(math.ceil(x - gap + pad_outer))
        self.setFixedWidth(max(120, total_w))

        if not self._pill_initialized and self._active_key in self._tab_rects:
            r = self._tab_rects[self._active_key]
            self._pill_x = r.x()
            self._pill_w = r.width()
            self._pill_initialized = True

    def set_ui_style(self, style_id: str) -> None:
        base_sid = get_base_style_id(style_id)
        if self._ui_style != base_sid:
            self._ui_style = base_sid
            self.update()

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        self._font = make_ui_font(10)
        self._active_font = make_ui_font(10, demibold=True)
        self._recompute_layout()
        self.update()

    def set_tabs(self, tabs: List[Tuple[str, str]]) -> None:
        self._tabs = list(tabs)
        self._hover_vals = {k: self._hover_vals.get(k, 0.0) for k, _ in self._tabs}
        self._press_vals = {k: self._press_vals.get(k, 0.0) for k, _ in self._tabs}
        self._recompute_layout()
        if self._active_key in self._tab_rects:
            r = self._tab_rects[self._active_key]
            self._pill_x = r.x()
            self._pill_w = r.width()
            self._pill_vx = 0.0
            self._pill_vw = 0.0
        self.update()

    def active_key(self) -> str:
        return self._active_key

    def set_active(self, key: str, animate: bool = True) -> None:
        if key not in self._tab_rects:
            return
        self._active_key = key
        target = self._tab_rects[key]
        if not animate or not self._pill_initialized:
            self._pill_x = target.x()
            self._pill_w = target.width()
            self._pill_vx = 0.0
            self._pill_vw = 0.0
            self._pill_initialized = True
            self.update()
        else:
            CLOCK_144.add(self._step)

    def _hit_test(self, pos: QPointF) -> Optional[str]:
        for key, rect in self._tab_rects.items():
            if rect.contains(pos):
                return key
        return None

    def _step(self, dt: float) -> bool:
        target = self._tab_rects.get(self._active_key)
        still_moving = False

        if target is not None:
            # Critically/slightly underdamped spring for Apple TV / Linear sliding pill
            if self._ui_style == "obsidian":
                stiffness = 680.0
                damping = 48.0
            else:
                stiffness = 340.0
                damping = 30.0
            ax = (target.x() - self._pill_x) * stiffness - self._pill_vx * damping
            aw = (target.width() - self._pill_w) * stiffness - self._pill_vw * damping
            self._pill_vx += ax * dt
            self._pill_vw += aw * dt
            self._pill_x += self._pill_vx * dt
            self._pill_w += self._pill_vw * dt

            if (
                abs(target.x() - self._pill_x) < 0.15
                and abs(self._pill_vx) < 0.5
                and abs(target.width() - self._pill_w) < 0.15
                and abs(self._pill_vw) < 0.5
            ):
                self._pill_x = target.x()
                self._pill_w = target.width()
                self._pill_vx = 0.0
                self._pill_vw = 0.0
            else:
                still_moving = True

        for key, _ in self._tabs:
            h_target = 1.0 if key == self._hovered_key else 0.0
            p_target = 1.0 if key == self._pressed_key else 0.0
            self._hover_vals[key] = _damp(self._hover_vals[key], h_target, 18.0, dt)
            self._press_vals[key] = _damp(self._press_vals[key], p_target, 28.0, dt)
            if abs(self._hover_vals[key] - h_target) > 0.004:
                still_moving = True
            else:
                self._hover_vals[key] = h_target
            if abs(self._press_vals[key] - p_target) > 0.004:
                still_moving = True
            else:
                self._press_vals[key] = p_target

        self.update()
        return still_moving

    def mouseMoveEvent(self, event) -> None:
        hit = self._hit_test(event.position())
        if hit != self._hovered_key:
            self._hovered_key = hit
            CLOCK_144.add(self._step)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hovered_key is not None or self._pressed_key is not None:
            self._hovered_key = None
            self._pressed_key = None
            CLOCK_144.add(self._step)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self._hit_test(event.position())
            if hit is not None:
                self._pressed_key = hit
                CLOCK_144.add(self._step)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self._hit_test(event.position())
            self._pressed_key = None
            CLOCK_144.add(self._step)
            if hit is not None and hit != self._active_key:
                self.set_active(hit, animate=True)
                self.category_changed.emit(hit)
            elif hit is not None:
                # Re-emit focus return even if same tab clicked
                self.category_changed.emit(hit)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def hideEvent(self, event) -> None:
        CLOCK_144.remove(self._step)
        super().hideEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        if self._ui_style == "obsidian":
            pal = resolve_style_palette("obsidian", self._theme)
            p.setPen(QPen(parse_qcolor(pal.divider), 1.0))
            p.drawLine(QPointF(2.0, self.height() - 1.5), QPointF(self.width() - 2.0, self.height() - 1.5))

            for key, rect in self._tab_rects.items():
                hv = self._hover_vals.get(key, 0.0)
                if hv > 0.01 and key != self._active_key:
                    p.setPen(Qt.PenStyle.NoPen)
                    wash = QColor(15, 23, 42, int(14 * hv)) if pal.is_light else QColor(255, 255, 255, int(18 * hv))
                    p.setBrush(wash)
                    p.drawRoundedRect(rect.adjusted(1.0, 1.0, -1.0, -2.0), 5.0, 5.0)

            if self._pill_w > 1.0:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(parse_qcolor(pal.accent))
                p.drawRect(QRectF(self._pill_x + 6.0, self.height() - 2.5, max(8.0, self._pill_w - 12.0), 2.0))

            for key, label in self._tabs:
                rect = self._tab_rects[key]
                is_act = key == self._active_key
                hv = self._hover_vals.get(key, 0.0)
                p.setFont(self._active_font if is_act else self._font)
                if is_act:
                    col = parse_qcolor(pal.text_primary)
                else:
                    col = parse_qcolor(pal.text_muted)
                    col.setAlpha(int(175 + hv * 70))
                p.setPen(col)
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
            return

        if self._ui_style == "tactile":
            pal = resolve_style_palette("tactile", self._theme)
            outer = QRectF(0.75, 0.75, self.width() - 1.5, self.height() - 1.5)
            p.setPen(QPen(parse_qcolor(pal.border), 1.5))
            p.setBrush(parse_qcolor(pal.recessed_bg))
            p.drawRoundedRect(outer, 8.0, 8.0)

            for key, rect in self._tab_rects.items():
                hv = self._hover_vals.get(key, 0.0)
                if hv > 0.01 and key != self._active_key:
                    p.setPen(Qt.PenStyle.NoPen)
                    wash = QColor(255, 255, 255, int(125 * hv)) if pal.is_light else QColor(255, 255, 255, int(24 * hv))
                    p.setBrush(wash)
                    p.drawRoundedRect(rect, 5.5, 5.5)

            key_bg = QColor("#18181b") if pal.is_light else parse_qcolor(pal.surface_hover)
            key_fg = QColor("#faf8f3") if pal.is_light else parse_qcolor(pal.text_primary)
            if self._pill_w > 1.0:
                pill_rect = QRectF(self._pill_x, 4.0, self._pill_w, self.height() - 8.0)
                p.setPen(QPen(parse_qcolor(pal.border), 1.0))
                p.setBrush(key_bg)
                p.drawRoundedRect(pill_rect, 5.5, 5.5)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(parse_qcolor(pal.accent))
                p.drawEllipse(QPointF(pill_rect.left() + 8.0, pill_rect.center().y()), 2.4, 2.4)

            for key, label in self._tabs:
                rect = self._tab_rects[key]
                is_act = key == self._active_key
                p.setFont(self._active_font if is_act else self._font)
                p.setPen(key_fg if is_act else parse_qcolor(pal.text_muted))
                tx = rect.adjusted(6.0, 0.0, 0.0, 0.0) if is_act else rect
                p.drawText(tx, Qt.AlignmentFlag.AlignCenter, label)
            return

        t = self._theme
        outer = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        outer_r = 15.0

        # Track container (translucent glass rail)
        if t.is_light:
            track_bg = QColor(15, 23, 42, 16)
            track_border = QColor(15, 23, 42, 34)
        else:
            track_bg = QColor(255, 255, 255, 16)
            track_border = QColor(255, 255, 255, 36)
        p.setPen(QPen(track_border, 1.0))
        p.setBrush(track_bg)
        p.drawRoundedRect(outer, outer_r, outer_r)

        # Hover highlights for inactive tabs
        for key, rect in self._tab_rects.items():
            hv = self._hover_vals.get(key, 0.0)
            if hv > 0.01 and key != self._active_key:
                p.setPen(Qt.PenStyle.NoPen)
                if t.is_light:
                    p.setBrush(QColor(15, 23, 42, int(14 * hv)))
                else:
                    p.setBrush(QColor(255, 255, 255, int(22 * hv)))
                p.drawRoundedRect(rect, 11.5, 11.5)

        # Sliding active pill (shared layout background)
        if self._pill_w > 1.0:
            pill_rect = QRectF(self._pill_x, 4.0, self._pill_w, self.height() - 8.0)
            accent = QColor(t.accent)
            swatch2 = QColor(t.swatch2)

            # Soft ambient glow under pill
            glow_grad = QRadialGradient(pill_rect.center(), pill_rect.width() * 0.65)
            glow_a = 45 if t.is_light else 65
            glow_grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), glow_a))
            glow_grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(glow_grad)
            p.drawRoundedRect(pill_rect.adjusted(-3, -2, 3, 2), 13.0, 13.0)

            # Pill glass gradient
            pill_grad = QLinearGradient(pill_rect.topLeft(), pill_rect.bottomRight())
            if t.is_light:
                pill_grad.setColorAt(0.0, QColor(255, 255, 255, 242))
                pill_grad.setColorAt(1.0, QColor(241, 245, 249, 232))
            else:
                pill_grad.setColorAt(
                    0.0,
                    QColor(
                        min(255, int(accent.red() * 0.45 + 140)),
                        min(255, int(accent.green() * 0.45 + 140)),
                        min(255, int(accent.blue() * 0.45 + 140)),
                        88,
                    ),
                )
                pill_grad.setColorAt(
                    1.0,
                    QColor(
                        min(255, int(swatch2.red() * 0.35 + 100)),
                        min(255, int(swatch2.green() * 0.35 + 100)),
                        min(255, int(swatch2.blue() * 0.35 + 100)),
                        56,
                    ),
                )
            p.setBrush(pill_grad)
            p.drawRoundedRect(pill_rect, 11.5, 11.5)

            # Specular rim on sliding pill
            rim = QLinearGradient(pill_rect.topLeft(), pill_rect.bottomRight())
            if t.is_light:
                rim.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 120))
                rim.setColorAt(1.0, QColor(15, 23, 42, 48))
            else:
                rim.setColorAt(0.0, QColor(255, 255, 255, 165))
                rim.setColorAt(0.5, QColor(accent.red(), accent.green(), accent.blue(), 120))
                rim.setColorAt(1.0, QColor(255, 255, 255, 65))
            p.setPen(QPen(QBrush(rim), 1.15))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(pill_rect, 11.5, 11.5)

        # Tab labels
        for key, label in self._tabs:
            rect = self._tab_rects[key]
            is_act = key == self._active_key
            hv = self._hover_vals.get(key, 0.0)
            pv = self._press_vals.get(key, 0.0)

            p.save()
            if pv > 0.01:
                s = 1.0 - pv * 0.04
                c = rect.center()
                p.translate(c)
                p.scale(s, s)
                p.translate(-c)

            p.setFont(self._active_font if is_act else self._font)
            if t.is_light:
                if is_act:
                    col = QColor(t.accent)
                else:
                    col = QColor(15, 23, 42, int(175 + hv * 65))
            else:
                if is_act:
                    col = QColor(255, 255, 255, 255)
                else:
                    col = QColor(241, 245, 249, int(180 + hv * 65))
            p.setPen(col)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
            p.restore()


class SmoothScrollArea(QScrollArea):
    """True 144 FPS inertial mouse-wheel scrolling."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scroll_pos: float = 0.0
        self._scroll_target: float = 0.0
        self._scrolling: bool = False

    def _step_scroll(self, dt: float) -> bool:
        bar = self.verticalScrollBar()
        self._scroll_pos = _damp(self._scroll_pos, self._scroll_target, 14.0, dt)
        if abs(self._scroll_pos - self._scroll_target) < 0.4:
            self._scroll_pos = self._scroll_target
            bar.setValue(int(round(self._scroll_pos)))
            self._scrolling = False
            return False
        bar.setValue(int(round(self._scroll_pos)))
        return True

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            super().wheelEvent(event)
            return

        bar = self.verticalScrollBar()
        if not self._scrolling:
            self._scroll_pos = float(bar.value())
            self._scroll_target = float(bar.value())

        step = -delta * 1.15
        self._scroll_target = max(float(bar.minimum()), min(float(bar.maximum()), self._scroll_target + step))
        self._scrolling = True
        CLOCK_144.add(self._step_scroll)
        event.accept()


class AppCard(QWidget):
    """Tactile 3D Frosted Glass card with 144 FPS tilt, glare, spotlight border, spring click, and micro-details."""

    launched = pyqtSignal(AppItem)
    run_as_admin_requested = pyqtSignal(AppItem)
    open_location_requested = pyqtSignal(AppItem)
    terminate_requested = pyqtSignal(AppItem)
    toggled_favorite = pyqtSignal(AppItem)
    edit_requested = pyqtSignal(AppItem)
    cover_requested = pyqtSignal(AppItem)
    delete_requested = pyqtSignal(AppItem)
    reset_launch_count_requested = pyqtSignal(AppItem)
    context_menu_active = pyqtSignal(bool)
    hover_changed = pyqtSignal(object, bool)

    CARD_W = 192
    CARD_H = 232
    RADIUS = 20
    MAX_TILT_DEG = 6.8
    SPOTLIGHT_RADIUS = 250.0

    def __init__(
        self,
        item: AppItem,
        parent=None,
        *,
        is_running: bool = False,
        selected: bool = False,
        light_mode: bool = False,
        theme: Optional[ThemeSpec] = None,
        ui_style: str = "glass",
        card_index: int = 1,
        custom_override: Optional[CustomizationConfig] = None,
    ):
        super().__init__(parent)
        self.item = item
        self._is_running = is_running
        self._selected = selected
        self._theme: ThemeSpec = theme or get_theme("white" if light_mode else "violet")
        self._light_mode = self._theme.is_light
        self._raw_style_id: str = ui_style
        self._ui_style: str = get_base_style_id(ui_style)
        self._custom_override: Optional[CustomizationConfig] = custom_override
        self._card_index: int = card_index
        self._card_w = self.CARD_W
        self._card_h = self.CARD_H

        # Core 144 FPS animation states
        self._hover = 0.0
        self._hover_target = 0.0
        self._appear = 1.0
        self._appear_target = 1.0

        # Springy click scale (compresses to 0.96, bounces back elastically)
        self._is_pressed = False
        self._click_scale = 1.0
        self._click_vel = 0.0

        # 3D tilt & dynamic cursor glare (normalized [-1..1] + local coords)
        self._tilt_x = 0.0
        self._tilt_y = 0.0
        self._tilt_tx = 0.0
        self._tilt_ty = 0.0
        self._glare_x = self.CARD_W * 0.5
        self._glare_y = self.CARD_H * 0.35
        self._glare_tx = self._glare_x
        self._glare_ty = self._glare_y

        # Spotlight border proximity (cursor in card-local coords, updated by parent grid)
        self._spot_pos: Optional[QPointF] = None
        self._spot_strength: float = 0.0
        self._spot_target: float = 0.0

        # Micro-details: favorite star & close (X) hover spring
        self._fav_rect = QRectF(self.CARD_W - 40, 12, 28, 28)
        self._close_rect = QRectF(151.5, 187.0, 26, 26)
        self._fav_hovered = False
        self._fav_hover_anim = 0.0
        self._close_hovered = False
        self._close_hover_anim = 0.0

        # Launch confirmation ripple / glow pulse
        self._ripple_active = False
        self._ripple_t = 0.0
        self._ripple_origin = QPointF(self.CARD_W * 0.5, self.CARD_H * 0.5)

        # Running badge dot pulse phase
        self._pulse_phase = 0.0

        # Mechanical drum-roll launch counter state
        self._display_count: int = item.launch_count
        self._prev_count: int = item.launch_count
        self._count_flip: float = 1.0

        self._cover_pixmap: Optional[QPixmap] = None
        self._icon_pixmap: Optional[QPixmap] = None
        self._blurred_backdrop: Optional[QPixmap] = None
        self._active_menu = None

        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setMouseTracking(True)
        self._configure_style_geometry(self._ui_style)

        self._load_media()
        if self._is_running and self._ui_style == "glass":
            self._kick()

    def _cfg(self) -> CustomizationConfig:
        return self._custom_override if self._custom_override is not None else get_active_customization()

    def set_custom_override(self, cfg: Optional[CustomizationConfig]) -> None:
        self._custom_override = cfg
        self._configure_style_geometry(self._raw_style_id)
        self.update()

    def _configure_style_geometry(self, style_id: str) -> None:
        cfg = self._cfg()
        self._raw_style_id = style_id
        spec = get_launcher_style(style_id, cfg)
        self._ui_style = spec.id
        layout_mode = resolve_card_layout_mode(style_id, cfg)
        self._card_w = spec.card_w
        self._card_h = spec.card_h
        self.setFixedSize(self._card_w, self._card_h)
        if layout_mode == "compact":
            self._fav_rect = QRectF(self._card_w - 32.0, 8.0, 24.0, 24.0)
            self._close_rect = QRectF(self._card_w - 31.0, self._card_h - 30.0, 22.0, 22.0)
        elif layout_mode == "tactile":
            self._fav_rect = QRectF(self._card_w - 32.0, 5.0, 24.0, 22.0)
            self._close_rect = QRectF(self._card_w - 34.0, self._card_h - 36.0, 24.0, 24.0)
        elif layout_mode == "minimal_icon":
            self._fav_rect = QRectF(self._card_w - 30.0, 6.0, 24.0, 24.0)
            self._close_rect = QRectF(6.0, 6.0, 22.0, 22.0)
        elif layout_mode == "banner":
            self._fav_rect = QRectF(self._card_w - 34.0, 8.0, 24.0, 24.0)
            self._close_rect = QRectF(self._card_w - 34.0, self._card_h - 32.0, 24.0, 24.0)
        else:
            self._fav_rect = QRectF(self._card_w - 40.0, 12.0, 28.0, 28.0)
            self._close_rect = QRectF(self._card_w - 40.5, self._card_h - 45.0, 26.0, 26.0)

    def apply_ui_style(self, style_id: str) -> None:
        self._configure_style_geometry(style_id)
        self._tilt_x = self._tilt_y = self._tilt_tx = self._tilt_ty = 0.0
        self._spot_pos = None
        self._spot_strength = self._spot_target = 0.0
        self.update()

    def apply_theme(self, theme: ThemeSpec) -> None:
        light_changed = self._light_mode != theme.is_light
        self._theme = theme
        self._light_mode = theme.is_light
        if light_changed and self._cover_pixmap is None and self._icon_pixmap is not None and self.item.icon_path:
            self._blurred_backdrop = _get_blurred_icon_backdrop(self.item.icon_path, self._light_mode)
        self.update()

    def set_selected(self, selected: bool) -> None:
        if self._selected != selected:
            self._selected = selected
            self.update()

    def set_running(self, running: bool) -> None:
        if self._is_running != running:
            self._is_running = running
            if running and self.isVisible():
                self._kick()
            self.update()

    def set_light_mode(self, light: bool) -> None:
        if self._light_mode != light:
            self._light_mode = light
            if self._cover_pixmap is None and self._icon_pixmap is not None and self.item.icon_path:
                self._blurred_backdrop = _get_blurred_icon_backdrop(self.item.icon_path, self._light_mode)
            self.update()

    def set_accent(self, accent: Optional[QColor]) -> None:
        self._accent = accent
        self.update()

    def set_spotlight_cursor(self, local_pos: Optional[QPointF]) -> None:
        """Update spotlight border proximity from grid-level cursor tracking."""
        if self._ui_style != "glass":
            return
        if local_pos is None:
            if self._spot_target > 0.0:
                self._spot_target = 0.0
                self._kick()
            return

        # Shortest distance from cursor to card rect
        dx = max(0.0, max(0.0 - local_pos.x(), local_pos.x() - self.CARD_W))
        dy = max(0.0, max(0.0 - local_pos.y(), local_pos.y() - self.CARD_H))
        dist = math.hypot(dx, dy)

        if dist < self.SPOTLIGHT_RADIUS:
            self._spot_pos = local_pos
            strength = max(0.0, 1.0 - (dist / self.SPOTLIGHT_RADIUS))
            self._spot_target = strength * strength
            self._kick()
        elif self._spot_target > 0.0 or self._spot_strength > 0.005:
            self._spot_target = 0.0
            self._kick()

    def trigger_launch_pulse(self, origin: Optional[QPointF] = None) -> None:
        """Trigger a short, tactile glow ripple on card launch confirmation."""
        self._ripple_origin = origin if origin is not None else QPointF(self.CARD_W * 0.5, self.CARD_H * 0.45)
        self._ripple_active = True
        self._ripple_t = 0.0
        # Give a crisp elastic pop
        self._click_scale = 0.96
        self._click_vel = 0.95
        self._kick()

    def animate_launch_count(self, new_count: int) -> None:
        """Trigger mechanical drum-roll animation for the launch counter."""
        if new_count == self._display_count and self._count_flip >= 1.0:
            return
        self._prev_count = self._display_count
        self._display_count = new_count
        self._count_flip = 0.0
        self._kick()

    def _step(self, dt: float) -> bool:
        fast = self._ui_style == "obsidian"
        self._hover = _damp(self._hover, self._hover_target, 32.0 if fast else 16.0, dt)
        self._appear = _damp(self._appear, self._appear_target, 36.0 if fast else 15.0, dt)
        if self._ui_style == "glass":
            self._tilt_x = _damp(self._tilt_x, self._tilt_tx, 16.0, dt)
            self._tilt_y = _damp(self._tilt_y, self._tilt_ty, 16.0, dt)
            self._glare_x = _damp(self._glare_x, self._glare_tx, 18.0, dt)
            self._glare_y = _damp(self._glare_y, self._glare_ty, 18.0, dt)
            self._spot_strength = _damp(self._spot_strength, self._spot_target, 20.0, dt)
        else:
            self._tilt_x = self._tilt_y = self._tilt_tx = self._tilt_ty = 0.0
            self._spot_strength = self._spot_target = 0.0

        fav_t = 1.0 if self._fav_hovered else 0.0
        close_t = 1.0 if self._close_hovered else 0.0
        self._fav_hover_anim = _damp(self._fav_hover_anim, fav_t, 20.0, dt)
        self._close_hover_anim = _damp(self._close_hover_anim, close_t, 20.0, dt)

        # Spring physics for click press (0.96) -> bounce back to 1.0
        click_target = 0.96 if self._is_pressed else 1.0
        stiffness = 460.0 if self._is_pressed else 380.0
        damping = 34.0 if self._is_pressed else 21.0  # slightly underdamped on release for bounce
        acc = (click_target - self._click_scale) * stiffness - self._click_vel * damping
        self._click_vel += acc * dt
        self._click_scale += self._click_vel * dt

        # Launch confirmation ripple progression (~340ms)
        if self._ripple_active:
            self._ripple_t += dt * 3.0
            if self._ripple_t >= 1.0:
                self._ripple_active = False
                self._ripple_t = 0.0

        # Running green dot gentle pulse (only while visible in glass mode)
        running_anim = self._is_running and self.isVisible() and self._ui_style == "glass"
        if running_anim:
            self._pulse_phase = (self._pulse_phase + dt * 2.8) % (math.tau)

        # Mechanical drum-roll launch counter (~260ms)
        if self._count_flip < 1.0:
            self._count_flip = min(1.0, self._count_flip + dt / 0.26)

        done = (
            not running_anim
            and not self._ripple_active
            and self._count_flip >= 1.0
            and abs(self._hover - self._hover_target) < 0.0025
            and abs(self._appear - self._appear_target) < 0.0025
            and abs(self._tilt_x - self._tilt_tx) < 0.02
            and abs(self._tilt_y - self._tilt_ty) < 0.02
            and abs(self._spot_strength - self._spot_target) < 0.004
            and abs(self._fav_hover_anim - fav_t) < 0.004
            and abs(self._close_hover_anim - close_t) < 0.004
            and abs(self._click_scale - click_target) < 0.0008
            and abs(self._click_vel) < 0.01
        )
        if done:
            self._hover = self._hover_target
            self._appear = self._appear_target
            self._tilt_x = self._tilt_tx
            self._tilt_y = self._tilt_ty
            self._spot_strength = self._spot_target
            self._fav_hover_anim = fav_t
            self._close_hover_anim = close_t
            self._click_scale = click_target
            self._click_vel = 0.0
        self.update()
        return not done

    def _kick(self) -> None:
        CLOCK_144.add(self._step)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._is_running and self._ui_style == "glass":
            self._kick()

    def hideEvent(self, event) -> None:
        CLOCK_144.remove(self._step)
        super().hideEvent(event)

    def play_entrance(self, delay_ms: int = 0) -> None:
        self._appear = 0.0
        self._appear_target = 0.0
        self.update()

        def _start():
            self._appear_target = 1.0
            self._kick()

        if delay_ms > 0:
            QTimer.singleShot(delay_ms, _start)
        else:
            _start()

    def _load_media(self) -> None:
        self._cover_pixmap = None
        self._icon_pixmap = None
        self._blurred_backdrop = None
        if self.item.cover_path and Path(self.item.cover_path).exists():
            pm = QPixmap(self.item.cover_path)
            if not pm.isNull():
                self._cover_pixmap = pm
        if self.item.icon_path and Path(self.item.icon_path).exists():
            pm = QPixmap(self.item.icon_path)
            if not pm.isNull():
                self._icon_pixmap = pm
        if self._cover_pixmap is None and self._icon_pixmap is not None and self.item.icon_path:
            self._blurred_backdrop = _get_blurred_icon_backdrop(self.item.icon_path, self._light_mode)

    def update_item(self, item: AppItem) -> None:
        old_count = self._display_count
        self.item = item
        self._load_media()
        if item.launch_count != old_count:
            if self.isVisible():
                self.animate_launch_count(item.launch_count)
            else:
                self._prev_count = item.launch_count
                self._display_count = item.launch_count
                self._count_flip = 1.0
        self.update()

    def enterEvent(self, event) -> None:
        self._hover_target = 1.0
        self.hover_changed.emit(self, True)
        self._kick()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hover_target = 0.0
        self._tilt_tx = 0.0
        self._tilt_ty = 0.0
        self._is_pressed = False
        if self._close_hovered:
            self._close_hovered = False
            self.setToolTip("")
        if self._fav_hovered:
            self._fav_hovered = False
        self.hover_changed.emit(self, False)
        self._kick()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        if self._ui_style == "glass":
            nx = max(-1.0, min(1.0, (pos.x() / max(1.0, self._card_w)) * 2.0 - 1.0))
            ny = max(-1.0, min(1.0, (pos.y() / max(1.0, self._card_h)) * 2.0 - 1.0))
            # Subtle Apple TV / Steam Big Picture 3D tilt (6.8 deg max)
            self._tilt_tx = -ny * self.MAX_TILT_DEG
            self._tilt_ty = nx * self.MAX_TILT_DEG
            self._glare_tx = pos.x()
            self._glare_ty = pos.y()

        over_fav = self._fav_rect.contains(pos)
        if over_fav != self._fav_hovered:
            self._fav_hovered = over_fav

        if self._is_running:
            over_close = self._close_rect.contains(pos)
            if over_close != self._close_hovered:
                self._close_hovered = over_close
                self.setToolTip(tr("card.close_tooltip") if over_close else "")
        elif self._close_hovered:
            self._close_hovered = False
            self.setToolTip("")

        self._kick()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if not (self._is_running and self._close_rect.contains(event.position())):
                self._is_pressed = True
                self._kick()
        elif event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_pressed = False
            self._kick()
            if self.rect().contains(event.position().toPoint()):
                if self._is_running and self._close_rect.contains(event.position()):
                    self.terminate_requested.emit(self.item)
                elif self._fav_rect.contains(event.position()):
                    self.toggled_favorite.emit(self.item)
                else:
                    self.trigger_launch_pulse(event.position())
                    self.launched.emit(self.item)

    def _show_context_menu(self, global_pos) -> None:
        from ui.context_menu import AuraContextMenu

        if self._active_menu is not None:
            try:
                self._active_menu.close()
            except RuntimeError:
                pass
            self._active_menu = None

        menu = AuraContextMenu(theme=self._theme, ui_style=self._ui_style)

        menu.add_action(
            tr("card.menu.switch") if self._is_running else tr("card.menu.launch"),
            lambda: self.launched.emit(self.item),
        )

        if "://" not in self.item.path:
            menu.add_action(
                tr("card.menu.admin"),
                lambda: self.run_as_admin_requested.emit(self.item),
            )
            menu.add_action(
                tr("card.menu.open_loc"),
                lambda: self.open_location_requested.emit(self.item),
            )

        fav_label = tr("card.menu.unfav") if self.item.favorite else tr("card.menu.fav")
        menu.add_action(fav_label, lambda: self.toggled_favorite.emit(self.item))

        if self._is_running:
            menu.add_separator()
            menu.add_action(
                tr("card.menu.terminate"),
                lambda: self.terminate_requested.emit(self.item),
            )

        menu.add_separator()
        menu.add_action(tr("card.menu.cover"), lambda: self.cover_requested.emit(self.item))
        menu.add_action(tr("card.menu.edit"), lambda: self.edit_requested.emit(self.item))
        if self.item.launch_count > 0:
            menu.add_action(
                tr("card.menu.reset_count"),
                lambda: self.reset_launch_count_requested.emit(self.item),
            )

        menu.add_separator()
        menu.add_action(tr("card.menu.delete"), lambda: self.delete_requested.emit(self.item), danger=True)

        self._active_menu = menu

        def _on_closed() -> None:
            if self._active_menu is menu:
                self._active_menu = None
            menu.deleteLater()
            self.context_menu_active.emit(False)

        menu.closed.connect(_on_closed)
        self.context_menu_active.emit(True)
        menu.popup_at(global_pos)

    def _open_folder(self) -> None:
        folder = Path(self.item.path).parent
        if folder.exists():
            os.startfile(str(folder))

    def _category_short_label(self) -> str:
        if self.item.category == "games":
            return tr("card.cat_game")
        if self.item.category == "files":
            p_item = Path(self.item.path) if "://" not in self.item.path else None
            if p_item and p_item.is_dir():
                return tr("card.cat_folder")
            if p_item and p_item.suffix:
                return tr("card.cat_file_ext", ext=p_item.suffix.upper())
            return tr("card.cat_file")
        return tr("card.cat_app")

    def _draw_shaped_icon(
        self,
        p: QPainter,
        icon_rect: QRectF,
        cfg: CustomizationConfig,
        pal,
        accent_hex: str,
        hover: float = 0.0,
    ) -> None:
        """Render the app icon with the user's chosen shape, frame style, and visual effect."""
        shape_path = build_icon_clip_path(icon_rect, cfg.icon_shape, cfg.icon_corner_radius)
        frame = cfg.icon_frame

        # Soft shadow (glass / shadow_only / solid)
        if frame in ("glass", "shadow_only", "solid"):
            shadow_col = QColor(6, 10, 20, 92 if pal.is_light else 148)
            p.save()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(shadow_col)
            sh_path = build_icon_clip_path(
                icon_rect.translated(0.0, 4.0 + hover * 2.0), cfg.icon_shape, cfg.icon_corner_radius
            )
            p.drawPath(sh_path)
            p.restore()

        # Frame background fill for solid / glass
        if frame == "solid":
            p.save()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(parse_qcolor(pal.recessed_bg))
            p.drawPath(shape_path)
            p.restore()
        elif frame == "glass":
            p.save()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 44 if pal.is_light else 24))
            p.drawPath(shape_path)
            p.restore()

        # Clipped icon / cover / letter
        p.save()
        p.setClipPath(shape_path, Qt.ClipOperation.IntersectClip)
        if self._icon_pixmap is not None:
            proc = process_icon_pixmap(self._icon_pixmap, self.item.icon_path or self.item.id, cfg, accent_hex)
            p.drawPixmap(icon_rect.toRect(), proc)
        elif self._cover_pixmap is not None and cfg.show_cover_art:
            proc_c = process_cover_pixmap(self._cover_pixmap, self.item.cover_path or self.item.id, cfg, accent_hex)
            sz_w, sz_h = max(1, int(icon_rect.width())), max(1, int(icon_rect.height()))
            scaled = proc_c.scaled(
                sz_w, sz_h, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation
            )
            sx = (scaled.width() - sz_w) // 2
            sy = (scaled.height() - sz_h) // 2
            p.drawPixmap(icon_rect.toRect(), scaled, QRect(sx, sy, sz_w, sz_h))
        else:
            p.fillRect(icon_rect, QColor(accent_hex))
            p.setPen(parse_qcolor(pal.text_on_accent))
            p.setFont(make_ui_font(max(12.0, icon_rect.height() * 0.34), bold=True, custom=cfg))
            p.drawText(icon_rect, Qt.AlignmentFlag.AlignCenter, (self.item.name[:1] or "?").upper())
        p.restore()

        # Frame outline
        if frame == "accent_ring":
            ring_col = QColor(accent_hex)
            p.setPen(QPen(ring_col, 2.0 + hover * 0.6))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(shape_path)
        elif frame == "glass":
            rim_col = (
                QColor(255, 255, 255, int(145 + hover * 55))
                if pal.is_light
                else QColor(255, 255, 255, int(72 + hover * 55))
            )
            p.setPen(QPen(rim_col, 1.15))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(shape_path)
        elif frame == "solid":
            bd = parse_qcolor(pal.border)
            bd.setAlpha(int(round(bd.alpha() * pal.border_opacity)))
            p.setPen(QPen(bd, max(0.5, pal.border_width)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(shape_path)

    def _display_title(self, cfg: CustomizationConfig) -> str:
        return self.item.name.upper() if cfg.uppercase_titles else self.item.name

    def _paint_minimal_icon(self, p: QPainter, cfg: CustomizationConfig, pal) -> None:
        p.setOpacity(max(0.0, min(1.0, self._appear)))
        lift = self._hover * 3.5 * (cfg.hover_lift / 100.0)
        p.translate(0.0, -lift)

        icon_base = min(self.width() * 0.56, self.height() * 0.54)
        icon_sz = icon_base * (cfg.icon_scale / 100.0) * (1.0 + self._hover * 0.06)
        icon_sz = max(36.0, min(min(self.width() - 18.0, self.height() - 34.0), icon_sz))
        ix = (self.width() - icon_sz) * 0.5
        iy = max(10.0, (self.height() - 34.0 - icon_sz) * 0.5 + 4.0)
        icon_rect = QRectF(ix, iy, icon_sz, icon_sz)

        # Subtle hover halo behind floating icon
        if self._hover > 0.02 or self._selected:
            bg = parse_qcolor(pal.surface_hover if self._hover > 0.1 else pal.surface_selected)
            bg.setAlpha(int(round((140 if pal.is_light else 70) * max(self._hover, 0.85 if self._selected else 0.0))))
            p.setPen(QPen(parse_qcolor(pal.accent), 1.6) if self._selected else Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(3.0, 3.0, self.width() - 6.0, self.height() - 6.0), float(pal.card_radius), float(pal.card_radius))

        accent_hex = self.item.accent_color or pal.accent
        self._draw_shaped_icon(p, icon_rect, cfg, pal, accent_hex, self._hover)

        if self._is_running and cfg.card_show_running_badge:
            p.setPen(QPen(parse_qcolor(pal.window_bg), 1.5))
            p.setBrush(QColor("#22c55e"))
            p.drawEllipse(QPointF(icon_rect.right() - 4.0, icon_rect.bottom() - 4.0), 5.0, 5.0)

        if cfg.card_show_favorite_star and (self.item.favorite or self._hover > 0.15):
            p.setFont(make_ui_font(10, custom=cfg))
            p.setPen(parse_qcolor("#eab308" if self.item.favorite else pal.text_muted))
            p.drawText(self._fav_rect, Qt.AlignmentFlag.AlignCenter, "★" if self.item.favorite else "☆")

        if cfg.card_show_title:
            title_font = make_ui_font(9.2, demibold=True, custom=cfg)
            p.setFont(title_font)
            p.setPen(parse_qcolor(pal.text_primary))
            title = QFontMetrics(title_font).elidedText(self._display_title(cfg), Qt.TextElideMode.ElideRight, int(self.width() - 14))
            p.drawText(QRectF(7.0, icon_rect.bottom() + 8.0, self.width() - 14.0, 22.0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, title)

        if self._is_running and self._hover > 0.15:
            p.setBrush(QColor("#dc2626") if self._close_hovered else parse_qcolor(pal.surface_bg))
            p.setPen(QPen(parse_qcolor(pal.border), 1.0))
            p.drawEllipse(self._close_rect)
            p.setPen(QColor("#ffffff") if self._close_hovered else parse_qcolor(pal.text_muted))
            p.setFont(make_ui_font(7.5, bold=True, custom=cfg))
            p.drawText(self._close_rect, Qt.AlignmentFlag.AlignCenter, "✕")

    def _paint_banner(self, p: QPainter, cfg: CustomizationConfig, pal) -> None:
        p.setOpacity(max(0.0, min(1.0, self._appear)))
        rect = QRectF(1.5, 1.5, self.width() - 3.0, self.height() - 3.0)
        r = float(pal.card_radius)
        clip = QPainterPath()
        clip.addRoundedRect(rect, r, r)
        p.save()
        p.setClipPath(clip)

        p.fillRect(rect, parse_qcolor(pal.surface_hover if self._hover > 0.2 else pal.surface_bg))
        accent_hex = self.item.accent_color or pal.accent

        if self._cover_pixmap is not None and cfg.show_cover_art:
            proc_c = process_cover_pixmap(self._cover_pixmap, self.item.cover_path or self.item.id, cfg, accent_hex)
            sw, sh = max(1, int(rect.width())), max(1, int(rect.height()))
            scaled = proc_c.scaled(sw, sh, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            sx = (scaled.width() - sw) // 2
            sy = (scaled.height() - sh) // 2
            p.setOpacity(p.opacity() * 0.85)
            p.drawPixmap(rect.toRect(), scaled, QRect(sx, sy, sw, sh))
            p.setOpacity(max(0.0, min(1.0, self._appear)))
            grad = QLinearGradient(rect.left(), 0, rect.right(), 0)
            base_c = parse_qcolor(pal.window_bg)
            c0 = QColor(base_c.red(), base_c.green(), base_c.blue(), 225)
            c1 = QColor(base_c.red(), base_c.green(), base_c.blue(), 125)
            grad.setColorAt(0.0, c0)
            grad.setColorAt(0.55, c1)
            grad.setColorAt(1.0, c0)
            p.fillRect(rect, grad)
        else:
            acc = QColor(accent_hex)
            glow = QRadialGradient(QPointF(rect.left() + 58.0, rect.center().y()), rect.width() * 0.72)
            glow.setColorAt(0.0, QColor(acc.red(), acc.green(), acc.blue(), 58 if not pal.is_light else 38))
            glow.setColorAt(1.0, QColor(acc.red(), acc.green(), acc.blue(), 0))
            p.fillRect(rect, glow)

        icon_sz = min(68.0, self.height() - 32.0) * (cfg.icon_scale / 100.0)
        icon_sz = max(36.0, min(self.height() - 20.0, icon_sz))
        icon_rect = QRectF(rect.left() + 14.0, (self.height() - icon_sz) * 0.5, icon_sz, icon_sz)
        self._draw_shaped_icon(p, icon_rect, cfg, pal, accent_hex, self._hover)

        tx = icon_rect.right() + 14.0
        tw = max(48.0, rect.right() - tx - 38.0)
        if cfg.card_show_title:
            tf = make_ui_font(11.0, bold=True, custom=cfg)
            p.setFont(tf)
            p.setPen(QColor("#ffffff") if (self._cover_pixmap is not None and cfg.show_cover_art) else parse_qcolor(pal.text_primary))
            title = QFontMetrics(tf).elidedText(self._display_title(cfg), Qt.TextElideMode.ElideRight, int(tw))
            p.drawText(QRectF(tx, rect.center().y() - 22.0, tw, 24.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, title)

        if cfg.card_show_subtitle:
            sf = make_ui_font(8.5, mono=cfg.mono_meta, custom=cfg)
            p.setFont(sf)
            cat_label = self._category_short_label()
            meta = f"{cat_label}  •  {self._display_count}×" if (cfg.card_show_launch_count and self._display_count > 0) else cat_label
            p.setPen(QColor(226, 232, 240, 220) if (self._cover_pixmap is not None and cfg.show_cover_art) else parse_qcolor(pal.text_muted))
            p.drawText(QRectF(tx, rect.center().y() + 3.0, tw, 18.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, meta)

        if self._is_running and cfg.card_show_running_badge:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#22c55e"))
            p.drawEllipse(QPointF(tx + 4.0, rect.bottom() - 16.0), 3.2, 3.2)
            p.setFont(make_ui_font(7.5, demibold=True, mono=cfg.mono_meta, custom=cfg))
            p.setPen(QColor("#4ade80"))
            p.drawText(QRectF(tx + 12.0, rect.bottom() - 23.0, tw, 14.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, tr("card.running"))

        if cfg.card_show_favorite_star and (self.item.favorite or self._hover > 0.1):
            p.setFont(make_ui_font(10.5, custom=cfg))
            p.setPen(parse_qcolor("#facc15" if self.item.favorite else pal.text_muted))
            p.drawText(self._fav_rect, Qt.AlignmentFlag.AlignCenter, "★" if self.item.favorite else "☆")

        if self._is_running:
            p.setBrush(QColor("#dc2626") if self._close_hovered else parse_qcolor(pal.btn_bg))
            p.setPen(QPen(parse_qcolor(pal.border), 1.0))
            p.drawRoundedRect(self._close_rect, 5.0, 5.0)
            p.setPen(QColor("#ffffff") if self._close_hovered else parse_qcolor(pal.text_muted))
            p.setFont(make_ui_font(8.0, bold=True, custom=cfg))
            p.drawText(self._close_rect, Qt.AlignmentFlag.AlignCenter, "✕")

        p.restore()
        bd = parse_qcolor(pal.accent if self._selected else (pal.border_hover if self._hover > 0.15 else pal.border))
        if not self._selected:
            bd.setAlpha(int(round(bd.alpha() * pal.border_opacity)))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(bd, max(0.0, 2.0 if self._selected else pal.border_width)))
        if self._selected or pal.border_width > 0.05:
            p.drawRoundedRect(rect, r, r)

    def _paint_obsidian(self, p: QPainter) -> None:
        cfg = self._cfg()
        pal = resolve_style_palette("obsidian", self._theme, cfg)
        rect = QRectF(0.75, 0.75, self.width() - 1.5, self.height() - 1.5)
        r = float(pal.card_radius)

        if self._is_pressed:
            bg = parse_qcolor(pal.surface_selected)
        elif self._selected:
            bg = parse_qcolor(pal.surface_selected)
        elif self._hover > 0.15:
            bg = parse_qcolor(pal.surface_hover)
        else:
            bg = parse_qcolor(pal.surface_bg)

        if self._selected:
            border = parse_qcolor(pal.accent)
            bw = max(1.25, pal.border_width)
        elif self._hover > 0.15:
            border = parse_qcolor(pal.border_hover)
            border.setAlpha(int(round(border.alpha() * pal.border_opacity)))
            bw = pal.border_width
        else:
            border = parse_qcolor(pal.border)
            border.setAlpha(int(round(border.alpha() * pal.border_opacity)))
            bw = pal.border_width

        p.setBrush(bg)
        p.setPen(QPen(border, bw) if bw > 0.05 else Qt.PenStyle.NoPen)
        p.drawRoundedRect(rect, r, r)

        if self._selected:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(parse_qcolor(pal.accent))
            p.drawRoundedRect(QRectF(rect.left() + 1.0, rect.top() + 10.0, 2.5, rect.height() - 20.0), 1.2, 1.2)

        icon_sz = max(28.0, min(self.height() - 16.0, 46.0 * (cfg.icon_scale / 100.0)))
        icon_rect = QRectF(12.0, (self.height() - icon_sz) * 0.5, icon_sz, icon_sz)
        accent_hex = self.item.accent_color or pal.accent
        self._draw_shaped_icon(p, icon_rect, cfg, pal, accent_hex, self._hover)

        tx = icon_rect.right() + 12.0
        tw = max(40.0, self._fav_rect.left() - tx - 6.0)
        if cfg.card_show_title:
            name_font = make_ui_font(10.0, demibold=True, custom=cfg)
            p.setFont(name_font)
            p.setPen(parse_qcolor(pal.text_primary))
            elided_name = QFontMetrics(name_font).elidedText(self._display_title(cfg), Qt.TextElideMode.ElideRight, int(tw))
            p.drawText(QRectF(tx, 14.0, tw, 20.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided_name)

        if cfg.card_show_subtitle:
            sub_font = make_ui_font(8.0, mono=cfg.mono_meta, custom=cfg)
            p.setFont(sub_font)
            cat_label = self._category_short_label()
            sub_text = f"{cat_label}  •  {self._display_count}×" if (cfg.card_show_launch_count and self._display_count > 0) else cat_label
            p.setPen(parse_qcolor(pal.text_muted))
            p.drawText(QRectF(tx, 34.0, tw, 18.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, sub_text)

        if self._is_running and cfg.card_show_running_badge:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(parse_qcolor("#16a34a" if pal.is_light else "#22c55e"))
            p.drawEllipse(QPointF(tx + 4.0, self.height() - 14.0), 3.0, 3.0)
            p.setFont(make_ui_font(7.0, demibold=True, mono=cfg.mono_meta, custom=cfg))
            p.setPen(parse_qcolor("#15803d" if pal.is_light else "#4ade80"))
            p.drawText(QRectF(tx + 11.0, self.height() - 21.0, tw - 11.0, 14.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, tr("card.running"))

        if cfg.card_show_favorite_star and (self.item.favorite or self._hover > 0.1 or self._fav_hovered):
            p.setFont(QFont("Segoe UI Symbol", 10))
            if self.item.favorite:
                p.setPen(parse_qcolor("#d97706" if pal.is_light else "#facc15"))
            else:
                p.setPen(parse_qcolor(pal.text_primary) if self._fav_hovered else parse_qcolor(pal.text_muted))
            p.drawText(self._fav_rect, Qt.AlignmentFlag.AlignCenter, "★" if self.item.favorite else "☆")

        if self._is_running:
            p.setBrush(QColor("#dc2626") if self._close_hovered else parse_qcolor(pal.btn_bg))
            p.setPen(QPen(QColor("#ef4444") if self._close_hovered else parse_qcolor(pal.btn_border), 1.0))
            p.drawRoundedRect(self._close_rect, 4.0, 4.0)
            p.setPen(QColor("#ffffff") if self._close_hovered else parse_qcolor(pal.text_muted))
            p.setFont(make_ui_font(8.0, bold=True, custom=cfg))
            p.drawText(self._close_rect, Qt.AlignmentFlag.AlignCenter, "✕")

    def _paint_tactile(self, p: QPainter) -> None:
        cfg = self._cfg()
        pal = resolve_style_palette("tactile", self._theme, cfg)
        p.setOpacity(max(0.0, min(1.0, self._appear)))
        r = float(pal.card_radius)

        hover = self._hover
        lift_s = cfg.hover_lift / 100.0
        shadow_x = 0.0 if self._is_pressed else (3.5 + hover * 1.5 * lift_s)
        shadow_y = 0.0 if self._is_pressed else (4.0 + hover * 1.5 * lift_s)
        shift_x = 3.0 if self._is_pressed else (-hover * 1.0 * lift_s)
        shift_y = 3.5 if self._is_pressed else (-hover * 1.5 * lift_s)

        face = QRectF(2.5 + shift_x, 2.5 + shift_y, self.width() - 8.5, self.height() - 9.0)

        if shadow_x > 0.1 or shadow_y > 0.1:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(parse_qcolor(pal.ink_shadow))
            p.drawRoundedRect(face.translated(shadow_x, shadow_y), r, r)

        clip = QPainterPath()
        clip.addRoundedRect(face, r, r)
        p.save()
        p.setClipPath(clip)

        face_bg = parse_qcolor(pal.surface_hover if (hover > 0.35 or self._selected) else pal.surface_bg)
        p.fillRect(face, face_bg)

        header_h = 28.0
        header_rect = QRectF(face.left(), face.top(), face.width(), header_h)
        p.fillRect(header_rect, parse_qcolor(pal.header_bg))
        div_c = parse_qcolor(pal.border)
        div_c.setAlpha(90 if not pal.is_light else 55)
        p.setPen(QPen(div_c, 1.0))
        p.drawLine(QPointF(face.left(), header_rect.bottom()), QPointF(face.right(), header_rect.bottom()))

        led_col = QColor("#16a34a") if (self._is_running and cfg.card_show_running_badge) else (parse_qcolor(pal.accent) if self._selected else parse_qcolor(pal.dot_color))
        p.setPen(QPen(parse_qcolor(pal.border), 0.8))
        p.setBrush(led_col)
        p.drawEllipse(QPointF(face.left() + 12.0, header_rect.center().y()), 3.6, 3.6)

        mono_font = make_ui_font(8.0, demibold=True, mono=True, custom=cfg)
        p.setFont(mono_font)
        p.setPen(parse_qcolor(pal.text_muted))
        p.drawText(
            QRectF(face.left() + 21.0, header_rect.top(), 40.0, header_h),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            f"{self._card_index:02d}",
        )

        fav_draw = self._fav_rect.translated(shift_x, shift_y)
        if cfg.card_show_favorite_star and (self.item.favorite or hover > 0.1 or self._fav_hovered):
            p.setFont(QFont("Segoe UI Symbol", 11))
            p.setPen(parse_qcolor(pal.accent) if self.item.favorite else parse_qcolor(pal.text_muted))
            p.drawText(fav_draw, Qt.AlignmentFlag.AlignCenter, "★" if self.item.favorite else "☆")

        bay = QRectF(face.left() + 10.0, header_rect.bottom() + 9.0, face.width() - 20.0, max(44.0, face.height() - header_h - 62.0))
        bay_clip = QPainterPath()
        bay_clip.addRoundedRect(bay, 6.0, 6.0)
        p.save()
        p.setClipPath(bay_clip, Qt.ClipOperation.IntersectClip)
        p.fillRect(bay, parse_qcolor(pal.recessed_bg))

        accent_hex = self.item.accent_color or pal.accent
        if self._cover_pixmap is not None and cfg.show_cover_art:
            proc_c = process_cover_pixmap(self._cover_pixmap, self.item.cover_path or self.item.id, cfg, accent_hex)
            scaled = proc_c.scaled(
                int(bay.width()),
                int(bay.height()),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            sx = (scaled.width() - int(bay.width())) // 2
            sy = (scaled.height() - int(bay.height())) // 2
            p.drawPixmap(bay.toRect(), scaled, QRect(sx, sy, int(bay.width()), int(bay.height())))
        else:
            isz = max(36.0, min(bay.height() - 10.0, (62.0 + hover * 3.0) * (cfg.icon_scale / 100.0)))
            ir = QRectF(bay.center().x() - isz * 0.5, bay.center().y() - isz * 0.5, isz, isz)
            self._draw_shaped_icon(p, ir, cfg, pal, accent_hex, hover)

        if hover > 0.15 and cfg.card_show_play_button:
            tag = QRectF(bay.right() - 52.0, bay.bottom() - 22.0, 48.0, 18.0)
            p.setPen(QPen(parse_qcolor(pal.border), 1.0))
            p.setBrush(parse_qcolor(pal.accent))
            p.drawRoundedRect(tag, 3.0, 3.0)
            p.setFont(mono_font)
            p.setPen(parse_qcolor(pal.text_on_accent))
            p.drawText(tag, Qt.AlignmentFlag.AlignCenter, "▶ RUN")

        if self._is_running and cfg.card_show_running_badge:
            rtag = QRectF(bay.left() + 5.0, bay.top() + 5.0, 56.0, 17.0)
            p.setPen(QPen(parse_qcolor(pal.border), 1.0))
            p.setBrush(QColor("#16a34a"))
            p.drawRoundedRect(rtag, 3.0, 3.0)
            p.setFont(make_ui_font(7.0, bold=True, mono=True, custom=cfg))
            p.setPen(QColor("#ffffff"))
            p.drawText(rtag, Qt.AlignmentFlag.AlignCenter, "LIVE")

        p.restore()
        p.setPen(QPen(parse_qcolor(pal.border), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(bay, 6.0, 6.0)

        ty = bay.bottom() + 9.0
        text_right = 34.0 if self._is_running else 12.0
        tw = max(40.0, face.width() - 12.0 - text_right)
        if cfg.card_show_title:
            title_font = make_ui_font(10.0, bold=True, custom=cfg)
            p.setFont(title_font)
            p.setPen(parse_qcolor(pal.text_primary))
            elided_name = QFontMetrics(title_font).elidedText(self._display_title(cfg), Qt.TextElideMode.ElideRight, int(tw))
            p.drawText(
                QRectF(face.left() + 11.0, ty, tw, 20.0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                elided_name,
            )

        if cfg.card_show_subtitle:
            cat_label = self._category_short_label().upper()
            meta = f"{cat_label} • {self._display_count}×" if (cfg.card_show_launch_count and self._display_count > 0) else cat_label
            p.setFont(mono_font)
            p.setPen(parse_qcolor(pal.text_muted))
            p.drawText(
                QRectF(face.left() + 11.0, ty + 20.0, tw, 16.0),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                meta,
            )

        if self._is_running:
            cr = QRectF(face.right() - 32.0, face.bottom() - 32.0, 22.0, 22.0)
            p.setBrush(QColor("#dc2626") if self._close_hovered else (QColor("#fee2e2") if pal.is_light else QColor("#351b1e")))
            p.setPen(QPen(parse_qcolor(pal.border), 1.2))
            p.drawRoundedRect(cr, 4.0, 4.0)
            p.setPen(QColor("#ffffff") if self._close_hovered else (QColor("#991b1b") if pal.is_light else QColor("#fca5a5")))
            p.setFont(make_ui_font(8.0, bold=True, custom=cfg))
            p.drawText(cr, Qt.AlignmentFlag.AlignCenter, "✕")

        p.restore()

        p.setBrush(Qt.BrushStyle.NoBrush)
        outline_col = parse_qcolor(pal.accent) if self._selected else parse_qcolor(pal.border)
        if not self._selected:
            outline_col.setAlpha(int(round(outline_col.alpha() * pal.border_opacity)))
        bw = max(2.2, pal.border_width + 0.7) if self._selected else pal.border_width
        if bw > 0.05 or self._selected:
            p.setPen(QPen(outline_col, bw))
            p.drawRoundedRect(face, r, r)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        cfg = self._cfg()
        layout_mode = resolve_card_layout_mode(self._raw_style_id, cfg)
        pal = resolve_style_palette(self._raw_style_id, self._theme, cfg)

        if layout_mode == "compact":
            self._paint_obsidian(p)
            return
        if layout_mode == "tactile":
            self._paint_tactile(p)
            return
        if layout_mode == "minimal_icon":
            self._paint_minimal_icon(p, cfg, pal)
            return
        if layout_mode == "banner":
            self._paint_banner(p, cfg, pal)
            return

        # Poster (upgraded AURA Glass showcase card)
        card_r = float(pal.card_radius)
        lift_s = cfg.hover_lift / 100.0
        tilt_s = (cfg.tilt_intensity / 100.0) if cfg.enable_3d_tilt else 0.0

        p.setOpacity(max(0.0, min(1.0, self._appear)))
        slide_y = (1.0 - self._appear) * 16.0 - self._hover * 3.5 * lift_s
        scale = (0.92 + self._appear * 0.08) * (1.0 + self._hover * 0.018 * lift_s) * self._click_scale

        cx = self.width() * 0.5
        cy = self.height() * 0.5
        xf = QTransform()
        xf.translate(cx, cy + slide_y)
        xf.scale(scale, scale)
        if tilt_s > 0.01:
            if abs(self._tilt_x) > 0.01:
                xf.rotate(self._tilt_x * tilt_s, Qt.Axis.XAxis)
            if abs(self._tilt_y) > 0.01:
                xf.rotate(self._tilt_y * tilt_s, Qt.Axis.YAxis)
        xf.translate(-cx, -cy)
        p.setTransform(xf, True)

        rect = QRectF(3.5, 4.5, self.width() - 7.0, self.height() - 9.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, card_r, card_r)
        p.setClipPath(clip)

        theme_accent = parse_qcolor(pal.accent)
        theme_swatch2 = parse_qcolor(pal.accent2)
        accent = parse_qcolor(self.item.accent_color or pal.accent or "#6366f1")

        # 1. Clean frosted glass card body
        bg_grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
        if pal.is_light:
            bg_grad.setColorAt(0.0, QColor(255, 255, 255, int(198 + self._hover * 36)))
            bg_grad.setColorAt(1.0, QColor(232, 238, 248, int(208 + self._hover * 30)))
        else:
            bg_grad.setColorAt(0.0, QColor(255, 255, 255, int(26 + self._hover * 20)))
            bg_grad.setColorAt(1.0, QColor(20, 24, 36, int(82 + self._hover * 18)))
        p.fillRect(rect, bg_grad)

        # 2. Subtle ambient color aura behind icon
        if cfg.enable_ambient_glow:
            glow = QRadialGradient(
                QPointF(self.width() * 0.5 + self._tilt_y * 1.4 * tilt_s, self.height() * 0.36 - self._tilt_x * 1.4 * tilt_s),
                self.width() * (0.65 + self._hover * 0.14),
            )
            glow_mult = cfg.ambient_glow_intensity / 100.0
            glow_alpha = min(255, int(((34 if pal.is_light else 44) + self._hover * (42 if pal.is_light else 58)) * glow_mult))
            glow.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), glow_alpha))
            glow.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
            p.fillRect(rect, glow)

        # 3. Cover or Icon artwork (with subtle 3D parallax)
        art_rect = QRectF(rect.left(), rect.top(), rect.width(), rect.height() - 56)
        px_shift = self._tilt_y * 0.45 * tilt_s
        py_shift = -self._tilt_x * 0.45 * tilt_s

        if self._cover_pixmap is not None and cfg.show_cover_art:
            proc_c = process_cover_pixmap(self._cover_pixmap, self.item.cover_path or self.item.id, cfg, accent.name())
            scaled = proc_c.scaled(
                int(art_rect.width()),
                int(art_rect.height()),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            sx = (scaled.width() - int(art_rect.width())) // 2
            sy = (scaled.height() - int(art_rect.height())) // 2
            p.drawPixmap(art_rect.toRect(), scaled, QRect(sx, sy, int(art_rect.width()), int(art_rect.height())))

            fade = QLinearGradient(0, art_rect.bottom() - 50, 0, art_rect.bottom())
            fade.setColorAt(0.0, QColor(14, 18, 30, 0))
            fade.setColorAt(1.0, QColor(14, 18, 30, 170))
            p.fillRect(art_rect, fade)
        elif self._icon_pixmap is not None:
            if cfg.show_blurred_backdrop and self._blurred_backdrop is not None:
                p.save()
                p.setClipRect(art_rect, Qt.ClipOperation.IntersectClip)
                pad = 6.0
                bg_target = QRectF(
                    art_rect.left() - pad - px_shift * 0.4,
                    art_rect.top() - pad - py_shift * 0.4,
                    art_rect.width() + pad * 2.0,
                    art_rect.height() + pad * 2.0,
                )
                p.drawPixmap(bg_target.toRect(), self._blurred_backdrop)
                if pal.is_light:
                    wash = QLinearGradient(0, art_rect.top(), 0, art_rect.bottom())
                    wash.setColorAt(0.0, QColor(255, 255, 255, int(138 - self._hover * 18)))
                    wash.setColorAt(0.7, QColor(246, 249, 253, int(122 - self._hover * 16)))
                    wash.setColorAt(1.0, QColor(235, 241, 250, 178))
                    p.fillRect(art_rect, wash)
                else:
                    wash = QLinearGradient(0, art_rect.top(), 0, art_rect.bottom())
                    wash.setColorAt(0.0, QColor(12, 16, 28, int(92 - self._hover * 16)))
                    wash.setColorAt(0.65, QColor(12, 16, 28, int(108 - self._hover * 14)))
                    wash.setColorAt(1.0, QColor(12, 16, 28, 175))
                    p.fillRect(art_rect, wash)
                p.restore()

            icon_sz = max(44.0, min(min(art_rect.width() - 24.0, art_rect.height() - 18.0), (92.0 + self._hover * 5.0) * (cfg.icon_scale / 100.0)))
            icx = self.width() * 0.5 + px_shift * 1.15
            icy = art_rect.top() + art_rect.height() * 0.5 + 1.0 - self._hover * 3.0 * lift_s + py_shift * 1.15
            icon_rect = QRectF(icx - icon_sz * 0.5, icy - icon_sz * 0.5, icon_sz, icon_sz)
            self._draw_shaped_icon(p, icon_rect, cfg, pal, accent.name(), self._hover)
        else:
            plate_size = max(56.0, min(art_rect.height() - 18.0, (114.0 + self._hover * 5.0) * (cfg.icon_scale / 100.0)))
            plate_rect = QRectF(
                (self.width() - plate_size) / 2 + px_shift,
                art_rect.top() + (art_rect.height() - plate_size) / 2 + 2 - self._hover * 2.0 + py_shift,
                plate_size,
                plate_size,
            )
            self._draw_shaped_icon(p, plate_rect, cfg, pal, accent.name(), self._hover)

        # 4. Dynamic cursor-tracking specular glare / sheen
        if cfg.enable_card_glare and self._hover > 0.01:
            sheen = QRadialGradient(QPointF(self._glare_x, self._glare_y), self.width() * 0.78)
            sheen.setColorAt(0.0, QColor(255, 255, 255, int((105 if pal.is_light else 68) * self._hover)))
            sheen.setColorAt(
                0.44,
                QColor(theme_accent.red(), theme_accent.green(), theme_accent.blue(), int(24 * self._hover)),
            )
            sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.fillRect(rect, sheen)

        # 4b. Launch confirmation ripple / glow pulse wave
        if self._ripple_active:
            rt = max(0.0, min(1.0, self._ripple_t))
            eased = 1.0 - (1.0 - rt) ** 3
            fade_out = 1.0 - rt
            max_r = math.hypot(self.width(), self.height()) * 0.95
            cur_r = 14.0 + eased * max_r
            rip_grad = QRadialGradient(self._ripple_origin, cur_r)
            rip_grad.setColorAt(0.0, QColor(theme_accent.red(), theme_accent.green(), theme_accent.blue(), 0))
            rip_grad.setColorAt(
                0.72,
                QColor(
                    min(255, theme_accent.red() + 45),
                    min(255, theme_accent.green() + 45),
                    min(255, theme_accent.blue() + 45),
                    int(135 * fade_out),
                ),
            )
            rip_grad.setColorAt(0.92, QColor(255, 255, 255, int(175 * fade_out)))
            rip_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.fillRect(rect, rip_grad)

        # 5. Hover Play glass pill
        if cfg.card_show_play_button and self._hover > 0.02:
            p.save()
            p.setOpacity(self._hover * self._appear)
            play_r = 14 + self._hover * 4.0
            play_center = QPointF(rect.right() - 24, art_rect.bottom() - 20 + (1.0 - self._hover) * 6.0)
            p.setPen(QPen(QColor(255, 255, 255, 180), 1.2))
            p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 225))
            p.drawEllipse(play_center, play_r, play_r)
            tri = QPainterPath()
            tri.moveTo(play_center.x() - 4, play_center.y() - 6.5)
            tri.lineTo(play_center.x() + 7, play_center.y())
            tri.lineTo(play_center.x() - 4, play_center.y() + 6.5)
            tri.closeSubpath()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 252))
            p.drawPath(tri)
            p.restore()

        # 6. Favorite star glass bubble
        if cfg.card_show_favorite_star and (self.item.favorite or self._hover > 0.05 or self._fav_hover_anim > 0.01):
            p.save()
            p.setOpacity((1.0 if self.item.favorite else max(self._hover, self._fav_hover_anim)) * self._appear)
            fc = self._fav_rect.center()
            fav_scale = 1.0 + self._fav_hover_anim * 0.20
            fav_rot = self._fav_hover_anim * 16.0
            p.translate(fc)
            p.scale(fav_scale, fav_scale)
            p.rotate(fav_rot)
            p.translate(-fc)
            if self._fav_hover_anim > 0.01:
                fav_bg = QColor(250, 204, 21, int(45 + self._fav_hover_anim * 65))
                fav_bd = QColor(253, 224, 71, int(115 + self._fav_hover_anim * 110))
            else:
                fav_bg = QColor(15, 23, 42, 24) if pal.is_light else QColor(255, 255, 255, 38)
                fav_bd = QColor(15, 23, 42, 55) if pal.is_light else QColor(255, 255, 255, 105)
            p.setPen(QPen(fav_bd, 1.0))
            p.setBrush(fav_bg)
            p.drawEllipse(self._fav_rect)
            star_color = (QColor("#eab308") if pal.is_light else QColor("#fde047")) if self.item.favorite else (QColor(15, 23, 42, 210) if pal.is_light else QColor(255, 255, 255, 230))
            p.setPen(star_color)
            p.setFont(QFont("Segoe UI Symbol", 12))
            p.drawText(self._fav_rect, Qt.AlignmentFlag.AlignCenter, "★" if self.item.favorite else "☆")
            p.restore()

        # 6b. Running process green indicator badge
        if self._is_running and cfg.card_show_running_badge:
            p.save()
            badge_rect = QRectF(rect.left() + 10, rect.top() + 10, 82, 22)
            p.setPen(QPen(QColor(74, 222, 128, 135), 1.0))
            p.setBrush(QColor(15, 23, 20, 198))
            p.drawRoundedRect(badge_rect, 11, 11)
            dot_center = QPointF(badge_rect.left() + 11, badge_rect.center().y())
            pulse = 0.5 + 0.5 * math.sin(self._pulse_phase)
            halo_r = 4.2 + pulse * 3.8
            halo_grad = QRadialGradient(dot_center, halo_r)
            halo_grad.setColorAt(0.0, QColor(74, 222, 128, int(150 * (1.0 - pulse * 0.45))))
            halo_grad.setColorAt(1.0, QColor(74, 222, 128, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(halo_grad)
            p.drawEllipse(dot_center, halo_r, halo_r)
            p.setBrush(QColor(74, 222, 128, 255))
            p.drawEllipse(dot_center, 3.2 + pulse * 0.65, 3.2 + pulse * 0.65)
            p.setPen(QColor(220, 252, 231, 245))
            p.setFont(make_ui_font(8.0, demibold=True, mono=cfg.mono_meta, custom=cfg))
            p.drawText(
                QRectF(badge_rect.left() + 19, badge_rect.top(), badge_rect.width() - 22, badge_rect.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                tr("card.running"),
            )
            p.restore()

        # 7. Glass divider line
        p.setPen(QPen(parse_qcolor(pal.divider), 1.0))
        p.drawLine(QPointF(rect.left() + 12, art_rect.bottom()), QPointF(rect.right() - 12, art_rect.bottom()))

        # 8. Bottom text area
        text_y = art_rect.bottom() + 8
        text_right_pad = 54 if self._is_running else 24
        if cfg.card_show_title:
            name_font = make_ui_font(10.5, demibold=True, custom=cfg)
            p.setFont(name_font)
            p.setPen(parse_qcolor(pal.text_primary))
            fm = QFontMetrics(name_font)
            elided_name = fm.elidedText(self._display_title(cfg), Qt.TextElideMode.ElideRight, int(rect.width() - text_right_pad))
            p.drawText(
                QRectF(rect.left() + 12, text_y, rect.width() - text_right_pad, 22),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                elided_name,
            )

        if cfg.card_show_subtitle:
            sub_font = make_ui_font(8.8, mono=cfg.mono_meta, custom=cfg)
            p.setFont(sub_font)
            p.setPen(parse_qcolor(pal.text_muted))
            cat_label = self._category_short_label()
            sub_rect = QRectF(rect.left() + 12, text_y + 22, rect.width() - text_right_pad, 18)
            cat_w = float(QFontMetrics(sub_font).horizontalAdvance(cat_label))
            p.drawText(sub_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, cat_label)

            if cfg.card_show_launch_count:
                counter_rect = QRectF(sub_rect.left() + cat_w, sub_rect.top(), max(0.0, sub_rect.width() - cat_w), sub_rect.height())
                if counter_rect.width() > 6.0 and self._display_count > 0:
                    p.drawText(
                        counter_rect,
                        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                        f"  •  {self._display_count}×",
                    )

        # 8b. One-click close (✕) button
        if self._is_running:
            p.save()
            ch = self._close_hover_anim
            cc = self._close_rect.center()
            c_scale = 1.0 + ch * 0.18
            p.translate(cc)
            p.scale(c_scale, c_scale)
            p.rotate(ch * 90.0)
            p.translate(-cc)
            close_alpha = int(175 + self._hover * 50 + ch * 30)
            bg_alpha = int(35 + self._hover * 42 + ch * 165)
            p.setPen(QPen(QColor(int(248 + ch * 4), int(113 + ch * 52), int(113 + ch * 52), min(255, int(115 + self._hover * 75 + ch * 65))), 1.15))
            p.setBrush(QColor(220, 38, 38, min(255, bg_alpha)))
            p.drawEllipse(self._close_rect)
            p.setPen(QColor(255, 255, 255, min(255, close_alpha)))
            p.setFont(make_ui_font(9.0, bold=True, custom=cfg))
            p.drawText(self._close_rect, Qt.AlignmentFlag.AlignCenter, "✕")
            p.restore()

        # 9. Border + Spotlight Border + active focus ring
        p.setClipping(False)
        p.setBrush(Qt.BrushStyle.NoBrush)

        if self._selected:
            p.setPen(QPen(QColor(theme_accent.red(), theme_accent.green(), theme_accent.blue(), 238), max(2.1, pal.border_width + 0.6)))
            p.drawRoundedRect(rect, card_r, card_r)
        elif pal.border_width > 0.05 and pal.border_opacity > 0.01:
            bd = parse_qcolor(pal.border_hover if self._hover > 0.25 else pal.border)
            bd.setAlpha(int(round(bd.alpha() * pal.border_opacity)))
            p.setPen(QPen(bd, pal.border_width))
            p.drawRoundedRect(rect, card_r, card_r)

        if cfg.enable_spotlight_border and self._spot_strength > 0.01 and self._spot_pos is not None:
            spot_grad = QRadialGradient(self._spot_pos, self.SPOTLIGHT_RADIUS * 0.72)
            peak_a = int((210 if pal.is_light else 235) * self._spot_strength)
            mid_a = int((110 if pal.is_light else 135) * self._spot_strength)
            spot_grad.setColorAt(0.0, QColor(theme_accent.red(), theme_accent.green(), theme_accent.blue(), peak_a))
            spot_grad.setColorAt(0.45, QColor(theme_swatch2.red(), theme_swatch2.green(), theme_swatch2.blue(), mid_a))
            spot_grad.setColorAt(1.0, QColor(theme_accent.red(), theme_accent.green(), theme_accent.blue(), 0))
            p.setPen(QPen(QBrush(spot_grad), 1.75))
            p.drawRoundedRect(rect, card_r, card_r)

        if self._ripple_active:
            flash_a = int(220 * (1.0 - self._ripple_t))
            p.setPen(QPen(QColor(theme_accent.red(), theme_accent.green(), theme_accent.blue(), flash_a), 2.0))
            p.drawRoundedRect(rect, card_r, card_r)


class AddEditDialog(QDialog):
    """Style- and theme-adaptive item add/edit dialog."""

    def __init__(
        self,
        item: Optional[AppItem] = None,
        parent=None,
        theme: Optional[ThemeSpec] = None,
        ui_style: str = "glass",
    ):
        super().__init__(parent)
        self.item = item
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._ui_style: str = get_base_style_id(ui_style)
        pal = resolve_style_palette(self._ui_style, self._theme)
        self.setWindowTitle(tr("add_dlg.title_edit") if item else tr("add_dlg.title_new"))
        self.setFixedWidth(440)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        container = QWidget(self)
        container.setObjectName("dialogContainer")
        outer.addWidget(container)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        title = QLabel(tr("add_dlg.title_edit") if item else tr("add_dlg.header_new"))
        title.setObjectName("dialogTitle")
        layout.addWidget(title)

        layout.addWidget(QLabel(tr("add_dlg.path_lbl")))
        path_row = QHBoxLayout()
        self.path_edit = QLineEdit(item.path if item else "")
        self.path_edit.setPlaceholderText(tr("add_dlg.path_ph"))
        btn_browse = GlassButton(tr("add_dlg.browse"), radius=11, font_size=10, pad_x=14, pad_y=7)
        btn_browse.apply_theme(self._theme)
        btn_browse.set_ui_style(self._ui_style)
        btn_browse.set_light_mode(pal.is_light)
        btn_browse.clicked.connect(self._browse_file)
        path_row.addWidget(self.path_edit, 1)
        path_row.addWidget(btn_browse)
        layout.addLayout(path_row)

        layout.addWidget(QLabel(tr("add_dlg.name_lbl")))
        self.name_edit = QLineEdit(item.name if item else "")
        self.name_edit.setPlaceholderText(tr("add_dlg.name_ph"))
        layout.addWidget(self.name_edit)

        layout.addWidget(QLabel(tr("add_dlg.category_lbl")))
        self.cat_combo = QComboBox()
        self.cat_combo.addItem(tr("tab.games"), "games")
        self.cat_combo.addItem(tr("tab.apps"), "apps")
        self.cat_combo.addItem(tr("tab.files"), "files")
        if item:
            idx = self.cat_combo.findData(item.category)
            if idx >= 0:
                self.cat_combo.setCurrentIndex(idx)
        layout.addWidget(self.cat_combo)

        layout.addWidget(QLabel(tr("add_dlg.args_lbl")))
        self.args_edit = QLineEdit(item.args if item else "")
        self.args_edit.setPlaceholderText(tr("add_dlg.args_ph"))
        layout.addWidget(self.args_edit)

        layout.addWidget(QLabel(tr("add_dlg.cover_lbl")))
        cover_row = QHBoxLayout()
        self.cover_edit = QLineEdit(item.cover_path if item else "")
        self.cover_edit.setPlaceholderText(tr("add_dlg.cover_ph"))
        btn_cover = GlassButton(tr("add_dlg.choose"), radius=11, font_size=10, pad_x=14, pad_y=7)
        btn_cover.apply_theme(self._theme)
        btn_cover.set_ui_style(self._ui_style)
        btn_cover.set_light_mode(pal.is_light)
        btn_cover.clicked.connect(self._browse_cover)
        cover_row.addWidget(self.cover_edit, 1)
        cover_row.addWidget(btn_cover)
        layout.addLayout(cover_row)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = GlassButton(tr("add_dlg.cancel"), radius=12, font_size=10, pad_x=16, pad_y=8)
        btn_cancel.apply_theme(self._theme)
        btn_cancel.set_ui_style(self._ui_style)
        btn_cancel.set_light_mode(pal.is_light)
        btn_cancel.clicked.connect(self.reject)
        btn_save = GlassButton(
            tr("add_dlg.save") if item else tr("add_dlg.add"),
            accent=parse_qcolor(pal.accent),
            radius=12,
            font_size=10,
            bold=True,
            pad_x=20,
            pad_y=8,
        )
        btn_save.apply_theme(self._theme)
        btn_save.set_ui_style(self._ui_style)
        btn_save.clicked.connect(self._on_accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

        if self._ui_style == "glass":
            br, bg, bb = self._theme.bg_top
            container_bg = f"rgba({br}, {bg}, {bb}, {244 if self._theme.is_light else 234})"
            dlg_r = 22
            bd_w = "1px"
            bd_col = self._theme.accent
            popup_bg = "#f8fafc" if self._theme.is_light else f"rgb({br}, {bg}, {bb})"
        else:
            container_bg = pal.header_bg if self._ui_style == "tactile" else pal.window_bg
            dlg_r = 12 if self._ui_style == "tactile" else 8
            bd_w = "2px" if self._ui_style == "tactile" else "1px"
            bd_col = pal.border
            popup_bg = pal.surface_bg
        inp_r = 6 if self._ui_style == "obsidian" else (8 if self._ui_style == "tactile" else 12)
        self.setStyleSheet(
            f"""
            #dialogContainer {{
                background-color: {container_bg};
                border: {bd_w} solid {bd_col};
                border-radius: {dlg_r}px;
            }}
            QLabel {{
                color: {pal.text_muted};
                font-family: "Segoe UI Variable", "Segoe UI";
                font-size: 12px;
            }}
            #dialogTitle {{
                color: {pal.text_primary};
                font-size: 17px;
                font-weight: 600;
                margin-bottom: 4px;
            }}
            QLineEdit, QComboBox {{
                background-color: {pal.input_bg};
                border: 1px solid {pal.input_border};
                border-radius: {inp_r}px;
                padding: 8px 12px;
                color: {pal.text_primary};
                font-size: 13px;
            }}
            QLineEdit:focus, QComboBox:focus {{
                border: 1px solid {pal.input_focus_border};
                background-color: {pal.input_focus_bg};
            }}
            QComboBox QAbstractItemView {{
                background-color: {popup_bg};
                color: {pal.text_primary};
                selection-background-color: {pal.accent};
                border: 1px solid {pal.input_border};
            }}
            """
        )

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(200)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # Center directly over the launcher overlay so it never opens off-corner
        parent = self.parentWidget()
        if parent is not None and parent.isVisible():
            pg = parent.frameGeometry()
            x = pg.x() + (pg.width() - self.width()) // 2
            y = pg.y() + (pg.height() - self.height()) // 2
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

    def _open_native_file_dialog(self, title: str, filter_str: str) -> str:
        """Open native Windows file picker in front of the topmost dialog and launcher."""
        parent = self.parentWidget()
        set_window_topmost(int(self.winId()), False)
        if parent is not None and parent.isVisible():
            set_window_topmost(int(parent.winId()), False)
        try:
            path, _ = QFileDialog.getOpenFileName(self, title, "", filter_str)
            return path
        finally:
            if parent is not None and parent.isVisible():
                set_window_topmost(int(parent.winId()), True)
            set_window_topmost(int(self.winId()), True)
            self.raise_()
            self.activateWindow()
            force_foreground_window(int(self.winId()))

    def _browse_file(self) -> None:
        path = self._open_native_file_dialog(
            tr("add_dlg.browse_title"),
            tr("add_dlg.browse_filter"),
        )
        if path:
            p = Path(path)
            self.path_edit.setText(path)
            if not self.name_edit.text().strip():
                self.name_edit.setText(p.stem if p.suffix.lower() in APP_EXTENSIONS else p.name)
            if self.item is None:
                guessed = guess_category(path, p.name)
                idx = self.cat_combo.findData(guessed)
                if idx >= 0:
                    self.cat_combo.setCurrentIndex(idx)

    def _browse_cover(self) -> None:
        path = self._open_native_file_dialog(
            tr("add_dlg.cover_title"),
            tr("dialog.images_filter"),
        )
        if path:
            self.cover_edit.setText(path)

    def _on_accept(self) -> None:
        if not self.path_edit.text().strip():
            self.path_edit.setFocus()
            return
        if not self.name_edit.text().strip():
            self.name_edit.setText(Path(self.path_edit.text().strip()).stem)
        self.accept()

    def get_values(self) -> dict:
        return {
            "path": self.path_edit.text().strip(),
            "name": self.name_edit.text().strip(),
            "category": self.cat_combo.currentData(),
            "args": self.args_edit.text().strip(),
            "cover_path": self.cover_edit.text().strip(),
        }


class GlassCheckBox(QCheckBox):
    """Minimalist theme-adaptive checkbox with a crisp vector checkmark."""

    BOX_SIZE = 18
    SPACING = 9

    def __init__(self, text: str, theme: ThemeSpec, parent=None, ui_style: str = "glass"):
        super().__init__(text, parent)
        self._theme = theme
        self._ui_style = get_base_style_id(ui_style)
        self._hovered = False
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFont(make_ui_font(9.5))
        self.setMinimumHeight(24)

    def set_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self.update()

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        w = self.BOX_SIZE + self.SPACING + fm.horizontalAdvance(self.text()) + 8
        return QSize(w, max(24, fm.height() + 6))

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        t = self._theme
        pal = resolve_style_palette(self._ui_style, t)
        bx = 1.0
        by = (self.height() - self.BOX_SIZE) / 2.0
        box_rect = QRectF(bx, by, self.BOX_SIZE, self.BOX_SIZE)
        box_r = min(5.5, float(pal.ctrl_radius) * 0.45) if self._ui_style != "glass" else 5.5

        if self.isChecked():
            if self._ui_style == "glass":
                if t.id == "black":
                    fill = QColor(t.accent)
                    border = QColor(255, 255, 255, 220)
                elif t.is_light:
                    fill = QColor(t.accent)
                    border = QColor(t.accent)
                else:
                    fill = QColor(t.swatch)
                    border = QColor(t.accent)
                lum = 0.299 * fill.red() + 0.587 * fill.green() + 0.114 * fill.blue()
                check_color = QColor(12, 14, 20, 245) if lum > 155 else QColor(255, 255, 255, 248)
            else:
                fill = parse_qcolor(pal.accent)
                border = parse_qcolor(pal.border) if self._ui_style == "tactile" else parse_qcolor(pal.accent)
                check_color = parse_qcolor(pal.text_on_accent)

            if self._hovered:
                fill = fill.lighter(108)

            p.setPen(QPen(border, 1.3 if self._ui_style == "tactile" else 1.2))
            p.setBrush(fill)
            p.drawRoundedRect(box_rect, box_r, box_r)

            path = QPainterPath()
            path.moveTo(bx + 4.7, by + 9.4)
            path.lineTo(bx + 7.8, by + 12.5)
            path.lineTo(bx + 13.4, by + 6.0)
            pen = QPen(check_color, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        else:
            if self._ui_style != "glass":
                bg = parse_qcolor(pal.input_focus_bg if self._hovered else pal.input_bg)
                border = parse_qcolor(pal.accent if self._hovered else pal.border)
            elif t.is_light:
                bg = QColor(15, 23, 42, 24 if self._hovered else 14)
                border = QColor(15, 23, 42, 150 if self._hovered else 92)
            else:
                bg = QColor(255, 255, 255, 34 if self._hovered else 18)
                border = QColor(255, 255, 255, 165 if self._hovered else 95)

            p.setPen(QPen(border, 1.3 if self._ui_style == "tactile" else 1.2))
            p.setBrush(bg)
            p.drawRoundedRect(box_rect, box_r, box_r)

        p.setFont(self.font())
        p.setPen(parse_qcolor(pal.text_primary))
        text_x = bx + self.BOX_SIZE + self.SPACING
        p.drawText(
            QRectF(text_x, 0, self.width() - text_x, self.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            self.text(),
        )


class HotkeyRecorderButton(GlassButton):
    """Click to record a global hotkey combo (Alt/Ctrl/Shift + key); works on any keyboard layout."""

    _VK_NAME_MAP = {
        0x20: "Space",
        0x09: "Tab",
        0x0D: "Enter",
        0x08: "Backspace",
        0x2D: "Insert",
        0x2E: "Delete",
        0x24: "Home",
        0x23: "End",
        0x21: "PageUp",
        0x22: "PageDown",
        0x26: "Up",
        0x28: "Down",
        0x25: "Left",
        0x27: "Right",
        0xC0: "`",
        0xBD: "-",
        0xBB: "=",
        0xDB: "[",
        0xDD: "]",
        0xBA: ";",
        0xDE: "'",
        0xBC: ",",
        0xBE: ".",
        0xBF: "/",
    }

    def __init__(self, hotkey: str, theme: ThemeSpec, parent=None, ui_style: str = "glass"):
        super().__init__(hotkey, parent=parent, radius=10, font_size=9, bold=True, pad_x=10, pad_y=5)
        self._hotkey = hotkey
        self._theme = theme
        self._recording = False
        pal = resolve_style_palette(ui_style, theme)
        self.apply_theme(theme)
        self.set_ui_style(ui_style)
        self.set_light_mode(pal.is_light)
        self.setMinimumWidth(116)
        self.setFixedHeight(28)
        self.setToolTip(tr("hk.tooltip"))
        self.clicked.connect(self._start_recording)

    def hotkey(self) -> str:
        return self._hotkey

    def _start_recording(self) -> None:
        if self._recording:
            self._stop_recording()
            return
        self._recording = True
        self.setText(tr("hk.recording"))
        self.set_accent(QColor(self._theme.swatch if not self._theme.is_light else "#4f46e5"))
        self.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        self.grabKeyboard()

    def _stop_recording(self) -> None:
        if not self._recording:
            return
        self._recording = False
        self.releaseKeyboard()
        self.set_accent(None)
        self.setText(self._hotkey)

    def focusOutEvent(self, event) -> None:
        self._stop_recording()
        super().focusOutEvent(event)

    def keyPressEvent(self, event) -> None:
        if not self._recording:
            super().keyPressEvent(event)
            return

        key = event.key()
        if key == Qt.Key.Key_Escape:
            self._stop_recording()
            event.accept()
            return

        # Ignore lone modifier presses
        if key in (
            Qt.Key.Key_Control,
            Qt.Key.Key_Shift,
            Qt.Key.Key_Alt,
            Qt.Key.Key_AltGr,
            Qt.Key.Key_Meta,
        ):
            event.accept()
            return

        mods = event.modifiers()
        parts: List[str] = []
        if mods & Qt.KeyboardModifier.ControlModifier:
            parts.append("Ctrl")
        if mods & Qt.KeyboardModifier.AltModifier:
            parts.append("Alt")
        if mods & Qt.KeyboardModifier.ShiftModifier:
            parts.append("Shift")

        if not parts:
            event.accept()
            return

        vk = int(event.nativeVirtualKey() or 0)
        key_name = ""
        if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39:
            key_name = chr(vk)
        elif 0x70 <= vk <= 0x7B:
            key_name = f"F{vk - 0x6F}"
        elif vk in self._VK_NAME_MAP:
            key_name = self._VK_NAME_MAP[vk]
        elif Qt.Key.Key_F1 <= key <= Qt.Key.Key_F12:
            key_name = f"F{int(key) - int(Qt.Key.Key_F1) + 1}"
        elif key == Qt.Key.Key_Space:
            key_name = "Space"
        elif Qt.Key.Key_A <= key <= Qt.Key.Key_Z or Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
            key_name = chr(int(key))

        if key_name:
            parts.append(key_name)
            self._hotkey = "+".join(parts)
            self._stop_recording()
        event.accept()


class LanguageComboBox(QComboBox):
    """Clickable glass combo box containing all ~133 Google Translate languages."""

    language_changed = pyqtSignal(str)

    def __init__(self, parent=None, default_code: str = "en", compact: bool = False):
        super().__init__(parent)
        self._selected_code: str = default_code if default_code in GOOGLE_TRANSLATE_LANGUAGES else "en"
        self._compact = compact
        self._suppress_emit = False
        self._theme: ThemeSpec = get_theme("violet")
        self._ui_style: str = "glass"

        self.setEditable(False)
        self.setMaxVisibleItems(18)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(8)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

        for code, label in GOOGLE_TRANSLATE_LANGUAGES.items():
            self.addItem(label, code)

        # Keep the dropdown popup comfortably wide even when the closed button is compact
        if self.view() is not None:
            self.view().setMinimumWidth(260)

        self.set_selected_code(self._selected_code, emit=False)
        self.activated.connect(self._on_index_activated)
        self.apply_theme(self._theme)

    def sizeHint(self) -> QSize:
        w = 148 if self._compact else 210
        h = 26 if self._compact else 30
        return QSize(w, h)

    def minimumSizeHint(self) -> QSize:
        w = max(self.minimumWidth(), 148 if self._compact else 210)
        h = 26 if self._compact else 30
        return QSize(w, h)

    def selected_code(self) -> str:
        return self._selected_code

    def set_selected_code(self, code: str, emit: bool = False) -> None:
        target = code if code in GOOGLE_TRANSLATE_LANGUAGES else "en"
        self._selected_code = target
        idx = self.findData(target)
        self._suppress_emit = True
        try:
            if idx >= 0:
                self.setCurrentIndex(idx)
        finally:
            self._suppress_emit = False
        if emit:
            self.language_changed.emit(self._selected_code)

    def _on_index_activated(self, index: int) -> None:
        code = self.itemData(index)
        if code and code in GOOGLE_TRANSLATE_LANGUAGES:
            changed = str(code) != self._selected_code
            self._selected_code = str(code)
            if changed and not self._suppress_emit:
                self.language_changed.emit(self._selected_code)

    def is_popup_open(self) -> bool:
        try:
            return bool(self.view() is not None and self.view().isVisible())
        except Exception:
            return False

    def set_ui_style(self, style_id: str) -> None:
        base_sid = get_base_style_id(style_id)
        if self._ui_style != base_sid:
            self._ui_style = base_sid
            self.apply_theme(self._theme)

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        t = theme
        pal = resolve_style_palette(self._ui_style, t)
        if self._ui_style == "glass":
            accent_hex = t.swatch if not t.is_light else "#4f46e5"
            popup_bg = "#f8fafc" if t.is_light else f"rgb({t.bg_top[0]}, {t.bg_top[1]}, {t.bg_top[2]})"
            radius = "8px" if self._compact else "9px"
            arrow_color = "#334155" if t.is_light else "#e2e8f0"
            bw = "1px"
            sel_fg = "#ffffff"
        else:
            accent_hex = pal.accent
            popup_bg = pal.surface_bg
            radius = "5px" if self._ui_style == "obsidian" else "7px"
            arrow_color = pal.text_primary
            bw = "1.5px" if self._ui_style == "tactile" else "1px"
            sel_fg = pal.text_on_accent
        pad = "2px 22px 2px 8px" if self._compact else "4px 24px 4px 10px"
        fs = "10px" if self._compact else "11px"
        self.setStyleSheet(
            f"""
            QComboBox {{
                background-color: {pal.input_bg};
                border: {bw} solid {pal.input_border};
                border-radius: {radius};
                padding: {pad};
                color: {pal.text_primary};
                font-family: "Segoe UI Variable", "Segoe UI";
                font-size: {fs};
                font-weight: 600;
            }}
            QComboBox:hover {{
                background-color: {pal.input_focus_bg};
                border: {bw} solid {pal.input_focus_border};
            }}
            QComboBox::drop-down {{
                subcontrol-origin: padding;
                subcontrol-position: top right;
                width: 20px;
                border: none;
            }}
            QComboBox::down-arrow {{
                width: 0px;
                height: 0px;
                border-left: 4px solid transparent;
                border-right: 4px solid transparent;
                border-top: 5px solid {arrow_color};
                margin-right: 6px;
            }}
            QComboBox QAbstractItemView {{
                background-color: {popup_bg};
                color: {pal.text_primary};
                selection-background-color: {accent_hex};
                selection-color: {sel_fg};
                border: {bw} solid {pal.input_border};
                font-size: 11px;
                padding: 4px;
                outline: 0;
            }}
            """
        )


class SettingsDialog(QDialog):
    """Dark Liquid Glass settings window staying on top of the launcher overlay."""

    style_picker_requested = pyqtSignal()

    def __init__(
        self,
        settings: AuraSettings,
        autostart_enabled: bool,
        parent=None,
        theme: Optional[ThemeSpec] = None,
        ui_style: str = "glass",
    ):
        super().__init__(parent)
        self._settings = settings
        self._theme: ThemeSpec = theme or get_theme(settings.theme)
        self._raw_style_id: str = ui_style or settings.ui_style
        self._ui_style: str = get_base_style_id(self._raw_style_id)
        self.setWindowTitle(tr("settings.title"))
        self.setFixedWidth(490)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        container = QWidget(self)
        container.setObjectName("settingsContainer")
        outer.addWidget(container)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)

        title = QLabel(tr("settings.title"))
        title.setObjectName("settingsTitle")
        layout.addWidget(title)

        # --- General ---
        sec_general = QLabel(tr("settings.sec_general"))
        sec_general.setObjectName("sectionTitle")
        layout.addWidget(sec_general)

        ui_lang_row = QHBoxLayout()
        ui_lang_row.addWidget(QLabel(tr("settings.ui_lang")))
        ui_lang_row.addStretch()
        self.ui_lang_combo = QComboBox()
        self.ui_lang_combo.setMinimumWidth(190)
        for code, label in SUPPORTED_UI_LANGUAGES.items():
            self.ui_lang_combo.addItem(label, code)
            if code == settings.ui_language:
                self.ui_lang_combo.setCurrentIndex(self.ui_lang_combo.count() - 1)
        ui_lang_row.addWidget(self.ui_lang_combo)
        layout.addLayout(ui_lang_row)

        tab_row = QHBoxLayout()
        tab_row.addWidget(QLabel(tr("settings.default_tab")))
        tab_row.addStretch()
        self.tab_combo = QComboBox()
        self.tab_combo.setMinimumWidth(190)
        tabs = [
            (tr("settings.tab_fav_auto"), "favorites"),
            (tr("tab.all"), "all"),
            (tr("tab.games"), "games"),
            (tr("tab.apps"), "apps"),
            (tr("tab.files"), "files"),
        ]
        for label, key in tabs:
            self.tab_combo.addItem(label, key)
            if key == settings.default_tab:
                self.tab_combo.setCurrentIndex(self.tab_combo.count() - 1)
        tab_row.addWidget(self.tab_combo)
        layout.addLayout(tab_row)

        self.autostart_cb = GlassCheckBox(tr("settings.autostart"), self._theme, ui_style=self._ui_style)
        self.autostart_cb.setChecked(autostart_enabled)
        layout.addWidget(self.autostart_cb)

        self.focus_hide_cb = GlassCheckBox(tr("settings.focus_hide"), self._theme, ui_style=self._ui_style)
        self.focus_hide_cb.setChecked(settings.close_on_focus_loss)
        layout.addWidget(self.focus_hide_cb)

        self.tray_notif_cb = GlassCheckBox(tr("settings.tray_notif"), self._theme, ui_style=self._ui_style)
        self.tray_notif_cb.setChecked(settings.show_tray_notifications)
        layout.addWidget(self.tray_notif_cb)

        # --- Appearance ---
        sec_view = QLabel(tr("settings.sec_appearance"))
        sec_view.setObjectName("sectionTitle")
        layout.addWidget(sec_view)

        style_row = QHBoxLayout()
        style_row.addWidget(QLabel(tr("settings.launcher_style")))
        style_row.addStretch()
        self._style_name_lbl = QLabel(get_style_display_name(self._raw_style_id))
        self._style_name_lbl.setObjectName("styleValueBadge")
        style_row.addWidget(self._style_name_lbl)
        self.btn_choose_style = GlassButton(tr("settings.customize_studio"), radius=10, font_size=9, bold=True, pad_x=12, pad_y=5)
        self.btn_choose_style.set_ui_style(self._ui_style)
        self.btn_choose_style.clicked.connect(self._request_style_picker)
        style_row.addWidget(self.btn_choose_style)
        layout.addLayout(style_row)

        opacity_row = QHBoxLayout()
        opacity_row.addWidget(QLabel(tr("settings.glass_opacity")))
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(20, 100)
        self.opacity_slider.setValue(settings.glass_opacity)
        self.opacity_val_lbl = QLabel(f"{settings.glass_opacity}%")
        self.opacity_val_lbl.setMinimumWidth(38)
        self.opacity_val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.opacity_slider.valueChanged.connect(lambda v: self.opacity_val_lbl.setText(f"{v}%"))
        opacity_row.addWidget(self.opacity_slider, 1)
        opacity_row.addWidget(self.opacity_val_lbl)
        layout.addLayout(opacity_row)

        # --- Translator & Clipboard ---
        sec_tools = QLabel(tr("settings.sec_tools"))
        sec_tools.setObjectName("sectionTitle")
        layout.addWidget(sec_tools)

        lang_row = QHBoxLayout()
        lang_row.addWidget(QLabel(tr("settings.translate_lang")))
        lang_row.addStretch()
        self.lang_combo = LanguageComboBox(self, default_code=settings.translate_target_lang, compact=False)
        self.lang_combo.setMinimumWidth(220)
        self.lang_combo.set_ui_style(self._ui_style)
        self.lang_combo.apply_theme(self._theme)
        lang_row.addWidget(self.lang_combo)
        layout.addLayout(lang_row)

        clip_row = QHBoxLayout()
        clip_row.addWidget(QLabel(tr("settings.clipboard_max")))
        clip_row.addStretch()
        self.clip_spin = QSpinBox()
        self.clip_spin.setRange(5, 50)
        self.clip_spin.setValue(settings.clipboard_max_items)
        self.clip_spin.setMinimumWidth(84)
        clip_row.addWidget(self.clip_spin)
        layout.addLayout(clip_row)

        # --- AI Assistant (Google Gemini) ---
        sec_ai = QLabel(tr("settings.sec_ai"))
        sec_ai.setObjectName("sectionTitle")
        layout.addWidget(sec_ai)

        self.ai_enabled_cb = GlassCheckBox(tr("settings.ai_enabled"), self._theme, ui_style=self._ui_style)
        self.ai_enabled_cb.setChecked(settings.ai_enabled)
        layout.addWidget(self.ai_enabled_cb)

        ai_model_row = QHBoxLayout()
        ai_model_row.addWidget(QLabel(tr("settings.ai_model")))
        ai_model_row.addStretch()
        self.ai_model_combo = QComboBox()
        self.ai_model_combo.setMinimumWidth(250)
        for model_id, label in get_gemini_models_localized().items():
            self.ai_model_combo.addItem(label, model_id)
            if model_id == settings.ai_model:
                self.ai_model_combo.setCurrentIndex(self.ai_model_combo.count() - 1)
        ai_model_row.addWidget(self.ai_model_combo)
        layout.addLayout(ai_model_row)

        key_row = QHBoxLayout()
        key_row.setSpacing(6)
        self.ai_key_edit = QLineEdit(settings.ai_api_key)
        self.ai_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.ai_key_edit.setPlaceholderText(tr("settings.ai_key_ph"))
        key_row.addWidget(self.ai_key_edit, 1)

        self.btn_toggle_key = GlassButton("👁", radius=9, font_size=10, pad_x=8, pad_y=5)
        self.btn_toggle_key.setCheckable(True)
        self.btn_toggle_key.setToolTip(tr("settings.ai_key_toggle_tt"))
        self.btn_toggle_key.toggled.connect(self._toggle_api_key_vis)
        key_row.addWidget(self.btn_toggle_key)

        btn_get_key = GlassButton(tr("settings.ai_get_key"), radius=9, font_size=9, pad_x=10, pad_y=6)
        btn_get_key.setToolTip(tr("settings.ai_get_key_tt"))
        btn_get_key.clicked.connect(lambda: webbrowser.open("https://aistudio.google.com/apikey"))
        key_row.addWidget(btn_get_key)
        layout.addLayout(key_row)

        # --- Hotkeys (customizable) ---
        sec_hk = QLabel(tr("settings.sec_hotkeys"))
        sec_hk.setObjectName("sectionTitle")
        layout.addWidget(sec_hk)

        self.hk_toggle_btn = HotkeyRecorderButton(settings.hotkey_toggle, self._theme, self, ui_style=self._ui_style)
        self.hk_translate_btn = HotkeyRecorderButton(settings.hotkey_translate, self._theme, self, ui_style=self._ui_style)
        self.hk_live_btn = HotkeyRecorderButton(settings.hotkey_live_translate, self._theme, self, ui_style=self._ui_style)
        self.hk_clipboard_btn = HotkeyRecorderButton(settings.hotkey_clipboard, self._theme, self, ui_style=self._ui_style)

        hk_row1 = QHBoxLayout()
        hk_row1.setSpacing(8)
        hk_row1.addWidget(QLabel(tr("settings.hk_launcher")))
        hk_row1.addWidget(self.hk_toggle_btn)
        hk_row1.addSpacing(8)
        hk_row1.addWidget(QLabel(tr("settings.hk_clipboard")))
        hk_row1.addWidget(self.hk_clipboard_btn)
        layout.addLayout(hk_row1)

        hk_row2 = QHBoxLayout()
        hk_row2.setSpacing(8)
        hk_row2.addWidget(QLabel(tr("settings.hk_translate")))
        hk_row2.addWidget(self.hk_translate_btn)
        hk_row2.addSpacing(8)
        hk_row2.addWidget(QLabel(tr("settings.hk_live")))
        hk_row2.addWidget(self.hk_live_btn)
        layout.addLayout(hk_row2)

        btn_row = QHBoxLayout()
        btn_open_data = GlassButton(tr("settings.data_folder"), radius=11, font_size=9, pad_x=12, pad_y=7)
        btn_open_data.clicked.connect(self._open_data_folder)
        btn_row.addWidget(btn_open_data)
        btn_row.addStretch()

        btn_cancel = GlassButton(tr("settings.cancel"), radius=12, font_size=10, pad_x=16, pad_y=8)
        btn_cancel.clicked.connect(self.reject)
        btn_save = GlassButton(
            tr("settings.save"),
            accent=QColor("#6366f1"),
            radius=12,
            font_size=10,
            bold=True,
            pad_x=20,
            pad_y=8,
        )
        btn_save.clicked.connect(self.accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

        t = self._theme
        pal = resolve_style_palette(self._ui_style, t)
        if self._ui_style == "glass":
            bg_r, bg_g, bg_b = t.bg_top
            bg_a = 246 if t.is_light else 242
            bg_css = f"rgba({bg_r}, {bg_g}, {bg_b}, {bg_a})"
            border_css = t.accent
            dlg_r = 22
            sec_col = t.accent
            accent_hex = t.swatch if not t.is_light else "#4f46e5"
            popup_bg = "#f8fafc" if t.is_light else f"rgb({bg_r}, {bg_g}, {bg_b})"
            groove_bg = "rgba(15, 23, 42, 0.16)" if t.is_light else "rgba(255, 255, 255, 0.18)"
            border_w = "1px"
            inp_r = 10
        else:
            bg_css = pal.header_bg if self._ui_style == "tactile" else pal.window_bg
            border_css = pal.border
            dlg_r = 12 if self._ui_style == "tactile" else 8
            sec_col = pal.accent
            accent_hex = pal.accent
            popup_bg = pal.surface_bg
            groove_bg = pal.recessed_bg if self._ui_style == "tactile" else pal.divider
            border_w = "2px" if self._ui_style == "tactile" else "1px"
            inp_r = 6 if self._ui_style == "obsidian" else 8

        text_pri = pal.text_primary
        text_mut = pal.text_muted
        inp_bg = pal.input_bg
        inp_focus = pal.input_focus_bg
        inp_bd = pal.input_border
        inp_focus_bd = pal.input_focus_border
        is_light_ui = pal.is_light

        for b in (btn_open_data, btn_cancel, self.btn_toggle_key, btn_get_key, self.btn_choose_style):
            b.apply_theme(t)
            b.set_light_mode(is_light_ui)
            b.set_ui_style(self._ui_style)
        btn_save.apply_theme(t)
        btn_save.set_ui_style(self._ui_style)
        btn_save.set_accent(QColor(accent_hex))

        self.setStyleSheet(
            f"""
            #settingsContainer {{
                background-color: {bg_css};
                border: {border_w} solid {border_css};
                border-radius: {dlg_r}px;
            }}
            QLabel {{
                color: {text_mut};
                font-family: "Segoe UI Variable", "Segoe UI";
                font-size: 12px;
            }}
            #settingsTitle {{
                color: {text_pri};
                font-size: 18px;
                font-weight: 600;
                margin-bottom: 2px;
            }}
            #sectionTitle {{
                color: {sec_col};
                font-size: 11px;
                font-weight: 600;
                margin-top: 4px;
            }}
            #styleValueBadge {{
                color: {text_pri};
                font-size: 11px;
                font-weight: 600;
                padding: 2px 8px;
                border-radius: 6px;
                background: {inp_bg};
                border: 1px solid {inp_bd};
            }}
            #hotkeyHint {{
                color: {text_mut};
                font-size: 10px;
                margin-top: 4px;
            }}
            QLineEdit, QComboBox, QSpinBox {{
                background-color: {inp_bg};
                border: 1px solid {inp_bd};
                border-radius: {inp_r}px;
                padding: 5px 10px;
                color: {text_pri};
                font-size: 12px;
            }}
            QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
                border: 1px solid {inp_focus_bd};
                background-color: {inp_focus};
            }}
            QComboBox QAbstractItemView {{
                background-color: {popup_bg};
                color: {text_pri};
                selection-background-color: {accent_hex};
                selection-color: {pal.text_on_accent};
                border: 1px solid {inp_bd};
            }}
            QSlider::groove:horizontal {{
                height: 5px;
                background: {groove_bg};
                border-radius: 3px;
            }}
            QSlider::sub-page:horizontal {{
                background: {accent_hex};
                border-radius: 3px;
            }}
            QSlider::handle:horizontal {{
                width: 14px;
                height: 14px;
                margin: -5px 0;
                border-radius: 7px;
                background: {text_pri};
                border: 1px solid {accent_hex};
            }}
            """
        )

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(200)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        parent = self.parentWidget()
        if parent is not None and parent.isVisible():
            pg = parent.frameGeometry()
            x = pg.x() + (pg.width() - self.width()) // 2
            y = pg.y() + (pg.height() - self.height()) // 2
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

    def _toggle_api_key_vis(self, checked: bool) -> None:
        self.ai_key_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        )

    def _request_style_picker(self) -> None:
        self.reject()
        self.style_picker_requested.emit()

    def _open_data_folder(self) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(DATA_DIR))
        except Exception:
            pass

    def get_values(self) -> tuple[AuraSettings, bool]:
        cust = dict(self._settings.customization or {})
        cust["window_opacity"] = self.opacity_slider.value()
        kwargs = dict(
            ui_language=self.ui_lang_combo.currentData() or "en",
            default_tab=self.tab_combo.currentData(),
            close_on_focus_loss=self.focus_hide_cb.isChecked(),
            show_tray_notifications=self.tray_notif_cb.isChecked(),
            glass_opacity=self.opacity_slider.value(),
            translate_target_lang=self.lang_combo.selected_code(),
            clipboard_max_items=self.clip_spin.value(),
            ai_enabled=self.ai_enabled_cb.isChecked(),
            ai_api_key=self.ai_key_edit.text().strip(),
            ai_model=self.ai_model_combo.currentData() or "gemini-3.5-flash-lite",
            theme=self._settings.theme,
            ui_style=self._settings.ui_style,
            hotkey_toggle=self.hk_toggle_btn.hotkey(),
            hotkey_translate=self.hk_translate_btn.hotkey(),
            hotkey_live_translate=self.hk_live_btn.hotkey(),
            hotkey_clipboard=self.hk_clipboard_btn.hotkey(),
            customization=cust,
            custom_styles=list(self._settings.custom_styles or []),
            custom_themes=list(self._settings.custom_themes or []),
        )
        new_settings = AuraSettings(**kwargs)
        return new_settings, self.autostart_cb.isChecked()


class _ThemeRowButton(QPushButton):
    """Single clickable theme row with dual-tone color swatch and active checkmark."""

    def __init__(self, spec: ThemeSpec, active: bool = False, light_panel: bool = False, parent=None):
        super().__init__(parent)
        self.spec = spec
        self._active = active
        self._light_panel = light_panel
        self._hovered = False
        self.setFixedHeight(32)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFlat(True)

    def set_active(self, active: bool) -> None:
        if self._active != active:
            self._active = active
            self.update()

    def set_light_panel(self, light: bool) -> None:
        if self._light_panel != light:
            self._light_panel = light
            self.update()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)

        if self._active:
            bg = QColor(79, 70, 229, 42) if self._light_panel else QColor(255, 255, 255, 34)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(rect, 9, 9)
        elif self._hovered:
            bg = QColor(15, 23, 42, 18) if self._light_panel else QColor(255, 255, 255, 22)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(rect, 9, 9)

        # Dual-tone circular swatch
        swatch_rect = QRectF(10, (self.height() - 16) / 2, 16, 16)
        grad = QLinearGradient(swatch_rect.topLeft(), swatch_rect.bottomRight())
        grad.setColorAt(0.0, QColor(self.spec.swatch))
        grad.setColorAt(1.0, QColor(self.spec.swatch2))
        p.setPen(QPen(QColor(15, 23, 42, 70) if self.spec.is_light else QColor(255, 255, 255, 110), 1.1))
        p.setBrush(QBrush(grad))
        p.drawEllipse(swatch_rect)

        # Theme name
        p.setFont(make_ui_font(10, demibold=self._active))
        p.setPen(QColor(15, 23, 42, 240) if self._light_panel else QColor(248, 250, 252, 240))
        p.drawText(
            QRectF(34, 0, self.width() - 56, self.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            get_theme_display_name(self.spec.id),
        )

        # Active checkmark
        if self._active:
            p.setFont(make_ui_font(10, bold=True))
            p.setPen(QColor(self.spec.accent if not self._light_panel else "#4f46e5"))
            p.drawText(
                QRectF(self.width() - 26, 0, 18, self.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignCenter,
                "✓",
            )


class ThemeDropdownPanel(QWidget):
    """Animated unfolding glass dropdown list of all AURA themes + custom themes."""

    theme_selected = pyqtSignal(str)
    customize_requested = pyqtSignal()
    closed = pyqtSignal()

    PANEL_W = 228

    def __init__(self, active_theme_id: str = "violet", parent=None):
        super().__init__(parent)
        self._active_theme_id = active_theme_id
        self._theme: ThemeSpec = get_theme(active_theme_id)
        self._light_panel = self._theme.is_light
        self._ui_style = "glass"
        self._is_open = False
        self._rows: List[_ThemeRowButton] = []
        self._seps: List[QWidget] = []

        self.setFixedWidth(self.PANEL_W)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(8, 8, 8, 8)
        self._layout.setSpacing(4)

        self._scroll = QScrollArea(self)
        self._scroll.setObjectName("themeScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("#themeScroll { background: transparent; border: none; }")
        self._list_host = QWidget()
        self._list_host.setObjectName("themeListHost")
        self._list_host.setStyleSheet("#themeListHost { background: transparent; }")
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(3)
        self._scroll.setWidget(self._list_host)
        self._layout.addWidget(self._scroll)

        self._btn_customize = GlassButton(
            tr("theme.customize_btn"),
            radius=9,
            font_size=9,
            bold=True,
            pad_x=8,
            pad_y=6,
            parent=self,
        )
        self._btn_customize.clicked.connect(self._on_customize_clicked)
        self._layout.addWidget(self._btn_customize)

        self.rebuild_themes()
        self.setFixedHeight(0)
        self.hide()

        self._fx = QGraphicsOpacityEffect(self)
        self._fx.setOpacity(0.0)
        self.setGraphicsEffect(self._fx)

        self._anim_h = QPropertyAnimation(self, b"maximumHeight", self)
        self._anim_h.setDuration(220)
        self._anim_h.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim_h.valueChanged.connect(lambda v: self.setFixedHeight(int(v)))

        self._anim_op = QPropertyAnimation(self._fx, b"opacity", self)
        self._anim_op.setDuration(180)
        self._anim_op.setEasingCurve(QEasingCurve.Type.OutCubic)

    def is_open(self) -> bool:
        return self._is_open

    def _on_customize_clicked(self) -> None:
        self.fold()
        self.customize_requested.emit()

    def rebuild_themes(self) -> None:
        while self._list_layout.count():
            item = self._list_layout.takeAt(0)
            w = item.widget() if item else None
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._rows.clear()
        self._seps.clear()

        all_themes = get_all_themes()
        builtin_count = len(THEMES_LIST)
        for idx, spec in enumerate(all_themes):
            if idx == 3 or (idx == builtin_count and len(all_themes) > builtin_count):
                sep = QWidget(self._list_host)
                sep.setFixedHeight(1)
                sep.setStyleSheet("background: rgba(255, 255, 255, 0.14); margin: 3px 6px;")
                self._seps.append(sep)
                self._list_layout.addWidget(sep)
            row = _ThemeRowButton(spec, active=(spec.id == self._active_theme_id), parent=self._list_host)
            row.clicked.connect(lambda _c=False, tid=spec.id: self._pick(tid))
            self._rows.append(row)
            self._list_layout.addWidget(row)

        list_h = min(372, len(all_themes) * 35 + len(self._seps) * 7 + 4)
        self._scroll.setFixedHeight(list_h)
        self._full_h = 16 + list_h + 4 + 34
        self._sync_panel_rows()

    def apply_language(self) -> None:
        self._btn_customize.setText(tr("theme.customize_btn"))
        for row in self._rows:
            row.update()
        self.update()

    def set_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self._sync_panel_rows()

    def _sync_panel_rows(self) -> None:
        pal = resolve_style_palette(self._ui_style, self._theme)
        eff_light = pal.is_light
        sep_css = (
            f"background: {pal.divider}; margin: 3px 6px;"
            if self._ui_style != "glass"
            else (
                "background: rgba(15, 23, 42, 0.14); margin: 3px 6px;"
                if eff_light
                else "background: rgba(255, 255, 255, 0.14); margin: 3px 6px;"
            )
        )
        for sep in self._seps:
            sep.setStyleSheet(sep_css)
        for row in self._rows:
            row.set_active(row.spec.id == self._active_theme_id)
            row.set_light_panel(eff_light)
        self._btn_customize.apply_theme(self._theme)
        self._btn_customize.set_ui_style(self._ui_style)
        self._btn_customize.set_light_mode(eff_light)
        self.update()

    def set_theme_state(self, active_theme_id: str) -> None:
        self._active_theme_id = active_theme_id
        spec = get_theme(active_theme_id)
        self._theme = spec
        self._light_panel = spec.is_light
        self._sync_panel_rows()

    def unfold(self, pos: QPoint) -> None:
        self._is_open = True
        self.move(pos)
        try:
            self._anim_h.finished.disconnect()
        except Exception:
            pass
        self.show()
        self.raise_()
        self._anim_h.stop()
        self._anim_h.setStartValue(self.height())
        self._anim_h.setEndValue(self._full_h)
        self._anim_h.start()

        self._anim_op.stop()
        self._anim_op.setStartValue(self._fx.opacity())
        self._anim_op.setEndValue(1.0)
        self._anim_op.start()

    def fold(self) -> None:
        if not self._is_open and not self.isVisible():
            return
        self._is_open = False
        try:
            self._anim_h.finished.disconnect()
        except Exception:
            pass
        self._anim_h.stop()
        self._anim_h.setStartValue(self.height())
        self._anim_h.setEndValue(0)
        self._anim_h.finished.connect(self._on_folded)
        self._anim_h.start()

        self._anim_op.stop()
        self._anim_op.setStartValue(self._fx.opacity())
        self._anim_op.setEndValue(0.0)
        self._anim_op.start()

    def _on_folded(self) -> None:
        if not self._is_open:
            self.hide()
            self.closed.emit()

    def _pick(self, theme_id: str) -> None:
        self.set_theme_state(theme_id)
        self.theme_selected.emit(theme_id)
        self.fold()

    def paintEvent(self, event) -> None:
        if self.height() <= 2:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        if self._ui_style == "obsidian":
            pal = resolve_style_palette("obsidian", self._theme)
            p.setPen(QPen(parse_qcolor(pal.border), 1.0))
            p.setBrush(parse_qcolor(pal.surface_bg))
            p.drawRoundedRect(rect, 7, 7)
        elif self._ui_style == "tactile":
            pal = resolve_style_palette("tactile", self._theme)
            p.setPen(QPen(parse_qcolor(pal.border), 1.5))
            p.setBrush(parse_qcolor(pal.surface_bg))
            p.drawRoundedRect(rect, 10, 10)
        elif self._light_panel:
            p.setPen(QPen(QColor(15, 23, 42, 46), 1.2))
            p.setBrush(QColor(246, 249, 254, 245))
            p.drawRoundedRect(rect, 15, 15)
        else:
            p.setPen(QPen(QColor(255, 255, 255, 62), 1.2))
            p.setBrush(QColor(18, 22, 36, 244))
            p.drawRoundedRect(rect, 15, 15)


class DropOverlayWidget(QWidget):
    """Smooth 144 FPS glass drag-and-drop overlay rendered on top of the launcher."""

    def __init__(self, parent=None, theme: Optional[ThemeSpec] = None):
        super().__init__(parent)
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._ui_style: str = "glass"
        self._progress = 0.0
        self._target = 0.0
        self._subtitle = ""
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.hide()

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        if self.isVisible():
            self.update()

    def set_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        if self.isVisible():
            self.update()

    @staticmethod
    def _format_paths(paths: List[str]) -> str:
        if not paths:
            return tr("drop.default_sub")
        if len(paths) == 1:
            return Path(paths[0]).name
        return format_file_count(len(paths))

    def set_active(self, active: bool, paths: Optional[List[str]] = None) -> None:
        if active:
            self._subtitle = self._format_paths(paths or [])
            self._target = 1.0
            if self.parentWidget():
                self.setGeometry(self.parentWidget().rect())
            self.show()
            self.raise_()
        else:
            self._target = 0.0
        CLOCK_144.add(self._step)

    def _step(self, dt: float) -> bool:
        speed = 18.0 if self._target > 0.5 else 22.0
        self._progress = _damp(self._progress, self._target, speed, dt)
        if abs(self._progress - self._target) < 0.008:
            self._progress = self._target
            self.update()
            if self._progress <= 0.01:
                self.hide()
            return False
        self.update()
        return True

    def paintEvent(self, event) -> None:
        if self._progress <= 0.005:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        t = self._theme
        a = self._progress
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)

        clip = QPainterPath()
        clip.addRoundedRect(rect, 16, 16)
        p.setClipPath(clip)

        # Frosted backdrop tint
        if self._ui_style in ("obsidian", "tactile"):
            pal = resolve_style_palette(self._ui_style, t)
            bg_c = parse_qcolor(pal.window_bg)
            bg_c.setAlpha(int(232 * a))
            p.fillRect(rect, bg_c)
            accent_c = parse_qcolor(pal.accent)
        elif t.is_light:
            p.fillRect(rect, QColor(240, 245, 255, int(195 * a)))
            accent_c = QColor(t.accent)
        else:
            p.fillRect(rect, QColor(*t.bg_bot, int(195 * a)))
            p.fillRect(rect, QColor(*t.blob1, int(36 * a)))
            accent_c = QColor(t.accent)

        # Animated inset dashed border
        inset = 14.0 + (1.0 - a) * 14.0
        accent_c.setAlpha(int(215 * a))
        dash_pen = QPen(accent_c, 2.0, Qt.PenStyle.DashLine)
        dash_pen.setDashPattern([7, 6])
        p.setPen(dash_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset), 14, 14)

        # Centered glass drop card with subtle scale
        scale = 0.93 + 0.07 * a
        cw, ch = 340.0 * scale, 138.0 * scale
        cx = (self.width() - cw) / 2.0
        cy = (self.height() - ch) / 2.0
        card_rect = QRectF(cx, cy, cw, ch)

        if self._ui_style in ("obsidian", "tactile"):
            pal = resolve_style_palette(self._ui_style, t)
            card_bg = parse_qcolor(pal.surface_bg)
            card_bg.setAlpha(int(250 * a))
            card_border = parse_qcolor(pal.accent if self._ui_style == "obsidian" else pal.border)
            card_border.setAlpha(int((200 if self._ui_style == "obsidian" else 255) * a))
            title_c = parse_qcolor(pal.text_primary)
            title_c.setAlpha(int(250 * a))
            sub_c = parse_qcolor(pal.text_muted)
            sub_c.setAlpha(int(235 * a))
        elif t.is_light:
            card_bg = QColor(255, 255, 255, int(238 * a))
            card_border = QColor(79, 70, 229, int(130 * a))
            title_c = QColor(15, 23, 42, int(245 * a))
            sub_c = QColor(71, 85, 105, int(220 * a))
        else:
            card_bg = QColor(*t.bg_top, int(235 * a))
            card_border = QColor(t.accent)
            card_border.setAlpha(int(165 * a))
            title_c = QColor(255, 255, 255, int(248 * a))
            sub_c = QColor(226, 232, 240, int(205 * a))

        p.setPen(QPen(card_border, 1.4))
        p.setBrush(card_bg)
        p.drawRoundedRect(card_rect, 20, 20)

        # Minimalist vector drop icon (arrow into tray)
        icon_cx = card_rect.center().x()
        icon_cy = card_rect.top() + 42.0 * scale
        icon_pen = QPen(accent_c, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(icon_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        # Vertical arrow stem + head
        p.drawLine(QPointF(icon_cx, icon_cy - 13 * scale), QPointF(icon_cx, icon_cy + 5 * scale))
        arrow = QPainterPath()
        arrow.moveTo(icon_cx - 6.5 * scale, icon_cy - 1.5 * scale)
        arrow.lineTo(icon_cx, icon_cy + 5.5 * scale)
        arrow.lineTo(icon_cx + 6.5 * scale, icon_cy - 1.5 * scale)
        p.drawPath(arrow)

        # Tray base
        tray = QPainterPath()
        tray.moveTo(icon_cx - 12 * scale, icon_cy + 7 * scale)
        tray.lineTo(icon_cx - 12 * scale, icon_cy + 12 * scale)
        tray.lineTo(icon_cx + 12 * scale, icon_cy + 12 * scale)
        tray.lineTo(icon_cx + 12 * scale, icon_cy + 7 * scale)
        p.drawPath(tray)

        # Title
        title_font = QFont("Segoe UI Variable", 12, QFont.Weight.DemiBold)
        p.setFont(title_font)
        p.setPen(title_c)
        p.drawText(
            QRectF(card_rect.left() + 18, card_rect.top() + 68 * scale, cw - 36, 24 * scale),
            Qt.AlignmentFlag.AlignCenter,
            tr("drop.title"),
        )

        # Subtitle (filename or count)
        sub_font = QFont("Segoe UI Variable", 9)
        p.setFont(sub_font)
        p.setPen(sub_c)
        fm = QFontMetrics(sub_font)
        elided_sub = fm.elidedText(self._subtitle, Qt.TextElideMode.ElideMiddle, int(cw - 44))
        p.drawText(
            QRectF(card_rect.left() + 20, card_rect.top() + 94 * scale, cw - 40, 22 * scale),
            Qt.AlignmentFlag.AlignCenter,
            elided_sub,
        )


class StartupToastWindow(QWidget):
    """Custom AURA dark-glass notification popup shown in the bottom-right corner on startup."""

    def __init__(self, text: Optional[str] = None, duration_ms: int = 3200, parent=None):
        super().__init__(parent)
        self._text = text if text is not None else tr("startup.ready")
        self._duration_ms = duration_ms
        self._theme: ThemeSpec = get_theme("violet")
        self._ui_style: str = "glass"
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedHeight(50)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 10, 20, 10)
        layout.setSpacing(12)

        self._icon_lbl = AuraLogoWidget(size=15, theme=self._theme, glow=False, parent=self)
        layout.addWidget(self._icon_lbl)

        self._text_lbl = QLabel(self._text)
        layout.addWidget(self._text_lbl)
        self.apply_theme(self._theme)
        self.adjustSize()

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(240)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)

    def apply_language(self) -> None:
        self._text = tr("startup.ready")
        self._text_lbl.setText(self._text)
        self.adjustSize()

    def apply_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self._icon_lbl.set_ui_style(style_id)
        self.apply_theme(self._theme)

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        pal = resolve_style_palette(self._ui_style, theme)
        self._icon_lbl.apply_theme(theme)
        self._text_lbl.setStyleSheet(
            f'color: {pal.text_primary}; font-family: "Segoe UI Variable", "Segoe UI"; font-size: 13px; font-weight: 600;'
        )
        self.update()

    def show_notification(self) -> None:
        self.adjustSize()
        screen = QApplication.primaryScreen()
        if screen:
            avail = screen.availableGeometry()
            x = avail.right() - self.width() - 18
            y = avail.bottom() - self.height() - 18
            self.move(x, y)

        self._hide_timer.stop()
        try:
            self._fade_anim.finished.disconnect()
        except Exception:
            pass
        self.setWindowOpacity(0.0)
        self.show()
        self.raise_()
        self._fade_anim.stop()
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.start()
        self._hide_timer.start(self._duration_ms)

    def _fade_out(self) -> None:
        self._fade_anim.stop()
        try:
            self._fade_anim.finished.disconnect()
        except Exception:
            pass
        self._fade_anim.setStartValue(self.windowOpacity())
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.finished.connect(self.hide)
        self._fade_anim.start()

    def mousePressEvent(self, event) -> None:
        self._hide_timer.stop()
        self._fade_out()

    def paintEvent(self, event) -> None:
        t = self._theme
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        if self._ui_style == "obsidian":
            pal = resolve_style_palette("obsidian", t)
            p.setPen(QPen(parse_qcolor(pal.accent), 1.0))
            p.setBrush(parse_qcolor(pal.surface_bg))
            p.drawRoundedRect(rect, 6, 6)
        elif self._ui_style == "tactile":
            pal = resolve_style_palette("tactile", t)
            p.setPen(QPen(parse_qcolor(pal.border), 1.8))
            p.setBrush(parse_qcolor(pal.surface_bg))
            p.drawRoundedRect(rect, 8, 8)
        else:
            border_q = QColor(t.accent)
            p.setPen(QPen(QColor(border_q.red(), border_q.green(), border_q.blue(), 165), 1.3))
            p.setBrush(QColor(*t.bg_top, 244 if t.is_light else 236))
            p.drawRoundedRect(rect, 15, 15)


class ToastBanner(QLabel):
    """Floating iOS glass pill notification with smooth slide + fade animations."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._theme: ThemeSpec = get_theme("violet")
        self._ui_style: str = "glass"
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.apply_theme(self._theme)
        self._fx = QGraphicsOpacityEffect(self)
        self._fx.setOpacity(0.0)
        self.setGraphicsEffect(self._fx)

        self._fade_anim = QPropertyAnimation(self._fx, b"opacity", self)
        self._fade_anim.setDuration(220)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._pos_anim = QPropertyAnimation(self, b"pos", self)
        self._pos_anim.setDuration(240)
        self._pos_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)

    def set_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self.apply_theme(self._theme)

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        if self._ui_style == "obsidian":
            pal = resolve_style_palette("obsidian", theme)
            self.setStyleSheet(
                f"""
                QLabel {{
                    background-color: {pal.surface_bg};
                    color: {pal.text_primary};
                    border: 1px solid {pal.accent};
                    border-radius: 6px;
                    padding: 9px 20px;
                    font-family: "Segoe UI Variable", "Segoe UI";
                    font-size: 13px;
                    font-weight: 600;
                }}
                """
            )
            return
        if self._ui_style == "tactile":
            pal = resolve_style_palette("tactile", theme)
            self.setStyleSheet(
                f"""
                QLabel {{
                    background-color: {pal.accent};
                    color: {pal.text_on_accent};
                    border: 2px solid {pal.border};
                    border-radius: 8px;
                    padding: 9px 20px;
                    font-family: "Segoe UI Variable", "Segoe UI";
                    font-size: 13px;
                    font-weight: 700;
                }}
                """
            )
            return
        bg_r, bg_g, bg_b = theme.bg_top
        bg_a = 242 if theme.is_light else 230
        self.setStyleSheet(
            f"""
            QLabel {{
                background-color: rgba({bg_r}, {bg_g}, {bg_b}, {bg_a});
                color: {theme.text_primary};
                border: 1px solid {theme.accent};
                border-radius: 16px;
                padding: 10px 22px;
                font-family: "Segoe UI Variable", "Segoe UI";
                font-size: 13px;
                font-weight: 500;
            }}
            """
        )

    def show_message(self, text: str, duration_ms: int = 2400) -> None:
        self._timer.stop()
        self._fade_anim.stop()
        self._pos_anim.stop()
        try:
            self._fade_anim.finished.disconnect()
        except TypeError:
            pass

        self.setText(text)
        self.adjustSize()
        if self.parent():
            pw = self.parent().width()
            ph = self.parent().height()
            end_pos = QPoint((pw - self.width()) // 2, ph - self.height() - 26)
            start_pos = QPoint(end_pos.x(), end_pos.y() + 18)
            self.move(start_pos)
            self._pos_anim.setStartValue(start_pos)
            self._pos_anim.setEndValue(end_pos)
            self._pos_anim.start()

        self.show()
        self.raise_()
        self._fade_anim.setStartValue(self._fx.opacity())
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.start()
        self._timer.start(duration_ms)

    def _fade_out(self) -> None:
        self._fade_anim.stop()
        self._pos_anim.stop()
        start_pos = self.pos()
        end_pos = QPoint(start_pos.x(), start_pos.y() + 14)

        self._pos_anim.setStartValue(start_pos)
        self._pos_anim.setEndValue(end_pos)
        self._pos_anim.start()

        self._fade_anim.setStartValue(self._fx.opacity())
        self._fade_anim.setEndValue(0.0)
        self._fade_anim.finished.connect(self.hide)
        self._fade_anim.start()


class TaskbarSwooshOverlay(QWidget):
    """144 FPS smooth swoosh-into-taskbar-icon animation overlay (zero layout reflow)."""

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

        self._pixmap: Optional[QPixmap] = None
        self._start_rect = QRectF()
        self._end_rect = QRectF()
        self._t = 0.0
        self._duration = 0.24
        self._reverse = False
        self._on_done: Optional[Callable[[], None]] = None

    def play(
        self,
        pixmap: QPixmap,
        screen_geo: QRect,
        win_geo: QRect,
        anchor_x: int,
        reverse: bool = False,
        on_done: Optional[Callable[[], None]] = None,
    ) -> None:
        self._pixmap = pixmap
        self._reverse = reverse
        self._on_done = on_done
        self._t = 0.0
        self._duration = 0.24 if reverse else 0.22

        self.setGeometry(screen_geo)
        # Convert global window rect into screen-local coordinates
        local_win = QRectF(
            win_geo.x() - screen_geo.x(),
            win_geo.y() - screen_geo.y(),
            win_geo.width(),
            win_geo.height(),
        )
        # Small target icon rect right on the Windows taskbar
        tw, th = 72.0, 48.0
        local_ax = max(tw / 2, min(screen_geo.width() - tw / 2, float(anchor_x - screen_geo.x())))
        taskbar_rect = QRectF(
            local_ax - tw / 2,
            screen_geo.height() - th * 0.65,
            tw,
            th,
        )

        if reverse:
            self._start_rect = taskbar_rect
            self._end_rect = local_win
        else:
            self._start_rect = local_win
            self._end_rect = taskbar_rect

        self.show()
        self.raise_()
        self.update()
        CLOCK_144.add(self._step)

    def _step(self, dt: float) -> bool:
        self._t += dt / self._duration
        if self._t >= 1.0:
            self._t = 1.0
            self.hide()
            cb = self._on_done
            self._on_done = None
            if cb:
                cb()
            return False
        self.update()
        return True

    def paintEvent(self, event) -> None:
        if self._pixmap is None or self._pixmap.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        t = max(0.0, min(1.0, self._t))
        if self._reverse:
            # Smooth OutCubic bloom up from taskbar
            e = 1.0 - (1.0 - t) ** 3
            opacity = min(1.0, e * 1.15)
        else:
            # Smooth InOutCubic / accelerating swoosh down into taskbar icon
            e = t * t * (3.0 - 2.0 * t)
            opacity = max(0.0, 1.0 - (t ** 1.6))

        x = self._start_rect.x() + (self._end_rect.x() - self._start_rect.x()) * e
        y = self._start_rect.y() + (self._end_rect.y() - self._start_rect.y()) * e
        w = self._start_rect.width() + (self._end_rect.width() - self._start_rect.width()) * e
        h = self._start_rect.height() + (self._end_rect.height() - self._start_rect.height()) * e
        cur = QRectF(x, y, max(1.0, w), max(1.0, h))

        p.setOpacity(opacity)
        clip = QPainterPath()
        clip.addRoundedRect(cur, 14.0, 14.0)
        p.setClipPath(clip)
        p.drawPixmap(cur.toRect(), self._pixmap)


class SystemMiniWidget(QWidget):
    """Compact top-right system widget: live clock, RU/EN layout badge, and Power menu."""

    power_sleep_requested = pyqtSignal()
    power_restart_requested = pyqtSignal()
    power_shutdown_requested = pyqtSignal()
    menu_active = pyqtSignal(bool)

    def __init__(self, get_layout_fn: Callable[[], str], parent=None):
        super().__init__(parent)
        self._get_layout_fn = get_layout_fn
        self._theme: ThemeSpec = get_theme("violet")
        self._ui_style: str = "glass"

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 6, 4)
        layout.setSpacing(10)

        self.layout_lbl = QLabel("EN")
        self.layout_lbl.setObjectName("sysLayoutBadge")
        self.layout_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.layout_lbl.setFixedSize(32, 24)

        self.clock_lbl = QLabel(QTime.currentTime().toString("HH:mm"))
        self.clock_lbl.setObjectName("sysClock")

        self.power_btn = GlassButton("⏻", radius=11, danger=True, font_size=11, pad_x=0, pad_y=0)
        self.power_btn.setFixedSize(30, 30)
        self.power_btn.setToolTip(tr("sys.power_tt"))
        self.power_btn.clicked.connect(self._show_power_menu)

        layout.addWidget(self.layout_lbl)
        layout.addWidget(self.clock_lbl)
        layout.addWidget(self.power_btn)

        self.apply_theme(self._theme)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh_status)
        self._timer.start(800)
        self.refresh_status()

    def set_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self.power_btn.set_ui_style(style_id)
        self.apply_theme(self._theme)

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        t = theme
        cfg = get_active_customization()
        mono_css = get_ui_font_css(cfg, mono=(cfg.mono_meta or self._ui_style == "tactile"))
        pal = resolve_style_palette(self._ui_style, t)
        self.power_btn.apply_theme(t)
        self.power_btn.set_light_mode(pal.is_light)
        self.power_btn.set_ui_style(self._ui_style)
        if self._ui_style == "obsidian":
            self.setStyleSheet(
                f"""
                #sysLayoutBadge {{
                    background-color: {pal.recessed_bg};
                    border: 1px solid {pal.border};
                    border-radius: 4px;
                    color: {pal.text_primary};
                    font-family: {mono_css};
                    font-size: {scale_font_px(11, cfg)}px;
                    font-weight: 600;
                }}
                #sysClock {{
                    color: {pal.text_primary};
                    font-family: {mono_css};
                    font-size: {scale_font_px(13, cfg)}px;
                    font-weight: 600;
                }}
                """
            )
        elif self._ui_style == "tactile":
            self.setStyleSheet(
                f"""
                #sysLayoutBadge {{
                    background-color: {pal.accent};
                    border: 1px solid {pal.border};
                    border-radius: 4px;
                    color: {pal.text_on_accent};
                    font-family: {mono_css};
                    font-size: {scale_font_px(10, cfg)}px;
                    font-weight: 700;
                }}
                #sysClock {{
                    color: {pal.text_primary};
                    font-family: {mono_css};
                    font-size: {scale_font_px(13, cfg)}px;
                    font-weight: 700;
                }}
                """
            )
        else:
            self.setStyleSheet(
                f"""
                #sysLayoutBadge {{
                    background-color: {t.input_bg};
                    border: 1px solid {t.input_border};
                    border-radius: 7px;
                    color: {t.text_primary};
                    font-family: {mono_css};
                    font-size: {scale_font_px(11, cfg)}px;
                    font-weight: 600;
                }}
                #sysClock {{
                    color: {t.text_primary};
                    font-family: {mono_css};
                    font-size: {scale_font_px(14, cfg)}px;
                    font-weight: 600;
                }}
                """
            )
        self.update()

    def apply_customization(self, cfg: CustomizationConfig) -> None:
        self.clock_lbl.setVisible(bool(cfg.show_clock))
        self.layout_lbl.setVisible(bool(cfg.show_kb_layout))
        self.power_btn.setVisible(bool(cfg.show_power_btn))
        self.apply_theme(self._theme)

    def apply_language(self) -> None:
        self.power_btn.setToolTip(tr("sys.power_tt"))

    def refresh_status(self) -> None:
        self.clock_lbl.setText(QTime.currentTime().toString("HH:mm"))
        self.layout_lbl.setText(self._get_layout_fn())

    def paintEvent(self, event) -> None:
        t = self._theme
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        if self._ui_style == "obsidian":
            pal = resolve_style_palette("obsidian", t)
            p.setPen(QPen(parse_qcolor(pal.border), 1.0))
            p.setBrush(parse_qcolor(pal.surface_bg))
            p.drawRoundedRect(rect, 6, 6)
        elif self._ui_style == "tactile":
            pal = resolve_style_palette("tactile", t)
            p.setPen(QPen(parse_qcolor(pal.border), 1.5))
            p.setBrush(parse_qcolor(pal.surface_bg))
            p.drawRoundedRect(rect, 8, 8)
        elif t.is_light:
            p.setPen(QPen(QColor(15, 23, 42, 34), 1.0))
            p.setBrush(QColor(255, 255, 255, 130))
            p.drawRoundedRect(rect, 14, 14)
        else:
            p.setPen(QPen(QColor(255, 255, 255, 42), 1.0))
            p.setBrush(QColor(255, 255, 255, 18))
            p.drawRoundedRect(rect, 14, 14)

    def _show_power_menu(self) -> None:
        menu = QMenu(self)
        if self._ui_style == "obsidian":
            pal = resolve_style_palette("obsidian", self._theme)
            menu_qss = f"""
            QMenu {{
                background-color: {pal.surface_bg};
                border: 1px solid {pal.border};
                border-radius: 6px;
                padding: 5px;
                color: {pal.text_primary};
                font-family: "Segoe UI Variable", "Segoe UI";
                font-size: 13px;
            }}
            QMenu::item {{ padding: 7px 16px; border-radius: 4px; }}
            QMenu::item:selected {{ background-color: {pal.surface_hover}; color: {pal.accent}; }}
            """
        elif self._ui_style == "tactile":
            pal = resolve_style_palette("tactile", self._theme)
            menu_qss = f"""
            QMenu {{
                background-color: {pal.surface_bg};
                border: 1.5px solid {pal.border};
                border-radius: 8px;
                padding: 5px;
                color: {pal.text_primary};
                font-family: "Segoe UI Variable", "Segoe UI";
                font-size: 13px;
            }}
            QMenu::item {{ padding: 7px 16px; border-radius: 5px; }}
            QMenu::item:selected {{ background-color: {pal.accent}; color: {pal.text_on_accent}; }}
            """
        else:
            menu_qss = """
            QMenu {
                background-color: rgba(20, 24, 38, 242);
                border: 1px solid rgba(255, 255, 255, 0.24);
                border-radius: 14px;
                padding: 6px;
                color: #f8fafc;
                font-family: "Segoe UI Variable", "Segoe UI";
                font-size: 13px;
            }
            QMenu::item { padding: 8px 18px; border-radius: 9px; }
            QMenu::item:selected { background-color: rgba(255, 255, 255, 0.16); }
            """
        menu.setStyleSheet(menu_qss)

        act_sleep = QAction(tr("sys.sleep"), self)
        act_sleep.triggered.connect(self.power_sleep_requested.emit)
        menu.addAction(act_sleep)

        act_restart = QAction(tr("sys.restart"), self)
        act_restart.triggered.connect(self.power_restart_requested.emit)
        menu.addAction(act_restart)

        act_shutdown = QAction(tr("sys.shutdown"), self)
        act_shutdown.triggered.connect(self.power_shutdown_requested.emit)
        menu.addAction(act_shutdown)

        self.menu_active.emit(True)
        try:
            pos = self.power_btn.mapToGlobal(QPoint(-110, self.power_btn.height() + 6))
            menu.exec(pos)
        finally:
            self.menu_active.emit(False)
