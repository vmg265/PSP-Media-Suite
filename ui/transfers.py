"""The full queue, and what the queue and the dock have in common."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QMenu, QProgressBar, QScrollArea, QVBoxLayout, QWidget

from core.config import format_time
from core.downloader import fetch_image
from core.media_manager import IMPORT_EXTS, load_cover
from core.transcoder import VIDEO_FITS, VIDEO_QUALITIES
from core.transfer import DONE, FAILED, QUEUED, SKIPPED, WORKING
from ui.media_view import KIND_ICONS
from ui.state import run_async
from ui.widgets import SEPARATOR, Button, ElidedLabel, IconLabel, Thumb, label, to_qimage

KIND_NAMES = {"audio": "Music", "video": "Video", "photo": "Photo"}
STATUS_ICONS = {DONE: ("circle-check", "good"), SKIPPED: ("circle-check", "muted"), FAILED: ("circle-alert", "bad")}
_pictures = {}


def thumb_icon(item):
    return "list-music" if item.is_playlist else KIND_ICONS[item.kind]


def load_picture(item, thumb):
    """Fill in a queue item's picture: from YouTube, or from the file itself."""
    if item.source in _pictures:
        thumb.set_image(_pictures[item.source])
        return

    def load():
        image = fetch_image(item.thumb) if item.thumb else load_cover(item.source, item.kind) if item.is_local else None
        return to_qimage(image, 200) if image else None

    def show(image):
        if len(_pictures) > 500:
            _pictures.clear()
        _pictures[item.source] = image
        try:
            thumb.set_image(image)
        except RuntimeError:
            pass  # the item was removed while its picture loaded
    run_async(load, show, lambda e: None)


def describe(i, settings):
    """One line on what an item is, or what is happening to it."""
    if i.status == WORKING:
        return i.stage
    if i.status == DONE:
        return "Copied"
    if i.status == SKIPPED:
        return "Already on the PSP"
    parts = [KIND_NAMES[i.kind]]
    if i.is_playlist:
        parts = [f"{KIND_NAMES[i.kind]} playlist"] + ([f"{i.count} items"] if i.count else [])
    elif i.duration:
        parts.append(format_time(i.duration))
    if i.kind == "video" and i.status == QUEUED:
        parts.append(VIDEO_QUALITIES[i.quality or settings.video_quality][0])
    return SEPARATOR.join(parts)


def add_files(widget):
    """Pick files on the computer and put them in the queue."""
    everything = " ".join(f"*{e}" for exts in IMPORT_EXTS.values() for e in exts)
    filters = [f"Music, videos and photos ({everything})"]
    filters += [f"{KIND_NAMES[k]} ({' '.join('*' + e for e in exts)})" for k, exts in IMPORT_EXTS.items()]
    paths, _ = QFileDialog.getOpenFileNames(widget.window(), "Add files to the queue", "", ";;".join(filters))
    if paths:
        widget.state.queue_files(paths)


class TransferRow(QFrame):
    def __init__(self, state, item):
        super().__init__()
        self.state, self.item = state, item
        self.setObjectName("rowline")
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 9, 6, 9)
        row.setSpacing(10)
        self.thumb = Thumb(thumb_icon(item), 46, 46 if item.kind == "audio" else 35)
        row.addWidget(self.thumb, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(2)
        self.title = ElidedLabel(item.title, "strong")
        self.meta = ElidedLabel(name="small")
        self.error = label(name="bad", wrap=True)
        self.bar = QProgressBar(textVisible=False, maximum=1000)
        for w in (self.title, self.meta, self.error, self.bar):
            text.addWidget(w)
        row.addLayout(text, 1)
        self.status = IconLabel("check", "good", 18)
        row.addWidget(self.status)
        self.more = Button(icon="ellipsis", style="icononly", tip="Options", on_click=self._menu)
        row.addWidget(self.more)
        load_picture(item, self.thumb)
        self.refresh()

    def refresh(self):
        i = self.item
        self.bar.setVisible(i.status == WORKING)
        self.bar.setValue(round(i.progress * 1000))
        self.error.setVisible(i.status == FAILED)
        self.error.setText(i.error)
        self.meta.setText(describe(i, self.state.settings))
        shown = STATUS_ICONS.get(i.status)
        self.status.setVisible(bool(shown))
        if shown:
            self.status.set_icon(*shown)

    def _menu(self):
        menu, item, engine = QMenu(self), self.item, self.state.engine
        if item.status == FAILED:
            menu.addAction("Try again").triggered.connect(lambda: engine.retry(item.id))
        if item.kind == "video" and item.status in (QUEUED, FAILED):
            for name, attr, options, default in (
                    ("Quality", "quality", {k: f"{v[0]} ({v[1]} kbps)" for k, v in VIDEO_QUALITIES.items()},
                     self.state.settings.video_quality),
                    ("Picture", "fit", VIDEO_FITS, self.state.settings.video_fit)):
                sub = menu.addMenu(name)
                for key, text in options.items():
                    action = sub.addAction(text)
                    action.setCheckable(True)
                    action.setChecked((getattr(item, attr) or default) == key)
                    action.triggered.connect(lambda _=False, a=attr, k=key: self._set(a, k))
        if item.status == QUEUED:
            menu.addAction("Move to top").triggered.connect(lambda: engine.move(item.id, 0))
        if not menu.isEmpty():
            menu.addSeparator()
        menu.addAction("Stop and remove" if item.status == WORKING else "Remove").triggered.connect(
            lambda: engine.remove(item.id))
        menu.exec(self.more.mapToGlobal(self.more.rect().bottomLeft()))

    def _set(self, attr, value):
        setattr(self.item, attr, value)
        self.state.engine.save()
        self.refresh()


class QueuePanel(QFrame):
    """Every item, with its options and errors. Opens above the dock."""

    def __init__(self, state, parent):
        super().__init__(parent)
        self.state = state
        self.setObjectName("transfers")
        self._rows = {}
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 8)
        col.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(16, 12, 8, 8)
        head.addWidget(label("Queue", "heading"), 1)
        self.clear_done = Button("Clear finished", style="quiet", on_click=lambda: state.engine.clear(finished_only=True))
        head.addWidget(self.clear_done)
        head.addWidget(Button("Clear all", style="quiet", on_click=state.engine.clear))
        head.addWidget(Button(icon="x", style="icononly", tip="Close", on_click=self.hide))
        col.addLayout(head)
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        self.list = QVBoxLayout(holder)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(0)
        self.list.addStretch(1)
        self.scroll.setWidget(holder)
        col.addWidget(self.scroll, 1)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, self.hide, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        state.queue_changed.connect(self.refresh)
        state.item_changed.connect(self._item_changed)
        self.hide()
        self.refresh()

    def refresh(self):
        items = list(self.state.engine.items)
        ids = {i.id for i in items}
        for gone in [k for k in self._rows if k not in ids]:
            row = self._rows.pop(gone)
            self.list.removeWidget(row)
            row.hide()  # deleteLater leaves it on screen for a moment
            row.deleteLater()
        for n, item in enumerate(items):
            row = self._rows.get(item.id)
            if row is None:
                row = self._rows[item.id] = TransferRow(self.state, item)
                self.list.insertWidget(n, row)
            else:
                if self.list.indexOf(row) != n:
                    self.list.removeWidget(row)
                    self.list.insertWidget(n, row)
                row.refresh()
        self.clear_done.setEnabled(any(i.finished for i in items))
        if not items:
            self.hide()

    def _item_changed(self, item):
        if item.id in self._rows:
            self._rows[item.id].refresh()
