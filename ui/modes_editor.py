from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Set, Tuple
import uuid

from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.mode_switcher import (
    MODE_COLOR_PALETTE,
    MODE_ICON_PALETTE,
    POWER_BALANCED,
    POWER_HIGH,
    POWER_ULTIMATE,
    POWER_UNCHANGED,
    PROCESS_PRESETS,
    ModeLaunchEntry,
    ModeProcessEntry,
    ModeProfile,
    build_default_modes,
    friendly_name_for_exe,
    get_running_user_processes,
    is_protected_process,
    normalize_exe_name,
)
from i18n import tr
from launcher_styles import get_base_style_id, resolve_style_palette
from storage import AppItem
from themes import ThemeSpec, get_theme
from ui.media_fx import parse_qcolor
from ui.flow_layout import FlowLayout
from ui.widgets import GlassButton, GlassCheckBox
from ui.win_glass import force_foreground_window, set_window_topmost

_FONT_UI = '"Segoe UI Variable", "Segoe UI", "Segoe UI Emoji"'


def _center_dialog(dlg: QDialog) -> None:
    parent = dlg.parentWidget()
    if parent is not None and parent.isVisible():
        pg = parent.frameGeometry()
        x = pg.x() + (pg.width() - dlg.width()) // 2
        y = pg.y() + (pg.height() - dlg.height()) // 2
        dlg.move(x, y)
        return
    screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
    if screen:
        avail = screen.availableGeometry()
        x = avail.x() + (avail.width() - dlg.width()) // 2
        y = avail.y() + (avail.height() - dlg.height()) // 2
        dlg.move(x, y)


def _common_dialog_qss(t: ThemeSpec, container_id: str, ui_style: str = "glass") -> str:
    ui_style = get_base_style_id(ui_style)
    pal = resolve_style_palette(ui_style, t)
    if ui_style == "glass":
        bg_r, bg_g, bg_b = t.bg_top
        bg_a = 248 if t.is_light else 244
        bg_css = f"rgba({bg_r}, {bg_g}, {bg_b}, {bg_a})"
        border_css = t.accent
        border_w = "1px"
        dlg_r = 20
        inp_r = 10
        accent_hex = t.swatch if not t.is_light else "#4f46e5"
        popup_bg = "#f8fafc" if t.is_light else f"rgb({bg_r}, {bg_g}, {bg_b})"
        sel_fg = "#ffffff"
    else:
        bg_css = pal.window_bg
        border_css = pal.border
        border_w = "2px" if ui_style == "tactile" else "1px"
        dlg_r = 12 if ui_style == "tactile" else 8
        inp_r = 6 if ui_style == "obsidian" else 8
        accent_hex = pal.accent
        popup_bg = pal.surface_bg
        sel_fg = pal.text_on_accent
    return f"""
        #{container_id} {{
            background-color: {bg_css};
            border: {border_w} solid {border_css};
            border-radius: {dlg_r}px;
        }}
        QLabel {{
            color: {pal.text_muted};
            font-family: {_FONT_UI};
            font-size: 12px;
            background: transparent;
        }}
        QLineEdit, QComboBox {{
            background-color: {pal.input_bg};
            border: 1px solid {pal.input_border};
            border-radius: {inp_r}px;
            padding: 6px 10px;
            color: {pal.text_primary};
            font-family: {_FONT_UI};
            font-size: 12px;
        }}
        QLineEdit:focus, QComboBox:focus {{
            border: 1px solid {pal.input_focus_border};
            background-color: {pal.input_focus_bg};
        }}
        QComboBox QAbstractItemView {{
            background-color: {popup_bg};
            color: {pal.text_primary};
            selection-background-color: {accent_hex};
            selection-color: {sel_fg};
            border: 1px solid {pal.input_border};
            padding: 4px;
        }}
        QScrollArea {{
            background: transparent;
            border: none;
        }}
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
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
            background: transparent;
        }}
    """


