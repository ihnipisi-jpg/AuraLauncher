from __future__ import annotations

from ctypes import wintypes
from pathlib import Path
import time
from typing import List, Optional

from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from clipboard_manager import ClipboardEntry, ClipboardManager
from i18n import tr
from launcher_styles import get_base_style_id, resolve_style_palette
from themes import ThemeSpec, get_theme
from ui.media_fx import parse_qcolor
from ui.context_menu import AuraContextMenu
from ui.widgets import CLOCK_144, GlassButton, _damp
from ui.win_glass import apply_window_backdrop, set_window_no_activate

WM_MOUSEACTIVATE = 0x0021
MA_NOACTIVATE = 3


class ScreenshotPinToast(QWidget):
    """Bottom-right non-activating glass toast offering to pin a freshly captured screenshot."""

    pin_requested = pyqtSignal(str)
    dismissed = pyqtSignal()

    AUTO_HIDE_MS = 5000.0
    TOAST_W = 356
    TOAST_H = 92
    THUMB_W = 76
    THUMB_H = 58
    SLIDE_OFFSET_X = 32.0

    def __init__(self, theme: Optional[ThemeSpec] = None, parent: Optional[QWidget] = None, ui_style: str = "glass") -> None:
        super().__init__(parent)
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._ui_style: str = get_base_style_id(ui_style)
        self._glass_applied = False
        self._image_path: str = ""
        self._image_size: str = ""
        self._thumb: Optional[QPixmap] = None

        self._anim: float = 0.0
        self._anim_target: float = 0.0
        self._hiding: bool = False
        self._base_pos: QPoint = QPoint()

        self._hovered: bool = False
        self._remaining_ms: float = self.AUTO_HIDE_MS
        self._last_tick: float = 0.0

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)
        self.setFixedSize(self.TOAST_W, self.TOAST_H)

        self._build_ui()

        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(30)
        self._countdown_timer.timeout.connect(self._on_countdown_tick)

        self.apply_theme(self._theme)

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 12, 12, 16)
        root.setSpacing(12)

        # Spacer reserving left thumbnail rectangle (painted directly for crisp rounded clipping)
        self._thumb_spacer = QWidget(self)
        self._thumb_spacer.setFixedSize(self.THUMB_W, self.THUMB_H)
        self._thumb_spacer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        root.addWidget(self._thumb_spacer, 0, Qt.AlignmentFlag.AlignVCenter)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(5)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(6)

        self._title_lbl = QLabel(tr("pin.toast_title"), self)
        self._title_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._size_lbl = QLabel("", self)
        self._size_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        title_row.addWidget(self._title_lbl, 1)
        title_row.addWidget(self._size_lbl, 0)
        right.addLayout(title_row)

        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.setSpacing(8)

        self._btn_pin = GlassButton(
            tr("pin.toast_pin"),
            accent=QColor(self._theme.swatch),
            radius=10,
            font_size=9,
            bold=True,
            pad_x=14,
            pad_y=5,
            parent=self,
        )
        self._btn_pin.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_pin.clicked.connect(self._on_pin_clicked)

        self._btn_close = GlassButton(
            "✕",
            radius=10,
            font_size=9,
            bold=False,
            pad_x=0,
            pad_y=0,
            parent=self,
        )
        self._btn_close.setFixedSize(28, 28)
        self._btn_close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._btn_close.setToolTip(tr("pin.toast_close_tt"))
        self._btn_close.clicked.connect(self.dismiss)

        btn_row.addWidget(self._btn_pin, 0)
        btn_row.addWidget(self._btn_close, 0)
        btn_row.addStretch(1)
        right.addLayout(btn_row)

        root.addLayout(right, 1)

    @property
    def current_image_path(self) -> str:
        return self._image_path

    def apply_language(self) -> None:
        self._title_lbl.setText(tr("pin.toast_title"))
        self._btn_pin.setText(tr("pin.toast_pin"))
        self._btn_close.setToolTip(tr("pin.toast_close_tt"))
        self.update()

    def apply_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self.apply_theme(self._theme)

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        pal = resolve_style_palette(self._ui_style, theme)
        self._title_lbl.setStyleSheet(
            f'color: {pal.text_primary}; font-family: "Segoe UI Variable", "Segoe UI"; '
            f"font-size: 12px; font-weight: 600; background: transparent;"
        )
        self._size_lbl.setStyleSheet(
            f'color: {pal.text_muted}; font-family: "Segoe UI Variable", "Segoe UI"; '
            f"font-size: 10px; background: transparent;"
        )
        self._btn_pin.apply_theme(theme)
        self._btn_pin.set_ui_style(self._ui_style)
        self._btn_pin.set_light_mode(pal.is_light)
        self._btn_pin.set_accent(parse_qcolor(theme.swatch if self._ui_style == "glass" else pal.accent))
        self._btn_close.apply_theme(theme)
        self._btn_close.set_ui_style(self._ui_style)
        self._btn_close.set_light_mode(pal.is_light)
        if self._glass_applied and self.isVisible():
            apply_window_backdrop(int(self.winId()), self._ui_style, theme)
        self.update()

    def _compute_anchor(self) -> QPoint:
        screen = QApplication.primaryScreen()
        if not screen:
            return QPoint(0, 0)
        avail = screen.availableGeometry()
        return QPoint(avail.right() - self.width() - 16, avail.top() + 16)

    def show_suggestion(self, image_path: str, image_size: str = "", fingerprint: str = "") -> None:
        if not image_path or not Path(image_path).exists():
            return
        pm = QPixmap(image_path)
        if pm.isNull():
            return

        self._image_path = image_path
        self._image_size = image_size or f"{pm.width()}×{pm.height()}"
        self._thumb = pm
        self._size_lbl.setText(self._image_size)
        self._title_lbl.setText(tr("pin.toast_title"))
        self._btn_pin.setText(tr("pin.toast_pin"))

        self._remaining_ms = self.AUTO_HIDE_MS
        self._last_tick = time.monotonic()
        self._hiding = False
        self._anim_target = 1.0
        self._base_pos = self._compute_anchor()

        if not self.isVisible():
            self._anim = 0.0
            self.setWindowOpacity(0.0)
            self.move(int(round(self._base_pos.x() + self.SLIDE_OFFSET_X)), self._base_pos.y())
            self.show()
        self.raise_()
        if not self._countdown_timer.isActive():
            self._countdown_timer.start()
        CLOCK_144.add(self._step_anim)
        self.update()

    def dismiss(self) -> None:
        if not self.isVisible() or self._hiding:
            return
        self._countdown_timer.stop()
        self._hiding = True
        self._anim_target = 0.0
        CLOCK_144.add(self._step_anim)
        self.dismissed.emit()

    def hide_for_pin(self) -> None:
        if not self.isVisible():
            return
        self._countdown_timer.stop()
        self._hiding = True
        self._anim_target = 0.0
        CLOCK_144.add(self._step_anim)

    def _on_pin_clicked(self) -> None:
        path = self._image_path
        self.hide_for_pin()
        if path:
            self.pin_requested.emit(path)

    def _on_countdown_tick(self) -> None:
        now = time.monotonic()
        dt_ms = max(0.0, (now - self._last_tick) * 1000.0)
        self._last_tick = now
        if self._hovered or self._hiding:
            return
        self._remaining_ms = max(0.0, self._remaining_ms - dt_ms)
        self.update()
        if self._remaining_ms <= 0.0:
            self.dismiss()

    def _step_anim(self, dt: float) -> bool:
        speed = 16.0 if self._anim_target > 0.5 else 14.0
        self._anim = _damp(self._anim, self._anim_target, speed, dt)
        done = abs(self._anim - self._anim_target) < 0.012
        if done:
            self._anim = self._anim_target

        self.setWindowOpacity(max(0.0, min(1.0, self._anim)))
        offset_x = int(round((1.0 - self._anim) * self.SLIDE_OFFSET_X))
        self.move(self._base_pos.x() + offset_x, self._base_pos.y())

        if done and self._hiding:
            self._hiding = False
            self._anim = 0.0
            self.hide()
            return False
        if not self.isVisible():
            return False
        return not done

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._glass_applied:
            self._glass_applied = True
            hwnd = int(self.winId())
            set_window_no_activate(hwnd)
            apply_window_backdrop(hwnd, self._ui_style, self._theme)

    def hideEvent(self, event) -> None:
        self._countdown_timer.stop()
        CLOCK_144.remove(self._step_anim)
        super().hideEvent(event)

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self._last_tick = time.monotonic()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self._last_tick = time.monotonic()
        super().leaveEvent(event)

    def nativeEvent(self, eventType, message):
        try:
            if eventType == b"windows_generic_MSG":
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_MOUSEACTIVATE:
                    return True, MA_NOACTIVATE
        except Exception:
            pass
        return False, 0

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        t = self._theme
        pal = resolve_style_palette(self._ui_style, t)
        accent = parse_qcolor(pal.accent)
        swatch = parse_qcolor(t.swatch if self._ui_style == "glass" else pal.accent)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        card_r = 6.0 if self._ui_style == "obsidian" else (9.0 if self._ui_style == "tactile" else 14.0)

        clip = QPainterPath()
        clip.addRoundedRect(rect, card_r, card_r)
        p.setClipPath(clip)

        if self._ui_style in ("obsidian", "tactile"):
            p.fillRect(rect, parse_qcolor(pal.surface_bg))
        else:
            grad = QLinearGradient(0.0, rect.top(), 0.0, rect.bottom())
            if t.is_light:
                grad.setColorAt(0.0, QColor(*t.bg_top, 238))
                grad.setColorAt(1.0, QColor(*t.bg_bot, 246))
            else:
                grad.setColorAt(0.0, QColor(*t.bg_top, 226))
                grad.setColorAt(1.0, QColor(*t.bg_bot, 238))
            p.fillRect(rect, grad)

        # Thumbnail preview
        thumb_rect = QRectF(14.0, (self.height() - self.THUMB_H - 4.0) * 0.5, float(self.THUMB_W), float(self.THUMB_H))
        if self._thumb is not None and not self._thumb.isNull():
            t_clip = QPainterPath()
            t_clip.addRoundedRect(thumb_rect, 8.0, 8.0)
            p.save()
            p.setClipPath(t_clip)
            scaled = self._thumb.scaled(
                self.THUMB_W,
                self.THUMB_H,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            sx = max(0, (scaled.width() - self.THUMB_W) // 2)
            sy = max(0, (scaled.height() - self.THUMB_H) // 2)
            p.drawPixmap(thumb_rect.toRect(), scaled, scaled.rect().adjusted(sx, sy, -sx, -sy))
            p.restore()

            p.setPen(QPen(QColor(255, 255, 255, 48) if not t.is_light else QColor(15, 23, 42, 36), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(thumb_rect, 8.0, 8.0)

        # Thin auto-hide progress bar along bottom edge
        ratio = max(0.0, min(1.0, self._remaining_ms / self.AUTO_HIDE_MS))
        bar_y = rect.bottom() - 2.5
        bar_track = QRectF(rect.left() + 14.0, bar_y, rect.width() - 28.0, 2.2)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(15, 23, 42, 24) if t.is_light else QColor(255, 255, 255, 22))
        p.drawRoundedRect(bar_track, 1.1, 1.1)

        if ratio > 0.005:
            fill_w = bar_track.width() * ratio
            bar_fill = QRectF(bar_track.left(), bar_track.top(), fill_w, bar_track.height())
            bar_grad = QLinearGradient(bar_fill.topLeft(), bar_fill.topRight())
            bar_grad.setColorAt(0.0, QColor(swatch.red(), swatch.green(), swatch.blue(), 220))
            bar_grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 235))
            p.setBrush(bar_grad)
            p.drawRoundedRect(bar_fill, 1.1, 1.1)

        # Outer thin accent border
        p.setClipping(False)
        if self._ui_style == "tactile":
            p.setPen(QPen(parse_qcolor(pal.border), 1.8))
        elif self._ui_style == "obsidian":
            p.setPen(QPen(parse_qcolor(pal.accent), 1.1))
        else:
            border_grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            border_grad.setColorAt(0.0, QColor(swatch.red(), swatch.green(), swatch.blue(), 200))
            border_grad.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 110))
            p.setPen(QPen(border_grad, 1.25))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, card_r, card_r)


