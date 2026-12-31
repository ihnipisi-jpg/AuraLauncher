import ctypes
import math
import re
import tempfile
from pathlib import Path
from typing import Optional

from PIL import Image, ImageChops
from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QScreen,
)
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from i18n import tr
from launcher_styles import get_base_style_id, resolve_style_palette
from ocr_translate import recognize_text_windows_ocr, translate_to_russian
from process_tracker import focus_window
from themes import ThemeSpec, get_theme
from ui.media_fx import parse_qcolor
from ui.widgets import AuraLogoWidget, CLOCK_144, GlassButton, LanguageComboBox, render_themed_logo_pixmap
from ui.win_glass import (
    apply_window_backdrop,
    set_window_click_through,
    set_window_exclude_from_capture,
    set_window_topmost,
)

EMOJI_FONT_FAMILY = '"Segoe UI Variable", "Segoe UI", "Segoe UI Emoji", "Segoe UI Symbol"'


def _normalize_for_diff(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def _compute_tiny_thumb(img_path: str) -> Optional[Image.Image]:
    try:
        return Image.open(img_path).convert("L").resize((48, 24), Image.Resampling.BILINEAR)
    except Exception:
        return None


def _images_significantly_different(prev: Optional[Image.Image], cur: Optional[Image.Image], threshold: float = 2.4) -> bool:
    if prev is None or cur is None:
        return True
    try:
        diff = ImageChops.difference(prev, cur)
        data = diff.tobytes()
        mean_diff = sum(data) / max(1, len(data))
        return mean_diff >= threshold
    except Exception:
        return True


class _LiveOcrWorker(QThread):
    """Background OCR + conditional translation worker (never blocks UI or game FPS)."""

    finished_live = pyqtSignal(str, str, bool)  # ocr_text, translated_text, changed

    def __init__(self, img_path: str, last_ocr_norm: str, target_lang: str, parent=None):
        super().__init__(parent)
        self._img_path = img_path
        self._last_ocr_norm = last_ocr_norm
        self._target_lang = target_lang or "en"

    def run(self) -> None:
        try:
            ocr_text = recognize_text_windows_ocr(self._img_path, target_lang=self._target_lang)
            norm = _normalize_for_diff(ocr_text)
            if not norm:
                self.finished_live.emit("", "", False)
                return
            if norm == self._last_ocr_norm:
                self.finished_live.emit(ocr_text, "", False)
                return
            translated, ok, _diag = translate_to_russian(ocr_text, target_lang=self._target_lang)
            if ok and translated:
                self.finished_live.emit(ocr_text, translated, True)
            else:
                self.finished_live.emit(ocr_text, ocr_text, True)
        except Exception:
            self.finished_live.emit("", "", False)
        finally:
            Path(self._img_path).unlink(missing_ok=True)


class _LiveRetranslateWorker(QThread):
    finished_live = pyqtSignal(str, str, bool)

    def __init__(self, ocr_text: str, target_lang: str, parent=None):
        super().__init__(parent)
        self._ocr_text = ocr_text
        self._target_lang = target_lang or "en"

    def run(self) -> None:
        try:
            translated, ok, _diag = translate_to_russian(self._ocr_text, target_lang=self._target_lang)
            if ok and translated:
                self.finished_live.emit(self._ocr_text, translated, True)
            else:
                self.finished_live.emit(self._ocr_text, self._ocr_text, True)
        except Exception:
            self.finished_live.emit(self._ocr_text, "", False)


class _LiveRegionSelector(QWidget):
    """Lightweight transparent dimming overlay for picking the live subtitle/chat region without freezing games."""

    region_selected = pyqtSignal(QRect, object)  # screen-local QRect, QScreen
    cancelled = pyqtSignal()

    def __init__(self):
        super().__init__(None)
        self._theme: ThemeSpec = get_theme("violet")
        self._ui_style: str = "glass"
        self._screen: Optional[QScreen] = None
        self._selecting = False
        self._start_pt = QPoint()
        self._end_pt = QPoint()
        self._rect = QRect()

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setCursor(QCursor(Qt.CursorShape.CrossCursor))
        self.setMouseTracking(True)

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        self.update()

    def apply_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self.update()

    def begin(self) -> None:
        cursor_pos = QCursor.pos()
        screen = QApplication.screenAt(cursor_pos) or QApplication.primaryScreen()
        if not screen:
            return
        self._screen = screen
        self._selecting = False
        self._rect = QRect()
        self.setGeometry(screen.geometry())
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            self.cancelled.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.hide()
            self.cancelled.emit()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._selecting = True
            self._start_pt = event.position().toPoint()
            self._end_pt = self._start_pt
            self._rect = QRect(self._start_pt, self._end_pt).normalized()
            self.update()

    def mouseMoveEvent(self, event) -> None:
        if self._selecting:
            self._end_pt = event.position().toPoint()
            self._rect = QRect(self._start_pt, self._end_pt).normalized()
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._selecting:
            self._selecting = False
            self._end_pt = event.position().toPoint()
            self._rect = QRect(self._start_pt, self._end_pt).normalized()
            self.hide()
            if self._rect.width() >= 20 and self._rect.height() >= 14 and self._screen is not None:
                self.region_selected.emit(QRect(self._rect), self._screen)
            else:
                self.cancelled.emit()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        dim = QColor(8, 10, 18, 108)
        if not self._rect.isEmpty():
            sel_rf = QRectF(self._rect)
            radius = min(12.0, sel_rf.width() * 0.25, sel_rf.height() * 0.25)
            full_path = QPainterPath()
            full_path.addRect(QRectF(self.rect()))
            sel_path = QPainterPath()
            sel_path.addRoundedRect(sel_rf, radius, radius)
            p.fillPath(full_path.subtracted(sel_path), dim)

            accent_q = QColor(self._theme.accent)
            swatch2_q = QColor(self._theme.swatch2)

            # Minimalist soft outer halo + thin rounded gradient border
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(accent_q.red(), accent_q.green(), accent_q.blue(), 42), 4.0))
            p.drawRoundedRect(sel_rf, radius, radius)

            border_grad = QLinearGradient(sel_rf.topLeft(), sel_rf.bottomRight())
            border_grad.setColorAt(0.0, QColor(accent_q.red(), accent_q.green(), accent_q.blue(), 225))
            border_grad.setColorAt(1.0, QColor(swatch2_q.red(), swatch2_q.green(), swatch2_q.blue(), 225))
            p.setPen(QPen(QBrush(border_grad), 1.6))
            p.drawRoundedRect(sel_rf, radius, radius)

            # Live dimension tag
            dim_txt = f"{self._rect.width()} × {self._rect.height()}"
            tag_rect = QRectF(sel_rf.left(), max(8.0, sel_rf.top() - 28.0), 94.0, 22.0)
            p.setPen(QPen(QColor(accent_q.red(), accent_q.green(), accent_q.blue(), 150), 1.0))
            p.setBrush(QColor(*self._theme.bg_top, 232))
            p.drawRoundedRect(tag_rect, 8, 8)
            p.setPen(QColor(self._theme.text_primary))
            p.setFont(QFont("Segoe UI Variable", 8, QFont.Weight.DemiBold))
            p.drawText(tag_rect, Qt.AlignmentFlag.AlignCenter, dim_txt)
        else:
            p.fillRect(self.rect(), dim)

        # Top minimalist instruction pill
        t = self._theme
        pal = resolve_style_palette(self._ui_style, t)
        pill_w, pill_h = 430, 36
        pill_rect = QRectF((self.width() - pill_w) / 2, 22, pill_w, pill_h)
        pill_r = 6.0 if self._ui_style == "obsidian" else (9.0 if self._ui_style == "tactile" else 18.0)
        if self._ui_style == "glass":
            p.setPen(QPen(QColor(*t.border_rgba), 1.2))
            p.setBrush(QColor(*t.bg_top, 238 if t.is_light else 220))
        else:
            p.setPen(QPen(parse_qcolor(pal.border), 1.8 if self._ui_style == "tactile" else 1.0))
            p.setBrush(parse_qcolor(pal.surface_bg))
        p.drawRoundedRect(pill_rect, pill_r, pill_r)

        logo_pm = render_themed_logo_pixmap(18, t, glow=False, ui_style=self._ui_style)
        p.drawPixmap(int(pill_rect.left() + 14), int(pill_rect.top() + (pill_h - 18) / 2), logo_pm)

        p.setPen(parse_qcolor(pal.text_primary))
        p.setFont(QFont("Segoe UI Variable", 10, QFont.Weight.DemiBold))
        p.drawText(
            pill_rect.adjusted(26, 0, -10, 0),
            Qt.AlignmentFlag.AlignCenter,
            tr("live.pill"),
        )


