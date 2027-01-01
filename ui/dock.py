"""The bar along the bottom: the connected PSP, what is being copied, and Sync."""

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QMenu, QProgressBar, QPushButton, QVBoxLayout, QWidget

from core.config import format_size
from core.device import eject_device
from core.transfer import DONE, FAILED, QUEUED, WORKING
from ui.state import run_async
from ui.transfers import add_files, describe, load_picture, thumb_icon
from ui.widgets import Button, ElidedLabel, Thumb, label

CARD_WIDTHS = 180, 320


class DeviceCard(QFrame):
    """The connected PSP: its name, how full it is, and switching or ejecting."""

    def __init__(self, state):
        super().__init__()
        self.state = state
        self.setObjectName("device")
        self.setFixedSize(236, 62)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 6, 9)
        row.setSpacing(0)
        text = QVBoxLayout()
        text.setSpacing(0)
        self.name = ElidedLabel(name="strong")
        self.detail = ElidedLabel(name="small")
        self.space = QProgressBar(textVisible=False, maximum=1000)
        self.space.setAccessibleName("Storage used")
        self.space.setStyleSheet("QProgressBar { max-height: 4px; min-height: 4px; } "
                                 "QProgressBar, QProgressBar::chunk { border-radius: 2px; } "
                                 "QProgressBar::chunk { background: rgba(255,255,255,0.7); }")
        for w in (self.name, self.detail):
            text.addWidget(w)
        text.addStretch(1)
        text.addWidget(self.space)
        row.addLayout(text, 1)
        row.addSpacing(6)
        self.eject = self._button("log-out", "Eject safely", self._eject)
        self.switch = self._button("chevron-down", "Choose a PSP or folder", self._menu)
        row.addWidget(self.eject)
        row.addWidget(self.switch)
        state.devices_changed.connect(self.refresh)
        state.device_changed.connect(self.refresh)
        state.queue_changed.connect(self.refresh)
        self.refresh()

    def _button(self, icon, tip, action):
        return Button(icon=icon, style="icononly", tip=tip, on_click=action, color="#ffffff")

    def refresh(self):
        device, running = self.state.device, self.state.engine.running
        self.eject.setVisible(bool(device) and not device.custom)
        self.eject.setEnabled(not running)
        self.switch.setEnabled(not running)
        self.space.setVisible(bool(device and device.total))
        if not device:
            self.name.setText("No PSP connected")
            self.detail.setText("Plug it in, or choose a folder")
            return
        self.name.setText(device.name)
        if device.total:
            where = f"{device.tag}, " if device.tag else ""
            self.detail.setToolTip(f"{format_size(device.free)} free of {format_size(device.total)}")
            self.detail.setText(f"{where}{format_size(device.free)} free")
            self.space.setValue(round(1000 * device.used / device.total))
        else:
            self.detail.setText("Connected")

    def _menu(self):
        menu = QMenu(self)
        group = QActionGroup(menu)
        for d in self.state.devices:
            action = menu.addAction(f"{d.label}   {format_size(d.free)} free")
            action.setCheckable(True)
            action.setChecked(d == self.state.device)
            action.triggered.connect(lambda _=False, p=d.path: self.state.select_device(p))
            group.addAction(action)
        if self.state.devices:
            menu.addSeparator()
        menu.addAction("Choose a folder…").triggered.connect(self.choose_folder)
        if self.state.device and self.state.device.custom:
            path = self.state.device.path
            menu.addAction("Forget this folder").triggered.connect(lambda: self.state.forget_folder(path))
        menu.exec(self.switch.mapToGlobal(self.switch.rect().bottomLeft()))

    def choose_folder(self):
        path = QFileDialog.getExistingDirectory(self.window(), "Choose the PSP's memory card or a folder")
        if path:
            self.state.add_folder(path)

    def _eject(self):
        device = self.state.device
        self.eject.setEnabled(False)

        if device.demo:
            self.state.connect_demo(None, lambda: self.state.toast.emit("Safe to unplug your PSP", "good"))
            return

        def done(_):
            self.state.toast.emit("Safe to unplug your PSP", "good")
            self.state.poll_devices()

        def failed(error):
            self.eject.setEnabled(True)
            self.state.toast.emit(f"Could not eject: {error}", "bad")
        run_async(lambda: eject_device(device.path), done, failed)


class QueueCard(QPushButton):
    """The item being worked on, or one that failed. Clicking it opens the full queue."""

    def __init__(self, state, item):
        super().__init__(objectName="queued")
        self.state, self.item = state, item
        self.setMinimumWidth(CARD_WIDTHS[0])
        self.setMaximumWidth(CARD_WIDTHS[1])
        self.setFixedHeight(62)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 7, 8, 7)
        row.setSpacing(11)
        self.thumb = Thumb(thumb_icon(item), 48, 48, on_dock=True)
        row.addWidget(self.thumb)
        text = QVBoxLayout()
        text.setSpacing(2)
        text.addStretch(1)
        self.title, self.meta = ElidedLabel(item.title, "strong"), ElidedLabel(name="small")
        self.bar = QProgressBar(textVisible=False, maximum=1000)
        for w in (self.title, self.meta, self.bar):
            text.addWidget(w)
        text.addStretch(1)
        row.addLayout(text, 1)
        for w in (self.thumb, self.title, self.meta, self.bar):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        load_picture(item, self.thumb)
        self.refresh()

    def refresh(self):
        i = self.item
        self.meta.setObjectName("bad" if i.status == FAILED else "small")
        self.meta.style().polish(self.meta)
        self.meta.setText(i.error if i.status == FAILED else describe(i, self.state.settings))
        self.bar.setVisible(i.status == WORKING)
        self.bar.setValue(round(i.progress * 1000))
        self.setAccessibleName(f"{i.title}, {self.meta.full_text()}")


