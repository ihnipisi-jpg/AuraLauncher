import math
import re
import tempfile
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QKeyEvent,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ai_assistant import ask_gemini, generate_screenshot_questions
from i18n import get_short_language_name, tr
from launcher_styles import get_base_style_id, resolve_style_palette
from ocr_translate import recognize_text_windows_ocr, translate_to_russian
from themes import ThemeSpec, get_theme
from ui.media_fx import parse_qcolor
from ui.flow_layout import FlowLayout
from ui.widgets import AuraLogoWidget, CLOCK_144, GlassButton, LanguageComboBox, _damp, render_themed_logo_pixmap

EMOJI_FONT_FAMILY = '"Segoe UI Variable", "Segoe UI", "Segoe UI Emoji", "Segoe UI Symbol"'


class _AiShimmerWidget(QWidget):
    """Animated themed gradient shimmer placeholder while Gemini is thinking."""

    def __init__(self, theme: Optional[ThemeSpec] = None, parent=None):
        super().__init__(parent)
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._phase: float = 0.0
        self._running: bool = False
        self.setFixedHeight(64)

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        self.update()

    def start(self) -> None:
        self._running = True
        self._phase = 0.0
        self.show()
        CLOCK_144.add(self._step)

    def stop(self) -> None:
        self._running = False
        CLOCK_144.remove(self._step)
        self.hide()

    def hideEvent(self, event) -> None:
        CLOCK_144.remove(self._step)
        super().hideEvent(event)

    def _step(self, dt: float) -> bool:
        if not self._running or not self.isVisible():
            return False
        self._phase = (self._phase + dt * 1.45) % 2.0
        self.update()
        return True

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = self._theme
        accent = QColor(t.accent)
        swatch2 = QColor(t.swatch2)

        pulse = 0.5 + 0.5 * math.sin(self._phase * math.pi)
        dot_c = QPointF(9.0, 10.0)
        halo = QRadialGradient(dot_c, 7.0 + pulse * 3.0)
        halo.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(150 * (0.5 + 0.5 * pulse))))
        halo.setColorAt(1.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(halo)
        p.drawEllipse(dot_c, 8.0, 8.0)

        p.setBrush(accent)
        p.drawEllipse(dot_c, 3.2, 3.2)

        p.setPen(QColor(t.accent))
        p.setFont(QFont("Segoe UI Variable", 9, QFont.Weight.DemiBold))
        p.drawText(
            QRectF(20, 1, self.width() - 24, 18),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            tr("ai.thinking"),
        )

        w = max(80.0, float(self.width()) - 6.0)
        bars = [
            QRectF(2.0, 24.0, w * 0.94, 9.0),
            QRectF(2.0, 38.0, w * 0.78, 9.0),
            QRectF(2.0, 52.0, w * 0.54, 9.0),
        ]
        sweep_x = (self._phase - 0.5) * (w * 1.45)
        for idx, bar in enumerate(bars):
            base_col = QColor(15, 23, 42, 22) if t.is_light else QColor(255, 255, 255, 20)
            p.setBrush(base_col)
            p.drawRoundedRect(bar, 4.5, 4.5)

            shimmer = QLinearGradient(sweep_x - 75.0 + idx * 18.0, 0, sweep_x + 75.0 + idx * 18.0, 0)
            shimmer.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), 0))
            shimmer.setColorAt(0.45, QColor(accent.red(), accent.green(), accent.blue(), 95 if t.is_light else 125))
            shimmer.setColorAt(0.65, QColor(swatch2.red(), swatch2.green(), swatch2.blue(), 80 if t.is_light else 110))
            shimmer.setColorAt(1.0, QColor(swatch2.red(), swatch2.green(), swatch2.blue(), 0))
            p.setBrush(shimmer)
            p.drawRoundedRect(bar, 4.5, 4.5)


class _SwapLangButton(GlassButton):
    """Compact RU <-> EN swap button with smooth 180-degree rotation animation."""

    def __init__(self, parent=None):
        super().__init__("⇄", parent=parent, radius=9, font_size=11, bold=True, pad_x=0, pad_y=0)
        self.setFixedSize(32, 34)
        self._angle = 0.0
        self._angle_target = 0.0
        self.clicked.connect(self._spin)

    def _spin(self) -> None:
        self._angle_target += 180.0
        CLOCK_144.add(self._step_spin)

    def _step_spin(self, dt: float) -> bool:
        self._angle = _damp(self._angle, self._angle_target, 14.0, dt)
        if abs(self._angle - self._angle_target) < 0.35:
            self._angle = self._angle_target % 360.0
            self._angle_target = self._angle
            self.update()
            return False
        self.update()
        return True

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        scale = (1.0 - self._press * 0.055) * self._extra_scale
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

        p.save()
        p.translate(self.width() / 2, self.height() / 2)
        p.scale(scale, scale)
        p.translate(-self.width() / 2, -self.height() / 2)

        if self._light_mode:
            a_top = int(155 + self._hover * 55)
            a_bot = int(115 + self._hover * 45)
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            grad.setColorAt(0.0, QColor(255, 255, 255, min(255, a_top)))
            grad.setColorAt(1.0, QColor(226, 232, 240, min(255, a_bot)))
            rim_c = QColor(15, 23, 42, int(55 + self._hover * 65))
            txt_c = QColor(15, 23, 42, 235)
        else:
            a_top = int(28 + self._hover * 28)
            a_bot = int(14 + self._hover * 18)
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            grad.setColorAt(0.0, QColor(255, 255, 255, a_top))
            grad.setColorAt(1.0, QColor(255, 255, 255, a_bot))
            rim_c = QColor(255, 255, 255, int(90 + self._hover * 75))
            txt_c = QColor(255, 255, 255, 240)

        p.setPen(QPen(rim_c, 1.1))
        p.setBrush(grad)
        p.drawRoundedRect(rect, self._radius, self._radius)

        p.translate(rect.center())
        p.rotate(self._angle)
        p.translate(-rect.center())
        p.setPen(txt_c)
        p.setFont(self.font())
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, "⇄")
        p.restore()


class _CopyFeedbackButton(GlassButton):
    """Copy button that morphs into a bouncing green checkmark on click."""

    def __init__(
        self,
        label: Optional[str] = None,
        parent=None,
        copied_label: Optional[str] = None,
        radius: int = 9,
        font_size: int = 9,
        pad_x: int = 10,
        pad_y: int = 4,
    ):
        self._default_label = label if label is not None else tr("tr.copy")
        self._copied_label = copied_label if copied_label is not None else tr("tr.copied")
        super().__init__(self._default_label, parent=parent, radius=radius, font_size=font_size, pad_x=pad_x, pad_y=pad_y)
        self._pop_vel = 0.0
        self._reset_timer = QTimer(self)
        self._reset_timer.setSingleShot(True)
        self._reset_timer.timeout.connect(self.reset_state)

    def set_labels(self, default_label: str, copied_label: str) -> None:
        self._default_label = default_label
        self._copied_label = copied_label
        if not self._reset_timer.isActive():
            self.setText(self._default_label)

    def trigger_copied(self) -> None:
        self.setText(self._copied_label)
        self.set_accent(QColor("#16a34a"))
        self._extra_scale = 0.86
        self._pop_vel = 2.8
        CLOCK_144.add(self._step_pop)
        self._reset_timer.start(1800)

    def reset_state(self) -> None:
        self._reset_timer.stop()
        self.setText(self._default_label)
        self.set_accent(None)

    def _step_pop(self, dt: float) -> bool:
        acc = (1.0 - self._extra_scale) * 340.0 - self._pop_vel * 18.0
        self._pop_vel += acc * dt
        self._extra_scale += self._pop_vel * dt
        if abs(1.0 - self._extra_scale) < 0.002 and abs(self._pop_vel) < 0.02:
            self._extra_scale = 1.0
            self._pop_vel = 0.0
            self.update()
            return False
        self.update()
        return True


class _OcrTranslateWorker(QThread):
    finished_result = pyqtSignal(str, str, bool)  # original, translated, ok

    def __init__(self, img_path: str, target_lang: str = "en", parent=None):
        super().__init__(parent)
        self._img_path = img_path
        self._target_lang = target_lang or "en"

    def run(self) -> None:
        try:
            original = recognize_text_windows_ocr(self._img_path, target_lang=self._target_lang)
            if not original:
                self.finished_result.emit("", tr("tr.no_text"), False)
                return
            translated, ok, diag = translate_to_russian(original, target_lang=self._target_lang)
            if not ok:
                self.finished_result.emit(
                    original,
                    f"{original}\n\n" + tr("tr.err_translate", diag=diag),
                    False,
                )
            else:
                self.finished_result.emit(original, translated, True)
        except Exception as exc:
            self.finished_result.emit("", tr("tr.err_ocr", exc_type=type(exc).__name__, exc=exc), False)


class _RetranslateWorker(QThread):
    finished_result = pyqtSignal(str, str, bool)  # original, translated, ok

    def __init__(self, original_text: str, target_lang: str = "en", parent=None):
        super().__init__(parent)
        self._original_text = original_text
        self._target_lang = target_lang or "en"

    def run(self) -> None:
        try:
            translated, ok, diag = translate_to_russian(self._original_text, target_lang=self._target_lang)
            if not ok:
                self.finished_result.emit(
                    self._original_text,
                    f"{self._original_text}\n\n" + tr("tr.err_translate", diag=diag),
                    False,
                )
            else:
                self.finished_result.emit(self._original_text, translated, True)
        except Exception as exc:
            self.finished_result.emit(
                self._original_text,
                tr("tr.err_trans_exc", exc_type=type(exc).__name__, exc=exc),
                False,
            )