class _CrossfadeTextWidget(QWidget):
    """Lightweight QPainter text widget with smooth 135ms cross-fade + slide-up + 140ms accent highlight (game-FPS safe)."""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._text: str = text
        self._prev_text: str = ""
        self._fade: float = 1.0
        self._highlight_t: float = 1.0
        self._theme: ThemeSpec = get_theme("violet")
        self._ui_style: str = "glass"
        self._color: QColor = QColor(self._theme.text_primary)
        self._font: QFont = QFont("Segoe UI Variable", 15, QFont.Weight.DemiBold)
        sp = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

    def apply_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self.apply_theme(self._theme)

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        pal = resolve_style_palette(self._ui_style, theme)
        self._color = parse_qcolor(pal.text_primary)
        self.update()

    def setText(self, text: str) -> None:
        if text == self._text:
            return
        self._prev_text = self._text
        self._text = text
        self._fade = 0.0
        self._highlight_t = 0.0
        self.updateGeometry()
        CLOCK_144.add(self._step_fade)
        self.update()

    def text(self) -> str:
        return self._text

    def set_text_color(self, color: QColor) -> None:
        self._color = color
        self.update()

    def _step_fade(self, dt: float) -> bool:
        self._fade = min(1.0, self._fade + dt / 0.135)
        self._highlight_t = min(1.0, self._highlight_t + dt / 0.140)
        self.update()
        if self._fade >= 1.0:
            self._prev_text = ""
        return self._fade < 1.0 or self._highlight_t < 1.0

    def hideEvent(self, event) -> None:
        CLOCK_144.remove(self._step_fade)
        super().hideEvent(event)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        w = max(80, width - 4)
        fm = QFontMetrics(self._font)
        r = fm.boundingRect(0, 0, w, 10000, int(Qt.TextFlag.TextWordWrap), self._text or " ")
        return max(28, r.height() + 8)

    def sizeHint(self) -> QSize:
        w = max(240, self.width())
        return QSize(w, self.heightForWidth(w))

    def minimumSizeHint(self) -> QSize:
        return QSize(120, 28)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(self._font)
        rect = QRectF(2.0, 2.0, max(1.0, self.width() - 4.0), max(1.0, self.height() - 4.0))
        flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap)

        # Fast 140ms soft translucent accent highlight wave behind new text
        if self._highlight_t < 1.0:
            ht = self._highlight_t
            fade_env = min(1.0, ht * 5.0) * ((1.0 - ht) ** 1.25)
            accent_q = QColor(self._theme.accent)
            swatch2_q = QColor(self._theme.swatch2)
            base_alpha = 46 if not self._theme.is_light else 36
            a_peak = max(0, min(255, int(base_alpha * fade_env)))
            a_mid = max(0, min(255, int(base_alpha * 0.72 * fade_env)))
            if a_peak > 0:
                sweep_cx = rect.left() + (-0.2 + 1.45 * ht) * rect.width()
                half_w = max(70.0, rect.width() * 0.42)
                wave = QLinearGradient(sweep_cx - half_w, 0.0, sweep_cx + half_w, 0.0)
                wave.setColorAt(0.0, QColor(accent_q.red(), accent_q.green(), accent_q.blue(), 0))
                wave.setColorAt(0.38, QColor(accent_q.red(), accent_q.green(), accent_q.blue(), a_peak))
                wave.setColorAt(0.66, QColor(swatch2_q.red(), swatch2_q.green(), swatch2_q.blue(), a_mid))
                wave.setColorAt(1.0, QColor(swatch2_q.red(), swatch2_q.green(), swatch2_q.blue(), 0))
                p.save()
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(wave)
                p.drawRoundedRect(rect.adjusted(0.0, 1.0, 0.0, -1.0), 8.0, 8.0)
                p.restore()

        if self._fade < 1.0 and self._prev_text:
            eased_prev = 1.0 - self._fade
            p.save()
            p.setOpacity(max(0.0, eased_prev))
            p.translate(0.0, -4.0 * self._fade)
            p.setPen(self._color)
            p.drawText(rect, flags, self._prev_text)
            p.restore()

        eased = 1.0 - (1.0 - self._fade) ** 3
        p.save()
        p.setOpacity(max(0.0, min(1.0, eased)))
        p.translate(0.0, (1.0 - eased) * 7.0)
        p.setPen(self._color)
        p.drawText(rect, flags, self._text)
        p.restore()


