from __future__ import annotations

import ctypes
import locale
import os
import shutil
import subprocess
import sys
import winreg
import zipfile
from pathlib import Path

from PyQt6.QtCore import QPoint, QRectF, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

APP_NAME = "AURA Launcher"
APP_VERSION = "0.9.8"
APP_EXE = "AuraLauncher.exe"
PUBLISHER = "AURA Launcher"
UNINSTALL_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\AuraLauncher"
RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _resource_path(relative: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / relative


def _detect_lang() -> str:
    try:
        loc = locale.getdefaultlocale()[0] or ""
        if loc.lower().startswith("ru"):
            return "ru"
    except Exception:
        pass
    try:
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        if (lang_id & 0xFF) == 0x19:
            return "ru"
    except Exception:
        pass
    return "en"


def _default_install_dir() -> Path:
    local_app = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local_app) / "Programs" / APP_NAME


STRINGS = {
    "en": {
        "subtitle": f"Version {APP_VERSION}  •  Windows 11 Glass Overlay",
        "path_lbl": "Install location:",
        "browse": "Browse",
        "opt_desktop": "Create Desktop shortcut",
        "opt_start": "Create Start Menu shortcut",
        "opt_autostart": "Run at Windows startup",
        "opt_launch": "Launch AURA after installation",
        "install": "Install",
        "installing": "Installing...",
        "finish": "Finish",
        "cancel": "Close",
        "step_stop": "Stopping running AURA Launcher...",
        "step_extract": "Extracting files ({pct}%)...",
        "step_shortcuts": "Creating shortcuts...",
        "step_registry": "Registering application...",
        "step_done": f"{APP_NAME} v{APP_VERSION} installed successfully!",
        "err_payload": "Installer payload (payload.zip) not found.",
        "err_title": "Installation failed",
        "pick_dir": "Select installation folder",
    },
    "ru": {
        "subtitle": f"Версия {APP_VERSION}  •  Стеклянный оверлей Windows 11",
        "path_lbl": "Папка установки:",
        "browse": "Обзор",
        "opt_desktop": "Создать ярлык на рабочем столе",
        "opt_start": "Создать ярлык в меню «Пуск»",
        "opt_autostart": "Запускать вместе с Windows",
        "opt_launch": "Запустить AURA после установки",
        "install": "Установить",
        "installing": "Установка...",
        "finish": "Готово",
        "cancel": "Закрыть",
        "step_stop": "Остановка запущенного AURA Launcher...",
        "step_extract": "Распаковка файлов ({pct}%)...",
        "step_shortcuts": "Создание ярлыков...",
        "step_registry": "Регистрация приложения...",
        "step_done": f"{APP_NAME} v{APP_VERSION} успешно установлен!",
        "err_payload": "Файл установки (payload.zip) не найден.",
        "err_title": "Ошибка установки",
        "pick_dir": "Выберите папку для установки",
    },
}


def _create_shortcut(lnk_path: Path, target_exe: Path, work_dir: Path, icon_path: Path) -> None:
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{str(lnk_path).replace(chr(39), chr(39)*2)}'); "
        f"$s.TargetPath = '{str(target_exe).replace(chr(39), chr(39)*2)}'; "
        f"$s.WorkingDirectory = '{str(work_dir).replace(chr(39), chr(39)*2)}'; "
        f"$s.IconLocation = '{str(icon_path).replace(chr(39), chr(39)*2)},0'; "
        "$s.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        check=False,
    )


