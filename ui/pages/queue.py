"""The queue: what is waiting, being copied or already done."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QMenu, QScrollArea, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from core.config import format_time
from core.downloader import fetch_image
from core.media_manager import IMPORT_EXTS, load_cover
from core.transcoder import VIDEO_FITS, VIDEO_QUALITIES
from core.transfer import DONE, FAILED, QUEUED, SKIPPED, WORKING
from ui.media_view import KIND_ICONS
from ui.pages.base import Page
from ui.state import run_async
from ui.widgets import SEPARATOR, Blocks, Button, ElidedLabel, EmptyState, Thumb, label, to_qimage

KIND_NAMES = {"audio": "Music", "video": "Video", "photo": "Photo"}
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


def summary(engine):
    """The state of the queue in a few words."""
    items = list(engine.items)
    if engine.running:
        return f"{sum(i.finished for i in items)} of {len(items)} copied"
    waiting, failed = sum(i.status == QUEUED for i in items), sum(i.status == FAILED for i in items)
    parts = ([f"{waiting} waiting"] if waiting else []) + ([f"{failed} failed"] if failed else [])
    return ", ".join(parts) or ("All copied" if items else "Nothing waiting")


def add_files(widget):
    """Pick files on the computer and put them in the queue."""
    everything = " ".join(f"*{e}" for exts in IMPORT_EXTS.values() for e in exts)
    filters = [f"Music, videos and photos ({everything})"]
    filters += [f"{KIND_NAMES[k]} ({' '.join('*' + e for e in exts)})" for k, exts in IMPORT_EXTS.items()]
    paths, _ = QFileDialog.getOpenFileNames(widget.window(), "Add files to the queue", "", ";;".join(filters))
    if paths:
        widget.state.queue_files(paths)


class QueueRow(QWidget):
    """One item, with its progress once copying has begun."""

    def __init__(self, state, item):
        super().__init__()
        self.state, self.item = state, item
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        self.thumb = Thumb(thumb_icon(item), 56, 56)
        row.addWidget(self.thumb, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(5)
        top = QHBoxLayout()
        top.setSpacing(14)
        self.title = ElidedLabel(item.title, "strong")
        self.meta = label(name="muted")
        top.addWidget(self.title, 1)
        top.addWidget(self.meta)
        col.addStretch(1)
        col.addLayout(top)
        self.bar = Blocks()
        self.bar.setAccessibleName(f"Progress of {item.title}")
        self.error = label(name="bad", wrap=True)
        col.addWidget(self.bar)
        col.addWidget(self.error)
        col.addStretch(1)
        row.addLayout(col, 1)
        self.more = Button(icon="ellipsis", style="icononly", tip="Options", on_click=self._open_menu)
        row.addWidget(self.more)
        load_picture(item, self.thumb)
        self.refresh()

    def refresh(self):
        i = self.item
        failed = i.status == FAILED
        self.bar.setVisible(not failed and (i.status != QUEUED or self.state.engine.running))
        self.bar.set_value(1.0 if i.finished else i.progress)
        self.error.setVisible(failed)
        self.error.setText(i.error)
        self.meta.setText("Not copied" if failed else describe(i, self.state.settings))

    def _open_menu(self):
        self.menu().exec(self.more.mapToGlobal(self.more.rect().bottomLeft()))

    def menu(self):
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
        return menu

    def _set(self, attr, value):
        setattr(self.item, attr, value)
        self.state.engine.save()
        self.refresh()


class QueuePage(Page):
    """Everything in the queue. While copying, its title is how far along it is."""

    def __init__(self, state):
        super().__init__(state, "Queue")
        self._rows = {}
        engine = state.engine
        self.side.addStretch(1)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.clear_done = Button("Clear finished", on_click=lambda: engine.clear(finished_only=True))
        self.clear_all = Button("Clear all", on_click=engine.clear)
        buttons.addWidget(self.clear_done)
        buttons.addWidget(self.clear_all)
        buttons.addStretch(1)
        self.side.addLayout(buttons)

        self.stack = QStackedWidget()
        self.body.addWidget(self.stack, 1)
        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        self.list = QVBoxLayout(holder)
        self.list.setContentsMargins(0, 6, 12, 12)
        self.list.setSpacing(18)
        self.list.addStretch(1)
        self.scroll.setWidget(holder)
        self.stack.addWidget(self.scroll)
        self.stack.addWidget(EmptyState("Nothing waiting", "Drop music, videos or photos anywhere on this window, "
                                                           "or find some on YouTube."))
        # Progress can arrive hundreds of times a second; redraw the total at most every 100 ms.
        self._throttle = QTimer(self, singleShot=True, interval=100)
        self._throttle.timeout.connect(self._refresh_total)
        state.queue_changed.connect(self.refresh)
        state.item_changed.connect(self._item_changed)
        state.transfer_finished.connect(lambda _: self.refresh())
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
                row = self._rows[item.id] = QueueRow(self.state, item)
                self.list.insertWidget(n, row)
            else:
                if self.list.indexOf(row) != n:
                    self.list.removeWidget(row)
                    self.list.insertWidget(n, row)
                row.refresh()
        self.stack.setCurrentIndex(0 if items else 1)
        self.clear_done.setVisible(any(i.finished for i in items))
        self.clear_all.setVisible(bool(items) and not self.state.engine.running)
        self._refresh_total()

    def _refresh_total(self):
        engine = self.state.engine
        self.title.setText(f"{round(engine.overall_progress() * 100)}%" if engine.running else "Queue")
        self.about.setText("Keep the cable plugged in" if engine.running else summary(engine))

    def _item_changed(self, item):
        if item.id in self._rows:
            self._rows[item.id].refresh()
        if not self._throttle.isActive():
            self._throttle.start()
