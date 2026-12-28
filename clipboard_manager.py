import hashlib
import json
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Optional

from PyQt6.QtCore import QBuffer, QIODevice, QObject, pyqtSignal
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import QApplication

from storage import DATA_DIR, ensure_dirs

CLIPBOARD_FILE = DATA_DIR / "clipboard.json"
CLIPBOARD_IMGS_DIR = DATA_DIR / "clipboard_imgs"
MAX_CLIPBOARD_ITEMS = 15


@dataclass
class ClipboardEntry:
    id: str
    kind: str  # "text" | "image"
    text: str = ""
    image_path: str = ""
    image_size: str = ""  # e.g. "1920×1080"
    fingerprint: str = ""
    timestamp: float = 0.0
    pinned: bool = False

    @classmethod
    def from_dict(cls, data: dict) -> "ClipboardEntry":
        valid = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in data.items() if k in valid})


class ClipboardManager(QObject):
    """Monitors the Windows clipboard in the background and persists up to 15 copies."""

    history_changed = pyqtSignal()
    new_image_captured = pyqtSignal(ClipboardEntry)

    def __init__(self, parent=None, max_items: int = MAX_CLIPBOARD_ITEMS):
        super().__init__(parent)
        ensure_dirs()
        CLIPBOARD_IMGS_DIR.mkdir(parents=True, exist_ok=True)
        self._max_items = max(5, min(50, int(max_items)))
        self.entries: List[ClipboardEntry] = []
        self._seen_image_fingerprints: set[str] = set()
        self._ignore_next = False
        self.load()

        cb = QApplication.clipboard()
        if cb is not None:
            cb.dataChanged.connect(self._on_clipboard_changed)

    def set_max_items(self, limit: int) -> None:
        self._max_items = max(5, min(50, int(limit)))
        self._trim()
        self.save()
        self.history_changed.emit()

    def load(self) -> None:
        if not CLIPBOARD_FILE.exists():
            self.entries = []
            return
        try:
            raw = json.loads(CLIPBOARD_FILE.read_text(encoding="utf-8"))
            loaded = [ClipboardEntry.from_dict(x) for x in raw]
            # Drop image entries whose cached PNG no longer exists
            self.entries = [
                e for e in loaded
                if e.kind == "text" or (e.image_path and Path(e.image_path).exists())
            ][:self._max_items]
            self._seen_image_fingerprints = {
                e.fingerprint for e in self.entries if e.kind == "image" and e.fingerprint
            }
        except Exception:
            self.entries = []
            self._seen_image_fingerprints = set()

    def save(self) -> None:
        ensure_dirs()
        CLIPBOARD_FILE.write_text(
            json.dumps([asdict(e) for e in self.entries], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _trim(self) -> None:
        """Keep at most self._max_items (protecting pinned items first)."""
        if len(self.entries) <= self._max_items:
            return
        pinned = [e for e in self.entries if e.pinned]
        unpinned = [e for e in self.entries if not e.pinned]
        keep_unpinned = max(0, self._max_items - len(pinned))
        dropped = unpinned[keep_unpinned:]
        for d in dropped:
            if d.kind == "image" and d.image_path:
                Path(d.image_path).unlink(missing_ok=True)
        self.entries = (pinned + unpinned[:keep_unpinned])[:self._max_items]
        self.entries.sort(key=lambda e: (not e.pinned, -e.timestamp))

    def _add_or_bump(self, entry: ClipboardEntry) -> bool:
        # Deduplicate by fingerprint: move existing entry to the top
        for idx, existing in enumerate(self.entries):
            if existing.fingerprint == entry.fingerprint and existing.kind == entry.kind:
                existing.timestamp = entry.timestamp
                # Clean up temp image if duplicate image was just saved
                if entry.kind == "image" and entry.image_path and entry.image_path != existing.image_path:
                    Path(entry.image_path).unlink(missing_ok=True)
                self.entries.pop(idx)
                self.entries.insert(0, existing)
                self.entries.sort(key=lambda e: (not e.pinned, -e.timestamp))
                self.save()
                self.history_changed.emit()
                return False

        self.entries.insert(0, entry)
        self.entries.sort(key=lambda e: (not e.pinned, -e.timestamp))
        self._trim()
        self.save()
        self.history_changed.emit()
        return True

    def _on_clipboard_changed(self) -> None:
        if self._ignore_next:
            self._ignore_next = False
            return

        cb = QApplication.clipboard()
        if cb is None:
            return

        mime = cb.mimeData()
        if mime is None:
            return

        if mime.hasImage():
            img: QImage = cb.image()
            if not img.isNull():
                entry_id = uuid.uuid4().hex[:10]
                img_path = CLIPBOARD_IMGS_DIR / f"{entry_id}.png"
                img.save(str(img_path), "PNG")
                try:
                    fp = hashlib.sha1(img_path.read_bytes()).hexdigest()[:16]
                except Exception:
                    fp = entry_id
                entry = ClipboardEntry(
                    id=entry_id,
                    kind="image",
                    image_path=str(img_path),
                    image_size=f"{img.width()}×{img.height()}",
                    fingerprint=fp,
                    timestamp=time.time(),
                )
                already_seen = fp in self._seen_image_fingerprints
                is_new = self._add_or_bump(entry)
                self._seen_image_fingerprints.add(fp)
                if is_new and not already_seen:
                    self.new_image_captured.emit(entry)
                return

        if mime.hasText():
            text = cb.text()
            if text and text.strip():
                fp = hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()[:16]
                entry = ClipboardEntry(
                    id=uuid.uuid4().hex[:10],
                    kind="text",
                    text=text,
                    fingerprint=fp,
                    timestamp=time.time(),
                )
                self._add_or_bump(entry)

    def put_on_clipboard(self, entry: ClipboardEntry) -> bool:
        cb = QApplication.clipboard()
        if cb is None:
            return False
        self._ignore_next = True
        if entry.kind == "image" and entry.image_path and Path(entry.image_path).exists():
            if entry.fingerprint:
                self._seen_image_fingerprints.add(entry.fingerprint)
            img = QImage(entry.image_path)
            if not img.isNull():
                cb.setImage(img)
                return True
            self._ignore_next = False
            return False
        if entry.kind == "text":
            cb.setText(entry.text)
            return True
        self._ignore_next = False
        return False

    def copy_pixmap_silent(self, pixmap: QPixmap) -> bool:
        """Copy a QPixmap to the clipboard without triggering a new_image_captured notification."""
        cb = QApplication.clipboard()
        if cb is None or pixmap.isNull():
            return False
        img = pixmap.toImage()
        if img.isNull():
            return False
        try:
            buf = QBuffer()
            if buf.open(QIODevice.OpenModeFlag.WriteOnly):
                img.save(buf, "PNG")
                fp = hashlib.sha1(bytes(buf.data())).hexdigest()[:16]
                self._seen_image_fingerprints.add(fp)
                buf.close()
        except Exception:
            pass
        self._ignore_next = True
        cb.setImage(img)
        return True

    def toggle_pin(self, entry_id: str) -> None:
        for e in self.entries:
            if e.id == entry_id:
                e.pinned = not e.pinned
                break
        self.entries.sort(key=lambda e: (not e.pinned, -e.timestamp))
        self.save()
        self.history_changed.emit()

    def remove(self, entry_id: str) -> None:
        kept: List[ClipboardEntry] = []
        for e in self.entries:
            if e.id == entry_id:
                if e.kind == "image" and e.image_path:
                    Path(e.image_path).unlink(missing_ok=True)
            else:
                kept.append(e)
        self.entries = kept
        self.save()
        self.history_changed.emit()

    def clear_unpinned(self) -> None:
        kept: List[ClipboardEntry] = []
        for e in self.entries:
            if e.pinned:
                kept.append(e)
            elif e.kind == "image" and e.image_path:
                Path(e.image_path).unlink(missing_ok=True)
        self.entries = kept
        self.save()
        self.history_changed.emit()