class _ColorDotButton(QPushButton):
    def __init__(self, hex_color: str, selected: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.hex_color = hex_color
        self._selected = selected
        self._hovered = False
        self.setFixedSize(26, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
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
        c = QColor(self.hex_color)
        center = QRectF(self.rect()).center()
        if self._selected:
            p.setPen(QPen(c, 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(center, 11.5, 11.5)
        r = 8.5 if (self._selected or self._hovered) else 7.5
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawEllipse(center, r, r)
        if self._selected:
            p.setPen(QColor(255, 255, 255))
            p.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "✓")


class _IconPillButton(QPushButton):
    def __init__(self, glyph: str, selected: bool = False, theme: Optional[ThemeSpec] = None, ui_style: str = "glass", parent=None) -> None:
        super().__init__(parent)
        self.glyph = glyph
        self._selected = selected
        self._theme = theme or get_theme("violet")
        self._ui_style = get_base_style_id(ui_style)
        self._hovered = False
        self.setFixedSize(30, 28)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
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
        t = self._theme
        pal = resolve_style_palette(self._ui_style, t)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        accent = parse_qcolor(pal.accent)
        r = 5.0 if self._ui_style == "obsidian" else (6.0 if self._ui_style == "tactile" else 8.0)
        if self._selected:
            p.setPen(QPen(accent, 1.5))
            p.setBrush(QColor(accent.red(), accent.green(), accent.blue(), 46 if pal.is_light else 64))
        elif self._hovered:
            p.setPen(QPen(parse_qcolor(pal.border_hover), 1.0))
            p.setBrush(parse_qcolor(pal.surface_hover))
        else:
            p.setPen(QPen(parse_qcolor(pal.border), 1.0))
            p.setBrush(parse_qcolor(pal.btn_bg))
        p.drawRoundedRect(rect, r, r)

        p.setPen(parse_qcolor(pal.text_primary))
        p.setFont(QFont("Segoe UI Emoji", 10))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.glyph)


class _ModeSidebarRow(QPushButton):
    def __init__(self, profile: ModeProfile, active: bool, theme: ThemeSpec, ui_style: str = "glass", parent=None) -> None:
        super().__init__(parent)
        self.mode_id = profile.id
        self._color = profile.color
        self._icon = profile.icon or "●"
        self._name = profile.display_name()
        self._close_cnt = len(profile.close_processes)
        self._launch_cnt = len(profile.launch_apps)
        self._active = active
        self._theme = theme
        self._ui_style = get_base_style_id(ui_style)
        self._hovered = False
        self.setFixedHeight(52)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)

    def update_meta(self, profile: ModeProfile, active: bool) -> None:
        self._color = profile.color
        self._icon = profile.icon or "●"
        self._name = profile.display_name()
        self._close_cnt = len(profile.close_processes)
        self._launch_cnt = len(profile.launch_apps)
        self._active = active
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
        t = self._theme
        pal = resolve_style_palette(self._ui_style, t)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        dot_c = QColor(self._color)
        r = 6.0 if self._ui_style == "obsidian" else (8.0 if self._ui_style == "tactile" else 11.0)

        if self._active:
            p.setPen(QPen(QColor(dot_c.red(), dot_c.green(), dot_c.blue(), 225), 1.6 if self._ui_style == "tactile" else 1.3))
            p.setBrush(parse_qcolor(pal.surface_selected) if self._ui_style != "glass" else QColor(dot_c.red(), dot_c.green(), dot_c.blue(), 34 if t.is_light else 42))
        elif self._hovered:
            p.setPen(QPen(parse_qcolor(pal.border_hover), 1.0))
            p.setBrush(parse_qcolor(pal.surface_hover))
        else:
            p.setPen(QPen(parse_qcolor(pal.border), 1.0) if self._ui_style == "tactile" else Qt.PenStyle.NoPen)
            p.setBrush(parse_qcolor(pal.surface_bg) if self._ui_style != "glass" else (QColor(15, 23, 42, 6) if t.is_light else QColor(255, 255, 255, 8)))
        p.drawRoundedRect(rect, r, r)

        # Colored icon badge
        badge_r = QRectF(10.0, (self.height() - 24.0) * 0.5, 24.0, 24.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dot_c)
        p.drawEllipse(badge_r)
        p.setPen(QColor(255, 255, 255))
        p.setFont(QFont("Segoe UI Emoji", 9))
        p.drawText(badge_r, Qt.AlignmentFlag.AlignCenter, self._icon)

        # Name
        p.setPen(parse_qcolor(pal.text_primary))
        p.setFont(QFont("Segoe UI Variable", 10, QFont.Weight.DemiBold if self._active else QFont.Weight.Normal))
        elided = p.fontMetrics().elidedText(self._name, Qt.TextElideMode.ElideRight, self.width() - 52)
        p.drawText(QRectF(42.0, 8.0, self.width() - 50.0, 20.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)

        # Compact counts
        sub = f"✕ {self._close_cnt}   •   ▶ {self._launch_cnt}"
        p.setPen(parse_qcolor(pal.text_muted))
        p.setFont(QFont("Segoe UI Variable", 8))
        p.drawText(QRectF(42.0, 28.0, self.width() - 50.0, 16.0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, sub)


class _ProcessChip(QFrame):
    removed = pyqtSignal(str)

    def __init__(self, entry: ModeProcessEntry, theme: ThemeSpec, parent=None) -> None:
        super().__init__(parent)
        self.exe = entry.exe
        bg = "rgba(239, 68, 68, 0.12)" if theme.is_light else "rgba(239, 68, 68, 0.16)"
        border = "rgba(239, 68, 68, 0.38)"
        self.setStyleSheet(
            f"QFrame {{ background-color: {bg}; border: 1px solid {border}; border-radius: 10px; }}"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 4, 6, 4)
        row.setSpacing(6)

        label_text = entry.name if entry.name else entry.exe
        if label_text.lower() != entry.exe.lower():
            shown = f"{label_text}  ({entry.exe})"
        else:
            shown = entry.exe
        lbl = QLabel(shown)
        lbl.setStyleSheet(
            f"color: {theme.text_primary}; border: none; background: transparent; font-size: 11px;"
        )
        row.addWidget(lbl)

        x_btn = QPushButton("✕")
        x_btn.setFixedSize(18, 18)
        x_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        x_btn.setStyleSheet(
            f"""
            QPushButton {{
                border: none;
                border-radius: 9px;
                background: transparent;
                color: {theme.text_muted};
                font-size: 10px;
                font-weight: 700;
            }}
            QPushButton:hover {{
                background: rgba(239, 68, 68, 0.35);
                color: #ffffff;
            }}
            """
        )
        x_btn.clicked.connect(lambda: self.removed.emit(self.exe))
        row.addWidget(x_btn)


class _RunningProcessesPickerDialog(QDialog):
    """Beginner-friendly picker showing currently running user applications."""

    def __init__(self, existing_exes: Set[str], theme: ThemeSpec, parent=None, ui_style: str = "glass") -> None:
        super().__init__(parent)
        self._theme = theme
        self._ui_style = get_base_style_id(ui_style)
        pal = resolve_style_palette(ui_style, theme)
        self._existing = {e.lower() for e in existing_exes}
        self._checkboxes: List[Tuple[GlassCheckBox, str, str]] = []  # (cb, label, exe)

        self.setWindowTitle(tr("modes_ed.running_title"))
        self.setFixedSize(460, 480)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        container = QWidget(self)
        container.setObjectName("pickerContainer")
        outer.addWidget(container)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        title = QLabel(tr("modes_ed.running_title"))
        title.setStyleSheet(f"color: {theme.text_primary}; font-size: 16px; font-weight: 600;")
        layout.addWidget(title)

        self._search = QLineEdit()
        self._search.setPlaceholderText(tr("modes_ed.running_search_ph"))
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._apply_filter)
        layout.addWidget(self._search)

        scroll = QScrollArea(container)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        host = QWidget()
        host.setStyleSheet("background: transparent;")
        self._list_layout = QVBoxLayout(host)
        self._list_layout.setContentsMargins(2, 2, 4, 2)
        self._list_layout.setSpacing(6)

        procs = get_running_user_processes()
        if not procs:
            empty = QLabel(tr("modes_ed.running_empty"))
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._list_layout.addWidget(empty)
        else:
            for label, exe in procs:
                cb = GlassCheckBox(f"{label}  ({exe})", theme, ui_style=ui_style)
                if exe in self._existing:
                    cb.setChecked(True)
                    cb.setEnabled(False)
                cb.toggled.connect(self._update_add_btn)
                self._list_layout.addWidget(cb)
                self._checkboxes.append((cb, label, exe))
        self._list_layout.addStretch()
        scroll.setWidget(host)
        layout.addWidget(scroll, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = GlassButton(tr("modes_ed.cancel"), radius=11, font_size=9, pad_x=14, pad_y=7)
        btn_cancel.apply_theme(theme)
        btn_cancel.set_ui_style(ui_style)
        btn_cancel.set_light_mode(pal.is_light)
        btn_cancel.clicked.connect(self.reject)
        self._btn_add = GlassButton(
            tr("modes_ed.add_selected", n=0),
            accent=parse_qcolor(pal.accent),
            radius=11,
            font_size=9,
            bold=True,
            pad_x=16,
            pad_y=7,
        )
        self._btn_add.apply_theme(theme)
        self._btn_add.set_ui_style(ui_style)
        self._btn_add.clicked.connect(self.accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(self._btn_add)
        layout.addLayout(btn_row)

        self.setStyleSheet(_common_dialog_qss(theme, "pickerContainer", ui_style=ui_style))
        self._update_add_btn()

    def _apply_filter(self, text: str) -> None:
        q = text.strip().lower()
        for cb, label, exe in self._checkboxes:
            visible = not q or q in label.lower() or q in exe
            cb.setVisible(visible)

    def _selected_entries(self) -> List[ModeProcessEntry]:
        out: List[ModeProcessEntry] = []
        for cb, label, exe in self._checkboxes:
            if cb.isEnabled() and cb.isChecked():
                out.append(ModeProcessEntry(exe=exe, name=label))
        return out

    def _update_add_btn(self) -> None:
        n = len(self._selected_entries())
        self._btn_add.setText(tr("modes_ed.add_selected", n=n))
        self._btn_add.setEnabled(n > 0)

    def get_selected(self) -> List[ModeProcessEntry]:
        return self._selected_entries()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        _center_dialog(self)
        set_window_topmost(int(self.winId()), True)
        self.raise_()
        self.activateWindow()
        force_foreground_window(int(self.winId()))


class _LauncherAppsPickerDialog(QDialog):
    """Picker allowing users to choose apps/games straight from their AURA Launcher library."""

    def __init__(
        self,
        items: List[AppItem],
        existing_paths: Set[str],
        theme: ThemeSpec,
        parent=None,
        ui_style: str = "glass",
    ) -> None:
        super().__init__(parent)
        self._theme = theme
        self._ui_style = get_base_style_id(ui_style)
        pal = resolve_style_palette(ui_style, theme)
        self._existing = {p.lower() for p in existing_paths}
        self._checkboxes: List[Tuple[GlassCheckBox, AppItem]] = []

        self.setWindowTitle(tr("modes_ed.launcher_title"))
        self.setFixedSize(460, 480)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        container = QWidget(self)
        container.setObjectName("launcherPickerContainer")
        outer.addWidget(container)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        title = QLabel(tr("modes_ed.launcher_title"))
        title.setStyleSheet(f"color: {theme.text_primary}; font-size: 16px; font-weight: 600;")
        layout.addWidget(title)

        self._search = QLineEdit()
        self._search.setPlaceholderText(tr("modes_ed.launcher_search_ph"))
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._apply_filter)
        layout.addWidget(self._search)

        scroll = QScrollArea(container)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        host = QWidget()
        host.setStyleSheet("background: transparent;")
        self._list_layout = QVBoxLayout(host)
        self._list_layout.setContentsMargins(2, 2, 4, 2)
        self._list_layout.setSpacing(6)

        sorted_items = sorted(items, key=lambda it: it.name.lower())
        if not sorted_items:
            empty = QLabel(tr("modes_ed.launcher_empty"))
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._list_layout.addWidget(empty)
        else:
            for item in sorted_items:
                short_src = item.path if "://" in item.path else Path(item.path).name
                cb = GlassCheckBox(f"{item.name}  ({short_src})", theme, ui_style=ui_style)
                if item.path.lower() in self._existing:
                    cb.setChecked(True)
                    cb.setEnabled(False)
                cb.toggled.connect(self._update_add_btn)
                self._list_layout.addWidget(cb)
                self._checkboxes.append((cb, item))
        self._list_layout.addStretch()
        scroll.setWidget(host)
        layout.addWidget(scroll, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = GlassButton(tr("modes_ed.cancel"), radius=11, font_size=9, pad_x=14, pad_y=7)
        btn_cancel.apply_theme(theme)
        btn_cancel.set_ui_style(ui_style)
        btn_cancel.set_light_mode(pal.is_light)
        btn_cancel.clicked.connect(self.reject)
        self._btn_add = GlassButton(
            tr("modes_ed.add_selected", n=0),
            accent=parse_qcolor(pal.accent),
            radius=11,
            font_size=9,
            bold=True,
            pad_x=16,
            pad_y=7,
        )
        self._btn_add.apply_theme(theme)
        self._btn_add.set_ui_style(ui_style)
        self._btn_add.clicked.connect(self.accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(self._btn_add)
        layout.addLayout(btn_row)

        self.setStyleSheet(_common_dialog_qss(theme, "launcherPickerContainer", ui_style=ui_style))
        self._update_add_btn()

    def _apply_filter(self, text: str) -> None:
        q = text.strip().lower()
        for cb, item in self._checkboxes:
            visible = not q or q in item.name.lower() or q in item.path.lower()
            cb.setVisible(visible)

    def _selected_entries(self) -> List[ModeLaunchEntry]:
        out: List[ModeLaunchEntry] = []
        for cb, item in self._checkboxes:
            if cb.isEnabled() and cb.isChecked():
                proc_name = ""
                if "://" not in item.path:
                    nm = Path(item.path).name.lower()
                    if nm.endswith(".exe"):
                        proc_name = nm
                args = item.args.split() if isinstance(item.args, str) and item.args.strip() else []
                out.append(
                    ModeLaunchEntry(
                        name=item.name,
                        path=item.path,
                        args=args,
                        process_name=proc_name,
                    )
                )
        return out

    def _update_add_btn(self) -> None:
        n = len(self._selected_entries())
        self._btn_add.setText(tr("modes_ed.add_selected", n=n))
        self._btn_add.setEnabled(n > 0)

    def get_selected(self) -> List[ModeLaunchEntry]:
        return self._selected_entries()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        _center_dialog(self)
        set_window_topmost(int(self.winId()), True)
        self.raise_()
        self.activateWindow()
        force_foreground_window(int(self.winId()))


class ModesEditorDialog(QDialog):
    """Beginner-friendly glass editor for adding, editing, and deleting PC Modes."""

    def __init__(
        self,
        modes: List[ModeProfile],
        active_mode_id: str,
        launcher_items: Optional[List[AppItem]] = None,
        parent=None,
        theme: Optional[ThemeSpec] = None,
        ui_style: str = "glass",
    ) -> None:
        super().__init__(parent)
        self._theme: ThemeSpec = theme or get_theme("violet")
        self._ui_style: str = ui_style
        self._modes: List[ModeProfile] = [m.clone() for m in modes] if modes else build_default_modes()
        self._launcher_items: List[AppItem] = list(launcher_items or [])
        self._selected_id: str = (
            active_mode_id
            if any(m.id == active_mode_id for m in self._modes)
            else self._modes[0].id
        )
        self._activate_on_save: Optional[str] = None
        self._sidebar_rows: List[_ModeSidebarRow] = []
        self._color_btns: List[_ColorDotButton] = []
        self._icon_btns: List[_IconPillButton] = []
        self._loading_form = False
        self._delete_armed = False
        self._reset_armed = False

        self._delete_confirm_timer = QTimer(self)
        self._delete_confirm_timer.setSingleShot(True)
        self._delete_confirm_timer.timeout.connect(self._disarm_delete)

        self._reset_confirm_timer = QTimer(self)
        self._reset_confirm_timer.setSingleShot(True)
        self._reset_confirm_timer.timeout.connect(self._disarm_reset)

        self._warn_timer = QTimer(self)
        self._warn_timer.setSingleShot(True)
        self._warn_timer.timeout.connect(lambda: self._warn_lbl.hide())

        self.setWindowTitle(tr("modes_ed.title"))
        self.setFixedSize(860, 640)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self._build_ui()
        self._rebuild_sidebar()
        self._load_selected_into_form()

        self._fade_anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade_anim.setDuration(190)
        self._fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _current_mode(self) -> Optional[ModeProfile]:
        for m in self._modes:
            if m.id == self._selected_id:
                return m
        return self._modes[0] if self._modes else None

    def _style_btn(self, btn: GlassButton, accent: Optional[QColor] = None) -> None:
        pal = resolve_style_palette(self._ui_style, self._theme)
        btn.apply_theme(self._theme)
        btn.set_ui_style(self._ui_style)
        btn.set_light_mode(pal.is_light)
        if accent is not None:
            btn.set_accent(accent)

    def _build_ui(self) -> None:
        t = self._theme
        sid = self._ui_style
        pal = resolve_style_palette(sid, t)
        accent_hex = pal.accent if sid != "glass" else (t.swatch if not t.is_light else "#4f46e5")
        card_bg = pal.header_bg if sid == "tactile" else (pal.surface_bg if sid == "obsidian" else ("rgba(15, 23, 42, 0.045)" if t.is_light else "rgba(255, 255, 255, 0.045)"))
        card_border = pal.border if sid != "glass" else ("rgba(15, 23, 42, 0.10)" if t.is_light else "rgba(255, 255, 255, 0.10)")
        card_r = 10 if sid == "tactile" else (7 if sid == "obsidian" else 14)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        container = QWidget(self)
        container.setObjectName("modesEditorContainer")
        outer.addWidget(container)

        root = QVBoxLayout(container)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(12)

        # --- Header ---
        hdr = QHBoxLayout()
        hdr_text = QVBoxLayout()
        hdr_text.setSpacing(2)
        title = QLabel(tr("modes_ed.title"))
        title.setStyleSheet(f"color: {pal.text_primary}; font-size: 18px; font-weight: 700;")
        sub = QLabel(tr("modes_ed.subtitle"))
        sub.setStyleSheet(f"color: {pal.text_muted}; font-size: 12px;")
        hdr_text.addWidget(title)
        hdr_text.addWidget(sub)
        hdr.addLayout(hdr_text, 1)

        btn_x = GlassButton("✕", radius=10, danger=True, font_size=10, pad_x=0, pad_y=0)
        btn_x.setFixedSize(30, 30)
        self._style_btn(btn_x)
        btn_x.clicked.connect(self.reject)
        hdr.addWidget(btn_x, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(hdr)

        # --- Body (Sidebar + Right Editor) ---
        body = QHBoxLayout()
        body.setSpacing(16)

        # Left sidebar
        sidebar = QFrame()
        sidebar.setFixedWidth(226)
        sidebar.setStyleSheet(
            f"QFrame {{ background-color: {card_bg}; border: 1px solid {card_border}; border-radius: {card_r}px; }}"
        )
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(10, 10, 10, 10)
        sb_layout.setSpacing(8)

        sb_scroll = QScrollArea()
        sb_scroll.setWidgetResizable(True)
        sb_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        sb_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sb_host = QWidget()
        sb_host.setStyleSheet("background: transparent;")
        self._sidebar_layout = QVBoxLayout(sb_host)
        self._sidebar_layout.setContentsMargins(0, 0, 0, 0)
        self._sidebar_layout.setSpacing(6)
        self._sidebar_layout.addStretch()
        sb_scroll.setWidget(sb_host)
        sb_layout.addWidget(sb_scroll, 1)

        btn_new = GlassButton(
            tr("modes_ed.new_btn"),
            accent=QColor(accent_hex),
            radius=10,
            font_size=10,
            bold=True,
            pad_x=10,
            pad_y=7,
        )
        self._style_btn(btn_new, QColor(accent_hex))
        btn_new.clicked.connect(self._create_new_mode)
        sb_layout.addWidget(btn_new)

        self._btn_reset = GlassButton(tr("modes_ed.reset_btn"), radius=10, font_size=9, pad_x=10, pad_y=6)
        self._style_btn(self._btn_reset)
        self._btn_reset.clicked.connect(self._on_reset_clicked)
        sb_layout.addWidget(self._btn_reset)
        body.addWidget(sidebar)

        # Right scrollable editor
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right_host = QWidget()
        right_host.setStyleSheet("background: transparent;")
        r_layout = QVBoxLayout(right_host)
        r_layout.setContentsMargins(0, 0, 6, 4)
        r_layout.setSpacing(12)

        # 1) Identity & Style card
        id_card = QFrame()
        id_card.setStyleSheet(
            f"QFrame {{ background-color: {card_bg}; border: 1px solid {card_border}; border-radius: {card_r}px; }}"
        )
        id_layout = QVBoxLayout(id_card)
        id_layout.setContentsMargins(14, 12, 14, 12)
        id_layout.setSpacing(10)

        name_hdr = QHBoxLayout()
        lbl_name = QLabel(tr("modes_ed.name_lbl"))
        lbl_name.setStyleSheet(f"color: {pal.accent}; font-weight: 600; border: none;")
        name_hdr.addWidget(lbl_name)
        name_hdr.addStretch()
        id_layout.addLayout(name_hdr)

        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        self._name_edit = QLineEdit()
        self._name_edit.setPlaceholderText(tr("modes_ed.name_ph"))
        self._name_edit.textChanged.connect(self._on_name_changed)
        name_row.addWidget(self._name_edit, 1)

        self._btn_delete = GlassButton(tr("modes_ed.delete_btn"), danger=True, radius=10, font_size=9, pad_x=12, pad_y=6)
        self._style_btn(self._btn_delete)
        self._btn_delete.clicked.connect(self._on_delete_clicked)
        name_row.addWidget(self._btn_delete)
        id_layout.addLayout(name_row)

        style_row = QHBoxLayout()
        style_row.setSpacing(8)
        lbl_style = QLabel(tr("modes_ed.style_lbl"))
        lbl_style.setStyleSheet(f"color: {pal.text_muted}; font-size: 11px; border: none;")
        style_row.addWidget(lbl_style)
        for hx in MODE_COLOR_PALETTE:
            cb = _ColorDotButton(hx, parent=id_card)
            cb.clicked.connect(lambda _c=False, col=hx: self._on_color_picked(col))
            style_row.addWidget(cb)
            self._color_btns.append(cb)
        style_row.addStretch()
        id_layout.addLayout(style_row)

        icon_row = QHBoxLayout()
        icon_row.setSpacing(6)
        for glyph in MODE_ICON_PALETTE:
            ib = _IconPillButton(glyph, theme=t, ui_style=sid, parent=id_card)
            ib.clicked.connect(lambda _c=False, g=glyph: self._on_icon_picked(g))
            icon_row.addWidget(ib)
            self._icon_btns.append(ib)
        icon_row.addStretch()
        id_layout.addLayout(icon_row)

        power_row = QHBoxLayout()
        power_row.setSpacing(10)
        lbl_power = QLabel(tr("modes_ed.power_lbl"))
        lbl_power.setStyleSheet(f"color: {t.accent}; font-weight: 600; border: none;")
        power_row.addWidget(lbl_power)
        self._power_combo = QComboBox()
        self._power_combo.addItem(tr("power.unchanged_desc"), POWER_UNCHANGED)
        self._power_combo.addItem(tr("power.balanced_desc"), POWER_BALANCED)
        self._power_combo.addItem(tr("power.high_desc"), POWER_HIGH)
        self._power_combo.addItem(tr("power.ultimate_desc"), POWER_ULTIMATE)
        self._power_combo.currentIndexChanged.connect(self._on_power_changed)
        power_row.addWidget(self._power_combo, 1)
        id_layout.addLayout(power_row)

        r_layout.addWidget(id_card)

        # 2) Close Processes card
        close_card = QFrame()
        close_card.setStyleSheet(
            f"QFrame {{ background-color: {card_bg}; border: 1px solid {card_border}; border-radius: 14px; }}"
        )
        cl_layout = QVBoxLayout(close_card)
        cl_layout.setContentsMargins(14, 12, 14, 12)
        cl_layout.setSpacing(8)

        cl_hdr = QHBoxLayout()
        lbl_close = QLabel(tr("modes_ed.close_sec"))
        lbl_close.setStyleSheet(f"color: {t.accent}; font-size: 13px; font-weight: 600; border: none;")
        cl_hdr.addWidget(lbl_close)
        cl_hdr.addStretch()
        self._btn_clear_close = GlassButton(tr("modes_ed.clear_list"), radius=8, font_size=8, pad_x=8, pad_y=3)
        self._btn_clear_close.set_light_mode(t.is_light)
        self._btn_clear_close.clicked.connect(self._clear_close_list)
        cl_hdr.addWidget(self._btn_clear_close)
        cl_layout.addLayout(cl_hdr)

        close_hint = QLabel(tr("modes_ed.close_hint"))
        close_hint.setWordWrap(True)
        close_hint.setStyleSheet(f"color: {t.text_muted}; font-size: 11px; border: none;")
        cl_layout.addWidget(close_hint)

        presets_row = QHBoxLayout()
        presets_row.setSpacing(6)
        for preset_key, i18n_key in (
            ("browsers", "modes_ed.preset_browsers"),
            ("messengers", "modes_ed.preset_messengers"),
            ("torrents", "modes_ed.preset_torrents"),
        ):
            pb = GlassButton(tr(i18n_key), radius=9, font_size=9, pad_x=9, pad_y=4)
            pb.set_light_mode(t.is_light)
            pb.clicked.connect(lambda _c=False, pk=preset_key: self._add_preset(pk))
            presets_row.addWidget(pb)
        presets_row.addStretch()
        cl_layout.addLayout(presets_row)

        add_close_row = QHBoxLayout()
        add_close_row.setSpacing(6)
        btn_pick_run = GlassButton(tr("modes_ed.pick_running"), radius=9, font_size=9, bold=True, pad_x=10, pad_y=6)
        btn_pick_run.set_light_mode(t.is_light)
        btn_pick_run.clicked.connect(self._open_running_picker)
        add_close_row.addWidget(btn_pick_run)

        self._exe_input = QLineEdit()
        self._exe_input.setPlaceholderText(tr("modes_ed.add_exe_ph"))
        self._exe_input.returnPressed.connect(self._add_manual_exe)
        add_close_row.addWidget(self._exe_input, 1)

        btn_add_exe = GlassButton(tr("modes_ed.add_btn"), radius=9, font_size=9, pad_x=10, pad_y=6)
        btn_add_exe.set_light_mode(t.is_light)
        btn_add_exe.clicked.connect(self._add_manual_exe)
        add_close_row.addWidget(btn_add_exe)

        btn_browse_exe = GlassButton("📁", radius=9, font_size=10, pad_x=0, pad_y=0)
        btn_browse_exe.setFixedSize(32, 30)
        btn_browse_exe.setToolTip(tr("modes_ed.browse_exe_tt"))
        btn_browse_exe.set_light_mode(t.is_light)
        btn_browse_exe.clicked.connect(self._browse_close_exe)
        add_close_row.addWidget(btn_browse_exe)
        cl_layout.addLayout(add_close_row)

        self._warn_lbl = QLabel("")
        self._warn_lbl.setStyleSheet("color: #f87171; font-size: 11px; border: none;")
        self._warn_lbl.hide()
        cl_layout.addWidget(self._warn_lbl)

        self._close_chips_host = QWidget()
        self._close_chips_host.setStyleSheet("background: transparent; border: none;")
        self._close_chips_layout = FlowLayout(self._close_chips_host, margin=0, h_spacing=6, v_spacing=6)
        cl_layout.addWidget(self._close_chips_host)

        self._close_empty_lbl = QLabel(tr("modes_ed.close_empty"))
        self._close_empty_lbl.setStyleSheet(f"color: {t.text_muted}; font-size: 11px; font-style: italic; border: none;")
        cl_layout.addWidget(self._close_empty_lbl)

        r_layout.addWidget(close_card)

        # 3) Launch Apps card
        launch_card = QFrame()
        launch_card.setStyleSheet(
            f"QFrame {{ background-color: {card_bg}; border: 1px solid {card_border}; border-radius: 14px; }}"
        )
        ln_layout = QVBoxLayout(launch_card)
        ln_layout.setContentsMargins(14, 12, 14, 12)
        ln_layout.setSpacing(8)

        ln_hdr = QHBoxLayout()
        lbl_launch = QLabel(tr("modes_ed.launch_sec"))
        lbl_launch.setStyleSheet(f"color: {t.accent}; font-size: 13px; font-weight: 600; border: none;")
        ln_hdr.addWidget(lbl_launch)
        ln_hdr.addStretch()
        self._btn_clear_launch = GlassButton(tr("modes_ed.clear_list"), radius=8, font_size=8, pad_x=8, pad_y=3)
        self._btn_clear_launch.set_light_mode(t.is_light)
        self._btn_clear_launch.clicked.connect(self._clear_launch_list)
        ln_hdr.addWidget(self._btn_clear_launch)
        ln_layout.addLayout(ln_hdr)

        launch_hint = QLabel(tr("modes_ed.launch_hint"))
        launch_hint.setWordWrap(True)
        launch_hint.setStyleSheet(f"color: {t.text_muted}; font-size: 11px; border: none;")
        ln_layout.addWidget(launch_hint)

        add_launch_row = QHBoxLayout()
        add_launch_row.setSpacing(8)
        btn_pick_launcher = GlassButton(tr("modes_ed.pick_launcher"), radius=9, font_size=9, bold=True, pad_x=11, pad_y=6)
        btn_pick_launcher.set_light_mode(t.is_light)
        btn_pick_launcher.clicked.connect(self._open_launcher_picker)
        add_launch_row.addWidget(btn_pick_launcher)

        btn_browse_app = GlassButton(tr("modes_ed.browse_app"), radius=9, font_size=9, pad_x=11, pad_y=6)
        btn_browse_app.set_light_mode(t.is_light)
        btn_browse_app.clicked.connect(self._browse_launch_app)
        add_launch_row.addWidget(btn_browse_app)
        add_launch_row.addStretch()
        ln_layout.addLayout(add_launch_row)

        self._launch_list_host = QWidget()
        self._launch_list_host.setStyleSheet("background: transparent; border: none;")
        self._launch_list_layout = QVBoxLayout(self._launch_list_host)
        self._launch_list_layout.setContentsMargins(0, 2, 0, 0)
        self._launch_list_layout.setSpacing(6)
        ln_layout.addWidget(self._launch_list_host)

        self._launch_empty_lbl = QLabel(tr("modes_ed.launch_empty"))
        self._launch_empty_lbl.setStyleSheet(f"color: {t.text_muted}; font-size: 11px; font-style: italic; border: none;")
        ln_layout.addWidget(self._launch_empty_lbl)

        r_layout.addWidget(launch_card)
        r_layout.addStretch()

        right_scroll.setWidget(right_host)
        body.addWidget(right_scroll, 1)
        root.addLayout(body, 1)

        # --- Footer ---
        footer = QHBoxLayout()
        footer.setSpacing(10)
        self._btn_save_apply = GlassButton(tr("modes_ed.save_apply"), radius=12, font_size=10, bold=True, pad_x=16, pad_y=8)
        self._style_btn(self._btn_save_apply)
        self._btn_save_apply.clicked.connect(self._save_and_activate)
        footer.addWidget(self._btn_save_apply)
        footer.addStretch()

        btn_cancel = GlassButton(tr("modes_ed.cancel"), radius=12, font_size=10, pad_x=16, pad_y=8)
        self._style_btn(btn_cancel)
        btn_cancel.clicked.connect(self.reject)
        btn_save = GlassButton(
            tr("modes_ed.save"),
            accent=QColor(accent_hex),
            radius=12,
            font_size=10,
            bold=True,
            pad_x=22,
            pad_y=8,
        )
        self._style_btn(btn_save, QColor(accent_hex))
        btn_save.clicked.connect(self._save_only)
        footer.addWidget(btn_cancel)
        footer.addWidget(btn_save)
        root.addLayout(footer)

        # Propagate active style & theme to every nested GlassButton inside the editor
        for gb in container.findChildren(GlassButton):
            gb.apply_theme(t)
            gb.set_ui_style(sid)
            gb.set_light_mode(pal.is_light)

        self.setStyleSheet(_common_dialog_qss(t, "modesEditorContainer", ui_style=sid))

    # --- Sidebar & selection ---
    def _rebuild_sidebar(self) -> None:
        while self._sidebar_layout.count() > 1:
            child = self._sidebar_layout.takeAt(0)
            if child and child.widget():
                child.widget().deleteLater()
        self._sidebar_rows.clear()

        for prof in self._modes:
            row = _ModeSidebarRow(prof, active=(prof.id == self._selected_id), theme=self._theme, ui_style=self._ui_style)
            row.clicked.connect(lambda _c=False, mid=prof.id: self._select_mode(mid))
            self._sidebar_layout.insertWidget(self._sidebar_layout.count() - 1, row)
            self._sidebar_rows.append(row)

    def _refresh_sidebar_row(self, profile: ModeProfile) -> None:
        for row in self._sidebar_rows:
            if row.mode_id == profile.id:
                row.update_meta(profile, active=(profile.id == self._selected_id))
            else:
                other = next((m for m in self._modes if m.id == row.mode_id), None)
                if other:
                    row.update_meta(other, active=(other.id == self._selected_id))

    def _select_mode(self, mode_id: str) -> None:
        if mode_id == self._selected_id:
            return
        self._disarm_delete()
        self._selected_id = mode_id
        self._load_selected_into_form()
        prof = self._current_mode()
        if prof:
            self._refresh_sidebar_row(prof)

    def _load_selected_into_form(self) -> None:
        prof = self._current_mode()
        if not prof:
            return
        self._loading_form = True
        try:
            self._name_edit.setText(prof.display_name())
            can_del = len(self._modes) > 1
            self._btn_delete.setEnabled(can_del)
            self._btn_delete.setToolTip("" if can_del else tr("modes_ed.delete_last_tt"))

            for cb in self._color_btns:
                cb.set_selected(cb.hex_color.lower() == prof.color.lower())
            for ib in self._icon_btns:
                ib.set_selected(ib.glyph == prof.icon)

            idx = self._power_combo.findData(prof.power_plan)
            self._power_combo.setCurrentIndex(idx if idx >= 0 else 1)

            self._render_close_chips(prof)
            self._render_launch_rows(prof)
        finally:
            self._loading_form = False

    def _render_close_chips(self, prof: ModeProfile) -> None:
        while self._close_chips_layout.count():
            child = self._close_chips_layout.takeAt(0)
            if child and child.widget():
                child.widget().deleteLater()

        has_items = bool(prof.close_processes)
        self._close_chips_host.setVisible(has_items)
        self._close_empty_lbl.setVisible(not has_items)
        self._btn_clear_close.setVisible(has_items)

        for entry in prof.close_processes:
            chip = _ProcessChip(entry, self._theme, self._close_chips_host)
            chip.removed.connect(self._remove_close_process)
            self._close_chips_layout.addWidget(chip)

    def _render_launch_rows(self, prof: ModeProfile) -> None:
        while self._launch_list_layout.count():
            child = self._launch_list_layout.takeAt(0)
            if child and child.widget():
                child.widget().deleteLater()

        has_items = bool(prof.launch_apps)
        self._launch_list_host.setVisible(has_items)
        self._launch_empty_lbl.setVisible(not has_items)
        self._btn_clear_launch.setVisible(has_items)

        t = self._theme
        row_bg = "rgba(15, 23, 42, 0.05)" if t.is_light else "rgba(255, 255, 255, 0.055)"
        row_border = "rgba(15, 23, 42, 0.10)" if t.is_light else "rgba(255, 255, 255, 0.10)"

        for entry in prof.launch_apps:
            row_w = QFrame(self._launch_list_host)
            row_w.setStyleSheet(
                f"QFrame {{ background-color: {row_bg}; border: 1px solid {row_border}; border-radius: 10px; }}"
            )
            rl = QHBoxLayout(row_w)
            rl.setContentsMargins(12, 7, 8, 7)
            rl.setSpacing(10)

            text_col = QVBoxLayout()
            text_col.setSpacing(1)
            nm_lbl = QLabel(entry.name)
            nm_lbl.setStyleSheet(f"color: {t.text_primary}; font-size: 12px; font-weight: 600; border: none;")
            sub_lbl = QLabel(entry.path)
            sub_lbl.setStyleSheet(f"color: {t.text_muted}; font-size: 10px; border: none;")
            text_col.addWidget(nm_lbl)
            text_col.addWidget(sub_lbl)
            rl.addLayout(text_col, 1)

            rm_btn = GlassButton("✕", danger=True, radius=8, font_size=9, pad_x=0, pad_y=0)
            rm_btn.setFixedSize(26, 26)
            self._style_btn(rm_btn)
            rm_btn.clicked.connect(lambda _c=False, p=entry.path: self._remove_launch_app(p))
            rl.addWidget(rm_btn)

            self._launch_list_layout.addWidget(row_w)

    # --- Mutations ---
    def _create_new_mode(self) -> None:
        used_colors = {m.color.lower() for m in self._modes}
        next_color = next((c for c in MODE_COLOR_PALETTE if c.lower() not in used_colors), MODE_COLOR_PALETTE[0])
        new_mode = ModeProfile(
            id=f"custom_{uuid.uuid4().hex[:8]}",
            name=tr("modes_ed.new_default_name"),
            use_i18n_name=False,
            color=next_color,
            icon="🎮",
            power_plan=POWER_BALANCED,
            close_processes=[],
            launch_apps=[],
            builtin=False,
        )
        self._modes.append(new_mode)
        self._selected_id = new_mode.id
        self._rebuild_sidebar()
        self._load_selected_into_form()
        self._name_edit.setFocus()
        self._name_edit.selectAll()

    def _on_name_changed(self, text: str) -> None:
        if self._loading_form:
            return
        prof = self._current_mode()
        if not prof:
            return
        prof.name = text.strip() or prof.name
        prof.use_i18n_name = False
        self._refresh_sidebar_row(prof)

    def _on_color_picked(self, hex_color: str) -> None:
        prof = self._current_mode()
        if not prof:
            return
        prof.color = hex_color
        for cb in self._color_btns:
            cb.set_selected(cb.hex_color.lower() == hex_color.lower())
        self._refresh_sidebar_row(prof)

    def _on_icon_picked(self, glyph: str) -> None:
        prof = self._current_mode()
        if not prof:
            return
        prof.icon = glyph
        for ib in self._icon_btns:
            ib.set_selected(ib.glyph == glyph)
        self._refresh_sidebar_row(prof)

    def _on_power_changed(self) -> None:
        if self._loading_form:
            return
        prof = self._current_mode()
        if not prof:
            return
        plan = self._power_combo.currentData()
        if plan:
            prof.power_plan = str(plan)

    def _disarm_delete(self) -> None:
        self._delete_armed = False
        self._btn_delete.setText(tr("modes_ed.delete_btn"))

    def _on_delete_clicked(self) -> None:
        if len(self._modes) <= 1:
            return
        if not self._delete_armed:
            self._delete_armed = True
            self._btn_delete.setText(tr("modes_ed.delete_confirm"))
            self._delete_confirm_timer.start(3000)
            return
        self._delete_confirm_timer.stop()
        self._disarm_delete()
        idx = next((i for i, m in enumerate(self._modes) if m.id == self._selected_id), -1)
        if idx >= 0:
            self._modes.pop(idx)
            new_idx = max(0, min(len(self._modes) - 1, idx))
            self._selected_id = self._modes[new_idx].id
            self._rebuild_sidebar()
            self._load_selected_into_form()

    def _disarm_reset(self) -> None:
        self._reset_armed = False
        self._btn_reset.setText(tr("modes_ed.reset_btn"))

    def _on_reset_clicked(self) -> None:
        if not self._reset_armed:
            self._reset_armed = True
            self._btn_reset.setText(tr("modes_ed.reset_confirm"))
            self._reset_confirm_timer.start(3000)
            return
        self._reset_confirm_timer.stop()
        self._disarm_reset()
        self._modes = build_default_modes()
        self._selected_id = self._modes[0].id
        self._rebuild_sidebar()
        self._load_selected_into_form()

    def _show_warning(self, msg: str) -> None:
        self._warn_lbl.setText(msg)
        self._warn_lbl.show()
        self._warn_timer.start(3000)

    def _add_close_entries(self, entries: List[ModeProcessEntry]) -> None:
        prof = self._current_mode()
        if not prof or not entries:
            return
        existing = {e.exe for e in prof.close_processes}
        added = False
        for e in entries:
            if not e.exe:
                continue
            if is_protected_process(e.exe):
                self._show_warning(tr("modes_ed.protected_warn"))
                continue
            if e.exe not in existing:
                prof.close_processes.append(ModeProcessEntry(e.exe, e.name))
                existing.add(e.exe)
                added = True
        if added:
            self._render_close_chips(prof)
            self._refresh_sidebar_row(prof)

    def _add_preset(self, preset_key: str) -> None:
        raw = PROCESS_PRESETS.get(preset_key, [])
        self._add_close_entries([ModeProcessEntry(exe, name) for exe, name in raw])

    def _add_manual_exe(self) -> None:
        raw = self._exe_input.text().strip()
        if not raw:
            return
        exe = normalize_exe_name(raw)
        if not exe:
            return
        if is_protected_process(exe):
            self._show_warning(tr("modes_ed.protected_warn"))
            return
        self._add_close_entries([ModeProcessEntry(exe, friendly_name_for_exe(exe))])
        self._exe_input.clear()

    def _open_native_file_dialog(self, title: str, filter_str: str) -> str:
        hwnd = int(self.winId())
        set_window_topmost(hwnd, False)
        try:
            path, _ = QFileDialog.getOpenFileName(self, title, "", filter_str)
            return path
        finally:
            set_window_topmost(hwnd, True)
            self.raise_()
            self.activateWindow()
            force_foreground_window(hwnd)

    def _browse_close_exe(self) -> None:
        path = self._open_native_file_dialog(
            tr("modes_ed.browse_exe_title"),
            "Executables (*.exe);;All files (*.*)",
        )
        if path:
            exe = normalize_exe_name(path)
            if exe:
                self._add_close_entries([ModeProcessEntry(exe, friendly_name_for_exe(exe))])

    def _open_running_picker(self) -> None:
        prof = self._current_mode()
        if not prof:
            return
        dlg = _RunningProcessesPickerDialog({e.exe for e in prof.close_processes}, self._theme, self, ui_style=self._ui_style)
        if dlg.exec():
            self._add_close_entries(dlg.get_selected())

    def _remove_close_process(self, exe: str) -> None:
        prof = self._current_mode()
        if not prof:
            return
        prof.close_processes = [e for e in prof.close_processes if e.exe != exe]
        self._render_close_chips(prof)
        self._refresh_sidebar_row(prof)

    def _clear_close_list(self) -> None:
        prof = self._current_mode()
        if not prof:
            return
        prof.close_processes.clear()
        self._render_close_chips(prof)
        self._refresh_sidebar_row(prof)

    def _add_launch_entries(self, entries: List[ModeLaunchEntry]) -> None:
        prof = self._current_mode()
        if not prof or not entries:
            return
        existing = {e.path.lower() for e in prof.launch_apps}
        added = False
        for e in entries:
            key = e.path.lower()
            if key and key not in existing:
                prof.launch_apps.append(e)
                existing.add(key)
                added = True
        if added:
            self._render_launch_rows(prof)
            self._refresh_sidebar_row(prof)

    def _open_launcher_picker(self) -> None:
        prof = self._current_mode()
        if not prof:
            return
        dlg = _LauncherAppsPickerDialog(
            self._launcher_items,
            {e.path for e in prof.launch_apps},
            self._theme,
            self,
            ui_style=self._ui_style,
        )
        if dlg.exec():
            self._add_launch_entries(dlg.get_selected())

    def _browse_launch_app(self) -> None:
        path = self._open_native_file_dialog(
            tr("modes_ed.browse_app_title"),
            "Apps & shortcuts (*.exe *.lnk *.url);;All files (*.*)",
        )
        if path:
            p = Path(path)
            proc = p.name.lower() if p.suffix.lower() == ".exe" else ""
            entry = ModeLaunchEntry(
                name=friendly_name_for_exe(p.name) if proc else p.stem,
                path=str(p),
                args=[],
                process_name=proc,
            )
            self._add_launch_entries([entry])

    def _remove_launch_app(self, path: str) -> None:
        prof = self._current_mode()
        if not prof:
            return
        low = path.lower()
        prof.launch_apps = [e for e in prof.launch_apps if e.path.lower() != low]
        self._render_launch_rows(prof)
        self._refresh_sidebar_row(prof)

    def _clear_launch_list(self) -> None:
        prof = self._current_mode()
        if not prof:
            return
        prof.launch_apps.clear()
        self._render_launch_rows(prof)
        self._refresh_sidebar_row(prof)

    # --- Save / Close ---
    def _save_only(self) -> None:
        self._activate_on_save = None
        self.accept()

    def _save_and_activate(self) -> None:
        prof = self._current_mode()
        self._activate_on_save = prof.id if prof else None
        self.accept()

    def get_result(self) -> Tuple[List[ModeProfile], Optional[str]]:
        return [m.clone() for m in self._modes], self._activate_on_save

    def showEvent(self, event) -> None:
        super().showEvent(event)
        _center_dialog(self)
        set_window_topmost(int(self.winId()), True)
        self.raise_()
        self.activateWindow()
        force_foreground_window(int(self.winId()))
        self.setWindowOpacity(0.0)
        self._fade_anim.stop()
        self._fade_anim.setStartValue(0.0)
        self._fade_anim.setEndValue(1.0)
        self._fade_anim.start()