class Dock(QFrame):
    toggle_queue = Signal()

    def __init__(self, state):
        super().__init__()
        self.state = state
        self.setObjectName("dock")
        self.setFixedHeight(84)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.bar = QProgressBar(textVisible=False, maximum=1000)
        self.bar.setAccessibleName("Overall progress")
        self.bar.setStyleSheet("QProgressBar, QProgressBar::chunk { border-radius: 0; }")
        keep = self.bar.sizePolicy()
        keep.setRetainSizeWhenHidden(True)
        self.bar.setSizePolicy(keep)
        self.bar.setFixedHeight(4)
        outer.addWidget(self.bar)

        row = QHBoxLayout()
        row.setContentsMargins(20, 4, 24, 8)
        row.setSpacing(10)
        outer.addLayout(row, 1)
        self.card = DeviceCard(state)
        row.addWidget(self.card)
        self.cards = QHBoxLayout()
        self.cards.setSpacing(4)
        self.strip = QWidget()
        self.strip.setLayout(self.cards)
        self.cards.setContentsMargins(0, 0, 0, 0)
        self.hint = label("Drop music, videos or photos anywhere on this window", "muted", wrap=True)
        self.cards.addWidget(self.hint, 9)
        self.cards.addStretch(1)
        row.addWidget(self.strip, 1)
        self._shown = {}

        self.all = Button("Queue", style="quiet", tip="Show the whole queue", on_click=self.toggle_queue.emit, color="#ffffff")
        self.add = Button("Add files", "plus", "quiet", "Add music, videos or photos from this computer",
                          on_click=lambda: add_files(self), color="#ffffff")
        self.sync = Button("Sync", "refresh-cw", "primary", on_click=self._sync)
        self.sync.setFixedHeight(44)
        self.sync.setMinimumWidth(148)  # room for its longest text, so it never changes size
        for w in (self.all, self.add, self.sync):
            row.addWidget(w)

        # Progress can arrive hundreds of times a second; redraw the totals at most every 100 ms.
        self._throttle = QTimer(self, singleShot=True, interval=100)
        self._throttle.timeout.connect(self._refresh_totals)
        state.queue_changed.connect(self.refresh)
        state.item_changed.connect(self._item_changed)
        state.device_changed.connect(self._refresh_totals)
        state.transfer_finished.connect(self._finished)
        self.refresh()

    def minimumSizeHint(self):
        return QSize(600, 84)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self.refresh)

    def refresh(self):
        """Show what is being worked on, or what failed; the rest is in the queue panel."""
        items = list(self.state.engine.items)
        shown = [i for status in (WORKING, FAILED) for i in items if i.status == status]
        wanted = {i.id: i for i in shown[:self.strip.width() >= CARD_WIDTHS[0]]}
        for gone in [k for k in self._shown if k not in wanted]:
            card = self._shown.pop(gone)
            self.cards.removeWidget(card)
            card.hide()
            card.deleteLater()
        for n, item in enumerate(wanted.values()):
            card = self._shown.get(item.id)
            if card is None:
                card = self._shown[item.id] = QueueCard(self.state, item)
                card.clicked.connect(self.toggle_queue)
                self.cards.insertWidget(n, card, 1)
            else:
                if self.cards.indexOf(card) != n:
                    self.cards.removeWidget(card)
                    self.cards.insertWidget(n, card)
                card.refresh()
        self.hint.setVisible(not items)
        self._refresh_totals()

    def _item_changed(self, item):
        if item.id in self._shown:
            self._shown[item.id].refresh()
        if not self._throttle.isActive():
            self._throttle.start()

    def _refresh_totals(self):
        engine = self.state.engine
        items = list(engine.items)
        waiting = sum(i.status == QUEUED for i in items)
        failed = sum(i.status == FAILED for i in items)
        self.all.setText(f"Queue ({sum(not i.finished for i in items)})")
        self.all.setVisible(bool(items))
        self.bar.setVisible(engine.running)
        self.bar.setValue(round(engine.overall_progress() * 1000))
        if engine.running:
            self.sync.setText("Stop")
            self.sync.set_icon("square")
            self.sync.setEnabled(True)
            self.sync.setToolTip("Unfinished items stay in the queue")
            return
        retry = failed and not waiting
        self.sync.setText("Try again" if retry else "Sync")
        self.sync.set_icon("rotate-ccw" if retry else "refresh-cw")
        self.sync.setEnabled(bool(self.state.device and (waiting or failed)))
        self.sync.setToolTip("" if self.state.device else "Connect your PSP first")

    def _sync(self):
        engine = self.state.engine
        if engine.running:
            engine.stop()
            self.sync.setText("Stopping…")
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
            self.state.toast.emit(f"{failed} could not be copied. Open the queue to see why.", "bad")
        else:
            self.state.toast.emit(f"Copied {copied} to your PSP" if copied else "Everything was already there", "good")
        self._refresh_totals()