class _ReplyTranslateWorker(QThread):
    finished_reply = pyqtSignal(str, bool)  # translated_reply, ok

    def __init__(self, text: str, target_lang: str = "en", parent=None):
        super().__init__(parent)
        self._text = text
        self._target_lang = target_lang or "en"

    def run(self) -> None:
        try:
            translated, ok, diag = translate_to_russian(self._text, target_lang=self._target_lang)
            if ok:
                self.finished_reply.emit(translated, True)
            else:
                self.finished_reply.emit(tr("tr.err_translate", diag=diag), False)
        except Exception as exc:
            self.finished_reply.emit(tr("tr.err_trans_exc", exc_type=type(exc).__name__, exc=exc), False)


class _AiQueryWorker(QThread):
    finished_ai = pyqtSignal(str, bool)  # text_or_error, ok

    def __init__(self, prompt: str, api_key: str, model: str, image_path: Optional[str], parent=None):
        super().__init__(parent)
        self._prompt = prompt
        self._api_key = api_key
        self._model = model
        self._image_path = image_path

    def run(self) -> None:
        try:
            text, ok, err = ask_gemini(
                prompt=self._prompt,
                api_key=self._api_key,
                model=self._model,
                image_path=self._image_path,
            )
            self.finished_ai.emit(text if ok else err, ok)
        except Exception as exc:
            self.finished_ai.emit(tr("ai.err_exc", exc_type=type(exc).__name__, exc=exc), False)


class _AiSuggestionsWorker(QThread):
    finished_suggestions = pyqtSignal(list)  # list[str]

    def __init__(self, image_path: str, api_key: str, model: str, parent=None):
        super().__init__(parent)
        self._image_path = image_path
        self._api_key = api_key
        self._model = model

    def run(self) -> None:
        try:
            qs = generate_screenshot_questions(
                image_path=self._image_path,
                api_key=self._api_key,
                model=self._model,
            )
            self.finished_suggestions.emit(qs)
        except Exception:
            self.finished_suggestions.emit([])


