import ctypes
from ctypes import wintypes
import math
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional

from PyQt6.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QVBoxLayout,
    QWidget,
)

from clipboard_manager import ClipboardManager
from core.mode_switcher import ModeSwitcher
from core.tray_controller import AuraTrayController
from i18n import set_ui_lang, tr
from launcher_styles import (
    CustomizationConfig,
    LauncherStyleSpec,
    get_active_customization,
    get_base_style_id,
    get_launcher_style,
    get_style_display_name,
    get_ui_font_css,
    resolve_effective_theme,
    resolve_style_palette,
    scale_font_px,
    set_active_customization,
    set_custom_styles,
)
from process_tracker import (
    RunningWindowInfo,
    focus_window,
    get_keyboard_layout_code,
    is_autostart_enabled,
    launch_as_admin,
    match_running_items,
    open_file_location,
    power_restart,
    power_shutdown,
    power_sleep,
    set_autostart,
    terminate_process,
)
from scanner import scan_all_apps
from search_engine import score_match
from settings_manager import AuraSettings, load_settings, save_settings
from storage import (
    AppItem,
    AppStorage,
    COVERS_DIR,
    create_item_from_path,
    extract_dominant_color,
)
from themes import ThemeSpec, get_theme, get_theme_display_name, set_custom_themes
from ui.clipboard_overlay import ClipboardOverlay
from ui.customization_studio import CustomizationStudioDialog
from ui.flow_layout import FlowLayout
from ui.live_translate import LiveTranslateController
from ui.media_fx import get_wallpaper_pixmap, make_ui_font, paint_background_pattern, parse_qcolor
from ui.mode_popup import ModeCornerPopup, ModeSwitchHudToast
from ui.modes_editor import ModesEditorDialog
from ui.screen_translate import ScreenTranslateOverlay
from ui.screenshot_pin import ScreenshotPinController
from ui.search_box import GlowingSearchInput
from ui.style_picker import StyleSwitcherButton
from ui.widgets import (
    AddEditDialog,
    AppCard,
    AuraLogoWidget,
    CLOCK_144,
    DropOverlayWidget,
    FilterTabBar,
    GlassButton,
    SettingsDialog,
    SmoothScrollArea,
    StartupToastWindow,
    SystemMiniWidget,
    ThemeDropdownPanel,
    ToastBanner,
    _damp,
)
from ui.win_glass import (
    HOTKEY_ID_CLIPBOARD,
    HOTKEY_ID_LIVE_TRANSLATE,
    HOTKEY_ID_TOGGLE,
    HOTKEY_ID_TRANSLATE,
    apply_window_backdrop,
    force_foreground_window,
    register_clipboard_hotkey,
    register_global_hotkey,
    register_live_translate_hotkey,
    register_translate_hotkey,
    set_window_topmost,
    unregister_global_hotkey,
)


WM_AURA_SHOW = 0x8000 + 101


def _resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / relative