class LiveTranslateOverlay(QWidget):
    """Floating Always-on-Top live translation card with drag, resize, hover controls, and click-through."""

    reselect_requested = pyqtSignal()
    target_lang_changed = pyqtSignal(str)
    closed = pyqtSignal()

    RESIZE_MARGIN = 18

    def __init__(self):
        super().__init__(None)
        self._theme: ThemeSpec = get_theme("violet")
        self._ui_style: str = "glass"
        self._target_lang: str = "en"
        self._watch_rect = QRect()
        self._watch_screen: Optional[QScreen] = None

        self._paused = False
        self._click_through = False
        self._busy = False
        self._last_thumb: Optional[Image.Image] = None
        self._last_ocr_norm: str = ""
        self._last_ocr_text: str = ""
        self._last_translated_text: str = ""
        self._worker: Optional[_LiveOcrWorker] = None
        self._retranslate_worker: Optional[_LiveRetranslateWorker] = None

        self._dragging = False
        self._resizing = False
        self._resize_edges = Qt.Edge(0)
        self._drag_offset = QPoint()
        self._resize_start_pos = QPoint()
        self._resize_start_geo = QRect()
        self._hovered = False
        self._glass_applied = False
        self._live_pulse_phase = 0.0

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMinimumSize(440, 78)
        self.resize(540, 124)
        self.setMouseTracking(True)

        self._build_ui()
        self.apply_theme(self._theme)

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(1600)
        self._poll_timer.timeout.connect(self._poll_tick)

        self._hint_timer = QTimer(self)
        self._hint_timer.setSingleShot(True)
        self._hint_timer.timeout.connect(lambda: self.status_hint_lbl.hide())

        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)
        self._copy_reset_timer.timeout.connect(self._reset_copy_btn)

        self._copy_orig_reset_timer = QTimer(self)
        self._copy_orig_reset_timer.setSingleShot(True)
        self._copy_orig_reset_timer.timeout.connect(self._reset_copy_orig_btn)

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 12)
        layout.setSpacing(6)

        # Hover Control Bar (minimalist, visible on mouse hover)
        self.ctrl_bar = QWidget(self)
        self.ctrl_bar.setStyleSheet("background: transparent;")
        c_layout = QHBoxLayout(self.ctrl_bar)
        c_layout.setContentsMargins(0, 0, 0, 0)
        c_layout.setSpacing(6)

        self.logo_mark = AuraLogoWidget(size=16, theme=self._theme, glow=False, parent=self.ctrl_bar)
        c_layout.addWidget(self.logo_mark)

        self.live_lbl = QLabel(tr("live.badge_live"))
        c_layout.addWidget(self.live_lbl)
        c_layout.addStretch()

        self.lang_combo = LanguageComboBox(self.ctrl_bar, default_code=self._target_lang, compact=True)
        self.lang_combo.setFixedSize(145, 24)
        self.lang_combo.setToolTip(tr("live.lang_tt"))
        self.lang_combo.language_changed.connect(self._on_lang_changed)
        c_layout.addWidget(self.lang_combo)

        self.btn_copy = GlassButton("📋", radius=8, font_size=9, pad_x=0, pad_y=0)
        self.btn_copy.setFixedSize(26, 24)
        self.btn_copy.setToolTip(tr("live.copy_tt"))
        self.btn_copy.clicked.connect(self._copy_translated)
        c_layout.addWidget(self.btn_copy)

        self.btn_copy_orig = GlassButton("T", radius=8, font_size=9, bold=True, pad_x=0, pad_y=0)
        self.btn_copy_orig.setFixedSize(26, 24)
        self.btn_copy_orig.setToolTip(tr("live.copy_orig_tt"))
        self.btn_copy_orig.clicked.connect(self._copy_original)
        c_layout.addWidget(self.btn_copy_orig)

        self.btn_pause = GlassButton("⏸", radius=8, font_size=9, pad_x=0, pad_y=0)
        self.btn_pause.setFixedSize(26, 24)
        self.btn_pause.setToolTip(tr("live.pause_tt"))
        self.btn_pause.clicked.connect(self._toggle_pause)
        c_layout.addWidget(self.btn_pause)

        self.btn_passthrough = GlassButton("◎", radius=8, font_size=10, pad_x=0, pad_y=0)
        self.btn_passthrough.setFixedSize(26, 24)
        self.btn_passthrough.setToolTip(tr("live.passthrough_tt"))
        self.btn_passthrough.clicked.connect(lambda: self.set_click_through(True))
        c_layout.addWidget(self.btn_passthrough)

        self.btn_reselect = GlassButton("⛶", radius=8, font_size=10, pad_x=0, pad_y=0)
        self.btn_reselect.setFixedSize(26, 24)
        self.btn_reselect.setToolTip(tr("live.reselect_tt"))
        self.btn_reselect.clicked.connect(self._on_reselect)
        c_layout.addWidget(self.btn_reselect)

        self.btn_close = GlassButton("✕", radius=8, danger=True, font_size=9, pad_x=0, pad_y=0)
        self.btn_close.setFixedSize(26, 24)
        self.btn_close.setToolTip(tr("live.close_tt"))
        self.btn_close.clicked.connect(self.stop_live)
        c_layout.addWidget(self.btn_close)

        self.ctrl_bar.hide()
        layout.addWidget(self.ctrl_bar)

        # Transient status hint (e.g. click-through reminder)
        self.status_hint_lbl = QLabel("")
        self.status_hint_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_hint_lbl.hide()
        layout.addWidget(self.status_hint_lbl)

        # Scrollable live translation text
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setStyleSheet("background: transparent;")
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        text_host = QWidget()
        text_host.setStyleSheet("background: transparent;")
        t_layout = QVBoxLayout(text_host)
        t_layout.setContentsMargins(2, 0, 2, 0)
        t_layout.setSpacing(0)

        self.text_lbl = _CrossfadeTextWidget(tr("live.waiting"))
        t_layout.addWidget(self.text_lbl)
        t_layout.addStretch()

        self.scroll.setWidget(text_host)
        self.scroll.setMouseTracking(True)
        self.scroll.viewport().setMouseTracking(True)
        self.text_lbl.setMouseTracking(True)
        self.scroll.installEventFilter(self)
        self.scroll.viewport().installEventFilter(self)
        self.text_lbl.installEventFilter(self)
        layout.addWidget(self.scroll, 1)

    def apply_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self.apply_theme(self._theme)

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        t = theme
        sid = self._ui_style
        pal = resolve_style_palette(sid, t)
        self.logo_mark.set_ui_style(sid)
        self.logo_mark.apply_theme(t)
        self._update_live_badge()
        self.text_lbl.apply_ui_style(sid)
        self.text_lbl.apply_theme(t)
        self.status_hint_lbl.setStyleSheet(
            f'color: {pal.accent}; font-family: {EMOJI_FONT_FAMILY}; font-size: 10px; font-weight: 600;'
        )
        self.lang_combo.set_ui_style(sid)
        self.lang_combo.apply_theme(t)
        for btn in (self.btn_copy, self.btn_copy_orig, self.btn_pause, self.btn_passthrough, self.btn_reselect, self.btn_close):
            btn.apply_theme(t)
            btn.set_ui_style(sid)
            btn.set_light_mode(pal.is_light)
        if self._glass_applied and self.isVisible():
            apply_window_backdrop(int(self.winId()), sid, t)
        self.update()

    def apply_language(self) -> None:
        self._update_live_badge()
        self.lang_combo.setToolTip(tr("live.lang_tt"))
        self.btn_copy.setToolTip(tr("live.copy_tt"))
        self.btn_copy_orig.setToolTip(tr("live.copy_orig_tt"))
        self.btn_pause.setToolTip(tr("live.pause_tt"))
        self.btn_passthrough.setToolTip(tr("live.passthrough_tt"))
        self.btn_reselect.setToolTip(tr("live.reselect_tt"))
        self.btn_close.setToolTip(tr("live.close_tt"))
        if not self._last_ocr_text:
            self.text_lbl.setText(tr("live.waiting"))

    def set_target_lang(self, lang: str) -> None:
        self._target_lang = lang or "en"
        self.lang_combo.set_selected_code(self._target_lang, emit=False)

    def _on_lang_changed(self, code: str) -> None:
        self._target_lang = code or "en"
        self._last_ocr_norm = ""
        self._last_thumb = None
        self.target_lang_changed.emit(self._target_lang)
        if self._last_ocr_text and self.isVisible():
            if self._retranslate_worker and self._retranslate_worker.isRunning():
                self._retranslate_worker.terminate()
                self._retranslate_worker.wait(150)
            self._retranslate_worker = _LiveRetranslateWorker(
                self._last_ocr_text, target_lang=self._target_lang, parent=self
            )
            self._retranslate_worker.finished_live.connect(self._on_worker_done)
            self._retranslate_worker.start()
        elif self.isVisible() and not self._paused:
            QTimer.singleShot(60, self._poll_tick)

    def _update_live_badge(self) -> None:
        if self._paused:
            self.live_lbl.setText(tr("live.badge_paused"))
            self.live_lbl.setStyleSheet(
                f'color: #fbbf24; font-family: {EMOJI_FONT_FAMILY}; font-size: 10px; font-weight: 700;'
            )
            self.btn_pause.setText("▶")
        else:
            self.live_lbl.setText(tr("live.badge_live"))
            self.live_lbl.setStyleSheet(
                f'color: #4ade80; font-family: {EMOJI_FONT_FAMILY}; font-size: 10px; font-weight: 700;'
            )
            self.btn_pause.setText("⏸")

    def start_watching(self, rect: QRect, screen: QScreen) -> None:
        self._watch_rect = QRect(rect)
        self._watch_screen = screen
        self._paused = False
        self._last_thumb = None
        self._last_ocr_norm = ""
        self._last_ocr_text = ""
        self._last_translated_text = ""
        self._update_live_badge()
        self.text_lbl.setText(tr("live.started"))

        # Position cleanly just above (or below) the selected subtitle area
        geo = screen.geometry()
        w = max(360, min(720, rect.width() + 40))
        h = 114
        self.resize(w, h)
        x = geo.left() + max(12, min(geo.width() - w - 12, rect.left()))
        y_above = geo.top() + rect.top() - h - 12
        y_below = geo.top() + rect.bottom() + 12
        if y_above >= geo.top() + 12:
            y = y_above
        elif y_below + h <= geo.bottom() - 12:
            y = y_below
        else:
            y = geo.top() + 24
        self.move(int(x), int(y))

        self.show()
        hwnd = int(self.winId())
        if not self._glass_applied:
            self._glass_applied = True
            apply_window_backdrop(hwnd, self._ui_style, self._theme)
        set_window_topmost(hwnd, True)
        set_window_exclude_from_capture(hwnd, True)
        self.set_click_through(False, announce=False)

        self._poll_timer.start()
        CLOCK_144.add(self._step_live_pulse)
        QTimer.singleShot(120, self._poll_tick)

    def _step_live_pulse(self, dt: float) -> bool:
        if not self.isVisible() or self._paused:
            return False
        self._live_pulse_phase = (self._live_pulse_phase + dt * 2.4) % math.tau
        self.update()
        return True

    def hideEvent(self, event) -> None:
        CLOCK_144.remove(self._step_live_pulse)
        super().hideEvent(event)

    def stop_live(self) -> None:
        self._poll_timer.stop()
        if self._worker and self._worker.isRunning():
            self._worker.terminate()
            self._worker.wait(150)
        self._busy = False
        self._click_through = False
        if self.isVisible():
            set_window_click_through(int(self.winId()), False)
        self.hide()
        self.closed.emit()

    def is_click_through(self) -> bool:
        return self._click_through

    def set_click_through(self, enabled: bool, announce: bool = True) -> None:
        self._click_through = bool(enabled)
        if self.isVisible():
            set_window_click_through(int(self.winId()), self._click_through)
        if self._click_through:
            self.ctrl_bar.hide()
            self._hovered = False
            if announce:
                self._show_status_hint(tr("live.passthrough_on"), 4200)
        else:
            if announce:
                self._show_status_hint(tr("live.passthrough_off"), 2200)
        self.update()

    def _show_status_hint(self, text: str, duration_ms: int = 3000) -> None:
        self.status_hint_lbl.setText(text)
        self.status_hint_lbl.show()
        self._hint_timer.start(duration_ms)

    def _reset_copy_btn(self) -> None:
        self.btn_copy.setText("📋")
        self.btn_copy.set_accent(None)

    def _reset_copy_orig_btn(self) -> None:
        self.btn_copy_orig.setText("T")
        self.btn_copy_orig.set_accent(None)

    def _copy_translated(self) -> None:
        text = (self._last_translated_text or self._last_ocr_text or "").strip()
        if not text:
            return
        QApplication.clipboard().setText(text)
        self.btn_copy.setText("✓")
        self.btn_copy.set_accent(QColor("#16a34a"))
        self._copy_reset_timer.start(1500)
        self._show_status_hint(tr("live.copied"), 1800)

    def _copy_original(self) -> None:
        text = (self._last_ocr_text or "").strip()
        if not text:
            return
        QApplication.clipboard().setText(text)
        self.btn_copy_orig.setText("✓")
        self.btn_copy_orig.set_accent(QColor("#16a34a"))
        self._copy_orig_reset_timer.start(1500)
        self._show_status_hint(tr("live.copied_orig"), 1800)

    def _toggle_pause(self) -> None:
        self._paused = not self._paused
        self._update_live_badge()
        if not self._paused:
            self._last_thumb = None
            CLOCK_144.add(self._step_live_pulse)
            QTimer.singleShot(100, self._poll_tick)
        else:
            CLOCK_144.remove(self._step_live_pulse)
            self.update()

    def _on_reselect(self) -> None:
        self._poll_timer.stop()
        self.reselect_requested.emit()

    def _poll_tick(self) -> None:
        if self._paused or self._busy or not self.isVisible() or self._watch_screen is None:
            return
        if self._watch_rect.isEmpty():
            return

        # Fast GDI capture of ONLY the watched rectangle (never freezes game!)
        r = self._watch_rect
        pm = self._watch_screen.grabWindow(0, r.x(), r.y(), r.width(), r.height())
        if pm.isNull():
            return

        tmp_path = Path(tempfile.gettempdir()) / "aura_live_ocr_crop.png"
        pm.save(str(tmp_path), "PNG")

        thumb = _compute_tiny_thumb(str(tmp_path))
        if not _images_significantly_different(self._last_thumb, thumb):
            tmp_path.unlink(missing_ok=True)
            return
        self._last_thumb = thumb

        self._busy = True
        self._worker = _LiveOcrWorker(
            str(tmp_path),
            last_ocr_norm=self._last_ocr_norm,
            target_lang=self._target_lang,
            parent=self,
        )
        self._worker.finished_live.connect(self._on_worker_done)
        self._worker.start()

    def _on_worker_done(self, ocr_text: str, translated: str, changed: bool) -> None:
        self._busy = False
        if not self.isVisible():
            return
        if changed and translated:
            self._last_ocr_text = ocr_text
            self._last_ocr_norm = _normalize_for_diff(ocr_text)
            self._last_translated_text = translated
            self.text_lbl.setText(translated)

    # --- Hover Controls, 8-Direction Resizing & Dragging ---
    def _edges_at(self, pt: QPoint) -> Qt.Edge:
        m = 10
        corner = self.RESIZE_MARGIN
        w, h = self.width(), self.height()
        edges = Qt.Edge(0)
        if pt.x() <= m or (pt.x() <= corner and (pt.y() <= corner or pt.y() >= h - corner)):
            edges |= Qt.Edge.LeftEdge
        elif pt.x() >= w - m or (pt.x() >= w - corner and (pt.y() <= corner or pt.y() >= h - corner)):
            edges |= Qt.Edge.RightEdge
        if pt.y() <= m or (pt.y() <= corner and (pt.x() <= corner or pt.x() >= w - corner)):
            edges |= Qt.Edge.TopEdge
        elif pt.y() >= h - m or (pt.y() >= h - corner and (pt.x() <= corner or pt.x() >= w - corner)):
            edges |= Qt.Edge.BottomEdge
        return edges

    def _update_cursor_for_pos(self, pt: QPoint) -> None:
        edges = self._edges_at(pt)
        if edges in (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge):
            self.setCursor(QCursor(Qt.CursorShape.SizeFDiagCursor))
        elif edges in (Qt.Edge.RightEdge | Qt.Edge.TopEdge, Qt.Edge.LeftEdge | Qt.Edge.BottomEdge):
            self.setCursor(QCursor(Qt.CursorShape.SizeBDiagCursor))
        elif edges in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
            self.setCursor(QCursor(Qt.CursorShape.SizeHorCursor))
        elif edges in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge):
            self.setCursor(QCursor(Qt.CursorShape.SizeVerCursor))
        else:
            self.setCursor(QCursor(Qt.CursorShape.SizeAllCursor))

    def _begin_drag_or_resize(self, local_pt: QPoint, global_pt: QPoint) -> bool:
        if self._click_through:
            return False
        edges = self._edges_at(local_pt)
        if edges != Qt.Edge(0):
            wh = self.windowHandle()
            if wh is not None and wh.startSystemResize(edges):
                return True
            self._resizing = True
            self._resize_edges = edges
            self._resize_start_pos = global_pt
            self._resize_start_geo = QRect(self.geometry())
            return True
        self._dragging = True
        self._drag_offset = global_pt - self.frameGeometry().topLeft()
        return True

    def _apply_manual_resize(self, global_pt: QPoint) -> None:
        delta = global_pt - self._resize_start_pos
        geo = QRect(self._resize_start_geo)
        min_w, min_h = self.minimumWidth(), self.minimumHeight()
        if self._resize_edges & Qt.Edge.LeftEdge:
            new_l = min(geo.right() - min_w + 1, geo.left() + delta.x())
            geo.setLeft(new_l)
        if self._resize_edges & Qt.Edge.RightEdge:
            geo.setRight(max(geo.left() + min_w - 1, geo.right() + delta.x()))
        if self._resize_edges & Qt.Edge.TopEdge:
            new_t = min(geo.bottom() - min_h + 1, geo.top() + delta.y())
            geo.setTop(new_t)
        if self._resize_edges & Qt.Edge.BottomEdge:
            geo.setBottom(max(geo.top() + min_h - 1, geo.bottom() + delta.y()))
        self.setGeometry(geo)

    def eventFilter(self, obj, event) -> bool:
        if not self._click_through and obj in (self.scroll, self.scroll.viewport(), self.text_lbl):
            et = event.type()
            if et == QEvent.Type.MouseMove:
                local_pt = self.mapFromGlobal(event.globalPosition().toPoint())
                if self._resizing:
                    self._apply_manual_resize(event.globalPosition().toPoint())
                    return True
                if self._dragging:
                    self.move(event.globalPosition().toPoint() - self._drag_offset)
                    return True
                self._update_cursor_for_pos(local_pt)
            elif et == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                g_pt = event.globalPosition().toPoint()
                local_pt = self.mapFromGlobal(g_pt)
                if self._begin_drag_or_resize(local_pt, g_pt):
                    return True
            elif et == QEvent.Type.MouseButtonRelease:
                self._dragging = False
                self._resizing = False
        return super().eventFilter(obj, event)

    def enterEvent(self, event) -> None:
        if not self._click_through:
            self._hovered = True
            self.ctrl_bar.show()
            self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if not self._dragging and not self._resizing:
            if self.lang_combo.is_popup_open() or self.lang_combo.hasFocus():
                super().leaveEvent(event)
                return
            self._hovered = False
            self.ctrl_bar.hide()
            self.setCursor(QCursor(Qt.CursorShape.ArrowCursor))
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if self._click_through:
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._begin_drag_or_resize(event.position().toPoint(), event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._click_through:
            return
        if self._resizing:
            self._apply_manual_resize(event.globalPosition().toPoint())
            event.accept()
            return
        if self._dragging:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        self._update_cursor_for_pos(event.position().toPoint())

    def mouseReleaseEvent(self, event) -> None:
        self._dragging = False
        self._resizing = False
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        t = self._theme
        pal = resolve_style_palette(self._ui_style, t)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)

        if self._ui_style == "obsidian":
            p.setPen(QPen(parse_qcolor(pal.accent if self._hovered else pal.border_hover), 1.1))
            p.setBrush(parse_qcolor(pal.window_bg))
            p.drawRoundedRect(rect, 6, 6)
        elif self._ui_style == "tactile":
            p.setPen(QPen(parse_qcolor(pal.accent if self._hovered else pal.border), 2.0))
            p.setBrush(parse_qcolor(pal.window_bg))
            p.drawRoundedRect(rect, 9, 9)
        else:
            alpha_top = 212 if t.is_light else (196 if self._hovered else 170)
            alpha_bot = 224 if t.is_light else (210 if self._hovered else 184)
            bg_grad = QLinearGradient(0, rect.top(), 0, rect.bottom())
            bg_grad.setColorAt(0.0, QColor(*t.bg_top, alpha_top))
            bg_grad.setColorAt(1.0, QColor(*t.bg_bot, alpha_bot))
            accent_q = QColor(t.accent)
            swatch2_q = QColor(t.swatch2)
            border_alpha = 210 if self._hovered else (95 if self._click_through else 142)
            border_grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            border_grad.setColorAt(0.0, QColor(accent_q.red(), accent_q.green(), accent_q.blue(), border_alpha))
            border_grad.setColorAt(1.0, QColor(swatch2_q.red(), swatch2_q.green(), swatch2_q.blue(), int(border_alpha * 0.72)))
            p.setPen(QPen(QBrush(border_grad), 1.3))
            p.setBrush(bg_grad)
            p.drawRoundedRect(rect, 14, 14)

        # Unobtrusive pulsing Live indicator dot in top-right when control bar is hidden
        if not self._hovered and not self._paused:
            dot_c = QPointF(self.width() - 12.0, 12.0)
            pulse = 0.5 + 0.5 * math.sin(self._live_pulse_phase)
            halo_r = 4.0 + pulse * 3.5
            halo = QRadialGradient(dot_c, halo_r)
            halo.setColorAt(0.0, QColor(74, 222, 128, int(135 * (1.0 - pulse * 0.4))))
            halo.setColorAt(1.0, QColor(74, 222, 128, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(halo)
            p.drawEllipse(dot_c, halo_r, halo_r)
            p.setBrush(QColor(74, 222, 128, 225))
            p.drawEllipse(dot_c, 2.7 + pulse * 0.4, 2.7 + pulse * 0.4)

        # Subtle bottom-right resize grip dots when hovered
        if self._hovered and not self._click_through:
            p.setPen(QPen(QColor(*t.border_rgba), 1.4))
            w, h = self.width(), self.height()
            p.drawLine(w - 13, h - 5, w - 5, h - 13)
            p.drawLine(w - 9, h - 5, w - 5, h - 9)


class LiveTranslateController(QObject):
    """Coordinates Alt+T hotkey, non-disruptive region selection, and the LiveTranslateOverlay."""

    target_lang_changed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._prev_hwnd: int = 0
        self._selector = _LiveRegionSelector()
        self._overlay = LiveTranslateOverlay()

        self._selector.region_selected.connect(self._on_region_selected)
        self._selector.cancelled.connect(self._on_cancelled)
        self._overlay.reselect_requested.connect(self._start_selection)
        self._overlay.target_lang_changed.connect(self.target_lang_changed.emit)

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._selector.apply_theme(theme)
        self._overlay.apply_theme(theme)

    def apply_ui_style(self, style_id: str) -> None:
        self._selector.apply_ui_style(style_id)
        self._overlay.apply_ui_style(style_id)

    def apply_language(self) -> None:
        self._selector.update()
        self._overlay.apply_language()

    def set_target_lang(self, lang: str) -> None:
        self._overlay.set_target_lang(lang)

    def trigger_hotkey(self) -> None:
        """Smart Alt+T behavior:
        - If click-through is ON -> turn click-through OFF to restore control immediately.
        - If selector is open -> cancel it.
        - Otherwise -> open region selector (remembering active game HWND).
        """
        if self._selector.isVisible():
            self._selector.hide()
            self._restore_prev_window()
            return
        if self._overlay.isVisible() and self._overlay.is_click_through():
            self._overlay.set_click_through(False, announce=True)
            return
        self._start_selection()

    def _start_selection(self) -> None:
        self._prev_hwnd = int(ctypes.windll.user32.GetForegroundWindow())
        self._selector.begin()

    def _on_region_selected(self, rect: QRect, screen: QScreen) -> None:
        self._overlay.start_watching(rect, screen)
        self._restore_prev_window()

    def _on_cancelled(self) -> None:
        self._restore_prev_window()

    def _restore_prev_window(self) -> None:
        if self._prev_hwnd:
            QTimer.singleShot(30, lambda hwnd=self._prev_hwnd: focus_window(hwnd))

    def stop(self) -> None:
        self._selector.hide()
        self._overlay.stop_live()