class PinnedScreenshotWindow(QWidget):
    """Independent frameless always-on-top pinned screenshot overlay with drag, zoom, inner zoom, resize, and brush."""

    closed = pyqtSignal(object)

    SHADOW_MARGIN = 10
    RESIZE_BORDER = 8
    MIN_CONTENT_W = 96
    MIN_CONTENT_H = 72
    MIN_SCALE = 0.20
    MAX_SCALE = 3.00
    MIN_INNER_ZOOM = 1.00
    MAX_INNER_ZOOM = 8.00
    MIN_OPACITY = 0.20
    MAX_OPACITY = 1.00

    BRUSH_COLORS = (
        "#ef4444",  # Red
        "#facc15",  # Yellow
        "#22c55e",  # Green
        "#38bdf8",  # Blue
        "#ffffff",  # White
        "#0f172a",  # Black
    )
    BRUSH_SIZES = (3.0, 6.0, 12.0)

    def __init__(
        self,
        pixmap: QPixmap,
        theme: Optional[ThemeSpec] = None,
        on_copy=None,
        cascade_index: int = 0,
        parent: Optional[QWidget] = None,
        ui_style: str = "glass",
    ) -> None:
        super().__init__(parent)
        self._pixmap = pixmap
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._ui_style: str = ui_style
        self._on_copy = on_copy

        self._scale: float = 1.0
        self._inner_zoom: float = 1.0
        self._view_center: QPointF = QPointF(pixmap.width() * 0.5, pixmap.height() * 0.5)
        self._opacity: float = 1.0
        self._hovered: bool = False

        # Drag / resize / pan state
        self._dragging: bool = False
        self._drag_offset: QPoint = QPoint()
        self._panning: bool = False
        self._pan_last_pos: QPointF = QPointF()
        self._resize_edges: str = ""
        self._resize_start_global: QPoint = QPoint()
        self._resize_start_geom = None

        # Brush drawing state (strokes stored in image coordinates)
        self._brush_active: bool = False
        self._brush_color: QColor = QColor(self.BRUSH_COLORS[0])
        self._brush_size_idx: int = 1  # default 6px
        self._drawing: bool = False
        self._strokes: List[tuple[QColor, float, List[QPointF]]] = []
        self._current_stroke: Optional[tuple[QColor, float, List[QPointF]]] = None

        # Floating hover toolbar hit rects
        self._toolbar_rect: QRectF = QRectF()
        self._tb_brush_rect: QRectF = QRectF()
        self._tb_color_rects: List[tuple[QRectF, str]] = []
        self._tb_size_rect: QRectF = QRectF()
        self._tb_undo_rect: QRectF = QRectF()
        self._tb_clear_rect: QRectF = QRectF()

        self._active_menu: Optional[AuraContextMenu] = None

        self._hud_text: str = ""
        self._hud_alpha: float = 0.0
        self._hud_hide_timer = QTimer(self)
        self._hud_hide_timer.setSingleShot(True)
        self._hud_hide_timer.timeout.connect(self._fade_hud)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setMouseTracking(True)
        self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))

        self._init_geometry(cascade_index)

    def _init_geometry(self, cascade_index: int) -> None:
        cursor = QCursor.pos()
        screen = QApplication.screenAt(cursor) or QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            max_w = max(120, int(avail.width() * 0.65))
            max_h = max(120, int(avail.height() * 0.65))
            pw = max(1, self._pixmap.width())
            ph = max(1, self._pixmap.height())
            fit = min(1.0, max_w / pw, max_h / ph)
            self._scale = max(self.MIN_SCALE, min(1.0, fit))
        else:
            avail = None
            self._scale = 1.0

        self._apply_size()

        if avail is not None:
            offset = (cascade_index % 8) * 26
            x = avail.center().x() - self.width() // 2 + offset
            y = avail.center().y() - self.height() // 2 + offset
            x = max(avail.left() + 8, min(avail.right() - self.width() - 8, x))
            y = max(avail.top() + 8, min(avail.bottom() - self.height() - 8, y))
            self.move(x, y)

    def _content_rect(self) -> QRectF:
        m = self.SHADOW_MARGIN
        return QRectF(m, m, max(1.0, self.width() - m * 2), max(1.0, self.height() - m * 2))

    def _effective_scale(self) -> float:
        content = self._content_rect()
        pw = max(1.0, float(self._pixmap.width()))
        ph = max(1.0, float(self._pixmap.height()))
        base = max(content.width() / pw, content.height() / ph)
        return base * self._inner_zoom

    def _clamp_view_center(self) -> None:
        content = self._content_rect()
        eff = self._effective_scale()
        pw = float(self._pixmap.width())
        ph = float(self._pixmap.height())
        half_vw = (content.width() * 0.5) / eff
        half_vh = (content.height() * 0.5) / eff

        if half_vw >= pw * 0.5:
            cx = pw * 0.5
        else:
            cx = max(half_vw, min(pw - half_vw, self._view_center.x()))

        if half_vh >= ph * 0.5:
            cy = ph * 0.5
        else:
            cy = max(half_vh, min(ph - half_vh, self._view_center.y()))

        self._view_center = QPointF(cx, cy)

    def _widget_to_image(self, pt: QPointF) -> QPointF:
        content = self._content_rect()
        eff = self._effective_scale()
        return QPointF(
            self._view_center.x() + (pt.x() - content.center().x()) / eff,
            self._view_center.y() + (pt.y() - content.center().y()) / eff,
        )

    def _content_size(self) -> tuple[int, int]:
        cw = max(self.MIN_CONTENT_W, int(round(self._pixmap.width() * self._scale)))
        ch = max(self.MIN_CONTENT_H, int(round(self._pixmap.height() * self._scale)))
        return cw, ch

    def _apply_size(self) -> None:
        cw, ch = self._content_size()
        m = self.SHADOW_MARGIN
        self.resize(cw + m * 2, ch + m * 2)
        self._clamp_view_center()
        self.update()

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        self.update()

    def apply_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self.update()

    def set_scale(self, scale: float, anchor_global: Optional[QPointF] = None) -> None:
        new_scale = max(self.MIN_SCALE, min(self.MAX_SCALE, float(scale)))
        if abs(new_scale - self._scale) < 1e-4:
            self._show_hud(f"{int(round(self._scale * 100))}%")
            return

        old_scale = self._scale
        m = self.SHADOW_MARGIN
        old_cw = max(1.0, self.width() - m * 2)
        old_ch = max(1.0, self.height() - m * 2)
        ratio = new_scale / old_scale
        new_cw = max(self.MIN_CONTENT_W, int(round(old_cw * ratio)))
        new_ch = max(self.MIN_CONTENT_H, int(round(old_ch * ratio)))

        if anchor_global is not None:
            local_x = anchor_global.x() - self.x() - m
            local_y = anchor_global.y() - self.y() - m
            new_local_x = local_x * (new_cw / old_cw)
            new_local_y = local_y * (new_ch / old_ch)
            new_x = int(round(anchor_global.x() - new_local_x - m))
            new_y = int(round(anchor_global.y() - new_local_y - m))
            self._scale = new_scale
            self.resize(new_cw + m * 2, new_ch + m * 2)
            self.move(new_x, new_y)
        else:
            center_x = self.x() + self.width() * 0.5
            center_y = self.y() + self.height() * 0.5
            self._scale = new_scale
            self.resize(new_cw + m * 2, new_ch + m * 2)
            self.move(int(round(center_x - self.width() * 0.5)), int(round(center_y - self.height() * 0.5)))

        self._clamp_view_center()
        self.update()
        self._show_hud(f"{int(round(self._scale * 100))}%")

    def set_inner_zoom(self, zoom: float, anchor_local: Optional[QPointF] = None) -> None:
        new_zoom = max(self.MIN_INNER_ZOOM, min(self.MAX_INNER_ZOOM, float(zoom)))
        if anchor_local is not None:
            img_before = self._widget_to_image(anchor_local)
            self._inner_zoom = new_zoom
            eff_after = self._effective_scale()
            content = self._content_rect()
            self._view_center = QPointF(
                img_before.x() - (anchor_local.x() - content.center().x()) / eff_after,
                img_before.y() - (anchor_local.y() - content.center().y()) / eff_after,
            )
        else:
            self._inner_zoom = new_zoom
        self._clamp_view_center()
        self.update()
        self._show_hud(tr("pin.hud_inner_zoom", pct=int(round(self._inner_zoom * 100))))

    def reset_view(self) -> None:
        self._inner_zoom = 1.0
        self._view_center = QPointF(self._pixmap.width() * 0.5, self._pixmap.height() * 0.5)
        center_x = self.x() + self.width() * 0.5
        center_y = self.y() + self.height() * 0.5
        self._scale = 1.0
        self._apply_size()
        self.move(int(round(center_x - self.width() * 0.5)), int(round(center_y - self.height() * 0.5)))
        self._show_hud("100%")

    def set_pinned_opacity(self, opacity: float) -> None:
        self._opacity = max(self.MIN_OPACITY, min(self.MAX_OPACITY, float(opacity)))
        self.setWindowOpacity(self._opacity)
        pct = int(round(self._opacity * 100))
        self._show_hud(tr("pin.hud_opacity", pct=pct))

    def toggle_brush(self) -> None:
        self._brush_active = not self._brush_active
        self._update_cursor_for_pos(self.mapFromGlobal(QCursor.pos()))
        self.update()

    def undo_stroke(self) -> None:
        if self._strokes:
            self._strokes.pop()
            self.update()

    def clear_strokes(self) -> None:
        if self._strokes:
            self._strokes.clear()
            self.update()

    def _render_flattened_pixmap(self) -> QPixmap:
        if not self._strokes:
            return self._pixmap
        out = QPixmap(self._pixmap)
        p = QPainter(out)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for col, width_img, pts in self._strokes:
            self._paint_stroke(p, col, width_img, pts)
        p.end()
        return out

    @staticmethod
    def _paint_stroke(p: QPainter, col: QColor, width_img: float, pts: List[QPointF]) -> None:
        if not pts:
            return
        pen = QPen(col, width_img, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if len(pts) == 1:
            p.drawPoint(pts[0])
            return
        path = QPainterPath()
        path.moveTo(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        p.drawPath(path)

    def _show_hud(self, text: str) -> None:
        self._hud_text = text
        self._hud_alpha = 1.0
        self._hud_hide_timer.start(800)
        CLOCK_144.remove(self._step_hud)
        self.update()

    def _fade_hud(self) -> None:
        CLOCK_144.add(self._step_hud)

    def _step_hud(self, dt: float) -> bool:
        self._hud_alpha = _damp(self._hud_alpha, 0.0, 12.0, dt)
        if self._hud_alpha <= 0.015:
            self._hud_alpha = 0.0
            self.update()
            return False
        self.update()
        return True

    def _copy_image(self) -> None:
        pm = self._render_flattened_pixmap()
        if self._on_copy is not None:
            self._on_copy(pm)
        else:
            cb = QApplication.clipboard()
            if cb is not None and not pm.isNull():
                cb.setPixmap(pm)

    def _show_context_menu(self, global_pos: QPoint) -> None:
        menu = AuraContextMenu(theme=self._theme, ui_style=self._ui_style)
        menu.add_action(
            tr("pin.menu_brush_on") if self._brush_active else tr("pin.menu_brush_off"),
            self.toggle_brush,
        )
        if self._strokes:
            menu.add_action(tr("pin.menu_undo"), self.undo_stroke)
            menu.add_action(tr("pin.menu_clear_draw"), self.clear_strokes)
        menu.add_separator()
        menu.add_action(tr("pin.menu_reset_scale"), self.reset_view)
        menu.add_action(tr("pin.menu_reset_opacity"), lambda: self.set_pinned_opacity(1.0))
        menu.add_action(tr("pin.menu_copy"), self._copy_image)
        menu.add_separator()
        menu.add_action(tr("pin.menu_close"), self.close, danger=True)
        self._active_menu = menu
        menu.closed.connect(lambda: setattr(self, "_active_menu", None))
        menu.popup_at(global_pos)

    def _hit_resize_edges(self, pt: QPointF) -> str:
        content = self._content_rect()
        if not content.adjusted(-4, -4, 4, 4).contains(pt):
            return ""
        b = self.RESIZE_BORDER
        edges = ""
        if abs(pt.y() - content.top()) <= b:
            edges += "T"
        elif abs(pt.y() - content.bottom()) <= b:
            edges += "B"
        if abs(pt.x() - content.left()) <= b:
            edges += "L"
        elif abs(pt.x() - content.right()) <= b:
            edges += "R"
        return edges

    def _update_cursor_for_pos(self, pt: QPointF | QPoint) -> None:
        pt = QPointF(pt)
        if self._toolbar_visible() and self._toolbar_rect.contains(pt):
            self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            return
        edges = self._hit_resize_edges(pt)
        if edges in ("TL", "BR"):
            self.setCursor(QCursor(Qt.CursorShape.SizeFDiagCursor))
        elif edges in ("TR", "BL"):
            self.setCursor(QCursor(Qt.CursorShape.SizeBDiagCursor))
        elif edges in ("L", "R"):
            self.setCursor(QCursor(Qt.CursorShape.SizeHorCursor))
        elif edges in ("T", "B"):
            self.setCursor(QCursor(Qt.CursorShape.SizeVerCursor))
        elif self._brush_active:
            self.setCursor(QCursor(Qt.CursorShape.CrossCursor))
        else:
            self.setCursor(QCursor(Qt.CursorShape.OpenHandCursor))

    def _toolbar_visible(self) -> bool:
        return self._hovered or self._brush_active

    def _layout_toolbar(self) -> None:
        content = self._content_rect()
        pad = 6.0
        btn_s = 22.0
        gap = 5.0
        # Items: [Brush] + (if brush active: 6 colors + size + undo + clear)
        if self._brush_active:
            n_colors = len(self.BRUSH_COLORS)
            total_w = pad * 2 + btn_s + gap + n_colors * 16.0 + (n_colors - 1) * 4.0 + gap + btn_s + gap + btn_s + gap + btn_s
        else:
            total_w = pad * 2 + btn_s
        total_h = btn_s + pad * 2
        if total_w > content.width() - 12.0:
            total_w = max(btn_s + pad * 2, content.width() - 12.0)

        x0 = content.center().x() - total_w * 0.5
        y0 = content.bottom() - total_h - 8.0
        self._toolbar_rect = QRectF(x0, y0, total_w, total_h)

        cx = x0 + pad
        cy = y0 + pad
        self._tb_brush_rect = QRectF(cx, cy, btn_s, btn_s)
        cx += btn_s + gap

        self._tb_color_rects = []
        self._tb_size_rect = QRectF()
        self._tb_undo_rect = QRectF()
        self._tb_clear_rect = QRectF()

        if self._brush_active:
            for hex_col in self.BRUSH_COLORS:
                if cx + 16.0 > self._toolbar_rect.right() - pad:
                    break
                self._tb_color_rects.append((QRectF(cx, cy + 3.0, 16.0, 16.0), hex_col))
                cx += 20.0
            cx += 2.0
            if cx + btn_s <= self._toolbar_rect.right() - pad + 1.0:
                self._tb_size_rect = QRectF(cx, cy, btn_s, btn_s)
                cx += btn_s + gap
            if cx + btn_s <= self._toolbar_rect.right() - pad + 1.0:
                self._tb_undo_rect = QRectF(cx, cy, btn_s, btn_s)
                cx += btn_s + gap
            if cx + btn_s <= self._toolbar_rect.right() - pad + 1.0:
                self._tb_clear_rect = QRectF(cx, cy, btn_s, btn_s)

    def _handle_toolbar_click(self, pt: QPointF) -> bool:
        if not self._toolbar_visible() or not self._toolbar_rect.contains(pt):
            return False
        if self._tb_brush_rect.contains(pt):
            self.toggle_brush()
            return True
        for rect, hex_col in self._tb_color_rects:
            if rect.contains(pt):
                self._brush_color = QColor(hex_col)
                self.update()
                return True
        if not self._tb_size_rect.isNull() and self._tb_size_rect.contains(pt):
            self._brush_size_idx = (self._brush_size_idx + 1) % len(self.BRUSH_SIZES)
            self._show_hud(f"{int(self.BRUSH_SIZES[self._brush_size_idx])}px")
            self.update()
            return True
        if not self._tb_undo_rect.isNull() and self._tb_undo_rect.contains(pt):
            self.undo_stroke()
            return True
        if not self._tb_clear_rect.isNull() and self._tb_clear_rect.contains(pt):
            self.clear_strokes()
            return True
        return True  # absorb click inside toolbar background

    def enterEvent(self, event: QEvent) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Z and (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            self.undo_stroke()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape and self._brush_active:
            self.toggle_brush()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        pt = event.position()
        self._layout_toolbar()

        if event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())
            event.accept()
            return

        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning = True
            self._pan_last_pos = pt
            self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            if self._handle_toolbar_click(pt):
                event.accept()
                return

            edges = self._hit_resize_edges(pt)
            if edges:
                self._resize_edges = edges
                self._resize_start_global = event.globalPosition().toPoint()
                self._resize_start_geom = self.geometry()
                event.accept()
                return

            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self._panning = True
                self._pan_last_pos = pt
                self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
                event.accept()
                return

            if self._brush_active and self._content_rect().contains(pt):
                self._drawing = True
                eff = self._effective_scale()
                width_img = self.BRUSH_SIZES[self._brush_size_idx] / max(0.1, eff)
                img_pt = self._widget_to_image(pt)
                self._current_stroke = (QColor(self._brush_color), width_img, [img_pt])
                self._strokes.append(self._current_stroke)
                self.update()
                event.accept()
                return

            self._dragging = True
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.setCursor(QCursor(Qt.CursorShape.ClosedHandCursor))
            self.raise_()
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pt = event.position()

        if self._resize_edges and self._resize_start_geom is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            delta = event.globalPosition().toPoint() - self._resize_start_global
            g = self._resize_start_geom
            left, top, right, bottom = g.left(), g.top(), g.right(), g.bottom()
            min_w = self.MIN_CONTENT_W + self.SHADOW_MARGIN * 2
            min_h = self.MIN_CONTENT_H + self.SHADOW_MARGIN * 2

            if "L" in self._resize_edges:
                left = min(right - min_w + 1, left + delta.x())
            if "R" in self._resize_edges:
                right = max(left + min_w - 1, right + delta.x())
            if "T" in self._resize_edges:
                top = min(bottom - min_h + 1, top + delta.y())
            if "B" in self._resize_edges:
                bottom = max(top + min_h - 1, bottom + delta.y())

            self.setGeometry(left, top, right - left + 1, bottom - top + 1)
            self._clamp_view_center()
            self.update()
            event.accept()
            return

        if self._panning:
            dp = pt - self._pan_last_pos
            self._pan_last_pos = pt
            eff = self._effective_scale()
            self._view_center = QPointF(
                self._view_center.x() - dp.x() / eff,
                self._view_center.y() - dp.y() / eff,
            )
            self._clamp_view_center()
            self.update()
            event.accept()
            return

        if self._drawing and self._current_stroke is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            img_pt = self._widget_to_image(pt)
            self._current_stroke[2].append(img_pt)
            self.update()
            event.accept()
            return

        if self._dragging and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return

        self._layout_toolbar()
        self._update_cursor_for_pos(pt)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton and self._panning:
            self._panning = False
            self._update_cursor_for_pos(event.position())
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            if self._resize_edges:
                self._resize_edges = ""
                self._resize_start_geom = None
                self._update_cursor_for_pos(event.position())
                event.accept()
                return
            if self._panning:
                self._panning = False
                self._update_cursor_for_pos(event.position())
                event.accept()
                return
            if self._drawing:
                self._drawing = False
                self._current_stroke = None
                event.accept()
                return
            if self._dragging:
                self._dragging = False
                self._update_cursor_for_pos(event.position())
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pt = event.position()
            self._layout_toolbar()
            if self._toolbar_visible() and self._toolbar_rect.contains(pt):
                event.accept()
                return
            if not self._brush_active:
                self.close()
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            super().wheelEvent(event)
            return
        steps = delta / 120.0
        mods = event.modifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            self.set_pinned_opacity(self._opacity + steps * 0.05)
        elif mods & Qt.KeyboardModifier.ShiftModifier:
            factor = 1.15 ** steps
            self.set_inner_zoom(self._inner_zoom * factor, anchor_local=event.position())
        else:
            factor = 1.10 ** steps
            self.set_scale(self._scale * factor, anchor_global=event.globalPosition())
        event.accept()

    def closeEvent(self, event) -> None:
        self._hud_hide_timer.stop()
        CLOCK_144.remove(self._step_hud)
        if self._active_menu is not None:
            self._active_menu.hide()
            self._active_menu = None
        self.closed.emit(self)
        super().closeEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        m = self.SHADOW_MARGIN
        content = self._content_rect()
        pal = resolve_style_palette(self._ui_style, self._theme)
        accent = parse_qcolor(pal.accent)
        frame_r = 2.0 if self._ui_style == "obsidian" else (6.0 if self._ui_style == "tactile" else 4.0)

        if self._ui_style == "tactile":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(parse_qcolor(pal.ink_shadow))
            p.drawRoundedRect(content.translated(4.0, 4.5), frame_r, frame_r)
        elif self._ui_style == "glass":
            for i in range(m, 0, -2):
                alpha = int(12 * ((m - i + 1) / m))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(0, 0, 0, alpha))
                p.drawRoundedRect(content.adjusted(-i * 0.65, -i * 0.45 + 2.0, i * 0.65, i * 0.8 + 2.0), 6.0, 6.0)

        clip = QPainterPath()
        clip.addRoundedRect(content, frame_r, frame_r)
        p.save()
        p.setClipPath(clip)
        eff = self._effective_scale()
        p.translate(content.center())
        p.scale(eff, eff)
        p.translate(-self._view_center)
        p.drawPixmap(0, 0, self._pixmap)
        for col, width_img, pts in self._strokes:
            self._paint_stroke(p, col, width_img, pts)
        p.restore()

        if self._ui_style == "tactile":
            border_col = accent if (self._brush_active or self._hovered) else parse_qcolor(pal.border)
            pen_w = 2.0
        elif self._ui_style == "obsidian":
            border_col = accent if (self._brush_active or self._hovered) else parse_qcolor(pal.border_hover)
            pen_w = 1.25
        elif self._brush_active or self._hovered:
            border_col = QColor(accent.red(), accent.green(), accent.blue(), 225)
            pen_w = 1.6
        else:
            border_col = QColor(255, 255, 255, 115) if not self._theme.is_light else QColor(15, 23, 42, 95)
            pen_w = 1.25
        p.setPen(QPen(border_col, pen_w))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(content, frame_r, frame_r)

        if self._toolbar_visible():
            self._layout_toolbar()
            tb_bg = parse_qcolor(pal.surface_bg) if self._ui_style != "glass" else QColor(15, 18, 28, 215)
            tb_bd = parse_qcolor(pal.border) if self._ui_style == "tactile" else QColor(accent.red(), accent.green(), accent.blue(), 130)
            tb_fg = parse_qcolor(pal.text_primary) if self._ui_style != "glass" else QColor(255, 255, 255, 245)
            tb_r = 6.0 if self._ui_style == "obsidian" else (8.0 if self._ui_style == "tactile" else 11.0)
            p.setPen(QPen(tb_bd, 1.5 if self._ui_style == "tactile" else 1.0))
            p.setBrush(tb_bg)
            p.drawRoundedRect(self._toolbar_rect, tb_r, tb_r)

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent if self._brush_active else parse_qcolor(pal.recessed_bg if self._ui_style != "glass" else "#282c38"))
            p.drawRoundedRect(self._tb_brush_rect, 5.0 if self._ui_style != "glass" else 7.0, 5.0 if self._ui_style != "glass" else 7.0)
            p.setPen(parse_qcolor(pal.text_on_accent) if self._brush_active else tb_fg)
            p.setFont(QFont("Segoe UI Symbol", 10))
            p.drawText(self._tb_brush_rect, Qt.AlignmentFlag.AlignCenter, "✎")

            if self._brush_active:
                for rect, hex_col in self._tb_color_rects:
                    selected = self._brush_color.name().lower() == hex_col.lower()
                    p.setPen(QPen(QColor(255, 255, 255, 240), 2.0) if selected else QPen(QColor(255, 255, 255, 80), 1.0))
                    p.setBrush(QColor(hex_col))
                    p.drawEllipse(rect.adjusted(1.0, 1.0, -1.0, -1.0))

                if not self._tb_size_rect.isNull():
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(255, 255, 255, 32))
                    p.drawRoundedRect(self._tb_size_rect, 7.0, 7.0)
                    r = (2.5, 4.2, 6.2)[self._brush_size_idx]
                    p.setBrush(QColor(248, 250, 252, 235))
                    p.drawEllipse(self._tb_size_rect.center(), r, r)

                if not self._tb_undo_rect.isNull():
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(255, 255, 255, 32 if self._strokes else 14))
                    p.drawRoundedRect(self._tb_undo_rect, 7.0, 7.0)
                    p.setPen(QColor(248, 250, 252, 235 if self._strokes else 90))
                    p.setFont(QFont("Segoe UI Symbol", 10))
                    p.drawText(self._tb_undo_rect, Qt.AlignmentFlag.AlignCenter, "↩")

                if not self._tb_clear_rect.isNull():
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QColor(239, 68, 68, 120 if self._strokes else 30))
                    p.drawRoundedRect(self._tb_clear_rect, 7.0, 7.0)
                    p.setPen(QColor(255, 255, 255, 235 if self._strokes else 90))
                    p.setFont(QFont("Segoe UI Symbol", 9))
                    p.drawText(self._tb_clear_rect, Qt.AlignmentFlag.AlignCenter, "✕")

        # Transient corner HUD pill for zoom / inner zoom / opacity feedback
        if self._hud_alpha > 0.02 and self._hud_text:
            p.save()
            p.setOpacity(self._hud_alpha)
            hud_font = QFont("Segoe UI Variable", 9, QFont.Weight.DemiBold)
            p.setFont(hud_font)
            tw = p.fontMetrics().horizontalAdvance(self._hud_text)
            pill_w = tw + 18.0
            pill_h = 24.0
            pill = QRectF(content.right() - pill_w - 8.0, content.top() + 8.0, pill_w, pill_h)
            if pill.left() < content.left() + 4.0:
                pill.moveLeft(content.left() + 4.0)
            p.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 145), 1.0))
            p.setBrush(QColor(15, 18, 28, 210))
            p.drawRoundedRect(pill, 8.0, 8.0)
            p.setPen(QColor(248, 250, 252, 245))
            p.drawText(pill, Qt.AlignmentFlag.AlignCenter, self._hud_text)
            p.restore()