def _write_uninstaller(install_dir: Path, desktop_lnk: Path, start_lnk: Path) -> Path:
    ps1 = install_dir / "uninstall.ps1"
    bat = install_dir / "uninstall.bat"
    ps1_content = f'''$ErrorActionPreference = "SilentlyContinue"
Stop-Process -Name "AuraLauncher" -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 400
Remove-Item -Path "{desktop_lnk}" -Force
Remove-Item -Path "{start_lnk}" -Force
Remove-Item -Path "HKCU:\\{UNINSTALL_REG_PATH}" -Recurse -Force
Remove-ItemProperty -Path "HKCU:\\{RUN_REG_PATH}" -Name "AuraLauncher" -ErrorAction SilentlyContinue
$target = "{install_dir}"
Start-Process cmd.exe -ArgumentList "/c timeout /t 2 /nobreak >nul & rmdir /s /q `"$target`"" -WindowStyle Hidden
'''
    ps1.write_text(ps1_content, encoding="utf-8")
    bat_content = '@echo off\r\npowershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall.ps1"\r\n'
    bat.write_text(bat_content, encoding="utf-8")
    return bat


class InstallWorker(QThread):
    progress = pyqtSignal(int, str)
    finished_ok = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(
        self,
        target_dir: Path,
        create_desktop: bool,
        create_start: bool,
        enable_autostart: bool,
        lang: str,
    ) -> None:
        super().__init__()
        self.target_dir = target_dir
        self.create_desktop = create_desktop
        self.create_start = create_start
        self.enable_autostart = enable_autostart
        self.lang = lang

    def _tr(self, key: str, **kw) -> str:
        s = STRINGS.get(self.lang, STRINGS["en"]).get(key, key)
        return s.format(**kw) if kw else s

    def run(self) -> None:
        try:
            payload = _resource_path("payload.zip")
            if not payload.exists():
                self.failed.emit(self._tr("err_payload"))
                return

            self.progress.emit(5, self._tr("step_stop"))
            subprocess.run(
                ["taskkill", "/IM", APP_EXE, "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=False,
            )
            self.msleep(350)

            self.target_dir.mkdir(parents=True, exist_ok=True)
            data_dir = self.target_dir / "data"
            data_existed = data_dir.exists()

            with zipfile.ZipFile(payload, "r") as zf:
                members = [m for m in zf.infolist() if not m.is_dir()]
                total = max(1, len(members))
                for idx, info in enumerate(members, 1):
                    # Always preserve existing user data directory on upgrade
                    norm = info.filename.replace("\\", "/").lstrip("/")
                    if data_existed and (norm == "data" or norm.startswith("data/")):
                        continue
                    dest = self.target_dir / norm
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src, open(dest, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    if idx % 10 == 0 or idx == total:
                        pct = 10 + int((idx / total) * 70)
                        self.progress.emit(pct, self._tr("step_extract", pct=int((idx / total) * 100)))

            target_exe = self.target_dir / APP_EXE
            icon_path = target_exe

            desktop_dir = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
            start_menu_dir = (
                Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
                / "Microsoft"
                / "Windows"
                / "Start Menu"
                / "Programs"
            )
            desktop_lnk = desktop_dir / f"{APP_NAME}.lnk"
            start_lnk = start_menu_dir / f"{APP_NAME}.lnk"

            self.progress.emit(85, self._tr("step_shortcuts"))
            if self.create_desktop:
                _create_shortcut(desktop_lnk, target_exe, self.target_dir, icon_path)
            if self.create_start:
                _create_shortcut(start_lnk, target_exe, self.target_dir, icon_path)

            self.progress.emit(93, self._tr("step_registry"))
            uninst_bat = _write_uninstaller(self.target_dir, desktop_lnk, start_lnk)

            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_PATH) as key:
                winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
                winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
                winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, PUBLISHER)
                winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(self.target_dir))
                winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, f"{target_exe},0")
                winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{uninst_bat}"')
                winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
                winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)

            if self.enable_autostart:
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH) as rkey:
                    winreg.SetValueEx(rkey, "AuraLauncher", 0, winreg.REG_SZ, f'"{target_exe}"')

            self.progress.emit(100, self._tr("step_done"))
            self.finished_ok.emit(str(target_exe))
        except Exception as exc:
            self.failed.emit(str(exc))


class AuraSetupWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._lang = _detect_lang()
        self._drag_pos: QPoint | None = None
        self._installed_exe: str = ""
        self._worker: InstallWorker | None = None

        self.setWindowTitle(f"{APP_NAME} Setup v{APP_VERSION}")
        self.setFixedSize(520, 410)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        ico = _resource_path("assets/aura.ico")
        if ico.exists():
            self.setWindowIcon(QIcon(str(ico)))

        self._build_ui()
        self._apply_lang()

    def _t(self, key: str) -> str:
        return STRINGS.get(self._lang, STRINGS["en"]).get(key, key)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 22)
        root.setSpacing(14)

        # Header
        hdr = QHBoxLayout()
        hdr.setSpacing(10)
        logo_lbl = QLabel()
        logo_path = _resource_path("assets/logo_mark.png")
        if logo_path.exists():
            pm = QPixmap(str(logo_path)).scaled(
                36, 36, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            logo_lbl.setPixmap(pm)
        hdr.addWidget(logo_lbl)

        title_col = QVBoxLayout()
        title_col.setSpacing(1)
        self.title_lbl = QLabel(APP_NAME)
        self.title_lbl.setStyleSheet(
            'color: #ffffff; font-family: "Segoe UI Variable", "Segoe UI"; font-size: 18px; font-weight: 700; letter-spacing: 1px;'
        )
        self.sub_lbl = QLabel()
        self.sub_lbl.setStyleSheet(
            'color: rgba(203, 213, 225, 0.85); font-family: "Segoe UI Variable", "Segoe UI"; font-size: 11px;'
        )
        title_col.addWidget(self.title_lbl)
        title_col.addWidget(self.sub_lbl)
        hdr.addLayout(title_col, 1)

        self.btn_lang = QPushButton("EN" if self._lang == "en" else "RU")
        self.btn_lang.setFixedSize(36, 28)
        self.btn_lang.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lang.clicked.connect(self._toggle_lang)
        self.btn_lang.setStyleSheet(
            """
            QPushButton {
                background: rgba(255,255,255,0.10);
                border: 1px solid rgba(255,255,255,0.22);
                border-radius: 8px;
                color: #f8fafc;
                font-size: 10px;
                font-weight: 700;
            }
            QPushButton:hover { background: rgba(255,255,255,0.18); }
            """
        )
        hdr.addWidget(self.btn_lang)

        self.btn_x = QPushButton("✕")
        self.btn_x.setFixedSize(28, 28)
        self.btn_x.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_x.clicked.connect(self.close)
        self.btn_x.setStyleSheet(
            """
            QPushButton {
                background: rgba(255,255,255,0.08);
                border: 1px solid rgba(255,255,255,0.16);
                border-radius: 8px;
                color: #e2e8f0;
                font-size: 12px;
            }
            QPushButton:hover { background: rgba(239,68,68,0.65); border-color: rgba(248,113,113,0.8); }
            """
        )
        hdr.addWidget(self.btn_x)
        root.addLayout(hdr)

        # Install path
        self.path_lbl = QLabel()
        self.path_lbl.setStyleSheet(
            'color: #e2e8f0; font-family: "Segoe UI Variable", "Segoe UI"; font-size: 12px; font-weight: 600;'
        )
        root.addWidget(self.path_lbl)

        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        self.path_edit = QLineEdit(str(_default_install_dir()))
        self.path_edit.setStyleSheet(
            """
            QLineEdit {
                background: rgba(255,255,255,0.10);
                border: 1px solid rgba(255,255,255,0.24);
                border-radius: 10px;
                padding: 8px 12px;
                color: #ffffff;
                font-family: "Segoe UI Variable", "Segoe UI";
                font-size: 12px;
            }
            QLineEdit:focus { border: 1px solid #818cf8; background: rgba(255,255,255,0.14); }
            """
        )
        self.btn_browse = QPushButton()
        self.btn_browse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_browse.clicked.connect(self._browse_dir)
        self.btn_browse.setStyleSheet(
            """
            QPushButton {
                background: rgba(255,255,255,0.12);
                border: 1px solid rgba(255,255,255,0.24);
                border-radius: 10px;
                padding: 8px 14px;
                color: #f8fafc;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover { background: rgba(255,255,255,0.20); }
            """
        )
        path_row.addWidget(self.path_edit, 1)
        path_row.addWidget(self.btn_browse)
        root.addLayout(path_row)

        # Options
        cb_style = """
            QCheckBox {
                color: rgba(241, 245, 249, 0.92);
                font-family: "Segoe UI Variable", "Segoe UI";
                font-size: 12px;
                spacing: 8px;
            }
            QCheckBox::indicator {
                width: 16px;
                height: 16px;
                border-radius: 4px;
                border: 1px solid rgba(255,255,255,0.34);
                background: rgba(255,255,255,0.08);
            }
            QCheckBox::indicator:checked {
                background: #6366f1;
                border: 1px solid #a5b4fc;
            }
        """
        self.chk_desktop = QCheckBox()
        self.chk_desktop.setChecked(True)
        self.chk_start = QCheckBox()
        self.chk_start.setChecked(True)
        self.chk_autostart = QCheckBox()
        self.chk_autostart.setChecked(True)
        self.chk_launch = QCheckBox()
        self.chk_launch.setChecked(True)
        for chk in (self.chk_desktop, self.chk_start, self.chk_autostart, self.chk_launch):
            chk.setStyleSheet(cb_style)
            root.addWidget(chk)

        root.addStretch(1)

        # Status & progress bar
        self.status_lbl = QLabel("")
        self.status_lbl.setWordWrap(True)
        self.status_lbl.setStyleSheet(
            'color: #a5b4fc; font-family: "Segoe UI Variable", "Segoe UI"; font-size: 11px;'
        )
        root.addWidget(self.status_lbl)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.setStyleSheet(
            """
            QProgressBar {
                background: rgba(255,255,255,0.10);
                border-radius: 3px;
            }
            QProgressBar::chunk {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366f1, stop:1 #38bdf8);
                border-radius: 3px;
            }
            """
        )
        root.addWidget(self.progress)

        # Footer buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.btn_cancel = QPushButton()
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.close)
        self.btn_cancel.setStyleSheet(
            """
            QPushButton {
                background: rgba(255,255,255,0.10);
                border: 1px solid rgba(255,255,255,0.22);
                border-radius: 10px;
                padding: 9px 18px;
                color: #e2e8f0;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton:hover { background: rgba(255,255,255,0.18); }
            """
        )

        self.btn_install = QPushButton()
        self.btn_install.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_install.clicked.connect(self._on_primary_clicked)
        self.btn_install.setStyleSheet(
            """
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366f1, stop:1 #3b82f6);
                border: 1px solid rgba(165,180,252,0.8);
                border-radius: 10px;
                padding: 9px 24px;
                color: #ffffff;
                font-size: 12px;
                font-weight: 700;
            }
            QPushButton:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #818cf8, stop:1 #38bdf8); }
            QPushButton:disabled { opacity: 0.6; }
            """
        )
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_install)
        root.addLayout(btn_row)

    def _toggle_lang(self) -> None:
        self._lang = "ru" if self._lang == "en" else "en"
        self._apply_lang()

    def _apply_lang(self) -> None:
        self.btn_lang.setText("EN" if self._lang == "en" else "RU")
        self.sub_lbl.setText(self._t("subtitle"))
        self.path_lbl.setText(self._t("path_lbl"))
        self.btn_browse.setText(self._t("browse"))
        self.chk_desktop.setText(self._t("opt_desktop"))
        self.chk_start.setText(self._t("opt_start"))
        self.chk_autostart.setText(self._t("opt_autostart"))
        self.chk_launch.setText(self._t("opt_launch"))
        self.btn_cancel.setText(self._t("cancel"))
        if self._installed_exe:
            self.btn_install.setText(self._t("finish"))
        elif self._worker is not None and self._worker.isRunning():
            self.btn_install.setText(self._t("installing"))
        else:
            self.btn_install.setText(self._t("install"))

    def _browse_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, self._t("pick_dir"), self.path_edit.text())
        if chosen:
            p = Path(chosen)
            if p.name.lower() != APP_NAME.lower():
                p = p / APP_NAME
            self.path_edit.setText(str(p))

    def _on_primary_clicked(self) -> None:
        if self._installed_exe:
            if self.chk_launch.isChecked() and Path(self._installed_exe).exists():
                subprocess.Popen([self._installed_exe, "--show"], cwd=str(Path(self._installed_exe).parent))
            self.close()
            return

        target = Path(self.path_edit.text().strip() or str(_default_install_dir()))
        self.btn_install.setEnabled(False)
        self.btn_install.setText(self._t("installing"))
        self.path_edit.setEnabled(False)
        self.btn_browse.setEnabled(False)
        self.chk_desktop.setEnabled(False)
        self.chk_start.setEnabled(False)
        self.chk_autostart.setEnabled(False)
        self.btn_cancel.setEnabled(False)

        self._worker = InstallWorker(
            target_dir=target,
            create_desktop=self.chk_desktop.isChecked(),
            create_start=self.chk_start.isChecked(),
            enable_autostart=self.chk_autostart.isChecked(),
            lang=self._lang,
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.finished_ok.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_progress(self, pct: int, msg: str) -> None:
        self.progress.setValue(pct)
        self.status_lbl.setText(msg)

    def _on_finished(self, exe_path: str) -> None:
        self._installed_exe = exe_path
        self.progress.setValue(100)
        self.status_lbl.setStyleSheet(
            'color: #4ade80; font-family: "Segoe UI Variable", "Segoe UI"; font-size: 12px; font-weight: 600;'
        )
        self.status_lbl.setText(self._t("step_done"))
        self.btn_install.setEnabled(True)
        self.btn_install.setText(self._t("finish"))
        self.btn_cancel.setEnabled(True)

    def _on_failed(self, err: str) -> None:
        self.status_lbl.setStyleSheet(
            'color: #f87171; font-family: "Segoe UI Variable", "Segoe UI"; font-size: 11px;'
        )
        self.status_lbl.setText(f"{self._t('err_title')}: {err}")
        self.btn_install.setEnabled(True)
        self.btn_install.setText(self._t("install"))
        self.path_edit.setEnabled(True)
        self.btn_browse.setEnabled(True)
        self.chk_desktop.setEnabled(True)
        self.chk_start.setEnabled(True)
        self.chk_autostart.setEnabled(True)
        self.btn_cancel.setEnabled(True)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)

        clip = QPainterPath()
        clip.addRoundedRect(rect, 16.0, 16.0)
        p.setClipPath(clip)

        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.0, QColor(20, 23, 36, 248))
        grad.setColorAt(1.0, QColor(12, 14, 24, 252))
        p.fillRect(rect, grad)

        blob1 = QRadialGradient(self.width() * 0.15, self.height() * 0.1, self.width() * 0.65)
        blob1.setColorAt(0.0, QColor(129, 140, 248, 56))
        blob1.setColorAt(1.0, QColor(129, 140, 248, 0))
        p.fillRect(rect, blob1)

        blob2 = QRadialGradient(self.width() * 0.85, self.height() * 0.9, self.width() * 0.6)
        blob2.setColorAt(0.0, QColor(56, 189, 248, 42))
        blob2.setColorAt(1.0, QColor(56, 189, 248, 0))
        p.fillRect(rect, blob2)

        p.setClipping(False)
        p.setPen(QPen(QColor(255, 255, 255, 58), 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, 16.0, 16.0)


def main() -> None:
    app = QApplication(sys.argv)
    win = AuraSetupWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