class MainWindow(QMainWindow):
    _sig_tray_modes_popup = pyqtSignal()
    _sig_tray_modes_editor = pyqtSignal()
    _sig_tray_quit = pyqtSignal()
    _sig_mode_switched = pyqtSignal(str, str)

    def __init__(self, start_hidden: bool = True):
        super().__init__()
        self.storage = AppStorage()
        self.settings: AuraSettings = load_settings()
        set_ui_lang(self.settings.ui_language)
        set_custom_themes(self.settings.custom_themes)
        set_custom_styles(self.settings.custom_styles)
        self._customization: CustomizationConfig = CustomizationConfig.from_dict(self.settings.customization)
        set_active_customization(self._customization)
        self._raw_theme: ThemeSpec = get_theme(self.settings.theme)
        self._theme: ThemeSpec = resolve_effective_theme(self._raw_theme, self._customization)
        self._ui_style_id: str = self.settings.ui_style
        self._ui_style: LauncherStyleSpec = get_launcher_style(self._ui_style_id, self._customization)
        self._last_typo_sig = None
        self._last_layout_sig = self._customization.layout_signature()
        self._last_base_style = self._ui_style.id
        self._mode_switcher = ModeSwitcher()
        self._tray_controller: Optional[AuraTrayController] = None
        self._active_category = "all"
        self._drag_pos: Optional[QPoint] = None
        self._glass_applied = False
        self._hotkey_registered = False
        self._force_quit = False
        self._modal_depth = 0
        self._modes_editor_open = False
        self._start_hidden = start_hidden

        # Cards, running state & keyboard navigation
        self._cards: List[AppCard] = []
        self._running_map: Dict[str, RunningWindowInfo] = {}
        self._selected_index: int = 0
        self._grid_nav_active: bool = False
        self._last_rendered_ids: List[str] = []

        # Adaptive Ambient Glow state (smoothly tints background toward hovered card color)
        self._hovered_card: Optional[AppCard] = None
        self._ambient_r: float = float(self._theme.blob1[0])
        self._ambient_g: float = float(self._theme.blob1[1])
        self._ambient_b: float = float(self._theme.blob1[2])
        self._ambient_tr: float = self._ambient_r
        self._ambient_tg: float = self._ambient_g
        self._ambient_tb: float = self._ambient_b
        self._ambient_alpha: float = 0.0
        self._ambient_alpha_target: float = 0.0
        self._ambient_pos: QPointF = QPointF(550.0, 360.0)
        self._ambient_pos_target: QPointF = QPointF(550.0, 360.0)

        # Overlay fade/scale/glide animation state (144 FPS)
        self._overlay_alpha = 0.0
        self._overlay_target = 0.0
        self._overlay_scale = 0.95
        self._overlay_scale_target = 1.0
        self._overlay_base_pos = QPoint()
        self._overlay_hiding = False
        self._is_dragging_over = False
        self._focus_loss_release_ticks = 0
        self._aurora_phase = 0.0

        self.setWindowTitle("Aura Launcher")
        self.resize(self._customization.window_width, self._customization.window_height)
        self.setMinimumSize(760, 520)
        # Lightweight Always-on-Top system overlay (hidden from Taskbar and Alt+Tab)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)

        # Smart focus-loss timer: keeps launcher open while user drags a file from Explorer
        self._focus_loss_timer = QTimer(self)
        self._focus_loss_timer.setInterval(45)
        self._focus_loss_timer.timeout.connect(self._check_deferred_focus_loss)

        self._build_ui()
        self._apply_customization(
            self._customization,
            style_id=self._ui_style_id,
            theme_id=self.settings.theme,
            save=False,
            force_rebuild_grid=False,
        )
        self._setup_tray()

        # Ensure native HWND exists immediately so hotkeys work even while hidden in tray!
        self._register_all_hotkeys()
        self._translate_overlay = ScreenTranslateOverlay()
        self._translate_overlay.set_target_lang(self.settings.translate_target_lang)
        self._translate_overlay.target_lang_changed.connect(self._on_translate_target_lang_changed)
        self._translate_overlay.set_ai_config(
            self.settings.ai_enabled,
            self.settings.ai_api_key,
            self.settings.ai_model,
        )
        self._translate_overlay.apply_theme(self._theme)
        self._live_translate = LiveTranslateController(self)
        self._live_translate.set_target_lang(self.settings.translate_target_lang)
        self._live_translate.target_lang_changed.connect(self._on_translate_target_lang_changed)
        self._live_translate.apply_theme(self._theme)
        self._clipboard_manager = ClipboardManager(self, max_items=self.settings.clipboard_max_items)
        self._clipboard_overlay = ClipboardOverlay(self._clipboard_manager)
        self._clipboard_overlay.apply_theme(self._theme)
        self._screenshot_pin = ScreenshotPinController(self._clipboard_manager, theme=self._theme, parent=self)
        self._clipboard_manager.new_image_captured.connect(self._screenshot_pin.on_new_clipboard_image)
        self._clipboard_overlay.pin_image_requested.connect(self._screenshot_pin.pin_image)
        self._startup_toast = StartupToastWindow(tr("startup.ready"))
        self._startup_toast.apply_theme(self._theme)
        self._apply_customization(
            self._customization,
            style_id=self._ui_style_id,
            theme_id=self.settings.theme,
            save=False,
            force_rebuild_grid=False,
        )

        # Auto-discover Steam, Discord, and games on first launch if library is empty
        if not self.storage.items:
            QTimer.singleShot(250, lambda: self._scan_apps(auto=True))

        if not self._start_hidden:
            QTimer.singleShot(40, self.show_overlay)

    def _register_all_hotkeys(self) -> None:
        hwnd = int(self.winId())
        unregister_global_hotkey(hwnd)
        self._hotkey_registered = register_global_hotkey(hwnd, self.settings.hotkey_toggle)
        self._translate_hotkey_registered = register_translate_hotkey(hwnd, self.settings.hotkey_translate)
        self._clipboard_hotkey_registered = register_clipboard_hotkey(hwnd, self.settings.hotkey_clipboard)
        self._live_translate_hotkey_registered = register_live_translate_hotkey(
            hwnd, self.settings.hotkey_live_translate
        )

    def _setup_tray(self) -> None:
        self._mode_popup = ModeCornerPopup(
            theme=self._theme,
            modes=self._mode_switcher.get_modes(),
        )
        self._mode_popup.mode_selected.connect(self._on_popup_mode_selected)
        self._mode_popup.edit_modes_requested.connect(self._open_modes_editor)
        self._mode_hud_toast = ModeSwitchHudToast(theme=self._theme)

        self._sig_tray_modes_popup.connect(self._toggle_modes_popup)
        self._sig_tray_modes_editor.connect(self._open_modes_editor)
        self._sig_tray_quit.connect(self._quit_app)
        self._sig_mode_switched.connect(self._on_mode_switched)

        icon_file = _resource_path("assets/aura.ico")
        base_icon = icon_file if icon_file.exists() else None
        self._tray_controller = AuraTrayController(
            mode_switcher=self._mode_switcher,
            base_icon_path=base_icon,
            on_open_modes_popup=self._sig_tray_modes_popup.emit,
            on_quit_launcher=self._sig_tray_quit.emit,
            on_mode_switched=self._sig_mode_switched.emit,
            on_open_modes_editor=self._sig_tray_modes_editor.emit,
        )
        self._tray_controller.start()

        if self._start_hidden and self.settings.show_tray_notifications:
            QTimer.singleShot(450, self._show_startup_notification)

    def _toggle_modes_popup(self) -> None:
        self._mode_popup.toggle_popup(self._mode_switcher.current_mode)

    def _on_popup_mode_selected(self, mode: str) -> None:
        if self._tray_controller is not None:
            self._tray_controller.select_mode(mode)

    def _open_modes_editor(self) -> None:
        if self._modes_editor_open:
            return
        self._modes_editor_open = True
        self._set_modal_active(True)
        try:
            parent_win = self if self.isVisible() else None
            dlg = ModesEditorDialog(
                self._mode_switcher.get_modes(),
                self._mode_switcher.current_mode,
                launcher_items=self.storage.items,
                parent=parent_win,
                theme=self._theme,
                ui_style=self._ui_style.id,
            )
            if dlg.exec():
                new_modes, activate_id = dlg.get_result()
                self._mode_switcher.save_modes(new_modes)
                if hasattr(self, "_mode_popup"):
                    self._mode_popup.set_modes(
                        self._mode_switcher.get_modes(),
                        self._mode_switcher.current_mode,
                    )
                if self._tray_controller is not None:
                    self._tray_controller.refresh_modes()
                if activate_id and self._tray_controller is not None:
                    self._tray_controller.select_mode(activate_id)
                elif self.isVisible():
                    self.toast.show_message(tr("modes_ed.saved_toast"))
        finally:
            self._modes_editor_open = False
            self._set_modal_active(False)

    def _on_mode_switched(self, mode: str, status: str) -> None:
        if hasattr(self, "_mode_hud_toast"):
            profile = self._mode_switcher.get_mode(mode) or self._mode_switcher.get_current_profile()
            self._mode_hud_toast.show_mode(profile, status)
        if status and self.isVisible():
            self.toast.show_message(status)

    def _show_startup_notification(self) -> None:
        self._startup_toast.show_notification()

    def _quit_app(self) -> None:
        self._force_quit = True
        self._startup_toast.hide()
        if hasattr(self, "_mode_popup"):
            self._mode_popup.hide()
        if hasattr(self, "_mode_hud_toast"):
            self._mode_hud_toast.hide()
        self._translate_overlay.close_overlay()
        self._live_translate.stop()
        self._clipboard_overlay.hide()
        if hasattr(self, "_screenshot_pin"):
            self._screenshot_pin.close_all()
        if (
            self._hotkey_registered
            or self._translate_hotkey_registered
            or self._clipboard_hotkey_registered
            or self._live_translate_hotkey_registered
        ):
            unregister_global_hotkey(int(self.winId()))
            self._hotkey_registered = False
            self._translate_hotkey_registered = False
            self._clipboard_hotkey_registered = False
            self._live_translate_hotkey_registered = False
        if self._tray_controller is not None:
            self._tray_controller.stop()
        QApplication.quit()

    def start_live_translate(self) -> None:
        # Never open MainWindow; if it happens to be open, hide it cleanly before selection
        if self.isVisible():
            self.hide()
            QTimer.singleShot(50, self._live_translate.trigger_hotkey)
        else:
            self._live_translate.trigger_hotkey()

    def toggle_clipboard_overlay(self) -> None:
        if self.isVisible():
            self.hide()
        self._clipboard_overlay.toggle()

    def start_screen_translate(self) -> None:
        if self._translate_overlay.isVisible():
            self._translate_overlay.close_overlay()
            return
        if self.isVisible():
            self.hide()
            QTimer.singleShot(60, self._translate_overlay.start)
        else:
            self._translate_overlay.start()

    # --- 144 FPS Overlay Show / Hide (scale 0.95 -> 1.0 + opacity + subtle glide) ---
    def _center_on_active_screen(self) -> None:
        cursor_pos = QCursor.pos()
        screen = QApplication.screenAt(cursor_pos) or QApplication.primaryScreen()
        if not screen:
            return
        avail = screen.availableGeometry()
        x = avail.x() + (avail.width() - self.width()) // 2
        pos_mode = self._customization.window_position
        if pos_mode == "top":
            y = avail.y() + 56
        elif pos_mode == "bottom":
            y = avail.bottom() - self.height() - 36
        else:
            y = avail.y() + (avail.height() - self.height()) // 2
        y = max(avail.y() + 8, min(avail.bottom() - self.height() - 8, y))
        self._overlay_base_pos = QPoint(x, y)
        self.move(self._overlay_base_pos)

    def _step_overlay_fade(self, dt: float) -> bool:
        mult = max(0.4, min(2.2, self._customization.anim_speed / 100.0))
        speed = (18.0 if self._overlay_target > 0.5 else 22.0) * mult
        self._overlay_alpha = _damp(self._overlay_alpha, self._overlay_target, speed, dt)
        self._overlay_scale = _damp(self._overlay_scale, self._overlay_scale_target, speed, dt)

        done_alpha = abs(self._overlay_alpha - self._overlay_target) < 0.006
        done_scale = abs(self._overlay_scale - self._overlay_scale_target) < 0.001
        if done_alpha and done_scale:
            self._overlay_alpha = self._overlay_target
            self._overlay_scale = self._overlay_scale_target
            self.setWindowOpacity(self._overlay_alpha)
            if not self._overlay_hiding and not self._overlay_base_pos.isNull():
                self.move(self._overlay_base_pos)
            self.update()
            if self._overlay_hiding and self._overlay_alpha <= 0.01:
                self._overlay_hiding = False
                self.hide()
            return False

        self.setWindowOpacity(max(0.0, min(1.0, self._overlay_alpha)))
        if not self._overlay_base_pos.isNull() and self._drag_pos is None:
            glide_y = int(round((1.0 - self._overlay_alpha) * 10.0))
            self.move(self._overlay_base_pos.x(), self._overlay_base_pos.y() + glide_y)
        self.update()
        return True

    def toggle_overlay(self) -> None:
        if self.isVisible() and not self._overlay_hiding and self._overlay_target > 0.5:
            self.hide_overlay()
        else:
            self.show_overlay()

    def show_overlay(self) -> None:
        self._overlay_hiding = False
        self._grid_nav_active = False

        # Respect configured default tab (favorites falls back to all if user has no favorites)
        default_cat = self.settings.default_tab
        if default_cat == "favorites" and not any(item.favorite for item in self.storage.items):
            default_cat = "all"
        self._active_category = default_cat
        self.filter_tabs.set_active(default_cat, animate=False)
        self._last_rendered_ids.clear()
        self._hovered_card = None
        self._ambient_alpha = 0.0
        self._ambient_alpha_target = 0.0

        # Reset search query cleanly
        self.search_input.blockSignals(True)
        self.search_input.clear()
        self.search_input.blockSignals(False)

        # Refresh running processes and system status
        self._running_map = match_running_items(self.storage.items)
        self.sys_widget.refresh_status()

        self._refresh_grid(animate=True, force=True)
        self._center_on_active_screen()

        self._overlay_alpha = 0.0
        self._overlay_target = 1.0
        self._overlay_scale = 0.95
        self._overlay_scale_target = 1.0
        self.setWindowOpacity(0.0)
        if not self._overlay_base_pos.isNull():
            self.move(self._overlay_base_pos.x(), self._overlay_base_pos.y() + 10)
        self.show()
        self.raise_()
        self.activateWindow()
        force_foreground_window(int(self.winId()))

        self.search_input.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        if self._ui_style.instant_open:
            self._overlay_alpha = 1.0
            self._overlay_target = 1.0
            self._overlay_scale = 1.0
            self._overlay_scale_target = 1.0
            self.setWindowOpacity(1.0)
            if not self._overlay_base_pos.isNull():
                self.move(self._overlay_base_pos)
            self.update()
        else:
            CLOCK_144.add(self._step_overlay_fade)

    def hide_overlay(self) -> None:
        if hasattr(self, "theme_dropdown") and self.theme_dropdown.is_open():
            self.theme_dropdown.fold()
            self.btn_theme.setChecked(False)
        self._hovered_card = None
        self._ambient_alpha_target = 0.0
        self._clear_spotlight_cards()
        if not self.isVisible() or self._overlay_hiding:
            return
        if self._ui_style.instant_open:
            self._overlay_hiding = False
            self._overlay_alpha = 0.0
            self._overlay_target = 0.0
            self.hide()
            return
        self._overlay_base_pos = self.pos()
        self._overlay_hiding = True
        self._overlay_target = 0.0
        self._overlay_scale_target = 0.96
        CLOCK_144.add(self._step_overlay_fade)

    def _apply_window_backdrop(self) -> None:
        if not self._glass_applied:
            return
        apply_window_backdrop(int(self.winId()), self._ui_style_id, self._theme, self._customization)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._glass_applied:
            self._glass_applied = True
            self._apply_window_backdrop()

    def closeEvent(self, event) -> None:
        if self._force_quit:
            event.accept()
            return
        # Always minimize to tray on close instead of terminating
        event.ignore()
        self.hide_overlay()

    @staticmethod
    def _is_mouse_button_down() -> bool:
        user32 = ctypes.windll.user32
        return bool((user32.GetAsyncKeyState(0x01) & 0x8000) or (user32.GetAsyncKeyState(0x02) & 0x8000))

    def _check_deferred_focus_loss(self) -> None:
        if (
            not self.isVisible()
            or self._overlay_hiding
            or self.isActiveWindow()
            or self._is_dragging_over
            or self._modal_depth > 0
        ):
            self._focus_loss_timer.stop()
            self._focus_loss_release_ticks = 0
            return
        if self._is_mouse_button_down():
            self._focus_loss_release_ticks = 0
            return
        self._focus_loss_release_ticks += 1
        if self._focus_loss_release_ticks >= 3:
            self._focus_loss_timer.stop()
            self._focus_loss_release_ticks = 0
            self.hide_overlay()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            if self.isMinimized():
                self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
                self.hide_overlay()
                return
        if event.type() == QEvent.Type.ActivationChange:
            if self.isActiveWindow():
                self._focus_loss_timer.stop()
                self._focus_loss_release_ticks = 0
            elif (
                self.settings.close_on_focus_loss
                and self.isVisible()
                and self._modal_depth == 0
                and not self._overlay_hiding
                and not self._is_dragging_over
            ):
                if self._is_mouse_button_down():
                    # User may be starting a drag from Explorer — wait until release or drag-enter
                    self._focus_loss_release_ticks = 0
                    self._focus_loss_timer.start()
                else:
                    self.hide_overlay()

    def nativeEvent(self, eventType, message):
        try:
            if eventType == b"windows_generic_MSG":
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_AURA_SHOW:
                    self.show_overlay()
                    return True, 0
                WM_HOTKEY = 0x0312
                if msg.message == WM_HOTKEY:
                    if msg.wParam == HOTKEY_ID_TOGGLE:
                        self.toggle_overlay()
                        return True, 0
                    if msg.wParam == HOTKEY_ID_TRANSLATE:
                        self.start_screen_translate()
                        return True, 0
                    if msg.wParam == HOTKEY_ID_LIVE_TRANSLATE:
                        self.start_live_translate()
                        return True, 0
                    if msg.wParam == HOTKEY_ID_CLIPBOARD:
                        self.toggle_clipboard_overlay()
                        return True, 0
        except Exception:
            pass
        return False, 0

    def _set_modal_active(self, active: bool) -> None:
        if active:
            self._modal_depth += 1
        else:
            self._modal_depth = max(0, self._modal_depth - 1)
            if self._modal_depth == 0 and self.isVisible():
                self.activateWindow()
                self.search_input.setFocus()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "drop_overlay"):
            self.drop_overlay.setGeometry(self.rect())

    # --- UI Construction ---
    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("rootWidget")
        root.setMouseTracking(True)
        self.setCentralWidget(root)

        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(26, 20, 26, 24)
        main_layout.setSpacing(18)
        self._main_layout = main_layout

        # --- Top Bar: Brand + Live Search + Gear Settings + System Mini-Widget ---
        top_bar = QHBoxLayout()
        top_bar.setSpacing(12)

        brand_box = QHBoxLayout()
        brand_box.setSpacing(8)
        self.logo_mark = AuraLogoWidget(size=26, theme=self._theme, glow=True, parent=self)
        brand_box.addWidget(self.logo_mark)
        top_bar.addLayout(brand_box)

        top_bar.addSpacing(8)

        self.search_input = GlowingSearchInput(theme=self._theme, parent=self)
        self.search_input.setObjectName("searchInput")
        self.search_input.setPlaceholderText(tr("search.placeholder"))
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._on_search_changed)
        self.search_input.installEventFilter(self)
        top_bar.addWidget(self.search_input, 1)

        # Prominent Launcher Style Switcher button (opens live preview modal)
        self.btn_style = StyleSwitcherButton(
            theme=self._theme,
            ui_style=self._ui_style.id,
            parent=self,
        )
        self.btn_style.clicked.connect(self._open_style_picker)
        top_bar.addWidget(self.btn_style)

        # In-launcher UI Language Switcher (EN / RU)
        self.btn_lang = GlassButton(
            "EN" if self.settings.ui_language == "en" else "RU",
            radius=14,
            font_size=10,
            bold=True,
            pad_x=0,
            pad_y=0,
        )
        self.btn_lang.setFixedSize(38, 38)
        self.btn_lang.setToolTip(tr("btn.lang.tooltip"))
        self.btn_lang.clicked.connect(self._toggle_ui_language)
        top_bar.addWidget(self.btn_lang)

        # Dedicated Theme Picker button (unfolds animated theme list)
        self.btn_theme = GlassButton("🎨", radius=14, font_size=13, pad_x=0, pad_y=0)
        self.btn_theme.setFixedSize(38, 38)
        self.btn_theme.setCheckable(True)
        self.btn_theme.setToolTip(tr("btn.theme.tooltip"))
        self.btn_theme.clicked.connect(self._toggle_theme_dropdown)
        top_bar.addWidget(self.btn_theme)

        # Compact Settings Gear button
        self.btn_settings = GlassButton("⚙", radius=14, font_size=13, pad_x=0, pad_y=0)
        self.btn_settings.setFixedSize(38, 38)
        self.btn_settings.setToolTip(tr("btn.settings.tooltip"))
        self.btn_settings.clicked.connect(self._show_settings_menu)
        top_bar.addWidget(self.btn_settings)

        top_bar.addSpacing(4)

        # Compact System Mini-Widget (Time + RU/EN Layout + Power Menu)
        self.sys_widget = SystemMiniWidget(get_keyboard_layout_code, self)
        self.sys_widget.menu_active.connect(self._set_modal_active)
        self.sys_widget.power_sleep_requested.connect(self._do_power_sleep)
        self.sys_widget.power_restart_requested.connect(self._do_power_restart)
        self.sys_widget.power_shutdown_requested.connect(self._do_power_shutdown)
        top_bar.addWidget(self.sys_widget)

        main_layout.addLayout(top_bar)

        # --- Filter Pills (Sliding Pill Tab Bar) + Hint/Stats ---
        filter_bar = QHBoxLayout()
        filter_bar.setSpacing(10)

        categories = [
            ("all", tr("tab.all")),
            ("games", tr("tab.games")),
            ("apps", tr("tab.apps")),
            ("files", tr("tab.files")),
            ("favorites", tr("tab.favorites")),
        ]
        self.filter_tabs = FilterTabBar(categories, theme=self._theme, parent=self)
        self.filter_tabs.category_changed.connect(self._set_category)
        filter_bar.addWidget(self.filter_tabs)

        filter_bar.addStretch()

        self.count_label = QLabel(tr("count.items", count=0) + "  •  Alt+Space")
        self.count_label.setObjectName("countLabel")
        filter_bar.addWidget(self.count_label)

        main_layout.addLayout(filter_bar)

        # --- Smooth 144 FPS Scrollable Card Grid ---
        self.scroll_area = SmoothScrollArea()
        self.scroll_area.setObjectName("cardScroll")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.viewport().setMouseTracking(True)
        self.scroll_area.viewport().installEventFilter(self)

        self.grid_container = QWidget()
        self.grid_container.setObjectName("gridContainer")
        self.grid_container.setMouseTracking(True)
        self.grid_container.installEventFilter(self)
        self.flow_layout = FlowLayout(self.grid_container, margin=4, h_spacing=18, v_spacing=18)
        self.scroll_area.setWidget(self.grid_container)
        main_layout.addWidget(self.scroll_area, 1)

        # --- Empty State ---
        self.empty_widget = QWidget()
        empty_layout = QVBoxLayout(self.empty_widget)
        empty_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.setSpacing(12)

        self.empty_logo = AuraLogoWidget(size=56, theme=self._theme, glow=True, parent=self)
        empty_icon_row = QHBoxLayout()
        empty_icon_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_icon_row.addWidget(self.empty_logo)

        self.empty_title = QLabel(tr("empty.title"))
        self.empty_title.setObjectName("emptyTitle")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.empty_sub = QLabel(tr("empty.sub"))
        self.empty_sub.setObjectName("emptySub")
        self.empty_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)

        empty_btn_row = QHBoxLayout()
        empty_btn_row.setSpacing(12)
        empty_btn_row.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.empty_scan_btn = GlassButton(
            tr("empty.scan_btn"),
            accent=QColor("#6366f1"),
            radius=15,
            font_size=10,
            bold=True,
            pad_x=20,
            pad_y=10,
        )
        self.empty_scan_btn.clicked.connect(lambda: self._scan_apps(auto=False))

        self.empty_btn = GlassButton(
            tr("empty.add_btn"),
            radius=15,
            font_size=10,
            pad_x=18,
            pad_y=10,
        )
        self.empty_btn.clicked.connect(self._open_add_dialog)

        empty_btn_row.addWidget(self.empty_scan_btn)
        empty_btn_row.addWidget(self.empty_btn)

        empty_layout.addLayout(empty_icon_row)
        empty_layout.addWidget(self.empty_title)
        empty_layout.addWidget(self.empty_sub)
        empty_layout.addSpacing(8)
        empty_layout.addLayout(empty_btn_row)

        main_layout.addWidget(self.empty_widget, 1)
        self.empty_widget.hide()

        # --- Animated Toast Notification ---
        self.toast = ToastBanner(self)

        # --- Animated Unfolding Theme Dropdown ---
        self.theme_dropdown = ThemeDropdownPanel(self.settings.theme, self)
        self.theme_dropdown.theme_selected.connect(lambda tid: self._apply_theme(tid, save=True))
        self.theme_dropdown.customize_requested.connect(lambda: self._open_style_picker(initial_tab="colors"))
        self.theme_dropdown.closed.connect(lambda: self.btn_theme.setChecked(False))

        # --- Smooth 144 FPS Drag & Drop Overlay ---
        self.drop_overlay = DropOverlayWidget(self, theme=self._theme)

    def _toggle_theme_dropdown(self, checked: bool) -> None:
        if checked:
            pos = self.btn_theme.mapTo(self, QPoint(self.btn_theme.width() - self.theme_dropdown.PANEL_W, self.btn_theme.height() + 8))
            pos.setX(max(14, min(self.width() - self.theme_dropdown.PANEL_W - 14, pos.x())))
            self.theme_dropdown.unfold(pos)
        else:
            self.theme_dropdown.fold()

    def _apply_theme(self, theme_id: str, save: bool = True) -> None:
        self._apply_customization(
            self._customization,
            style_id=self._ui_style_id,
            theme_id=theme_id,
            save=save,
            force_rebuild_grid=False,
        )
        if save:
            self.toast.show_message(tr("toast.theme", name=get_theme_display_name(self._raw_theme.id)))

    def _apply_ui_style(self, style_id: str, save: bool = True, rebuild_grid: bool = True) -> None:
        self._apply_customization(
            self._customization,
            style_id=style_id,
            theme_id=self._raw_theme.id,
            save=save,
            force_rebuild_grid=rebuild_grid,
        )
        if save:
            self.toast.show_message(tr("toast.style_switched", name=get_style_display_name(self._ui_style_id)))

    def _apply_customization(
        self,
        cfg: CustomizationConfig,
        *,
        style_id: Optional[str] = None,
        theme_id: Optional[str] = None,
        save: bool = True,
        force_rebuild_grid: bool = False,
    ) -> None:
        self._customization = cfg.clone()
        set_active_customization(self._customization)

        if style_id is not None:
            self._ui_style_id = style_id
        if theme_id is not None:
            self._raw_theme = get_theme(theme_id)
        self._theme = resolve_effective_theme(self._raw_theme, self._customization)
        self._ui_style = get_launcher_style(self._ui_style_id, self._customization)
        sid = self._ui_style.id  # base style id: glass | obsidian | tactile

        if save:
            self.settings.ui_style = self._ui_style_id
            self.settings.theme = self._raw_theme.id
            self.settings.customization = self._customization.to_dict()
            self.settings.glass_opacity = max(20, min(100, self._customization.window_opacity))
            save_settings(self.settings)

        # Global QApplication font (only when typography actually changes)
        typo_sig = self._customization.typography_signature()
        if typo_sig != self._last_typo_sig:
            self._last_typo_sig = typo_sig
            app = QApplication.instance()
            if app is not None:
                app.setFont(make_ui_font(10, custom=self._customization))
            self.btn_style.apply_language()

        # Margins & window size
        pad = self._customization.window_padding
        if hasattr(self, "_main_layout"):
            self._main_layout.setContentsMargins(pad, max(12, pad - 4), pad, pad)
        if self.width() != self._customization.window_width or self.height() != self._customization.window_height:
            screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
            tw = self._customization.window_width
            th = self._customization.window_height
            if screen is not None:
                av = screen.availableGeometry()
                tw = max(760, min(av.width() - 16, tw))
                th = max(520, min(av.height() - 16, th))
            self.resize(tw, th)
            if self.isVisible():
                self._center_on_active_screen()

        # Chrome visibility toggles
        self.logo_mark.setVisible(self._customization.show_logo)
        self.btn_style.setVisible(self._customization.show_style_button)
        self.btn_lang.setVisible(self._customization.show_lang_button)
        self.btn_theme.setVisible(self._customization.show_theme_button)
        self.filter_tabs.setVisible(self._customization.show_filter_tabs)
        self.count_label.setVisible(self._customization.show_count_label)
        self.sys_widget.setVisible(self._customization.show_sys_widget)
        self.sys_widget.apply_customization(self._customization)

        # Clear ambient card glow when disabled or non-glass
        if sid != "glass" or not self._customization.enable_ambient_glow:
            self._hovered_card = None
            self._ambient_alpha = 0.0
            self._ambient_alpha_target = 0.0
            CLOCK_144.remove(self._step_ambient_glow)

        pal = resolve_style_palette(self._ui_style_id, self._raw_theme, self._customization)
        eff_light = pal.is_light

        self.theme_dropdown.set_ui_style(self._ui_style_id)
        self.theme_dropdown.set_theme_state(self._raw_theme.id)
        self.search_input.set_ui_style(self._ui_style_id)
        self.search_input.apply_theme(self._theme)
        self.filter_tabs.set_ui_style(self._ui_style_id)
        self.filter_tabs.apply_theme(self._theme)
        self.btn_style.set_ui_style(self._ui_style_id)
        self.btn_style.apply_theme(self._theme)
        for btn in (self.btn_lang, self.btn_theme, self.btn_settings, self.empty_scan_btn, self.empty_btn):
            btn.apply_theme(self._theme)
            btn.set_ui_style(self._ui_style_id)
            btn.set_light_mode(eff_light)
        self.empty_scan_btn.set_accent(parse_qcolor(pal.accent if sid != "glass" else "#6366f1"))
        self.sys_widget.set_ui_style(self._ui_style_id)
        self.sys_widget.apply_theme(self._theme)
        self.logo_mark.set_ui_style(self._ui_style_id)
        self.logo_mark.apply_theme(self._theme)
        self.empty_logo.set_ui_style(self._ui_style_id)
        self.empty_logo.apply_theme(self._theme)
        self.toast.set_ui_style(self._ui_style_id)
        self.toast.apply_theme(self._theme)
        if hasattr(self, "drop_overlay"):
            self.drop_overlay.set_ui_style(self._ui_style_id)
            self.drop_overlay.apply_theme(self._theme)
        if hasattr(self, "_clipboard_overlay"):
            self._clipboard_overlay.apply_ui_style(self._ui_style_id)
            self._clipboard_overlay.apply_theme(self._theme)
        if hasattr(self, "_screenshot_pin"):
            self._screenshot_pin.apply_ui_style(self._ui_style_id)
            self._screenshot_pin.apply_theme(self._theme)
        if hasattr(self, "_translate_overlay"):
            self._translate_overlay.apply_ui_style(self._ui_style_id)
            self._translate_overlay.apply_theme(self._theme)
        if hasattr(self, "_live_translate"):
            self._live_translate.apply_ui_style(self._ui_style_id)
            self._live_translate.apply_theme(self._theme)
        if hasattr(self, "_startup_toast"):
            self._startup_toast.apply_ui_style(self._ui_style_id)
            self._startup_toast.apply_theme(self._theme)
        if hasattr(self, "_mode_popup"):
            self._mode_popup.apply_ui_style(self._ui_style_id)
            self._mode_popup.apply_theme(self._theme)
        if hasattr(self, "_mode_hud_toast"):
            self._mode_hud_toast.apply_ui_style(self._ui_style_id)
            self._mode_hud_toast.apply_theme(self._theme)

        self.flow_layout.set_spacing(self._ui_style.grid_h_spacing, self._ui_style.grid_v_spacing)
        self._apply_styles()
        self._apply_window_backdrop()

        layout_sig = self._customization.layout_signature()
        need_rebuild = force_rebuild_grid or (layout_sig != self._last_layout_sig) or (sid != self._last_base_style)
        self._last_layout_sig = layout_sig
        self._last_base_style = sid
        if need_rebuild:
            self._last_rendered_ids.clear()
            self._refresh_grid(animate=False, force=True)
        else:
            for card in self._cards:
                card.apply_theme(self._theme)
                card.apply_ui_style(self._ui_style_id)
        self.update()

    def _open_style_picker(self, initial_tab: str = "styles") -> None:
        if hasattr(self, "theme_dropdown") and self.theme_dropdown.is_open():
            self.theme_dropdown.fold()
            self.btn_theme.setChecked(False)
        orig_style = self._ui_style_id
        orig_theme = self._raw_theme.id
        orig_cfg = self._customization.clone()
        orig_custom_styles = [dict(x) for x in self.settings.custom_styles]
        orig_custom_themes = [dict(x) for x in self.settings.custom_themes]

        self._set_modal_active(True)
        try:
            dlg = CustomizationStudioDialog(
                current_style=orig_style,
                current_theme=orig_theme,
                customization=orig_cfg,
                custom_styles=orig_custom_styles,
                custom_themes=orig_custom_themes,
                initial_tab=initial_tab,
                parent=self,
            )

            def _on_live_preview(sid: str, tid: str, cfg_dict: dict) -> None:
                self._apply_customization(
                    CustomizationConfig.from_dict(cfg_dict),
                    style_id=sid,
                    theme_id=tid,
                    save=False,
                    force_rebuild_grid=False,
                )

            def _on_styles_upd(items: list) -> None:
                self.settings.custom_styles = [dict(x) for x in items]
                set_custom_styles(self.settings.custom_styles)

            def _on_themes_upd(items: list) -> None:
                self.settings.custom_themes = [dict(x) for x in items]
                set_custom_themes(self.settings.custom_themes)
                self.theme_dropdown.rebuild_themes()

            dlg.preview_changed.connect(_on_live_preview)
            dlg.custom_styles_updated.connect(_on_styles_upd)
            dlg.custom_themes_updated.connect(_on_themes_upd)

            if dlg.exec():
                self.settings.custom_styles = dlg.get_custom_styles()
                self.settings.custom_themes = dlg.get_custom_themes()
                set_custom_styles(self.settings.custom_styles)
                set_custom_themes(self.settings.custom_themes)
                self.theme_dropdown.rebuild_themes()
                self._apply_customization(
                    dlg.get_customization(),
                    style_id=dlg.selected_style(),
                    theme_id=dlg.selected_theme(),
                    save=True,
                    force_rebuild_grid=True,
                )
                self.toast.show_message(tr("studio.toast_applied"))
            else:
                self.settings.custom_styles = orig_custom_styles
                self.settings.custom_themes = orig_custom_themes
                set_custom_styles(orig_custom_styles)
                set_custom_themes(orig_custom_themes)
                self.theme_dropdown.rebuild_themes()
                self._apply_customization(
                    orig_cfg,
                    style_id=orig_style,
                    theme_id=orig_theme,
                    save=False,
                    force_rebuild_grid=True,
                )
        finally:
            self._set_modal_active(False)

    def _on_translate_target_lang_changed(self, lang_code: str) -> None:
        if not lang_code:
            return
        self.settings.translate_target_lang = lang_code
        save_settings(self.settings)
        if hasattr(self, "_translate_overlay"):
            self._translate_overlay.set_target_lang(lang_code)
        if hasattr(self, "_live_translate"):
            self._live_translate.set_target_lang(lang_code)

    def _toggle_ui_language(self) -> None:
        new_lang = "ru" if self.settings.ui_language == "en" else "en"
        self.settings.ui_language = new_lang
        save_settings(self.settings)
        set_ui_lang(new_lang)
        self._apply_language()
        self.toast.show_message(tr("toast.lang_switched"))

    def _apply_language(self) -> None:
        self.btn_lang.setText("EN" if self.settings.ui_language == "en" else "RU")
        self.btn_lang.setToolTip(tr("btn.lang.tooltip"))
        if hasattr(self, "btn_style"):
            self.btn_style.apply_language()
        self.btn_theme.setToolTip(tr("btn.theme.tooltip"))
        self.btn_settings.setToolTip(tr("btn.settings.tooltip"))
        self.search_input.setPlaceholderText(tr("search.placeholder"))
        self.filter_tabs.set_tabs(
            [
                ("all", tr("tab.all")),
                ("games", tr("tab.games")),
                ("apps", tr("tab.apps")),
                ("files", tr("tab.files")),
                ("favorites", tr("tab.favorites")),
            ]
        )
        self.empty_title.setText(tr("empty.title"))
        self.empty_sub.setText(tr("empty.sub"))
        self.empty_scan_btn.setText(tr("empty.scan_btn"))
        self.empty_btn.setText(tr("empty.add_btn"))
        self.theme_dropdown.apply_language()
        self.sys_widget.apply_language()
        if hasattr(self, "_startup_toast"):
            self._startup_toast.apply_language()
        if hasattr(self, "_mode_popup"):
            self._mode_popup.set_modes(
                self._mode_switcher.get_modes(),
                self._mode_switcher.current_mode,
            )
            self._mode_popup.apply_language()
        if hasattr(self, "_clipboard_overlay"):
            self._clipboard_overlay.apply_language()
        if hasattr(self, "_screenshot_pin"):
            self._screenshot_pin.apply_language()
        if hasattr(self, "_translate_overlay"):
            self._translate_overlay.apply_language()
        if hasattr(self, "_live_translate"):
            self._live_translate.apply_language()
        if self._tray_controller is not None:
            self._tray_controller.refresh_language()
        self._refresh_grid(animate=False, force=True)

    def _apply_styles(self) -> None:
        t = self._theme
        sid = self._ui_style.id
        pal = resolve_style_palette(self._ui_style_id, self._raw_theme, self._customization)
        sb_bg = pal.sb_bg
        sb_handle = pal.sb_handle
        sb_hover = pal.sb_hover
        sb_press = pal.sb_press
        count_col = pal.text_muted
        title_col = pal.text_primary
        sub_col = pal.text_muted
        accent_col = pal.accent
        font_css = get_ui_font_css(self._customization)
        mono_css = get_ui_font_css(self._customization, mono=(self._customization.mono_meta or sid == "tactile"))
        self.setStyleSheet(
            f"""
            #rootWidget, #gridContainer, #cardScroll {{
                background: transparent;
            }}
            #logoIcon {{
                color: {accent_col};
                font-size: {scale_font_px(20, self._customization)}px;
            }}
            #brandTitle {{
                color: {title_col};
                font-family: {font_css};
                font-size: {scale_font_px(16, self._customization)}px;
                font-weight: 700;
                letter-spacing: 4px;
            }}
            #countLabel {{
                color: {count_col};
                font-family: {mono_css};
                font-size: {scale_font_px(11 if sid == "tactile" else 12, self._customization)}px;
                font-weight: {pal.font_weight};
            }}
            #emptyIcon {{
                color: {accent_col};
                font-size: 44px;
            }}
            #emptyTitle {{
                color: {title_col};
                font-family: {font_css};
                font-size: {scale_font_px(20, self._customization)}px;
                font-weight: 700;
            }}
            #emptySub {{
                color: {sub_col};
                font-family: {font_css};
                font-size: {scale_font_px(13, self._customization)}px;
                font-weight: {pal.font_weight};
            }}
            QScrollBar:vertical {{
                background: {sb_bg};
                width: 12px;
                margin: 4px 2px 4px 4px;
                border-radius: 6px;
            }}
            QScrollBar::handle:vertical {{
                background: {sb_handle};
                border-radius: 6px;
                min-height: 48px;
            }}
            QScrollBar::handle:vertical:hover {{
                background: {sb_hover};
            }}
            QScrollBar::handle:vertical:pressed {{
                background: {sb_press};
            }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
                background: transparent;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
                background: transparent;
            }}
            """
        )

    # --- Settings Gear Menu ---
    def _show_settings_menu(self) -> None:
        menu = QMenu(self)
        sid = self._ui_style.id
        pal = resolve_style_palette(sid, self._theme)
        if sid == "obsidian":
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
            QMenu::item:disabled {{ color: {pal.text_muted}; }}
            QMenu::separator {{ height: 1px; background: {pal.divider}; margin: 4px 6px; }}
            """
        elif sid == "tactile":
            menu_qss = f"""
            QMenu {{
                background-color: {pal.surface_bg};
                border: 1.5px solid {pal.border};
                border-radius: 9px;
                padding: 5px;
                color: {pal.text_primary};
                font-family: "Segoe UI Variable", "Segoe UI";
                font-size: 13px;
            }}
            QMenu::item {{ padding: 7px 16px; border-radius: 5px; }}
            QMenu::item:selected {{ background-color: {pal.accent}; color: {pal.text_on_accent}; }}
            QMenu::item:disabled {{ color: {pal.text_muted}; }}
            QMenu::separator {{ height: 1px; background: {pal.dot_color}; margin: 4px 6px; }}
            """
        else:
            menu_qss = """
            QMenu {
                background-color: rgba(20, 24, 38, 245);
                border: 1px solid rgba(255, 255, 255, 0.24);
                border-radius: 14px;
                padding: 6px;
                color: #f8fafc;
                font-family: "Segoe UI Variable", "Segoe UI";
                font-size: 13px;
            }
            QMenu::item { padding: 8px 18px; border-radius: 9px; }
            QMenu::item:selected { background-color: rgba(255, 255, 255, 0.16); }
            QMenu::item:disabled { color: rgba(148, 163, 184, 180); }
            QMenu::separator { height: 1px; background: rgba(255, 255, 255, 0.12); margin: 4px 8px; }
            """
        menu.setStyleSheet(menu_qss)

        act_settings = QAction(tr("menu.settings"), self)
        act_settings.triggered.connect(self._open_settings_dialog)
        menu.addAction(act_settings)

        act_style = QAction(tr("menu.style"), self)
        act_style.triggered.connect(self._open_style_picker)
        menu.addAction(act_style)

        act_modes = QAction(tr("menu.modes"), self)
        act_modes.triggered.connect(self._open_modes_editor)
        menu.addAction(act_modes)

        menu.addSeparator()

        act_scan = QAction(tr("menu.scan"), self)
        act_scan.triggered.connect(lambda: self._scan_apps(auto=False))
        menu.addAction(act_scan)

        act_add = QAction(tr("menu.add"), self)
        act_add.triggered.connect(self._open_add_dialog)
        menu.addAction(act_add)

        act_tr = QAction(tr("menu.translate", hotkey=self.settings.hotkey_translate), self)
        act_tr.triggered.connect(self.start_screen_translate)
        menu.addAction(act_tr)

        act_live_tr = QAction(tr("menu.live_translate", hotkey=self.settings.hotkey_live_translate), self)
        act_live_tr.triggered.connect(self.start_live_translate)
        menu.addAction(act_live_tr)

        act_cb = QAction(tr("menu.clipboard", hotkey=self.settings.hotkey_clipboard), self)
        act_cb.triggered.connect(self.toggle_clipboard_overlay)
        menu.addAction(act_cb)

        act_autostart = QAction(tr("menu.autostart"), self)
        act_autostart.setCheckable(True)
        act_autostart.setChecked(is_autostart_enabled())
        act_autostart.triggered.connect(self._toggle_autostart)
        menu.addAction(act_autostart)

        menu.addSeparator()

        act_hk = QAction(
            f"⌨  {self.settings.hotkey_toggle} | {self.settings.hotkey_clipboard} | {self.settings.hotkey_translate}",
            self,
        )
        act_hk.setEnabled(False)
        menu.addAction(act_hk)

        menu.addSeparator()

        act_quit = QAction(tr("menu.quit"), self)
        act_quit.triggered.connect(self._quit_app)
        menu.addAction(act_quit)

        self._set_modal_active(True)
        try:
            pos = self.btn_settings.mapToGlobal(QPoint(-140, self.btn_settings.height() + 6))
            menu.exec(pos)
        finally:
            self._set_modal_active(False)

    # --- Keyboard Navigation (Arrows + Enter + Esc) ---
    def _grid_columns(self) -> int:
        margins = self.flow_layout.contentsMargins()
        avail = max(1, self.grid_container.width() - margins.left() - margins.right())
        step = self._ui_style.card_w + self.flow_layout.horizontalSpacing()
        return max(1, (avail + self.flow_layout.horizontalSpacing()) // step)

    def _set_selected_index(self, idx: int) -> None:
        if not self._cards:
            self._selected_index = -1
            return
        idx = max(0, min(len(self._cards) - 1, idx))
        if 0 <= self._selected_index < len(self._cards):
            self._cards[self._selected_index].set_selected(False)
        self._selected_index = idx
        card = self._cards[self._selected_index]
        card.set_selected(True)
        self.scroll_area.ensureWidgetVisible(card, 24, 24)

    def _handle_nav_key(self, key: int) -> bool:
        if key == Qt.Key.Key_Escape:
            if hasattr(self, "theme_dropdown") and self.theme_dropdown.is_open():
                self.theme_dropdown.fold()
                self.btn_theme.setChecked(False)
                return True
            self.hide_overlay()
            return True

        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if 0 <= self._selected_index < len(self._cards):
                card = self._cards[self._selected_index]
                card.trigger_launch_pulse()
                self._launch_item(card.item)
            return True

        if not self._cards:
            return False

        cols = self._grid_columns()
        if key == Qt.Key.Key_Down:
            self._grid_nav_active = True
            self._set_selected_index(self._selected_index + cols)
            return True
        if key == Qt.Key.Key_Up:
            self._grid_nav_active = True
            self._set_selected_index(self._selected_index - cols)
            return True
        if key == Qt.Key.Key_Right:
            if not self.search_input.text() or self._grid_nav_active or self.search_input.cursorPosition() == len(self.search_input.text()):
                self._grid_nav_active = True
                self._set_selected_index(self._selected_index + 1)
                return True
        if key == Qt.Key.Key_Left:
            if not self.search_input.text() or self._grid_nav_active or self.search_input.cursorPosition() == 0:
                self._grid_nav_active = True
                self._set_selected_index(self._selected_index - 1)
                return True

        return False

    def eventFilter(self, obj, event) -> bool:
        if (obj is self.search_input or obj is self.search_input.line_edit) and event.type() == QEvent.Type.KeyPress:
            if self._handle_nav_key(event.key()):
                return True
        elif event.type() == QEvent.Type.MouseMove and (
            obj is self.grid_container
            or obj is self.scroll_area.viewport()
            or isinstance(obj, AppCard)
        ):
            self._update_spotlight_cards(event.globalPosition().toPoint())
        elif event.type() == QEvent.Type.Leave and obj is self.scroll_area.viewport():
            self._clear_spotlight_cards()
        return super().eventFilter(obj, event)

    def _update_spotlight_cards(self, global_pos: QPoint) -> None:
        if self._ui_style.id != "glass":
            return
        for card in self._cards:
            if card.isVisible():
                local = card.mapFromGlobal(global_pos)
                card.set_spotlight_cursor(QPointF(float(local.x()), float(local.y())))

    def _clear_spotlight_cards(self) -> None:
        for card in self._cards:
            card.set_spotlight_cursor(None)

    def _on_card_hover_changed(self, card: AppCard, hovered: bool) -> None:
        if self._ui_style.id != "glass":
            return
        if hovered:
            self._hovered_card = card
            col = QColor(card.item.accent_color or self._theme.accent)
            self._ambient_tr = float(col.red())
            self._ambient_tg = float(col.green())
            self._ambient_tb = float(col.blue())
            center = card.mapTo(self, QPoint(card.width() // 2, card.height() // 2))
            self._ambient_pos_target = QPointF(float(center.x()), float(center.y()))
            if self._ambient_alpha < 0.02:
                self._ambient_r = self._ambient_tr
                self._ambient_g = self._ambient_tg
                self._ambient_b = self._ambient_tb
                self._ambient_pos = QPointF(self._ambient_pos_target)
            self._ambient_alpha_target = 1.0
            CLOCK_144.add(self._step_ambient_glow)
        elif self._hovered_card is card:
            self._hovered_card = None
            self._ambient_alpha_target = 0.0
            CLOCK_144.add(self._step_ambient_glow)

    def _step_ambient_glow(self, dt: float) -> bool:
        self._ambient_r = _damp(self._ambient_r, self._ambient_tr, 6.5, dt)
        self._ambient_g = _damp(self._ambient_g, self._ambient_tg, 6.5, dt)
        self._ambient_b = _damp(self._ambient_b, self._ambient_tb, 6.5, dt)
        self._ambient_alpha = _damp(self._ambient_alpha, self._ambient_alpha_target, 7.5, dt)
        self._ambient_pos = QPointF(
            _damp(self._ambient_pos.x(), self._ambient_pos_target.x(), 8.0, dt),
            _damp(self._ambient_pos.y(), self._ambient_pos_target.y(), 8.0, dt),
        )

        done = (
            abs(self._ambient_alpha - self._ambient_alpha_target) < 0.004
            and abs(self._ambient_r - self._ambient_tr) < 0.5
            and abs(self._ambient_g - self._ambient_tg) < 0.5
            and abs(self._ambient_b - self._ambient_tb) < 0.5
            and abs(self._ambient_pos.x() - self._ambient_pos_target.x()) < 0.8
            and abs(self._ambient_pos.y() - self._ambient_pos_target.y()) < 0.8
        )
        if done:
            self._ambient_r = self._ambient_tr
            self._ambient_g = self._ambient_tg
            self._ambient_b = self._ambient_tb
            self._ambient_alpha = self._ambient_alpha_target
            self._ambient_pos = QPointF(self._ambient_pos_target)
        self.update()
        return not done

    def keyPressEvent(self, event) -> None:
        if self._handle_nav_key(event.key()):
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_search_changed(self, _text: str) -> None:
        self._grid_nav_active = False
        self._refresh_grid(animate=True, fast=True, force=False)

    # --- Clean Smooth Window Background (supports all 3 styles, backdrops, patterns, wallpaper, color grading) ---
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        cfg = self._customization
        sid = self._ui_style.id
        pal = resolve_style_palette(self._ui_style_id, self._raw_theme, cfg)
        t = self._theme
        radius = float(pal.window_radius)
        bw = pal.border_width

        if sid == "glass" and abs(self._overlay_scale - 1.0) > 0.001:
            cx, cy = self.width() * 0.5, self.height() * 0.5
            p.translate(cx, cy)
            p.scale(self._overlay_scale, self._overlay_scale)
            p.translate(-cx, -cy)

        rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, radius, radius)
        p.setClipPath(clip)

        # Opacity mapping based on backdrop mode
        bmode = pal.backdrop_mode
        if bmode in ("solid", "gradient"):
            alpha_top = 255
            alpha_bot = 255
        elif bmode == "translucent":
            alpha_top = max(60, min(245, int(round(cfg.window_opacity * 2.4))))
            alpha_bot = max(75, min(250, int(round(cfg.window_opacity * 2.45))))
        elif bmode == "wallpaper":
            alpha_top = 248
            alpha_bot = 252
        elif t.is_light:
            alpha_top = max(175, min(245, int(round(145 + cfg.window_opacity * 1.1))))
            alpha_bot = max(185, min(250, int(round(160 + cfg.window_opacity * 1.0))))
        else:
            alpha_top = max(20, min(220, int(round(cfg.window_opacity * 1.44))))
            alpha_bot = max(30, min(240, int(round(cfg.window_opacity * 1.96))))

        # 1. Base fill / angled gradient
        c_top = parse_qcolor(pal.window_bg)
        c_top.setAlpha(alpha_top)
        c_bot = parse_qcolor(pal.window_bg_bot)
        c_bot.setAlpha(alpha_bot)
        if bmode == "gradient" or sid == "glass":
            ang = math.radians(cfg.bg_gradient_angle)
            dx = math.cos(ang) * self.width() * 0.5
            dy = math.sin(ang) * self.height() * 0.5
            ctr = rect.center()
            base_grad = QLinearGradient(ctr.x() - dx, ctr.y() - dy, ctr.x() + dx, ctr.y() + dy)
            base_grad.setColorAt(0.0, c_top)
            base_grad.setColorAt(1.0, c_bot)
            p.fillRect(rect, base_grad)
        else:
            base_grad = QLinearGradient(0, 0, 0, self.height())
            base_grad.setColorAt(0.0, c_top)
            base_grad.setColorAt(1.0, c_bot)
            p.fillRect(rect, base_grad)

        # 2. Custom Wallpaper (if set & backdrop is wallpaper or translucent overlay)
        if bmode == "wallpaper" and cfg.bg_image_path:
            wp = get_wallpaper_pixmap(cfg.bg_image_path, int(self.width()), int(self.height()), cfg)
            if wp is not None:
                p.save()
                p.setOpacity(max(0.1, min(1.0, cfg.bg_image_opacity / 100.0)))
                p.drawPixmap(rect.toRect(), wp)
                p.restore()
                if cfg.bg_image_dim > 0:
                    dim_c = QColor(0, 0, 0, int(round(255 * (cfg.bg_image_dim / 100.0))))
                    p.fillRect(rect, dim_c)

        # 3. Header bar for Obsidian / Tactile structural styles
        hdr_bottom = 0.0
        if sid in ("obsidian", "tactile"):
            hdr_h = 74.0 if sid == "tactile" else 72.0
            hdr = QRectF(0.0, 0.0, self.width(), hdr_h)
            hdr_c = parse_qcolor(pal.header_bg)
            if bmode in ("acrylic", "translucent", "wallpaper"):
                hdr_c.setAlpha(min(hdr_c.alpha(), 195))
            p.fillRect(hdr, hdr_c)
            p.setPen(QPen(parse_qcolor(pal.divider), 1.5 if sid == "tactile" else 1.0))
            p.drawLine(QPointF(0.0, hdr.bottom()), QPointF(self.width(), hdr.bottom()))
            hdr_bottom = hdr.bottom()

        # 4. Background Pattern
        eff_pat = cfg.bg_pattern if cfg.bg_pattern != "auto" else ("dots" if sid == "tactile" else "none")
        if eff_pat != "none":
            pat_rect = QRectF(0.0, hdr_bottom, self.width(), self.height() - hdr_bottom)
            pat_op = cfg.bg_pattern_opacity if cfg.bg_pattern != "auto" else 70
            paint_background_pattern(p, pat_rect, eff_pat, parse_qcolor(pal.dot_color), pat_op, cfg.bg_pattern_spacing)

        # 5. Ambient Blobs
        if cfg.enable_bg_blobs and (sid == "glass" or bmode == "acrylic"):
            blob1_a = 24 if pal.is_light else 36
            blob2_a = 20 if pal.is_light else 28
            blob1 = QRadialGradient(QPointF(self.width() * 0.14, self.height() * 0.10), self.width() * 0.45)
            blob1.setColorAt(0.0, QColor(*t.blob1, blob1_a))
            blob1.setColorAt(1.0, QColor(*t.blob1, 0))
            p.fillRect(rect, blob1)

            blob2 = QRadialGradient(QPointF(self.width() * 0.88, self.height() * 0.86), self.width() * 0.44)
            blob2.setColorAt(0.0, QColor(*t.blob2, blob2_a))
            blob2.setColorAt(1.0, QColor(*t.blob2, 0))
            p.fillRect(rect, blob2)

        # 6. Adaptive Ambient Glow from hovered card's dominant color
        if cfg.enable_ambient_glow and self._ambient_alpha > 0.005:
            amb_r = max(0, min(255, int(round(self._ambient_r))))
            amb_g = max(0, min(255, int(round(self._ambient_g))))
            amb_b = max(0, min(255, int(round(self._ambient_b))))
            glow_mult = cfg.ambient_glow_intensity / 100.0
            peak_a = min(200, int(round((30 if pal.is_light else 48) * self._ambient_alpha * glow_mult)))
            mid_a = min(120, int(round((14 if pal.is_light else 22) * self._ambient_alpha * glow_mult)))
            amb_rad = max(self.width(), self.height()) * 0.58
            amb_grad = QRadialGradient(self._ambient_pos, amb_rad)
            amb_grad.setColorAt(0.0, QColor(amb_r, amb_g, amb_b, peak_a))
            amb_grad.setColorAt(0.45, QColor(amb_r, amb_g, amb_b, mid_a))
            amb_grad.setColorAt(1.0, QColor(amb_r, amb_g, amb_b, 0))
            p.fillRect(rect, amb_grad)

        # 7. Crisp Window Border
        p.setClipping(False)
        if bw > 0.05 and pal.border_opacity > 0.01:
            bd = parse_qcolor(pal.border)
            bd.setAlpha(int(round(bd.alpha() * pal.border_opacity)))
            p.setPen(QPen(bd, bw))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect, radius, radius)

    # --- Frameless Window Dragging & 8-Direction Resizing ---
    def _resize_edges_at(self, pt: QPoint) -> Qt.Edge:
        m = 8
        c = 16
        w, h = self.width(), self.height()
        edges = Qt.Edge(0)
        if pt.x() <= m or (pt.x() <= c and (pt.y() <= c or pt.y() >= h - c)):
            edges |= Qt.Edge.LeftEdge
        elif pt.x() >= w - m or (pt.x() >= w - c and (pt.y() <= c or pt.y() >= h - c)):
            edges |= Qt.Edge.RightEdge
        if pt.y() <= m or (pt.y() <= c and (pt.x() <= c or pt.x() >= w - c)):
            edges |= Qt.Edge.TopEdge
        elif pt.y() >= h - m or (pt.y() >= h - c and (pt.x() <= c or pt.x() >= w - c)):
            edges |= Qt.Edge.BottomEdge
        return edges

    def _update_resize_cursor(self, pt: QPoint) -> None:
        edges = self._resize_edges_at(pt)
        if edges in (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge):
            self.setCursor(QCursor(Qt.CursorShape.SizeFDiagCursor))
        elif edges in (Qt.Edge.RightEdge | Qt.Edge.TopEdge, Qt.Edge.LeftEdge | Qt.Edge.BottomEdge):
            self.setCursor(QCursor(Qt.CursorShape.SizeBDiagCursor))
        elif edges in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
            self.setCursor(QCursor(Qt.CursorShape.SizeHorCursor))
        elif edges in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge):
            self.setCursor(QCursor(Qt.CursorShape.SizeVerCursor))
        else:
            self.unsetCursor()

    def mousePressEvent(self, event) -> None:
        if hasattr(self, "theme_dropdown") and self.theme_dropdown.is_open():
            if not self.theme_dropdown.geometry().contains(event.position().toPoint()):
                self.theme_dropdown.fold()
                self.btn_theme.setChecked(False)
        if event.button() == Qt.MouseButton.LeftButton:
            pt = event.position().toPoint()
            edges = self._resize_edges_at(pt)
            if edges != Qt.Edge(0):
                wh = self.windowHandle()
                if wh is not None and wh.startSystemResize(edges):
                    event.accept()
                    return
            if event.position().y() < 76:
                self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()
            return
        self._update_resize_cursor(event.position().toPoint())

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None

    # --- Smooth Universal Drag & Drop Support ---
    @staticmethod
    def _extract_local_drop_paths(event) -> List[str]:
        if not event.mimeData().hasUrls():
            return []
        paths: List[str] = []
        for url in event.mimeData().urls():
            if url.isLocalFile():
                local = url.toLocalFile()
                if local and Path(local).exists():
                    paths.append(local)
        return paths

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        paths = self._extract_local_drop_paths(event)
        if paths:
            self._is_dragging_over = True
            self._focus_loss_timer.stop()
            self.drop_overlay.set_active(True, paths=paths)
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if self._is_dragging_over:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._is_dragging_over = False
        self.drop_overlay.set_active(False)

    def dropEvent(self, event: QDropEvent) -> None:
        self._is_dragging_over = False
        self.drop_overlay.set_active(False)
        paths = self._extract_local_drop_paths(event)
        if not paths:
            event.ignore()
            return

        existing_norm = {
            str(Path(it.path).resolve()).lower()
            for it in self.storage.items
            if "://" not in it.path and Path(it.path).exists()
        }
        added_items: List[AppItem] = []
        for path in paths:
            try:
                norm = str(Path(path).resolve()).lower()
            except Exception:
                norm = path.lower()
            if norm in existing_norm:
                continue
            item = create_item_from_path(path)
            self.storage.add(item)
            existing_norm.add(norm)
            added_items.append(item)

        event.acceptProposedAction()
        self.activateWindow()
        force_foreground_window(int(self.winId()))

        if added_items:
            self._refresh_grid(animate=True)
            if len(added_items) == 1:
                self.toast.show_message(tr("toast.added_one", name=added_items[0].name))
            else:
                self.toast.show_message(tr("toast.added_many", count=len(added_items)))
        else:
            self.toast.show_message(tr("toast.already_added"))

    # --- Smart Filtering & Grid ---
    def _set_category(self, category: str) -> None:
        changed = category != self._active_category
        self._active_category = category
        self.filter_tabs.set_active(category, animate=True)
        if changed:
            self._refresh_grid(animate=True, fast=True, force=True)
        self.search_input.setFocus()

    def _filtered_items(self) -> List[AppItem]:
        query = self.search_input.text().strip()
        scored: List[tuple[int, AppItem]] = []

        for item in self.storage.items:
            # When typing a search query, search across ALL items (like Windows Search) so you always find it!
            if not query:
                if self._active_category == "games" and item.category != "games":
                    continue
                if self._active_category == "apps" and item.category != "apps":
                    continue
                if self._active_category == "files" and item.category != "files":
                    continue
                if self._active_category == "favorites" and not item.favorite:
                    continue
                scored.append((1, item))
            else:
                s = score_match(query, item.name)
                if s > 0:
                    scored.append((s, item))

        if query:
            scored.sort(
                key=lambda pair: (
                    -pair[0],
                    pair[1].id not in self._running_map,
                    not pair[1].favorite,
                    pair[1].name.lower(),
                )
            )
        else:
            scored.sort(
                key=lambda pair: (
                    pair[1].id not in self._running_map,
                    not pair[1].favorite,
                    -pair[1].last_launched,
                    pair[1].name.lower(),
                )
            )
        return [pair[1] for pair in scored]

    def _refresh_grid(self, animate: bool = False, fast: bool = False, force: bool = True) -> None:
        items = self._filtered_items()
        new_ids = [i.id for i in items]

        # Skip redundant rebuilds during live typing if the exact ordered card list did not change
        if not force and self._cards and new_ids == self._last_rendered_ids:
            return
        self._last_rendered_ids = new_ids

        self._hovered_card = None
        self._ambient_alpha_target = 0.0
        CLOCK_144.add(self._step_ambient_glow)

        while self.flow_layout.count():
            child = self.flow_layout.takeAt(0)
            if child and child.widget():
                w = child.widget()
                w.hide()
                w.setParent(None)
                w.deleteLater()
        self._cards.clear()

        running_cnt = sum(1 for i in items if i.id in self._running_map)
        if running_cnt > 0:
            self.count_label.setText(tr("count.running", count=len(items), running=running_cnt))
        else:
            self.count_label.setText(tr("count.items", count=len(items)))

        if not self.storage.items:
            self.scroll_area.hide()
            self.empty_widget.show()
            self._selected_index = -1
            return

        self.empty_widget.hide()
        self.scroll_area.show()

        stagger_step = self._ui_style.fast_stagger_ms if fast else self._ui_style.stagger_ms
        stagger_cap = 140 if fast else 220

        for idx, item in enumerate(items):
            is_running = item.id in self._running_map
            card = AppCard(
                item,
                self.grid_container,
                is_running=is_running,
                selected=(idx == 0),
                theme=self._theme,
                ui_style=self._ui_style_id,
                card_index=idx + 1,
            )
            card.installEventFilter(self)
            card.hover_changed.connect(self._on_card_hover_changed)
            card.launched.connect(self._launch_item)
            card.run_as_admin_requested.connect(self._run_as_admin)
            card.open_location_requested.connect(self._open_location)
            card.terminate_requested.connect(self._terminate_item)
            card.toggled_favorite.connect(self._toggle_favorite)
            card.edit_requested.connect(self._open_edit_dialog)
            card.cover_requested.connect(self._pick_cover)
            card.reset_launch_count_requested.connect(self._reset_launch_count)
            card.delete_requested.connect(self._delete_item)
            card.context_menu_active.connect(self._set_modal_active)
            self.flow_layout.addWidget(card)
            self._cards.append(card)
            if animate and stagger_step > 0:
                card.play_entrance(delay_ms=min(idx * stagger_step, stagger_cap))

        self._selected_index = 0 if self._cards else -1

    # --- Actions ---
    def _open_settings_dialog(self) -> None:
        self._set_modal_active(True)
        open_style_picker_after = False
        try:
            dlg = SettingsDialog(
                self.settings,
                autostart_enabled=is_autostart_enabled(),
                parent=self,
                theme=self._theme,
                ui_style=self._ui_style_id,
            )

            def _want_style_picker() -> None:
                nonlocal open_style_picker_after
                open_style_picker_after = True

            dlg.style_picker_requested.connect(_want_style_picker)
            if dlg.exec():
                old_lang = self.settings.ui_language
                new_settings, autostart_on = dlg.get_values()
                self.settings = new_settings
                self._customization = CustomizationConfig.from_dict(self.settings.customization)
                self._apply_customization(
                    self._customization,
                    style_id=self.settings.ui_style,
                    theme_id=self.settings.theme,
                    save=True,
                    force_rebuild_grid=False,
                )
                set_autostart(autostart_on)
                if hasattr(self, "_tray_autostart_act"):
                    self._tray_autostart_act.setChecked(is_autostart_enabled())
                self._translate_overlay.set_target_lang(self.settings.translate_target_lang)
                self._translate_overlay.set_ai_config(
                    self.settings.ai_enabled,
                    self.settings.ai_api_key,
                    self.settings.ai_model,
                )
                self._live_translate.set_target_lang(self.settings.translate_target_lang)
                self._clipboard_manager.set_max_items(self.settings.clipboard_max_items)
                self._register_all_hotkeys()
                if self.settings.ui_language != old_lang:
                    set_ui_lang(self.settings.ui_language)
                    self._apply_language()
                self.update()
                self.toast.show_message(tr("toast.settings_saved"))
        finally:
            self._set_modal_active(False)
        if open_style_picker_after:
            QTimer.singleShot(0, self._open_style_picker)

    def _toggle_autostart(self, checked: bool) -> None:
        ok = set_autostart(checked)
        if hasattr(self, "_tray_autostart_act"):
            self._tray_autostart_act.setChecked(is_autostart_enabled())
        if ok:
            self.toast.show_message(tr("toast.autostart_on") if checked else tr("toast.autostart_off"))
        else:
            self.toast.show_message(tr("toast.autostart_fail"))

    def _scan_apps(self, auto: bool = False) -> None:
        new_items = scan_all_apps(self.storage.items)
        if new_items:
            for item in new_items:
                self.storage.items.append(item)
            self.storage.save()
            self._running_map = match_running_items(self.storage.items)
            self._refresh_grid(animate=True)
            self.toast.show_message(tr("toast.scan_found", count=len(new_items)))
        elif not auto:
            self.toast.show_message(tr("toast.scan_none"))

    def _launch_item(self, item: AppItem) -> None:
        # If already running, bring its existing window to foreground instead of opening a second copy!
        win_info = self._running_map.get(item.id)
        if win_info is not None:
            self.hide_overlay()
            focus_window(win_info.hwnd)
            return

        ok, msg = self.storage.launch(item)
        if ok:
            for c in self._cards:
                if c.item.id == item.id:
                    c.animate_launch_count(item.launch_count)
                    break
            self.hide_overlay()
        else:
            self.toast.show_message(msg)

    def _reset_launch_count(self, item: AppItem) -> None:
        item.launch_count = 0
        self.storage.update(item)
        for c in self._cards:
            if c.item.id == item.id:
                c.animate_launch_count(0)
                break
        self.toast.show_message(tr("toast.counter_reset", name=item.name))

    def _run_as_admin(self, item: AppItem) -> None:
        ok, msg = launch_as_admin(item)
        if ok:
            self.hide_overlay()
        else:
            self.toast.show_message(msg)

    def _open_location(self, item: AppItem) -> None:
        self.hide_overlay()
        open_file_location(item)

    def _terminate_item(self, item: AppItem) -> None:
        win_info = self._running_map.get(item.id)
        if win_info and terminate_process(win_info.pid):
            self._running_map.pop(item.id, None)
            self._refresh_grid(animate=False)
            self.toast.show_message(tr("toast.closed", name=item.name))
        else:
            self.toast.show_message(tr("toast.close_fail"))

    def _toggle_favorite(self, item: AppItem) -> None:
        item.favorite = not item.favorite
        self.storage.update(item)
        self._refresh_grid(animate=False)

    def _open_add_dialog(self) -> None:
        self._set_modal_active(True)
        try:
            dlg = AddEditDialog(parent=self, theme=self._theme, ui_style=self._ui_style.id)
            if dlg.exec():
                vals = dlg.get_values()
                item = create_item_from_path(vals["path"], category=vals["category"])
                item.name = vals["name"]
                item.args = vals["args"]
                if vals["cover_path"] and Path(vals["cover_path"]).exists():
                    self._save_cover_for_item(item, vals["cover_path"])
                self.storage.add(item)
                self._refresh_grid(animate=True)
                self.toast.show_message(tr("toast.added_one", name=item.name))
        finally:
            self._set_modal_active(False)

    def _open_edit_dialog(self, item: AppItem) -> None:
        self._set_modal_active(True)
        try:
            dlg = AddEditDialog(item=item, parent=self, theme=self._theme, ui_style=self._ui_style.id)
            if dlg.exec():
                vals = dlg.get_values()
                item.path = vals["path"]
                item.name = vals["name"]
                item.category = vals["category"]
                item.args = vals["args"]
                if vals["cover_path"] and vals["cover_path"] != item.cover_path and Path(vals["cover_path"]).exists():
                    self._save_cover_for_item(item, vals["cover_path"])
                self.storage.update(item)
                self._refresh_grid(animate=False)
        finally:
            self._set_modal_active(False)

    def _open_native_file_dialog(self, title: str, filter_str: str) -> str:
        """Open native Windows file picker in front of the topmost launcher overlay without recreating HWND."""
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

    def _pick_cover(self, item: AppItem) -> None:
        self._set_modal_active(True)
        try:
            path = self._open_native_file_dialog(
                tr("dialog.pick_cover", name=item.name),
                tr("dialog.images_filter"),
            )
            if path:
                self._save_cover_for_item(item, path)
                self.storage.update(item)
                self._refresh_grid(animate=False)
        finally:
            self._set_modal_active(False)

    def _save_cover_for_item(self, item: AppItem, src_path: str) -> None:
        ext = Path(src_path).suffix.lower() or ".png"
        dst = COVERS_DIR / f"{item.id}{ext}"
        shutil.copy2(src_path, dst)
        item.cover_path = str(dst)
        item.accent_color = extract_dominant_color(str(dst), fallback=item.accent_color)

    def _delete_item(self, item: AppItem) -> None:
        self.storage.remove(item.id)
        self._refresh_grid(animate=False)
        self.toast.show_message(tr("toast.deleted", name=item.name))

    # --- Power Actions ---
    def _do_power_sleep(self) -> None:
        self.hide_overlay()
        power_sleep()

    def _do_power_restart(self) -> None:
        self.hide_overlay()
        power_restart()

    def _do_power_shutdown(self) -> None:
        self.hide_overlay()
        power_shutdown()