class ScreenshotPinController(QObject):
    """Coordinates the screenshot pin suggestion toast and all independent pinned overlay windows."""

    def __init__(
        self,
        clipboard_manager: ClipboardManager,
        theme: Optional[ThemeSpec] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._clipboard_manager = clipboard_manager
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._ui_style: str = "glass"
        self._windows: List[PinnedScreenshotWindow] = []
        self._suggested_fingerprints: set[str] = set()

        self._toast = ScreenshotPinToast(theme=self._theme, ui_style=self._ui_style)
        self._toast.pin_requested.connect(self.pin_image)

    def on_new_clipboard_image(self, entry: ClipboardEntry) -> None:
        if entry.kind != "image" or not entry.image_path:
            return
        if not Path(entry.image_path).exists():
            return
        fp = entry.fingerprint or entry.id
        if fp in self._suggested_fingerprints:
            return
        self._suggested_fingerprints.add(fp)
        self._toast.show_suggestion(entry.image_path, entry.image_size, fp)

    def pin_image(self, image_path: str) -> Optional[PinnedScreenshotWindow]:
        if not image_path or not Path(image_path).exists():
            return None
        pm = QPixmap(image_path)
        if pm.isNull():
            return None

        if self._toast.isVisible() and self._toast.current_image_path == image_path:
            self._toast.hide_for_pin()

        win = PinnedScreenshotWindow(
            pm,
            theme=self._theme,
            on_copy=self._clipboard_manager.copy_pixmap_silent,
            cascade_index=len(self._windows),
            ui_style=self._ui_style,
        )
        win.closed.connect(self._on_window_closed)
        self._windows.append(win)
        win.show()
        win.raise_()
        return win

    def _on_window_closed(self, win: object) -> None:
        if win in self._windows:
            self._windows.remove(win)  # type: ignore[arg-type]

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        self._toast.apply_theme(theme)
        for win in list(self._windows):
            win.apply_theme(theme)

    def apply_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self._toast.apply_ui_style(style_id)
        for win in list(self._windows):
            win.apply_ui_style(style_id)

    def apply_language(self) -> None:
        self._toast.apply_language()

    def close_all(self) -> None:
        self._toast.hide()
        for win in list(self._windows):
            win.close()
        self._windows.clear()
