"""Right column: what is waiting, what is being copied, and the Sync button."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QHBoxLayout, QMenu, QProgressBar, QScrollArea, QVBoxLayout, QWidget,
)

from core.config import format_time
from core.downloader import fetch_image
from core.media_manager import IMPORT_EXTS
from core.transcoder import VIDEO_FITS, VIDEO_QUALITIES
from core.transfer import DONE, FAILED, QUEUED, SKIPPED, WORKING
from ui.media_view import KIND_ICONS
from ui.state import run_async
from ui.widgets import SEPARATOR, Button, ElidedLabel, EmptyState, IconLabel, Thumb, label, to_qimage

KIND_NAMES = {"audio": "Music", "video": "Video", "photo": "Photo"}
STATUS_ICONS = {DONE: ("circle-check", "good"), SKIPPED: ("circle-check", "muted"), FAILED: ("circle-alert", "bad")}


class TransferRow(QFrame):
    def __init__(self, state, item):
        super().__init__()
        self.state, self.item = state, item
        self.setObjectName("rowline")
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 9, 6, 9)
        row.setSpacing(10)
        icon = "list-music" if item.is_playlist else KIND_ICONS[item.kind]
        self.thumb = Thumb(icon, 46, 46 if item.kind == "audio" else 35)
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
        if item.thumb:
            run_async(lambda: self._load(item.thumb), self._show_thumb, lambda e: None)
        self.refresh()

    @staticmethod
    def _load(url):
        image = fetch_image(url)
        return to_qimage(image, 160) if image else None

    def _show_thumb(self, image):
        try:
            self.thumb.set_image(image)
        except RuntimeError:
            pass  # the row was removed while its picture loaded

    def refresh(self):
        i = self.item
        self.bar.setVisible(i.status == WORKING)
        self.bar.setValue(round(i.progress * 1000))
        self.error.setVisible(i.status == FAILED)
        self.error.setText(i.error)
        self.meta.setText(self._describe())
        shown = STATUS_ICONS.get(i.status)
        self.status.setVisible(bool(shown))
        if shown:
            self.status.set_icon(*shown)

    def _describe(self):
        i = self.item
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
            parts.append(VIDEO_QUALITIES[i.quality or self.state.settings.video_quality][0])
        return SEPARATOR.join(parts)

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


class TransferPanel(QFrame):
    def __init__(self, state):
        super().__init__()
        self.state = state
        self.setObjectName("transfers")
        self.setFixedWidth(328)
        self._rows = {}
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)

        head = QHBoxLayout()
        head.setContentsMargins(16, 16, 8, 8)
        self.heading = label("Queue", "heading")
        head.addWidget(self.heading, 1)
        head.addWidget(Button("Add files", "plus", "quiet", "Add music, videos or photos from this computer",
                              self.add_files))
        self.more = Button(icon="ellipsis", style="icononly", tip="Queue options", on_click=self._menu)
        head.addWidget(self.more)
        col.addLayout(head)

        self.empty = EmptyState("download", "Nothing queued",
                                "Search for something, or drop music, videos and photos anywhere on this window.")
        self.empty.text.setFixedWidth(230)
        col.addWidget(self.empty, 1)

        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        self.list = QVBoxLayout(holder)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(0)
        self.list.addStretch(1)
        self.scroll.setWidget(holder)
        col.addWidget(self.scroll, 1)

        foot = QVBoxLayout()
        foot.setContentsMargins(16, 12, 16, 16)
        foot.setSpacing(9)
        self.summary = label(name="muted", wrap=True)
        self.bar = QProgressBar(textVisible=False, maximum=1000)
        self.bar.setAccessibleName("Overall progress")
        self.sync = Button("Sync to PSP", "refresh-cw", "primary", on_click=self._sync)
        self.sync.setMinimumHeight(44)
        for w in (self.summary, self.bar, self.sync):
            foot.addWidget(w)
        col.addLayout(foot)

        # Progress can arrive hundreds of times a second; redraw the totals at most every 100 ms.
        self._throttle = QTimer(self, singleShot=True, interval=100)
        self._throttle.timeout.connect(self._refresh_footer)
        state.queue_changed.connect(self.refresh)
        state.item_changed.connect(self._item_changed)
        state.device_changed.connect(self._refresh_footer)
        state.transfer_finished.connect(self._finished)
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
        self.empty.setVisible(not items)
        self.scroll.setVisible(bool(items))
        self._refresh_footer()

    def _item_changed(self, item):
        row = self._rows.get(item.id)
        if row:
            row.refresh()
        if not self._throttle.isActive():
            self._throttle.start()

    def _refresh_footer(self):
        engine = self.state.engine
        items = list(engine.items)
        waiting = sum(i.status == QUEUED for i in items)
        failed = sum(i.status == FAILED for i in items)
        finished = sum(i.finished for i in items)
        left = len(items) - finished
        self.heading.setText(f"Queue ({left})" if left else "Queue")
        self.more.setEnabled(bool(items))
        self.bar.setVisible(engine.running)
        self.bar.setValue(round(engine.overall_progress() * 1000))
        if engine.running:
            self.summary.setText(f"{finished} of {len(items)} finished. Keep the PSP plugged in.")
            self.sync.setText("Stop")
            self.sync.set_icon("square")
            self.sync.setEnabled(True)
        else:
            retry = failed and not waiting
            self.sync.setText("Try again" if retry else "Sync to PSP")
            self.sync.set_icon("rotate-ccw" if retry else "refresh-cw")
            self.sync.setEnabled(bool(self.state.device and (waiting or failed)))
            if failed:
                self.summary.setText(f"{failed} could not be copied" + (f", {waiting} waiting" if waiting else ""))
            elif waiting:
                self.summary.setText(f"{waiting} ready to copy" if self.state.device else "Connect your PSP to sync")
            else:
                self.summary.setText("Everything is on your PSP" if items else "")
        self.summary.setVisible(bool(self.summary.text()))

    def _sync(self):
        engine = self.state.engine
        if engine.running:
            engine.stop()
            self.summary.setText("Stopping…")
            self.sync.setEnabled(False)
            return
        if not engine.pending():
            engine.retry()
        self.state.sync()

    def _finished(self, summary):
        copied, failed = summary[DONE], summary[FAILED]
        if summary["stopped"]:
            self.state.toast.emit("Stopped. Unfinished items stay in the queue.", "")
        elif failed:
            self.state.toast.emit(f"{failed} could not be copied. The queue shows why.", "bad")
        else:
            self.state.toast.emit(f"Copied {copied} to your PSP" if copied else "Everything was already there", "good")
        self._refresh_footer()

    def add_files(self):
        everything = " ".join(f"*{e}" for exts in IMPORT_EXTS.values() for e in exts)
        filters = [f"Music, videos and photos ({everything})"]
        filters += [f"{KIND_NAMES[k]} ({' '.join('*' + e for e in exts)})" for k, exts in IMPORT_EXTS.items()]
        paths, _ = QFileDialog.getOpenFileNames(self.window(), "Add files to the queue", "", ";;".join(filters))
        if paths:
            self.state.queue_files(paths)

    def _menu(self):
        menu, engine = QMenu(self), self.state.engine
        menu.addAction("Clear finished").triggered.connect(lambda: engine.clear(finished_only=True))
        menu.addAction("Clear all").triggered.connect(lambda: engine.clear())
        menu.exec(self.more.mapToGlobal(self.more.rect().bottomLeft()))
