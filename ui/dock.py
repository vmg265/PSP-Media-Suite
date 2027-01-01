"""The bar along the bottom: the connected PSP, the state of the queue, and Sync."""

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QActionGroup, QIcon
from PySide6.QtWidgets import QFileDialog, QFrame, QMenu

from core.config import format_size
from core.device import eject_device
from core.transfer import DONE, FAILED, QUEUED
from ui import icons
from ui.pages.queue import add_files, summary
from ui.scale import HBox, sized
from ui.state import run_async
from ui.theme import px, theme
from ui.widgets import Button, label


class Dock(QFrame):
    show_queue = Signal()

    def __init__(self, state):
        super().__init__()
        self.state = state
        self.setObjectName("dock")
        sized(self, height=74)
        row = HBox(self)
        row.setContentsMargins(36, 0, 28, 0)
        row.setSpacing(14)

        self.device = Button(style="device", tip="Choose a PSP or folder", on_click=self._open_devices)
        self.space = label(name="muted")
        self.eject = Button("Eject", style="link", tip="Make it safe to unplug", on_click=self._eject)
        for w in (self.device, self.space, self.eject):
            row.addWidget(w)
        row.addStretch(1)

        self.add = Button("Add files", style="link", tip="Add music, videos or photos from this computer",
                          on_click=lambda: add_files(self))
        self.all = Button(style="link", tip="Show the queue", on_click=self.show_queue.emit)
        self.sync = Button("Sync", style="primary", on_click=self._sync)
        self.sync.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # puts the arrows after the word
        sized(self.sync, min_width=140)  # room for its longest text, so it never changes size
        for w in (self.add, self.all, self.sync):
            row.addWidget(w)
        row.insertSpacing(row.indexOf(self.sync), 6)

        # Progress can arrive hundreds of times a second; redraw the totals at most every 100 ms.
        self._throttle = QTimer(self, singleShot=True, interval=100)
        self._throttle.timeout.connect(self._refresh_queue)
        state.devices_changed.connect(self.refresh)
        state.device_changed.connect(self.refresh)
        state.queue_changed.connect(self.refresh)
        state.item_changed.connect(lambda _: self._throttle.isActive() or self._throttle.start())
        state.transfer_finished.connect(self._finished)
        theme.changed.connect(self._refresh_queue)
        self.refresh()

    def minimumSizeHint(self):
        return QSize(px(600), px(74))

    def refresh(self):
        device, running = self.state.device, self.state.engine.running
        self.device.setText(device.name if device else "No PSP connected")
        self.device.setEnabled(not running)
        self.space.setVisible(bool(device and device.total))
        if device and device.total:
            where = f"{device.tag}, " if device.tag else ""
            self.space.setText(f"{where}{format_size(device.free)} free")
            self.space.setToolTip(f"{format_size(device.free)} free of {format_size(device.total)}")
        self.eject.setVisible(bool(device) and not device.custom)
        self.eject.setEnabled(not running)
        self._refresh_queue()

    def _refresh_queue(self):
        engine = self.state.engine
        items = list(engine.items)
        waiting = any(i.status == QUEUED for i in items)
        failed = any(i.status == FAILED for i in items)
        self.all.setText(summary(engine))
        self.all.setVisible(bool(items))
        if engine.running:
            self._show_sync("Stop", True, "Unfinished items stay in the queue")
            return
        self._show_sync("Try again" if failed and not waiting else "Sync", bool(self.state.device and (waiting or failed)),
                        "" if self.state.device else "Connect your PSP first")

    def _show_sync(self, text, enabled, tip):
        self.sync.setText(text)
        self.sync.setEnabled(enabled)
        self.sync.setToolTip(tip)
        self.sync.setIconSize(QSize(px(36), px(15)))
        arrows = QIcon()
        if text == "Sync":
            arrows.addPixmap(icons.arrows(theme.on_accent))
            arrows.addPixmap(icons.arrows(theme.faint), QIcon.Mode.Disabled)
        self.sync.setIcon(arrows)

    # ── The PSP ──

    def devices_menu(self):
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
        return menu

    def _open_devices(self):
        menu = self.devices_menu()
        menu.exec(self.device.mapToGlobal(self.device.rect().topLeft()) - QPoint(0, menu.sizeHint().height()))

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

    # ── Syncing ──

    def _sync(self):
        engine = self.state.engine
        if engine.running:
            engine.stop()
            self._show_sync("Stopping…", False, "")
            return
        if not engine.pending():
            engine.retry()
        self.state.sync()
        self.show_queue.emit()

    def _finished(self, counts):
        copied, failed = counts[DONE], counts[FAILED]
        if counts["stopped"]:
            self.state.toast.emit("Stopped. Unfinished items stay in the queue.", "")
        elif failed:
            self.state.toast.emit(f"{failed} could not be copied. The queue says why.", "bad")
        else:
            self.state.toast.emit(f"Copied {copied} to your PSP" if copied else "Everything was already there", "good")
        self.refresh()
