from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Optional

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PyQt6.QtWidgets import QApplication, QWidget

from launcher_styles import get_base_style_id, resolve_style_palette
from themes import ThemeSpec, get_theme
from ui.media_fx import make_ui_font, parse_qcolor
from ui.widgets import CLOCK_144, _damp
from ui.win_glass import apply_window_backdrop


@dataclass
class _MenuEntry:
    kind: str  # "action" | "separator"
    label: str = ""
    callback: Optional[Callable[[], None]] = None
    danger: bool = False
    rect: QRectF = None  # type: ignore[assignment]
    hover: float = 0.0


class AuraContextMenu(QWidget):
    """Custom frameless, theme-aware glass popup menu with 144 FPS animations."""

    closed = pyqtSignal()

    PAD_X = 6.0
    PAD_Y = 6.0
    ITEM_H = 34.0
    ITEM_PAD_X = 14.0
    SEP_H = 9.0
    MIN_W = 210.0
    RADIUS = 14.0
    ITEM_RADIUS = 9.0
    REVEAL_SLIDE_PX = 6.0
    REVEAL_DURATION = 0.16

    def __init__(
        self,
        theme: Optional[ThemeSpec] = None,
        parent: Optional[QWidget] = None,
        ui_style: str = "glass",
    ) -> None:
        super().__init__(parent)
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._ui_style: str = get_base_style_id(ui_style)
        self._entries: List[_MenuEntry] = []
        self._hovered_idx: int = -1
        self._pressed_idx: int = -1
        self._reveal: float = 0.0
        self._target_pos: QPoint = QPoint()
        self._glass_applied: bool = False
        self._is_open: bool = False
        self._closed_emitted: bool = False

        self._font = make_ui_font(10)

        self.setWindowFlags(
            Qt.WindowType.Popup
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))

    def add_action(
        self,
        label: str,
        callback: Callable[[], None],
        *,
        danger: bool = False,
    ) -> None:
        self._entries.append(
            _MenuEntry(
                kind="action",
                label=label,
                callback=callback,
                danger=danger,
                rect=QRectF(),
                hover=0.0,
            )
        )

    def add_separator(self) -> None:
        if not self._entries or self._entries[-1].kind == "separator":
            return
        self._entries.append(_MenuEntry(kind="separator", rect=QRectF()))

    def _compute_layout(self) -> tuple[int, int]:
        # Trim trailing separator if present
        while self._entries and self._entries[-1].kind == "separator":
            self._entries.pop()

        fm = QFontMetrics(self._font)
        max_text_w = 0.0
        for entry in self._entries:
            if entry.kind == "action":
                w = float(fm.horizontalAdvance(entry.label))
                if w > max_text_w:
                    max_text_w = w

        width = max(self.MIN_W, max_text_w + self.ITEM_PAD_X * 2.0 + self.PAD_X * 2.0 + 12.0)
        y = self.PAD_Y
        for entry in self._entries:
            if entry.kind == "separator":
                entry.rect = QRectF(self.PAD_X + 8.0, y, width - (self.PAD_X + 8.0) * 2.0, self.SEP_H)
                y += self.SEP_H
            else:
                entry.rect = QRectF(self.PAD_X, y, width - self.PAD_X * 2.0, self.ITEM_H)
                y += self.ITEM_H

        height = y + self.PAD_Y
        return int(round(width)), int(round(height))

    def popup_at(self, global_pos: QPoint) -> None:
        w, h = self._compute_layout()
        self.setFixedSize(w, h)

        screen = QApplication.screenAt(global_pos) or QApplication.primaryScreen()
        x, y = global_pos.x(), global_pos.y()
        if screen is not None:
            avail = screen.availableGeometry()
            margin = 8
            if x + w > avail.right() - margin:
                x = avail.right() - w - margin
            if y + h > avail.bottom() - margin:
                y = avail.bottom() - h - margin
            x = max(avail.left() + margin, x)
            y = max(avail.top() + margin, y)

        self._target_pos = QPoint(x, y)
        self._reveal = 0.0
        self._hovered_idx = -1
        self._pressed_idx = -1
        self._is_open = True
        self._closed_emitted = False
        for entry in self._entries:
            entry.hover = 0.0

        self.setWindowOpacity(0.0)
        self.move(self._target_pos.x(), int(round(self._target_pos.y() - self.REVEAL_SLIDE_PX)))
        self.show()

        if not self._glass_applied:
            apply_window_backdrop(int(self.winId()), self._ui_style, self._theme)
            self._glass_applied = True

        self.raise_()
        self.activateWindow()
        self.setFocus()
        CLOCK_144.add(self._step)

    def _step(self, dt: float) -> bool:
        if not self._is_open or not self.isVisible():
            return False

        still_moving = False

        if self._reveal < 1.0:
            self._reveal = min(1.0, self._reveal + dt / self.REVEAL_DURATION)
            eased = 1.0 - (1.0 - self._reveal) ** 3
            self.setWindowOpacity(eased)
            cur_y = int(round(self._target_pos.y() - self.REVEAL_SLIDE_PX * (1.0 - eased)))
            if self.y() != cur_y or self.x() != self._target_pos.x():
                self.move(self._target_pos.x(), cur_y)
            if self._reveal < 1.0:
                still_moving = True
            else:
                self.setWindowOpacity(1.0)
                self.move(self._target_pos)

        for idx, entry in enumerate(self._entries):
            if entry.kind != "action":
                continue
            target = 1.0 if idx == self._hovered_idx else 0.0
            entry.hover = _damp(entry.hover, target, 22.0, dt)
            if abs(entry.hover - target) > 0.004:
                still_moving = True
            else:
                entry.hover = target

        self.update()
        return still_moving

    def _hit_test(self, pos: QPointF) -> int:
        for idx, entry in enumerate(self._entries):
            if entry.kind == "action" and entry.rect.contains(pos):
                return idx
        return -1

    def _close_menu(self) -> None:
        if not self._is_open and self._closed_emitted:
            return
        self._is_open = False
        CLOCK_144.remove(self._step)
        if self.isVisible():
            self.hide()
        self._emit_closed_once()

    def _emit_closed_once(self) -> None:
        if not self._closed_emitted:
            self._closed_emitted = True
            self.closed.emit()

    def _trigger_entry(self, idx: int) -> None:
        if idx < 0 or idx >= len(self._entries):
            return
        entry = self._entries[idx]
        if entry.kind != "action":
            return
        cb = entry.callback
        self._close_menu()
        if cb is not None:
            QTimer.singleShot(0, cb)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        idx = self._hit_test(event.position())
        if idx != self._hovered_idx:
            self._hovered_idx = idx
            CLOCK_144.add(self._step)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        if self._hovered_idx != -1:
            self._hovered_idx = -1
            CLOCK_144.add(self._step)
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if not self.rect().contains(event.position().toPoint()):
            self._close_menu()
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_idx = self._hit_test(event.position())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            idx = self._hit_test(event.position())
            pressed = self._pressed_idx
            self._pressed_idx = -1
            if idx != -1 and (pressed == -1 or idx == pressed):
                self._trigger_entry(idx)
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self._close_menu()
            event.accept()
            return

        action_indices = [i for i, e in enumerate(self._entries) if e.kind == "action"]
        if not action_indices:
            super().keyPressEvent(event)
            return

        if key == Qt.Key.Key_Down:
            if self._hovered_idx in action_indices:
                pos = action_indices.index(self._hovered_idx)
                self._hovered_idx = action_indices[(pos + 1) % len(action_indices)]
            else:
                self._hovered_idx = action_indices[0]
            CLOCK_144.add(self._step)
            event.accept()
            return
        if key == Qt.Key.Key_Up:
            if self._hovered_idx in action_indices:
                pos = action_indices.index(self._hovered_idx)
                self._hovered_idx = action_indices[(pos - 1) % len(action_indices)]
            else:
                self._hovered_idx = action_indices[-1]
            CLOCK_144.add(self._step)
            event.accept()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._hovered_idx != -1:
                self._trigger_entry(self._hovered_idx)
                event.accept()
                return
        super().keyPressEvent(event)

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.WindowDeactivate and self._is_open:
            self._close_menu()
        super().changeEvent(event)

    def hideEvent(self, event) -> None:
        self._is_open = False
        CLOCK_144.remove(self._step)
        self._emit_closed_once()
        super().hideEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        if self._ui_style == "obsidian":
            pal = resolve_style_palette("obsidian", self._theme)
            outer = QRectF(0.75, 0.75, self.width() - 1.5, self.height() - 1.5)
            p.setBrush(parse_qcolor(pal.surface_bg))
            p.setPen(QPen(parse_qcolor(pal.border), 1.0))
            p.drawRoundedRect(outer, 6.0, 6.0)
            p.setFont(self._font)
            acc = parse_qcolor(pal.accent)
            for entry in self._entries:
                if entry.kind == "separator":
                    cy = entry.rect.center().y()
                    p.setPen(QPen(parse_qcolor(pal.divider), 1.0))
                    p.drawLine(QPointF(entry.rect.left(), cy), QPointF(entry.rect.right(), cy))
                    continue
                hv = entry.hover
                r = entry.rect
                if hv > 0.01:
                    hov_c = QColor(220, 38, 38) if entry.danger else parse_qcolor(pal.surface_hover)
                    hov_c.setAlpha(int((48 if entry.danger else 255) * hv))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(hov_c)
                    p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 4.0, 4.0)
                    if not entry.danger:
                        tick = QColor(acc)
                        tick.setAlpha(int(255 * hv))
                        p.setBrush(tick)
                        p.drawRect(QRectF(r.left() + 1.0, r.top() + 7.0, 2.2, r.height() - 14.0))
                text_col = parse_qcolor("#dc2626" if pal.is_light else "#f87171") if entry.danger else parse_qcolor(pal.text_primary)
                p.setPen(text_col)
                p.drawText(
                    r.adjusted(self.ITEM_PAD_X, 0.0, -self.ITEM_PAD_X, 0.0),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    entry.label,
                )
            return

        if self._ui_style == "tactile":
            pal = resolve_style_palette("tactile", self._theme)
            outer = QRectF(0.75, 0.75, self.width() - 1.5, self.height() - 1.5)
            p.setBrush(parse_qcolor(pal.surface_bg))
            p.setPen(QPen(parse_qcolor(pal.border), 1.5))
            p.drawRoundedRect(outer, 9.0, 9.0)
            p.setFont(self._font)
            for entry in self._entries:
                if entry.kind == "separator":
                    cy = entry.rect.center().y()
                    div = parse_qcolor(pal.border)
                    div.setAlpha(65)
                    p.setPen(QPen(div, 1.0))
                    p.drawLine(QPointF(entry.rect.left(), cy), QPointF(entry.rect.right(), cy))
                    continue
                hv = entry.hover
                r = entry.rect
                is_hot = hv > 0.35
                if hv > 0.01:
                    bg_col = QColor("#dc2626") if entry.danger else parse_qcolor(pal.accent)
                    bg_col.setAlpha(int(255 * hv))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(bg_col)
                    p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 6.0, 6.0)
                if entry.danger:
                    text_col = QColor("#ffffff") if is_hot else QColor("#dc2626")
                else:
                    text_col = parse_qcolor(pal.text_on_accent) if is_hot else parse_qcolor(pal.text_primary)
                p.setPen(text_col)
                p.drawText(
                    r.adjusted(self.ITEM_PAD_X, 0.0, -self.ITEM_PAD_X, 0.0),
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    entry.label,
                )
            return

        t = self._theme
        outer = QRectF(0.75, 0.75, self.width() - 1.5, self.height() - 1.5)
        clip = QPainterPath()
        clip.addRoundedRect(outer, self.RADIUS, self.RADIUS)
        p.setClipPath(clip)

        # Theme-aware frosted glass gradient
        bg_grad = QLinearGradient(outer.topLeft(), outer.bottomLeft())
        if t.is_light:
            bg_grad.setColorAt(0.0, QColor(*t.bg_top, 236))
            bg_grad.setColorAt(1.0, QColor(*t.bg_bot, 228))
        else:
            bg_grad.setColorAt(0.0, QColor(*t.bg_top, 224))
            bg_grad.setColorAt(1.0, QColor(*t.bg_bot, 232))
        p.fillRect(outer, bg_grad)

        # Subtle top specular sheen
        sheen = QLinearGradient(outer.topLeft(), QPointF(outer.left(), outer.top() + 36.0))
        if t.is_light:
            sheen.setColorAt(0.0, QColor(255, 255, 255, 95))
            sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        else:
            sheen.setColorAt(0.0, QColor(255, 255, 255, 22))
            sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.fillRect(outer, sheen)

        accent = QColor(t.accent)
        swatch = QColor(t.swatch)
        p.setFont(self._font)

        for entry in self._entries:
            if entry.kind == "separator":
                cy = entry.rect.center().y()
                sep_col = QColor(15, 23, 42, 24) if t.is_light else QColor(255, 255, 255, 28)
                p.setPen(QPen(sep_col, 1.0))
                p.drawLine(QPointF(entry.rect.left(), cy), QPointF(entry.rect.right(), cy))
                continue

            hv = entry.hover
            r = entry.rect

            # Smooth 144 FPS hover highlight pill
            if hv > 0.005:
                hl_grad = QLinearGradient(r.topLeft(), r.bottomRight())
                if entry.danger:
                    hl_grad.setColorAt(0.0, QColor(239, 68, 68, int((46 if t.is_light else 64) * hv)))
                    hl_grad.setColorAt(1.0, QColor(220, 38, 38, int((34 if t.is_light else 48) * hv)))
                    rim_col = QColor(248, 113, 113, int((110 if t.is_light else 135) * hv))
                else:
                    if t.is_light:
                        hl_grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(34 * hv)))
                        hl_grad.setColorAt(1.0, QColor(swatch.red(), swatch.green(), swatch.blue(), int(22 * hv)))
                        rim_col = QColor(accent.red(), accent.green(), accent.blue(), int(85 * hv))
                    else:
                        hl_grad.setColorAt(0.0, QColor(accent.red(), accent.green(), accent.blue(), int(54 * hv)))
                        hl_grad.setColorAt(1.0, QColor(swatch.red(), swatch.green(), swatch.blue(), int(34 * hv)))
                        rim_col = QColor(accent.red(), accent.green(), accent.blue(), int(115 * hv))

                p.setPen(QPen(rim_col, 1.0))
                p.setBrush(QBrush(hl_grad))
                p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), self.ITEM_RADIUS, self.ITEM_RADIUS)

            # Label text
            if entry.danger:
                if t.is_light:
                    text_col = QColor(
                        int(185 + 35 * hv),
                        int(28 + 10 * hv),
                        int(28 + 10 * hv),
                        245,
                    )
                else:
                    text_col = QColor(
                        254,
                        int(202 - 42 * hv),
                        int(202 - 42 * hv),
                        248,
                    )
            else:
                if t.is_light:
                    text_col = QColor(15, 23, 42, int(225 + 30 * hv))
                else:
                    text_col = QColor(248, 250, 252, int(222 + 33 * hv))

            p.setPen(text_col)
            text_rect = r.adjusted(self.ITEM_PAD_X, 0.0, -self.ITEM_PAD_X, 0.0)
            p.drawText(
                text_rect,
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                entry.label,
            )

        # Crisp theme glass border
        p.setClipping(False)
        br, bg, bb, ba = t.border_rgba
        rim = QLinearGradient(outer.topLeft(), outer.bottomRight())
        rim.setColorAt(0.0, QColor(br, bg, bb, min(255, ba + 36)))
        rim.setColorAt(0.5, QColor(accent.red(), accent.green(), accent.blue(), 85))
        rim.setColorAt(1.0, QColor(br, bg, bb, max(24, ba - 12)))
        p.setPen(QPen(QBrush(rim), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(outer, self.RADIUS, self.RADIUS)
