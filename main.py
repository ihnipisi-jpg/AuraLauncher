import ctypes
import sys
from pathlib import Path

from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import QApplication

from ui.main_window import MainWindow, WM_AURA_SHOW

_SINGLE_INSTANCE_MUTEX_NAME = "Local\\AuraLauncher_SingleInstance_Mutex"
_ERROR_ALREADY_EXISTS = 183


def resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / relative


def _acquire_single_instance_or_activate() -> object:
    """Ensure only one AuraLauncher process runs; if already running, wake its window."""
    kernel32 = ctypes.windll.kernel32
    mutex = kernel32.CreateMutexW(None, False, _SINGLE_INSTANCE_MUTEX_NAME)
    if kernel32.GetLastError() == _ERROR_ALREADY_EXISTS:
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.FindWindowW(None, "Aura Launcher")
            if hwnd:
                user32.PostMessageW(hwnd, WM_AURA_SHOW, 0, 0)
        except Exception:
            pass
        if mutex:
            kernel32.CloseHandle(mutex)
        sys.exit(0)
    return mutex


def main() -> None:
    _mutex_handle = _acquire_single_instance_or_activate()

    app = QApplication(sys.argv)
    app.setApplicationName("Aura Launcher")
    app.setQuitOnLastWindowClosed(False)
    init_font = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
    init_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias | QFont.StyleStrategy.PreferQuality)
    app.setFont(init_font)

    icon_file = resource_path("assets/aura.ico")
    if icon_file.exists():
        app.setWindowIcon(QIcon(str(icon_file)))

    start_hidden = "--show" not in sys.argv
    window = MainWindow(start_hidden=start_hidden)
    rc = app.exec()
    if _mutex_handle:
        ctypes.windll.kernel32.CloseHandle(_mutex_handle)
    sys.exit(rc)


if __name__ == "__main__":
    main()