class _AiAssistantPopup(QWidget):
    """Left-side compact 'ИИ' pill that expands into a minimalist Gemini input bar + answer area."""

    query_requested = pyqtSignal(str, bool)  # prompt, attach_screenshot
    expanded_changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._expanded = False
        self._answer_text = ""
        self._theme: ThemeSpec = get_theme("violet")
        self._ui_style: str = "glass"
        self._chip_buttons: list[GlassButton] = []
        self._reveal_chunks: list[str] = []
        self._reveal_idx: int = 0
        self._reveal_step: int = 1
        self._reveal_tick_count: int = 0
        self._reveal_timer = QTimer(self)
        self._reveal_timer.setInterval(18)
        self._reveal_timer.timeout.connect(self._step_reveal)

        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(0, 0, 0, 0)
        self._root_layout.setSpacing(0)

        # --- Compact Pill Button (collapsed state) ---
        self._pill_btn = GlassButton(
            tr("ai.pill"),
            accent=QColor("#6366f1"),
            radius=14,
            font_size=10,
            bold=True,
            pad_x=14,
            pad_y=7,
        )
        self._pill_btn.setToolTip(tr("ai.pill_tt"))
        self._pill_btn.clicked.connect(self.expand)
        self._root_layout.addWidget(self._pill_btn)

        # --- Minimalist Expanded AI Panel (input + arrow button, answer appears below) ---
        self._panel = QWidget(self)
        self._panel.setStyleSheet("background: transparent;")
        p_layout = QVBoxLayout(self._panel)
        p_layout.setContentsMargins(12, 10, 12, 10)
        p_layout.setSpacing(8)

        input_row = QHBoxLayout()
        input_row.setSpacing(8)
        self.prompt_input = QLineEdit()
        self.prompt_input.setPlaceholderText(tr("ai.prompt_ph"))
        self.prompt_input.setStyleSheet(
            f"""
            QLineEdit {{
                background-color: rgba(255, 255, 255, 0.10);
                border: 1px solid rgba(196, 181, 253, 0.42);
                border-radius: 12px;
                padding: 7px 12px;
                color: #ffffff;
                font-family: {EMOJI_FONT_FAMILY};
                font-size: 13px;
            }}
            QLineEdit:focus {{
                border: 1px solid rgba(196, 181, 253, 0.85);
                background-color: rgba(255, 255, 255, 0.15);
            }}
            """
        )
        self.prompt_input.returnPressed.connect(self._emit_prompt)
        input_row.addWidget(self.prompt_input, 1)

        self.send_btn = GlassButton(
            "→",
            accent=QColor("#6366f1"),
            radius=12,
            font_size=13,
            bold=True,
            pad_x=0,
            pad_y=0,
        )
        self.send_btn.setFixedSize(36, 34)
        self.send_btn.setToolTip(tr("ai.send_tt"))
        self.send_btn.clicked.connect(self._emit_prompt)
        input_row.addWidget(self.send_btn)
        p_layout.addLayout(input_row)

        # --- Dynamic AI-Generated Question Chips (populated right after selection!) ---
        self._chips_widget = QWidget(self._panel)
        self._chips_widget.setStyleSheet("background: transparent;")
        self._chips_layout = FlowLayout(self._chips_widget, margin=0, h_spacing=6, v_spacing=6)
        p_layout.addWidget(self._chips_widget)
        self._chips_widget.hide()

        self.scroll = QScrollArea(self._panel)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setStyleSheet("background: transparent;")

        resp_container = QWidget()
        resp_container.setStyleSheet("background: transparent;")
        r_layout = QVBoxLayout(resp_container)
        r_layout.setContentsMargins(2, 2, 2, 2)
        r_layout.setSpacing(4)

        self._shimmer = _AiShimmerWidget(theme=self._theme, parent=resp_container)
        self._shimmer.hide()
        r_layout.addWidget(self._shimmer)

        self.answer_lbl = QLabel("")
        self.answer_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.answer_lbl.setWordWrap(True)
        self.answer_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.answer_lbl.setStyleSheet(
            f'color: #f8fafc; font-family: {EMOJI_FONT_FAMILY}; font-size: 13px; font-weight: 400;'
        )
        r_layout.addWidget(self.answer_lbl)
        r_layout.addStretch()

        self.scroll.setWidget(resp_container)
        self.scroll.hide()
        p_layout.addWidget(self.scroll, 1)

        self._panel.hide()
        self._root_layout.addWidget(self._panel)
        self.apply_theme(self._theme)
        self.collapse()

    def apply_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self.apply_theme(self._theme)

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        t = theme
        sid = self._ui_style
        pal = resolve_style_palette(sid, t)
        accent_color = QColor(t.swatch if (sid == "glass" and not t.is_light) else ("#4f46e5" if sid == "glass" else pal.accent))
        self._pill_btn.apply_theme(t)
        self._pill_btn.set_ui_style(sid)
        self._pill_btn.set_accent(accent_color)
        self.send_btn.apply_theme(t)
        self.send_btn.set_ui_style(sid)
        self.send_btn.set_accent(accent_color)
        inp_r = 6 if sid == "obsidian" else (8 if sid == "tactile" else 12)
        inp_bw = "1.5px" if sid == "tactile" else "1px"
        self.prompt_input.setStyleSheet(
            f"""
            QLineEdit {{
                background-color: {pal.input_bg};
                border: {inp_bw} solid {pal.input_border};
                border-radius: {inp_r}px;
                padding: 7px 12px;
                color: {pal.text_primary};
                font-family: {EMOJI_FONT_FAMILY};
                font-size: 13px;
            }}
            QLineEdit:focus {{
                border: {inp_bw} solid {pal.input_focus_border};
                background-color: {pal.input_focus_bg};
            }}
            """
        )
        self.answer_lbl.setStyleSheet(
            f'color: {pal.text_primary}; font-family: {EMOJI_FONT_FAMILY}; font-size: 13px; font-weight: 400;'
        )
        self._shimmer.apply_theme(t)
        for b in self._chip_buttons:
            b.apply_theme(t)
            b.set_ui_style(sid)
            b.set_light_mode(pal.is_light)
        self.update()

    def is_expanded(self) -> bool:
        return self._expanded

    def apply_language(self) -> None:
        self._pill_btn.setText(tr("ai.pill"))
        self._pill_btn.setToolTip(tr("ai.pill_tt"))
        self.prompt_input.setPlaceholderText(tr("ai.prompt_ph"))
        self.send_btn.setToolTip(tr("ai.send_tt"))
        self._shimmer.update()

    def set_suggestions(self, questions: list[str]) -> None:
        while self._chips_layout.count():
            child = self._chips_layout.takeAt(0)
            if child and child.widget():
                child.widget().deleteLater()
        self._chip_buttons.clear()
        pal = resolve_style_palette(self._ui_style, self._theme)
        for q in questions[:5]:
            btn = GlassButton(q, radius=10, font_size=9, pad_x=10, pad_y=5)
            btn.apply_theme(self._theme)
            btn.set_ui_style(self._ui_style)
            btn.set_light_mode(pal.is_light)
            btn.clicked.connect(lambda _checked=False, text=q: self._emit_chip(text))
            self._chips_layout.addWidget(btn)
            self._chip_buttons.append(btn)
        self._chips_widget.setVisible(bool(questions) and not self.scroll.isVisible())
        self._chips_widget.adjustSize()
        if self._expanded and not self.scroll.isVisible():
            self._resize_for_answer()

    def _emit_chip(self, question: str) -> None:
        self.prompt_input.clear()
        self._chips_widget.hide()
        self.query_requested.emit(question, True)

    def reset_for_selection(self) -> None:
        self._reveal_timer.stop()
        self._shimmer.stop()
        self._answer_text = ""
        self.prompt_input.clear()
        self.answer_lbl.clear()
        self.answer_lbl.show()
        self.scroll.hide()
        self.set_suggestions([])
        self.send_btn.setEnabled(True)
        self.collapse()

    def collapse(self) -> None:
        self._reveal_timer.stop()
        self._shimmer.stop()
        self._expanded = False
        self._panel.hide()
        self._pill_btn.show()
        self.setFixedSize(84, 36)
        self.expanded_changed.emit()

    def hideEvent(self, event) -> None:
        self._reveal_timer.stop()
        self._shimmer.stop()
        super().hideEvent(event)

    def expand(self) -> None:
        self._expanded = True
        self._pill_btn.hide()
        self._panel.show()
        self.setMinimumSize(360, 56)
        self.setMaximumSize(700, 680)
        self._resize_for_answer()
        self.expanded_changed.emit()
        self.prompt_input.setFocus(Qt.FocusReason.ActiveWindowFocusReason)

    def set_loading(self) -> None:
        self._reveal_timer.stop()
        self._answer_text = ""
        self.send_btn.setEnabled(False)
        self._chips_widget.hide()
        self.answer_lbl.clear()
        self.answer_lbl.hide()
        self._shimmer.start()
        self.scroll.show()
        self._resize_for_answer()

    def set_answer(self, text: str, ok: bool) -> None:
        self._reveal_timer.stop()
        self._shimmer.stop()
        self.send_btn.setEnabled(True)
        self._answer_text = text if ok else ""
        self.answer_lbl.show()

        if ok and len(text) > 12:
            self._reveal_chunks = re.findall(r"\S+\s*", text) or [text]
            self._reveal_idx = 0
            self._reveal_tick_count = 0
            self._reveal_step = max(1, len(self._reveal_chunks) // 45)
            self.answer_lbl.setText("")
            self.scroll.setVisible(True)
            self._resize_for_answer()
            self._reveal_timer.start()
        else:
            self.answer_lbl.setText(text)
            self.scroll.setVisible(bool(text))
            self._resize_for_answer()

    def _step_reveal(self) -> None:
        if not self._reveal_chunks or self._reveal_idx >= len(self._reveal_chunks):
            self._reveal_timer.stop()
            self._resize_for_answer()
            return
        end_idx = min(len(self._reveal_chunks), self._reveal_idx + self._reveal_step)
        cur = self.answer_lbl.text() + "".join(self._reveal_chunks[self._reveal_idx:end_idx])
        self._reveal_idx = end_idx
        self._reveal_tick_count += 1
        self.answer_lbl.setText(cur)
        if self._reveal_idx >= len(self._reveal_chunks):
            self._reveal_timer.stop()
            self._resize_for_answer()
        elif self._reveal_tick_count % 3 == 0:
            self._resize_for_answer()

    def _resize_for_answer(self) -> None:
        if not self._expanded:
            return
        if not self.scroll.isVisible():
            target_w = 430
            chips_h = self._chips_layout.heightForWidth(target_w - 24) if self._chips_widget.isVisible() else 0
            target_h = max(60, 62 + chips_h)
            self.resize(target_w, target_h)
            self.expanded_changed.emit()
            return
        if self._shimmer.isVisible():
            target_w = 430
            target_h = 128
            self.resize(target_w, target_h)
            self.expanded_changed.emit()
            return
        parent_w = self.parent().width() if self.parent() else 1920
        parent_h = self.parent().height() if self.parent() else 1080
        max_w = min(640, int(parent_w * 0.44))
        max_h = min(640, int(parent_h * 0.76))
        full_len = max(len(self._answer_text), len(self.answer_lbl.text()))
        target_w = max(400, max_w if full_len > 260 else min(max_w, 480))
        inner_w = max(320, target_w - 36)
        self.answer_lbl.setFixedWidth(inner_w)
        ans_h = self.answer_lbl.heightForWidth(inner_w)
        target_h = min(max_h, max(104, ans_h + 84))
        self.resize(target_w, target_h)
        self.expanded_changed.emit()

    def _emit_prompt(self) -> None:
        prompt = self.prompt_input.text().strip()
        self.prompt_input.clear()
        self.query_requested.emit(prompt, True)

    def paintEvent(self, event) -> None:
        if not self._expanded:
            return
        t = self._theme
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        if self._ui_style == "obsidian":
            pal = resolve_style_palette("obsidian", t)
            p.setPen(QPen(parse_qcolor(pal.accent), 1.1))
            p.setBrush(parse_qcolor(pal.window_bg))
            p.drawRoundedRect(rect, 7, 7)
        elif self._ui_style == "tactile":
            pal = resolve_style_palette("tactile", t)
            p.setPen(QPen(parse_qcolor(pal.border), 2.0))
            p.setBrush(parse_qcolor(pal.window_bg))
            p.drawRoundedRect(rect, 10, 10)
        else:
            border_q = QColor(t.accent)
            p.setPen(QPen(QColor(border_q.red(), border_q.green(), border_q.blue(), 190), 1.3))
            p.setBrush(QColor(*t.bg_top, 244 if t.is_light else 240))
            p.drawRoundedRect(rect, 15, 15)


class _HistoryDrawerFrame(QWidget):
    """Themed sliding drawer container for recent translations."""

    def __init__(self, theme: Optional[ThemeSpec] = None, parent=None):
        super().__init__(parent)
        self._theme: ThemeSpec = theme or get_theme("violet")

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        self.update()

    def paintEvent(self, event) -> None:
        if self.height() < 6:
            return
        t = self._theme
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        bg = QColor(15, 23, 42, 14) if t.is_light else QColor(255, 255, 255, 11)
        accent_q = QColor(t.accent)
        border = QColor(accent_q.red(), accent_q.green(), accent_q.blue(), 80 if t.is_light else 90)
        p.setPen(QPen(border, 1.0))
        p.setBrush(bg)
        p.drawRoundedRect(rect, 12.0, 12.0)


class _TranslationPopup(QWidget):
    """Floating AURA dark-glass card showing translated text right next to the selection."""

    close_requested = pyqtSignal()
    size_changed = pyqtSignal()
    target_lang_changed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(720)
        self.setMaximumWidth(1440)
        self.setMaximumHeight(1040)
        self._translated_text = ""
        self._original_text = ""
        self._reply_translated_text = ""
        self._target_lang = "en"
        self._reply_worker: Optional[_ReplyTranslateWorker] = None
        self._theme: ThemeSpec = get_theme("violet")
        self._ui_style: str = "glass"
        self._flash_t: float = 1.0
        self._history: list[tuple[str, str]] = []
        self._history_open: bool = False
        self._history_anim_t: float = 0.0
        self._history_target_h: int = 0
        self._history_copy_btns: list[_CopyFeedbackButton] = []
        self._history_row_widgets: list[tuple[QWidget, QLabel]] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(8)
        self.logo_mark = AuraLogoWidget(size=20, theme=self._theme, glow=True, parent=self)
        header.addWidget(self.logo_mark)
        self.title_lbl = QLabel(tr("tr.title"))
        self.title_lbl.setStyleSheet(
            f'color: #a5b4fc; font-family: {EMOJI_FONT_FAMILY}; font-size: 13px; font-weight: 600;'
        )
        header.addWidget(self.title_lbl)
        header.addStretch()

        self.target_lang_combo = LanguageComboBox(self, default_code=self._target_lang, compact=True)
        self.target_lang_combo.setFixedSize(148, 28)
        self.target_lang_combo.setToolTip(tr("tr.lang_tt"))
        self.target_lang_combo.language_changed.connect(self._on_target_lang_picked)
        header.addWidget(self.target_lang_combo)

        self.history_btn = GlassButton(tr("tr.history_btn"), radius=9, font_size=9, pad_x=10, pad_y=4)
        self.history_btn.setCheckable(True)
        self.history_btn.setToolTip(tr("tr.history_tt"))
        self.history_btn.toggled.connect(self._toggle_history_drawer)
        self.history_btn.hide()
        header.addWidget(self.history_btn)

        self.reply_btn = GlassButton(tr("tr.reply_btn"), radius=9, font_size=9, pad_x=10, pad_y=4)
        self.reply_btn.setCheckable(True)
        self.reply_btn.setToolTip(tr("tr.reply_tt"))
        self.reply_btn.toggled.connect(self._toggle_reply_panel)
        self.reply_btn.hide()
        header.addWidget(self.reply_btn)

        self.copy_orig_btn = _CopyFeedbackButton(
            label=tr("tr.copy_orig"),
            copied_label=tr("tr.copied"),
            parent=self,
        )
        self.copy_orig_btn.setToolTip(tr("tr.copy_orig_tt"))
        self.copy_orig_btn.clicked.connect(self._copy_original_text)
        self.copy_orig_btn.hide()
        header.addWidget(self.copy_orig_btn)

        self.copy_btn = _CopyFeedbackButton(parent=self)
        self.copy_btn.setToolTip(tr("tr.copy_tt"))
        self.copy_btn.clicked.connect(self._copy_text)
        self.copy_btn.hide()
        header.addWidget(self.copy_btn)
        layout.addLayout(header)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setStyleSheet("background: transparent;")

        content = QWidget()
        content.setStyleSheet("background: transparent;")
        c_layout = QVBoxLayout(content)
        c_layout.setContentsMargins(0, 0, 0, 0)
        c_layout.setSpacing(10)

        self.result_lbl = QLabel(tr("tr.title_loading"))
        self.result_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.result_lbl.setWordWrap(True)
        self.result_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.result_lbl.setStyleSheet(
            f'color: #ffffff; font-family: {EMOJI_FONT_FAMILY}; font-size: 15px; font-weight: 500;'
        )
        c_layout.addWidget(self.result_lbl)

        self.orig_lbl = QLabel("")
        self.orig_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.orig_lbl.setWordWrap(True)
        self.orig_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.orig_lbl.setStyleSheet(
            f'color: rgba(148, 163, 184, 215); font-family: {EMOJI_FONT_FAMILY}; font-size: 12px;'
        )
        self.orig_lbl.hide()
        c_layout.addWidget(self.orig_lbl)
        c_layout.addStretch()

        self.scroll.setWidget(content)
        layout.addWidget(self.scroll)

        # --- Inline Reply Translator Section (toggled by "Reply") ---
        self.reply_panel = QWidget(self)
        self.reply_panel.setStyleSheet("background: transparent;")
        rp_layout = QVBoxLayout(self.reply_panel)
        rp_layout.setContentsMargins(0, 6, 0, 2)
        rp_layout.setSpacing(8)

        rp_input_row = QHBoxLayout()
        rp_input_row.setSpacing(6)

        self.reply_input = QLineEdit()
        self.reply_input.setMinimumHeight(34)
        self.reply_input.setPlaceholderText(tr("tr.reply_ph"))
        self.reply_input.returnPressed.connect(self._send_reply_translate)
        rp_input_row.addWidget(self.reply_input, 1)

        self.reply_swap_btn = _SwapLangButton(self)
        self.reply_swap_btn.setToolTip(tr("tr.reply_swap_tt"))
        self.reply_swap_btn.clicked.connect(self._swap_reply_lang)
        rp_input_row.addWidget(self.reply_swap_btn)

        self.reply_lang_combo = LanguageComboBox(self, default_code="en", compact=True)
        self.reply_lang_combo.setFixedSize(145, 34)
        rp_input_row.addWidget(self.reply_lang_combo)

        self.reply_send_btn = GlassButton(
            "→",
            accent=QColor("#6366f1"),
            radius=10,
            font_size=12,
            bold=True,
            pad_x=0,
            pad_y=0,
        )
        self.reply_send_btn.setFixedSize(36, 34)
        self.reply_send_btn.setToolTip(tr("tr.reply_send_tt"))
        self.reply_send_btn.clicked.connect(self._send_reply_translate)
        rp_input_row.addWidget(self.reply_send_btn)
        rp_layout.addLayout(rp_input_row)

        rp_out_row = QHBoxLayout()
        rp_out_row.setSpacing(8)
        self.reply_result_lbl = QLabel("")
        self.reply_result_lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.reply_result_lbl.setWordWrap(True)
        self.reply_result_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.reply_result_lbl.hide()
        rp_out_row.addWidget(self.reply_result_lbl, 1)

        self.reply_copy_btn = _CopyFeedbackButton(parent=self)
        self.reply_copy_btn.clicked.connect(self._copy_reply)
        self.reply_copy_btn.hide()
        rp_out_row.addWidget(self.reply_copy_btn, 0, Qt.AlignmentFlag.AlignTop)
        rp_layout.addLayout(rp_out_row)

        self.reply_panel.hide()
        layout.addWidget(self.reply_panel)

        # --- Sliding Translation History Drawer ---
        self._history_drawer = _HistoryDrawerFrame(theme=self._theme, parent=self)
        self._history_drawer.setMaximumHeight(0)
        hd_layout = QVBoxLayout(self._history_drawer)
        hd_layout.setContentsMargins(12, 10, 12, 10)
        hd_layout.setSpacing(8)

        hd_header = QHBoxLayout()
        hd_header.setSpacing(8)
        self._history_title_lbl = QLabel(tr("tr.history_title", count=0))
        hd_header.addWidget(self._history_title_lbl)
        hd_header.addStretch()
        self._history_clear_btn = GlassButton(tr("tr.history_clear"), radius=8, font_size=8, pad_x=8, pad_y=3)
        self._history_clear_btn.setToolTip(tr("tr.history_clear_tt"))
        self._history_clear_btn.clicked.connect(self._clear_history)
        hd_header.addWidget(self._history_clear_btn)
        hd_layout.addLayout(hd_header)

        self._history_empty_lbl = QLabel(tr("tr.history_empty"))
        self._history_empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hd_layout.addWidget(self._history_empty_lbl)

        self._history_scroll = QScrollArea(self._history_drawer)
        self._history_scroll.setWidgetResizable(True)
        self._history_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._history_scroll.setStyleSheet("background: transparent;")
        self._history_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._history_list_host = QWidget()
        self._history_list_host.setStyleSheet("background: transparent;")
        self._history_list_layout = QVBoxLayout(self._history_list_host)
        self._history_list_layout.setContentsMargins(0, 0, 2, 0)
        self._history_list_layout.setSpacing(6)
        self._history_list_layout.addStretch()
        self._history_scroll.setWidget(self._history_list_host)
        self._history_scroll.hide()
        hd_layout.addWidget(self._history_scroll, 1)

        self._history_drawer.hide()
        layout.addWidget(self._history_drawer)

        self.hint_lbl = QLabel(tr("tr.hint"))
        layout.addWidget(self.hint_lbl)
        self.apply_theme(self._theme)

    def _on_target_lang_picked(self, code: str) -> None:
        self._target_lang = code
        self.target_lang_changed.emit(code)

    def set_target_lang(self, code: str) -> None:
        self._target_lang = code or "en"
        self.target_lang_combo.set_selected_code(self._target_lang, emit=False)

    def apply_language(self) -> None:
        self.target_lang_combo.setToolTip(tr("tr.lang_tt"))
        self.history_btn.setText(tr("tr.history_btn"))
        self.history_btn.setToolTip(tr("tr.history_tt"))
        self.reply_btn.setText(tr("tr.reply_btn"))
        self.reply_btn.setToolTip(tr("tr.reply_tt"))
        self.copy_orig_btn.set_labels(tr("tr.copy_orig"), tr("tr.copied"))
        self.copy_orig_btn.setToolTip(tr("tr.copy_orig_tt"))
        self.copy_btn.set_labels(tr("tr.copy"), tr("tr.copied"))
        self.copy_btn.setToolTip(tr("tr.copy_tt"))
        self.reply_copy_btn.set_labels(tr("tr.copy"), tr("tr.copied"))
        self.reply_input.setPlaceholderText(tr("tr.reply_ph"))
        self.reply_swap_btn.setToolTip(tr("tr.reply_swap_tt"))
        self.reply_send_btn.setToolTip(tr("tr.reply_send_tt"))
        self._history_title_lbl.setText(tr("tr.history_title", count=len(self._history)))
        self._history_clear_btn.setText(tr("tr.history_clear"))
        self._history_clear_btn.setToolTip(tr("tr.history_clear_tt"))
        self._history_empty_lbl.setText(tr("tr.history_empty"))
        self.hint_lbl.setText(tr("tr.hint"))
        self._refresh_history_ui()

    def apply_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self.apply_theme(self._theme)

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        t = theme
        sid = self._ui_style
        pal = resolve_style_palette(sid, t)
        accent_hex = pal.accent if sid != "glass" else (t.swatch if not t.is_light else "#4f46e5")
        inp_r = 6 if sid == "obsidian" else (8 if sid == "tactile" else 10)
        inp_bw = "1.5px" if sid == "tactile" else "1px"
        self.logo_mark.set_ui_style(sid)
        self.logo_mark.apply_theme(t)
        self.title_lbl.setStyleSheet(
            f'color: {pal.accent}; font-family: {EMOJI_FONT_FAMILY}; font-size: 13px; font-weight: 600;'
        )
        self.result_lbl.setStyleSheet(
            f'color: {pal.text_primary}; font-family: {EMOJI_FONT_FAMILY}; font-size: 15px; font-weight: 500;'
        )
        self.orig_lbl.setStyleSheet(
            f'color: {pal.text_muted}; font-family: {EMOJI_FONT_FAMILY}; font-size: 12px;'
        )
        self.hint_lbl.setStyleSheet(
            f'color: {pal.text_muted}; font-family: {EMOJI_FONT_FAMILY}; font-size: 10px;'
        )
        self.reply_input.setStyleSheet(
            f"""
            QLineEdit {{
                background-color: {pal.input_bg};
                border: {inp_bw} solid {pal.input_border};
                border-radius: {inp_r}px;
                padding: 4px 12px;
                color: {pal.text_primary};
                font-family: {EMOJI_FONT_FAMILY};
                font-size: 13px;
            }}
            QLineEdit:focus {{
                border: {inp_bw} solid {pal.input_focus_border};
                background-color: {pal.input_focus_bg};
            }}
            """
        )
        self.target_lang_combo.set_ui_style(sid)
        self.target_lang_combo.apply_theme(t)
        self.reply_lang_combo.set_ui_style(sid)
        self.reply_lang_combo.apply_theme(t)
        self.scroll.setStyleSheet(
            f"""
            QScrollArea {{ background: transparent; }}
            QScrollBar:vertical {{
                background: {pal.sb_bg};
                width: 8px;
                margin: 2px;
                border-radius: 4px;
            }}
            QScrollBar::handle:vertical {{
                background: {pal.sb_handle};
                border-radius: 4px;
                min-height: 28px;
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
        self.reply_result_lbl.setStyleSheet(
            f'color: {pal.text_primary}; font-family: {EMOJI_FONT_FAMILY}; font-size: 13px; font-weight: 500;'
        )
        for btn in (self.history_btn, self.reply_btn, self.reply_swap_btn, self.copy_orig_btn, self.copy_btn, self.reply_copy_btn, self._history_clear_btn):
            btn.apply_theme(t)
            btn.set_ui_style(sid)
            btn.set_light_mode(pal.is_light)
        self.reply_send_btn.apply_theme(t)
        self.reply_send_btn.set_ui_style(sid)
        self.reply_send_btn.set_accent(QColor(accent_hex))
        self._history_drawer.apply_theme(t)
        self._history_title_lbl.setStyleSheet(
            f'color: {pal.accent}; font-family: {EMOJI_FONT_FAMILY}; font-size: 11px; font-weight: 600;'
        )
        self._history_empty_lbl.setStyleSheet(
            f'color: {pal.text_muted}; font-family: {EMOJI_FONT_FAMILY}; font-size: 12px; padding: 6px 0;'
        )
        row_bg = pal.surface_bg if sid != "glass" else ("rgba(15, 23, 42, 0.05)" if t.is_light else "rgba(255, 255, 255, 0.06)")
        row_border = pal.border if sid != "glass" else ("rgba(15, 23, 42, 0.10)" if t.is_light else "rgba(255, 255, 255, 0.10)")
        row_r = 6 if sid == "obsidian" else (8 if sid == "tactile" else 9)
        for row_w, lbl in self._history_row_widgets:
            row_w.setStyleSheet(
                f"QWidget {{ background-color: {row_bg}; border: 1px solid {row_border}; border-radius: {row_r}px; }}"
            )
            lbl.setStyleSheet(
                f'color: {pal.text_primary}; background: transparent; border: none; '
                f'font-family: {EMOJI_FONT_FAMILY}; font-size: 12px; font-weight: 400;'
            )
        for cbtn in self._history_copy_btns:
            cbtn.apply_theme(t)
            cbtn.set_ui_style(sid)
            cbtn.set_light_mode(pal.is_light)
        self.update()

    def _compute_history_drawer_target_height(self) -> int:
        count = len(self._history)
        if count == 0:
            return 84
        return min(230, max(96, 46 + count * 46))

    def _toggle_history_drawer(self, checked: bool) -> None:
        self._history_open = bool(checked)
        self._history_target_h = self._compute_history_drawer_target_height()
        if self._history_open:
            self._history_drawer.show()
        CLOCK_144.add(self._step_history_drawer)

    def _step_history_drawer(self, dt: float) -> bool:
        step = dt / 0.180
        if self._history_open:
            self._history_anim_t = min(1.0, self._history_anim_t + step)
        else:
            self._history_anim_t = max(0.0, self._history_anim_t - step)

        t = self._history_anim_t
        eased = t * t * (3.0 - 2.0 * t)
        cur_h = int(round(self._history_target_h * eased))
        self._history_drawer.setMaximumHeight(cur_h)
        self._recompute_height()

        if self._history_open and self._history_anim_t >= 1.0:
            self._history_drawer.setMaximumHeight(self._history_target_h)
            self._recompute_height()
            return False
        if not self._history_open and self._history_anim_t <= 0.0:
            self._history_drawer.setMaximumHeight(0)
            self._history_drawer.hide()
            self._recompute_height()
            return False
        return True

    def _clear_history(self) -> None:
        self._history.clear()
        self._refresh_history_ui()
        if self._history_open:
            self._history_target_h = self._compute_history_drawer_target_height()
            self._history_drawer.setMaximumHeight(self._history_target_h)
            self._recompute_height()

    def _copy_history_item(self, full_text: str, btn: _CopyFeedbackButton) -> None:
        if full_text:
            QApplication.clipboard().setText(full_text)
            btn.trigger_copied()

    def _refresh_history_ui(self) -> None:
        t = self._theme
        count = len(self._history)
        self._history_title_lbl.setText(tr("tr.history_title", count=count))
        self._history_clear_btn.setEnabled(count > 0)

        while self._history_list_layout.count() > 1:
            item = self._history_list_layout.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        self._history_copy_btns.clear()
        self._history_row_widgets.clear()

        if count == 0:
            self._history_scroll.hide()
            self._history_empty_lbl.show()
            return

        self._history_empty_lbl.hide()
        self._history_scroll.show()

        row_bg = "rgba(15, 23, 42, 0.05)" if t.is_light else "rgba(255, 255, 255, 0.06)"
        row_border = "rgba(15, 23, 42, 0.10)" if t.is_light else "rgba(255, 255, 255, 0.10)"

        for _orig, full_tr in self._history:
            row = QWidget(self._history_list_host)
            row.setStyleSheet(
                f"QWidget {{ background-color: {row_bg}; border: 1px solid {row_border}; border-radius: 9px; }}"
            )
            r_layout = QHBoxLayout(row)
            r_layout.setContentsMargins(10, 6, 8, 6)
            r_layout.setSpacing(8)

            flat = re.sub(r"\s+", " ", full_tr).strip()
            snippet = flat if len(flat) <= 120 else flat[:117].rstrip() + "…"
            lbl = QLabel(snippet)
            lbl.setTextFormat(Qt.TextFormat.PlainText)
            lbl.setWordWrap(True)
            lbl.setMaximumHeight(36)
            lbl.setToolTip(full_tr)
            lbl.setStyleSheet(
                f'color: {t.text_primary}; background: transparent; border: none; '
                f'font-family: {EMOJI_FONT_FAMILY}; font-size: 12px; font-weight: 400;'
            )
            r_layout.addWidget(lbl, 1)

            cbtn = _CopyFeedbackButton(
                "📋",
                parent=row,
                copied_label="✓",
                radius=8,
                font_size=9,
                pad_x=0,
                pad_y=0,
            )
            cbtn.setFixedSize(30, 26)
            cbtn.setToolTip(tr("tr.history_copy_tt"))
            cbtn.apply_theme(t)
            cbtn.set_ui_style(self._ui_style)
            cbtn.set_light_mode(resolve_style_palette(self._ui_style, t).is_light)
            cbtn.clicked.connect(lambda _checked=False, txt=full_tr, b=cbtn: self._copy_history_item(txt, b))
            r_layout.addWidget(cbtn, 0, Qt.AlignmentFlag.AlignVCenter)

            self._history_list_layout.insertWidget(self._history_list_layout.count() - 1, row)
            self._history_copy_btns.append(cbtn)
            self._history_row_widgets.append((row, lbl))

    def _step_flash(self, dt: float) -> bool:
        self._flash_t = min(1.0, self._flash_t + dt / 0.150)
        self.update()
        return self._flash_t < 1.0

    def hideEvent(self, event) -> None:
        CLOCK_144.remove(self._step_flash)
        CLOCK_144.remove(self._step_history_drawer)
        super().hideEvent(event)

    def _swap_reply_lang(self) -> None:
        cur = self.reply_lang_combo.selected_code()
        alt = self._target_lang if self._target_lang != "en" else "ru"
        target = alt if cur == "en" else "en"
        self.reply_lang_combo.set_selected_code(target, emit=False)

    def _toggle_reply_panel(self, checked: bool) -> None:
        self.reply_panel.setVisible(checked)
        if checked:
            self.reply_input.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        self._recompute_height()

    def _send_reply_translate(self) -> None:
        text = self.reply_input.text().strip()
        if not text:
            self.reply_input.setFocus()
            return
        if self._reply_worker and self._reply_worker.isRunning():
            self._reply_worker.terminate()
            self._reply_worker.wait(150)

        target_lang = self.reply_lang_combo.selected_code() or "en"
        self.reply_send_btn.setEnabled(False)
        self.reply_copy_btn.hide()
        self.reply_result_lbl.setText(tr("tr.reply_translating"))
        self.reply_result_lbl.show()
        self._recompute_height()

        self._reply_worker = _ReplyTranslateWorker(text, target_lang=target_lang, parent=self)
        self._reply_worker.finished_reply.connect(self._on_reply_done)
        self._reply_worker.start()

    def _on_reply_done(self, translated: str, ok: bool) -> None:
        self.reply_send_btn.setEnabled(True)
        self._reply_translated_text = translated if ok else ""
        self.reply_result_lbl.setText(translated)
        self.reply_result_lbl.show()
        self.reply_copy_btn.setVisible(ok and bool(translated))
        self.reply_copy_btn.reset_state()
        self._recompute_height()

    def _copy_reply(self) -> None:
        if self._reply_translated_text:
            QApplication.clipboard().setText(self._reply_translated_text)
            self.reply_copy_btn.trigger_copied()

    def _recompute_height(self) -> None:
        parent_h = self.parent().height() if self.parent() else 1080
        max_h = min(980, int(parent_h * 0.88))
        inner_w = max(320, self.width() - 60)
        res_h = self.result_lbl.heightForWidth(inner_w)
        orig_h = self.orig_lbl.heightForWidth(inner_w) + 12 if self.orig_lbl.isVisible() else 0
        reply_h = 0
        if self.reply_panel.isVisible():
            reply_h += 68
            if self.reply_result_lbl.isVisible():
                reply_inner = max(200, inner_w - 110)
                self.reply_result_lbl.setFixedWidth(reply_inner)
                reply_h += max(28, self.reply_result_lbl.heightForWidth(reply_inner) + 14)
        history_h = 0
        if self._history_drawer.isVisible() and self._history_drawer.maximumHeight() > 0:
            history_h = self._history_drawer.maximumHeight() + 12
        target_h = min(max_h, max(160, res_h + orig_h + reply_h + history_h + 122))
        self.resize(self.width(), target_h)
        self.size_changed.emit()

    def set_loading(self) -> None:
        self._translated_text = ""
        self._original_text = ""
        self._reply_translated_text = ""
        self._flash_t = 1.0
        CLOCK_144.remove(self._step_flash)
        CLOCK_144.remove(self._step_history_drawer)
        lang_name = get_short_language_name(self._target_lang)
        self.title_lbl.setText(tr("tr.title_loading"))
        self.result_lbl.setText(tr("tr.loading_body", lang=lang_name))
        self.orig_lbl.hide()
        self.copy_orig_btn.hide()
        self.copy_btn.hide()
        self.history_btn.blockSignals(True)
        self.history_btn.setChecked(False)
        self.history_btn.blockSignals(False)
        self.history_btn.hide()
        self._history_open = False
        self._history_anim_t = 0.0
        self._history_drawer.setMaximumHeight(0)
        self._history_drawer.hide()
        self.reply_btn.blockSignals(True)
        self.reply_btn.setChecked(False)
        self.reply_btn.blockSignals(False)
        self.reply_btn.hide()
        self.reply_panel.hide()
        self.reply_input.clear()
        self.reply_result_lbl.hide()
        self.reply_copy_btn.hide()
        self.adjustSize()

    def set_result(self, original: str, translated: str, ok: bool, selection_width: int = 0) -> None:
        self._original_text = (original or "").strip()
        self._translated_text = translated if ok else original
        self.title_lbl.setText(tr("tr.title") if ok else tr("tr.ocr_title"))
        self.result_lbl.setText(translated)
        is_distinct_orig = (
            bool(self._original_text)
            and ok
            and self._original_text.lower() != (self._translated_text or "").strip().lower()
        )
        if is_distinct_orig:
            preview = original if len(original) <= 1200 else original[:1200].rstrip() + "..."
            self.orig_lbl.setText(tr("tr.orig_prefix", text=preview))
            self.orig_lbl.show()
        else:
            self.orig_lbl.hide()
        self.copy_orig_btn.setVisible(is_distinct_orig)
        self.copy_orig_btn.reset_state()
        self.copy_btn.setVisible(bool(self._translated_text))
        self.copy_btn.reset_state()
        self.reply_btn.setVisible(True)
        self.history_btn.setVisible(True)

        if ok and translated:
            clean_tr = translated.strip()
            clean_orig = (original or "").strip()
            if clean_tr and (not self._history or self._history[0][1] != clean_tr):
                self._history.insert(0, (clean_orig, clean_tr))
                self._history = self._history[:10]
                self._refresh_history_ui()
                if self._history_open:
                    self._history_target_h = self._compute_history_drawer_target_height()
                    self._history_drawer.setMaximumHeight(self._history_target_h)
            self._flash_t = 0.0
            CLOCK_144.add(self._step_flash)

        # Dynamically size popup generously so large translations read comfortably without scrolling
        parent_w = self.parent().width() if self.parent() else 1920
        parent_h = self.parent().height() if self.parent() else 1080
        max_w = min(1320, int(parent_w * 0.82))
        max_h = min(980, int(parent_h * 0.88))

        lines = translated.splitlines() or [translated]
        line_count = len(lines)
        max_line_len = max((len(line) for line in lines), default=0)
        text_len = len(translated)

        if text_len > 450 or line_count >= 10 or max_line_len > 95:
            target_w = max_w
        elif text_len > 220 or line_count >= 6 or max_line_len > 68:
            target_w = min(max_w, 1020)
        elif text_len > 90 or line_count >= 3 or max_line_len > 42:
            target_w = min(max_w, 780)
        else:
            target_w = min(max_w, 720)

        if selection_width > 0:
            target_w = min(max_w, max(target_w, int(selection_width * 0.95)))
        target_w = max(self.minimumWidth(), target_w)

        inner_w = max(320, target_w - 60)
        self.result_lbl.setFixedWidth(inner_w)
        if self.orig_lbl.isVisible():
            self.orig_lbl.setFixedWidth(inner_w)

        res_h = self.result_lbl.heightForWidth(inner_w)
        orig_h = self.orig_lbl.heightForWidth(inner_w) + 12 if self.orig_lbl.isVisible() else 0
        target_h = min(max_h, max(160, res_h + orig_h + 122))
        self.resize(target_w, target_h)

    def _copy_original_text(self) -> None:
        if self._original_text:
            QApplication.clipboard().setText(self._original_text)
            self.copy_orig_btn.trigger_copied()

    def _copy_text(self) -> None:
        if self._translated_text:
            QApplication.clipboard().setText(self._translated_text)
            self.copy_btn.trigger_copied()

    def paintEvent(self, event) -> None:
        t = self._theme
        pal = resolve_style_palette(self._ui_style, t)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        border_q = parse_qcolor(pal.accent)
        swatch2_q = QColor(t.swatch2)
        popup_r = 7.0 if self._ui_style == "obsidian" else (10.0 if self._ui_style == "tactile" else 16.0)
        if self._ui_style == "obsidian":
            p.setPen(QPen(border_q, 1.1))
            p.setBrush(parse_qcolor(pal.window_bg))
        elif self._ui_style == "tactile":
            p.setPen(QPen(parse_qcolor(pal.border), 2.0))
            p.setBrush(parse_qcolor(pal.window_bg))
        else:
            p.setPen(QPen(QColor(border_q.red(), border_q.green(), border_q.blue(), 180), 1.4))
            p.setBrush(QColor(*t.bg_top, 244 if t.is_light else 238))
        p.drawRoundedRect(rect, popup_r, popup_r)

        # Subtle themed accent flash glow across translation area + crisp rim highlight
        if self._flash_t < 1.0:
            ft = self._flash_t
            fade = (1.0 - ft) ** 1.35
            clip_path = QPainterPath()
            clip_path.addRoundedRect(rect, 16.0, 16.0)
            p.save()
            p.setClipPath(clip_path)

            area = QRectF(self.scroll.geometry()).adjusted(-6.0, -4.0, 6.0, 4.0)
            if area.width() > 8 and area.height() > 8:
                sweep_cx = area.left() + (-0.15 + 1.35 * ft) * area.width()
                half_w = max(90.0, area.width() * 0.48)
                base_a = 34 if t.is_light else 46
                a1 = max(0, min(255, int(base_a * fade)))
                a2 = max(0, min(255, int(base_a * 0.7 * fade)))
                glow = QLinearGradient(sweep_cx - half_w, area.top(), sweep_cx + half_w, area.bottom())
                glow.setColorAt(0.0, QColor(border_q.red(), border_q.green(), border_q.blue(), 0))
                glow.setColorAt(0.42, QColor(border_q.red(), border_q.green(), border_q.blue(), a1))
                glow.setColorAt(0.68, QColor(swatch2_q.red(), swatch2_q.green(), swatch2_q.blue(), a2))
                glow.setColorAt(1.0, QColor(swatch2_q.red(), swatch2_q.green(), swatch2_q.blue(), 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(glow)
                p.drawRoundedRect(area, 12.0, 12.0)

            p.restore()

            rim_a = max(0, min(255, int(150 * fade)))
            rim_grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            rim_grad.setColorAt(0.0, QColor(border_q.red(), border_q.green(), border_q.blue(), rim_a))
            rim_grad.setColorAt(1.0, QColor(swatch2_q.red(), swatch2_q.green(), swatch2_q.blue(), int(rim_a * 0.85)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QBrush(rim_grad), 2.2))
            p.drawRoundedRect(rect, 16, 16)


class ScreenTranslateOverlay(QWidget):
    """Freezes the active screen, lets the user drag-select a region, runs local Windows OCR,
    translates into any Google Translate language, and displays the result next to the selection."""

    target_lang_changed = pyqtSignal(str)

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setCursor(QCursor(Qt.CursorShape.CrossCursor))
        self.setMouseTracking(True)

        self._frozen_pixmap: Optional[QPixmap] = None
        self._dpr: float = 1.0
        self._selecting = False
        self._start_pt = QPoint()
        self._end_pt = QPoint()
        self._selection_rect = QRect()
        self._worker: Optional[_OcrTranslateWorker] = None
        self._retranslate_worker: Optional[_RetranslateWorker] = None
        self._ai_worker: Optional[_AiQueryWorker] = None
        self._suggest_worker: Optional[_AiSuggestionsWorker] = None
        self._current_crop_path: Optional[Path] = None
        self._last_ocr_text: str = ""
        self._target_lang: str = "en"
        self._ai_enabled: bool = True
        self._ai_api_key: str = ""
        self._ai_model: str = "gemini-3.5-flash-lite"
        self._theme: ThemeSpec = get_theme("violet")
        self._ui_style: str = "glass"
        self._scan_active: bool = False
        self._scan_t: float = 0.0

        self._popup = _TranslationPopup(self)
        self._popup.size_changed.connect(self._position_popup_near_selection)
        self._popup.target_lang_changed.connect(self._on_target_lang_changed)
        self._popup.hide()

        self._ai_popup = _AiAssistantPopup(self)
        self._ai_popup.query_requested.connect(self._on_ai_query)
        self._ai_popup.expanded_changed.connect(self._position_ai_near_selection)
        self._ai_popup.hide()

    def apply_theme(self, theme: ThemeSpec) -> None:
        self._theme = theme
        self._popup.apply_theme(theme)
        self._ai_popup.apply_theme(theme)
        self.update()

    def apply_ui_style(self, style_id: str) -> None:
        self._ui_style = get_base_style_id(style_id)
        self._popup.apply_ui_style(style_id)
        self._ai_popup.apply_ui_style(style_id)
        self.update()

    def apply_language(self) -> None:
        self._popup.apply_language()
        self._ai_popup.apply_language()
        self.update()

    def set_target_lang(self, lang_code: str) -> None:
        self._target_lang = lang_code or "en"
        self._popup.set_target_lang(self._target_lang)

    def _on_target_lang_changed(self, lang_code: str) -> None:
        self._target_lang = lang_code or "en"
        self.target_lang_changed.emit(self._target_lang)
        if self._last_ocr_text and self._popup.isVisible():
            if self._retranslate_worker and self._retranslate_worker.isRunning():
                self._retranslate_worker.terminate()
                self._retranslate_worker.wait(150)
            lang_name = get_short_language_name(self._target_lang)
            self._popup.title_lbl.setText(tr("tr.title_loading"))
            self._popup.result_lbl.setText(tr("tr.loading_body", lang=lang_name))
            self._retranslate_worker = _RetranslateWorker(
                self._last_ocr_text, target_lang=self._target_lang, parent=self
            )
            self._retranslate_worker.finished_result.connect(self._on_ocr_done)
            self._retranslate_worker.start()

    def set_ai_config(self, enabled: bool, api_key: str, model: str) -> None:
        self._ai_enabled = bool(enabled)
        self._ai_api_key = (api_key or "").strip()
        self._ai_model = (model or "gemini-3.5-flash-lite").strip()

    def _cleanup_crop(self) -> None:
        if self._current_crop_path is not None:
            self._current_crop_path.unlink(missing_ok=True)
            self._current_crop_path = None

    def start(self) -> None:
        # Cancel any running workers
        if self._worker and self._worker.isRunning():
            self._worker.terminate()
            self._worker.wait(200)
        if self._retranslate_worker and self._retranslate_worker.isRunning():
            self._retranslate_worker.terminate()
            self._retranslate_worker.wait(150)
        if self._ai_worker and self._ai_worker.isRunning():
            self._ai_worker.terminate()
            self._ai_worker.wait(200)
        if self._suggest_worker and self._suggest_worker.isRunning():
            self._suggest_worker.terminate()
            self._suggest_worker.wait(200)
        self._cleanup_crop()

        cursor_pos = QCursor.pos()
        screen = QApplication.screenAt(cursor_pos) or QApplication.primaryScreen()
        if not screen:
            return

        # Freeze the entire active screen immediately!
        self._scan_active = False
        CLOCK_144.remove(self._step_scanline)
        self._frozen_pixmap = screen.grabWindow(0)
        self._dpr = screen.devicePixelRatio()
        self._selecting = False
        self._selection_rect = QRect()
        self._popup.hide()
        self._ai_popup.hide()

        self.setGeometry(screen.geometry())
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        self.update()

    def close_overlay(self) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.terminate()
            self._worker.wait(150)
        if self._retranslate_worker and self._retranslate_worker.isRunning():
            self._retranslate_worker.terminate()
            self._retranslate_worker.wait(150)
        if self._ai_worker and self._ai_worker.isRunning():
            self._ai_worker.terminate()
            self._ai_worker.wait(150)
        if self._suggest_worker and self._suggest_worker.isRunning():
            self._suggest_worker.terminate()
            self._suggest_worker.wait(150)
        self._scan_active = False
        CLOCK_144.remove(self._step_scanline)
        self._cleanup_crop()
        self._popup.hide()
        self._ai_popup.hide()
        self._frozen_pixmap = None
        self.hide()

    def hideEvent(self, event) -> None:
        self._scan_active = False
        CLOCK_144.remove(self._step_scanline)
        super().hideEvent(event)

    def _step_scanline(self, dt: float) -> bool:
        if not self._scan_active or not self.isVisible():
            return False
        self._scan_t = (self._scan_t + dt * 1.15) % 1.0
        self.update()
        return True

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close_overlay()
            event.accept()
            return
        if (
            self._popup.isVisible()
            and event.key() == Qt.Key.Key_C
            and (event.modifiers() & Qt.KeyboardModifier.ControlModifier)
            and not isinstance(QApplication.focusWidget(), QLineEdit)
        ):
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self._popup._copy_original_text()
            else:
                self._popup._copy_text()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.close_overlay()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            # Ignore clicks inside the translation popup or AI panel itself
            pt = event.position().toPoint()
            if self._popup.isVisible() and self._popup.geometry().contains(pt):
                return
            if self._ai_popup.isVisible() and self._ai_popup.geometry().contains(pt):
                return
            self._popup.hide()
            self._ai_popup.hide()
            self._scan_active = False
            CLOCK_144.remove(self._step_scanline)
            self._selecting = True
            self._start_pt = pt
            self._end_pt = self._start_pt
            self._selection_rect = QRect(self._start_pt, self._end_pt).normalized()
            self.update()

    def mouseMoveEvent(self, event) -> None:
        if self._selecting:
            self._end_pt = event.position().toPoint()
            self._selection_rect = QRect(self._start_pt, self._end_pt).normalized()
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._selecting:
            self._selecting = False
            self._end_pt = event.position().toPoint()
            self._selection_rect = QRect(self._start_pt, self._end_pt).normalized()
            self.update()

            if self._selection_rect.width() < 12 or self._selection_rect.height() < 12:
                self._selection_rect = QRect()
                self.update()
                return

            self._run_ocr_on_selection()

    def _position_popup_near_selection(self) -> None:
        sel = self._selection_rect
        pw, ph = self._popup.width(), self._popup.height()
        margin = 14
        pad = 12
        sw, sh = self.width(), self.height()

        # Prefer right of selection, then below, then above, then left
        candidates = [
            (sel.right() + margin, sel.top()),
            (sel.left(), sel.bottom() + margin),
            (sel.left(), sel.top() - margin - ph),
            (sel.left() - margin - pw, sel.top()),
        ]

        best_pos = None
        for cx, cy in candidates:
            if cx >= pad and cy >= pad and cx + pw <= sw - pad and cy + ph <= sh - pad:
                best_pos = (cx, cy)
                break

        if best_pos is None:
            # Clamp all candidates into screen bounds and pick the one overlapping selection the least
            sel_rect = QRect(sel)
            best_area = None
            for cx, cy in candidates:
                clamped_x = max(pad, min(sw - pw - pad, cx))
                clamped_y = max(pad, min(sh - ph - pad, cy))
                inter = QRect(clamped_x, clamped_y, pw, ph).intersected(sel_rect)
                overlap = inter.width() * inter.height() if not inter.isEmpty() else 0
                if best_area is None or overlap < best_area:
                    best_area = overlap
                    best_pos = (clamped_x, clamped_y)

        self._popup.move(int(best_pos[0]), int(best_pos[1]))
        if self._ai_enabled and self._ai_popup.isVisible():
            self._position_ai_near_selection()

    def _position_ai_near_selection(self) -> None:
        if self._selection_rect.isEmpty():
            return
        sel = self._selection_rect
        aw, ah = self._ai_popup.width(), self._ai_popup.height()
        margin = 14
        pad = 12
        sw, sh = self.width(), self.height()

        popup_rect = self._popup.geometry() if self._popup.isVisible() else QRect()

        # Prefer LEFT of selection, then above/below/right of selection, plus clean positions around translation popup
        candidates = [
            (sel.left() - margin - aw, sel.top()),
            (sel.left(), sel.top() - margin - ah),
            (sel.left(), sel.bottom() + margin),
            (sel.right() + margin, sel.top()),
        ]
        if not popup_rect.isEmpty():
            candidates.extend([
                (popup_rect.left() - margin - aw, popup_rect.top()),
                (popup_rect.left(), popup_rect.top() - margin - ah),
                (popup_rect.left(), popup_rect.bottom() + margin),
                (popup_rect.right() + margin, popup_rect.top()),
            ])

        def _overlap_area(r1: QRect, r2: QRect) -> int:
            if r2.isEmpty():
                return 0
            inter = r1.intersected(r2)
            return inter.width() * inter.height() if not inter.isEmpty() else 0

        best_pos = None
        best_score = None
        for cx, cy in candidates:
            clamped_x = max(pad, min(sw - aw - pad, cx))
            clamped_y = max(pad, min(sh - ah - pad, cy))
            cand_rect = QRect(clamped_x, clamped_y, aw, ah)
            ov_popup = _overlap_area(cand_rect, popup_rect)
            ov_sel = _overlap_area(cand_rect, sel)
            # Zero overlap with both popup and selection wins immediately
            if ov_popup == 0 and ov_sel == 0 and clamped_x == cx and clamped_y == cy:
                best_pos = (clamped_x, clamped_y)
                break
            score = ov_popup * 10 + ov_sel
            if best_score is None or score < best_score:
                best_score = score
                best_pos = (clamped_x, clamped_y)

        if best_pos is not None:
            self._ai_popup.move(int(best_pos[0]), int(best_pos[1]))
            self._ai_popup.raise_()

    def _run_ocr_on_selection(self) -> None:
        if self._frozen_pixmap is None:
            return

        if self._ai_worker and self._ai_worker.isRunning():
            self._ai_worker.terminate()
            self._ai_worker.wait(150)
        if self._suggest_worker and self._suggest_worker.isRunning():
            self._suggest_worker.terminate()
            self._suggest_worker.wait(150)
        self._cleanup_crop()

        # Crop taking devicePixelRatio into account
        r = self._selection_rect
        crop_rect = QRect(
            int(round(r.x() * self._dpr)),
            int(round(r.y() * self._dpr)),
            int(round(r.width() * self._dpr)),
            int(round(r.height() * self._dpr)),
        )
        cropped = self._frozen_pixmap.copy(crop_rect)
        tmp_path = Path(tempfile.gettempdir()) / "aura_ocr_crop.png"
        cropped.save(str(tmp_path), "PNG")
        self._current_crop_path = tmp_path

        # Window 1 (right): automatic OCR + translation
        self._popup.set_loading()
        self._popup.resize(320, 120)
        self._position_popup_near_selection()
        self._popup.show()
        self._popup.raise_()

        # Window 2 (left): compact "ИИ" trigger button + instant background AI question generation
        if self._ai_enabled:
            self._ai_popup.reset_for_selection()
            self._position_ai_near_selection()
            self._ai_popup.show()
            self._ai_popup.raise_()
            if self._ai_api_key:
                self._suggest_worker = _AiSuggestionsWorker(
                    str(tmp_path),
                    self._ai_api_key,
                    self._ai_model,
                    parent=self,
                )
                self._suggest_worker.finished_suggestions.connect(self._on_ai_suggestions_ready)
                self._suggest_worker.start()
        else:
            self._ai_popup.hide()

        self._worker = _OcrTranslateWorker(str(tmp_path), target_lang=self._target_lang, parent=self)
        self._worker.finished_result.connect(self._on_ocr_done)
        self._worker.start()

        self._scan_active = True
        self._scan_t = 0.0
        CLOCK_144.add(self._step_scanline)

    def _on_ai_suggestions_ready(self, questions: list) -> None:
        if not self.isVisible() or not self._ai_enabled or not questions:
            return
        self._ai_popup.set_suggestions(questions)
        self._position_ai_near_selection()

    def _on_ai_query(self, prompt: str, attach_screenshot: bool) -> None:
        if self._ai_worker and self._ai_worker.isRunning():
            self._ai_worker.terminate()
            self._ai_worker.wait(150)

        img_path = str(self._current_crop_path) if (attach_screenshot and self._current_crop_path) else None
        self._ai_popup.set_loading()
        self._position_ai_near_selection()
        self._ai_worker = _AiQueryWorker(
            prompt=prompt,
            api_key=self._ai_api_key,
            model=self._ai_model,
            image_path=img_path,
            parent=self,
        )
        self._ai_worker.finished_ai.connect(self._on_ai_done)
        self._ai_worker.start()

    def _on_ai_done(self, text: str, ok: bool) -> None:
        if not self.isVisible():
            return
        self._ai_popup.set_answer(text, ok)
        self._position_ai_near_selection()
        self._ai_popup.raise_()

    def _on_ocr_done(self, original: str, translated: str, ok: bool) -> None:
        self._scan_active = False
        CLOCK_144.remove(self._step_scanline)
        self.update()
        if not self.isVisible():
            return
        if original:
            self._last_ocr_text = original
        self._popup.set_result(original, translated, ok, selection_width=self._selection_rect.width())
        self._position_popup_near_selection()
        self._popup.show()
        self._popup.raise_()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 1. Draw the frozen screen
        if self._frozen_pixmap is not None:
            p.drawPixmap(self.rect(), self._frozen_pixmap)

        # 2. Dim everything EXCEPT the selected area
        dim_color = QColor(8, 10, 18, 128)
        if not self._selection_rect.isEmpty():
            sel_rf = QRectF(self._selection_rect)
            radius = min(12.0, sel_rf.width() * 0.25, sel_rf.height() * 0.25)
            full_path = QPainterPath()
            full_path.addRect(QRectF(self.rect()))
            sel_path = QPainterPath()
            sel_path.addRoundedRect(sel_rf, radius, radius)
            p.fillPath(full_path.subtracted(sel_path), dim_color)

            accent_q = QColor(self._theme.accent)
            swatch2_q = QColor(self._theme.swatch2)

            # Animated scanning line inside selection while OCR runs
            if self._scan_active:
                p.save()
                p.setClipPath(sel_path)
                sy = sel_rf.top() + self._scan_t * sel_rf.height()
                trail_h = max(24.0, min(68.0, sel_rf.height() * 0.35))
                trail_grad = QLinearGradient(0, sy - trail_h, 0, sy)
                trail_grad.setColorAt(0.0, QColor(accent_q.red(), accent_q.green(), accent_q.blue(), 0))
                trail_grad.setColorAt(1.0, QColor(accent_q.red(), accent_q.green(), accent_q.blue(), 95))
                p.fillRect(QRectF(sel_rf.left(), sy - trail_h, sel_rf.width(), trail_h), trail_grad)

                line_grad = QLinearGradient(sel_rf.left(), sy, sel_rf.right(), sy)
                line_grad.setColorAt(0.0, QColor(swatch2_q.red(), swatch2_q.green(), swatch2_q.blue(), 140))
                line_grad.setColorAt(0.5, QColor(255, 255, 255, 245))
                line_grad.setColorAt(1.0, QColor(accent_q.red(), accent_q.green(), accent_q.blue(), 140))
                p.setPen(QPen(QBrush(line_grad), 2.2))
                p.drawLine(QPointF(sel_rf.left(), sy), QPointF(sel_rf.right(), sy))
                p.restore()

            # Minimalist soft outer halo + thin rounded gradient border
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(accent_q.red(), accent_q.green(), accent_q.blue(), 42), 4.0))
            p.drawRoundedRect(sel_rf, radius, radius)

            border_grad = QLinearGradient(sel_rf.topLeft(), sel_rf.bottomRight())
            border_grad.setColorAt(0.0, QColor(accent_q.red(), accent_q.green(), accent_q.blue(), 225))
            border_grad.setColorAt(1.0, QColor(swatch2_q.red(), swatch2_q.green(), swatch2_q.blue(), 225))
            p.setPen(QPen(QBrush(border_grad), 1.6))
            p.drawRoundedRect(sel_rf, radius, radius)

            # Live dimension pill while drag-selecting
            if self._selecting and self._selection_rect.width() >= 24 and self._selection_rect.height() >= 16:
                dim_txt = f"{self._selection_rect.width()} × {self._selection_rect.height()}"
                tag_rect = QRectF(sel_rf.left(), max(8.0, sel_rf.top() - 28.0), 94.0, 22.0)
                p.setPen(QPen(QColor(accent_q.red(), accent_q.green(), accent_q.blue(), 150), 1.0))
                p.setBrush(QColor(*self._theme.bg_top, 232))
                p.drawRoundedRect(tag_rect, 8, 8)
                p.setPen(QColor(self._theme.text_primary))
                p.setFont(QFont("Segoe UI Variable", 8, QFont.Weight.DemiBold))
                p.drawText(tag_rect, Qt.AlignmentFlag.AlignCenter, dim_txt)
        else:
            p.fillRect(self.rect(), dim_color)

        # 3. Minimalist top instruction pill (themed + new logo mark)
        t = self._theme
        pal = resolve_style_palette(self._ui_style, t)
        pill_w, pill_h = 390, 36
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
            tr("tr.pill"),
        )
