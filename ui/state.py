"""What the whole window shares: settings, the connected PSP, its library, and the queue."""

import os
import traceback

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal

from core import media_manager
from core.config import Settings, clean_filename
from core.demo import demo
from core.device import list_devices
from core.transfer import TransferEngine, item_from_file
from core.web_server import PSPWebServer
from ui.theme import theme


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(object)


class _Job(QRunnable):
    def __init__(self, fn, signals):
        super().__init__()
        self.fn, self.signals = fn, signals

    def run(self):
        try:
            result = self.fn()
        except Exception as e:
            self._send(self.signals.failed, e)
        else:
            self._send(self.signals.done, result)

    @staticmethod
    def _send(signal, value):
        try:
            signal.emit(value)
        except RuntimeError:
            pass  # the window closed while we were working


_live = set()


def run_async(fn, done=None, failed=None, pool=None):
    """Run fn on a worker thread and hand its result back on the UI thread."""
    signals = _Signals()
    _live.add(signals)

    def finish(callback, value):
        _live.discard(signals)
        if callback:
            callback(value)
    # The receivers are plain functions, so Qt needs telling to queue them onto this thread.
    signals.done.connect(lambda v: finish(done, v), Qt.ConnectionType.QueuedConnection)
    signals.failed.connect(lambda e: finish(failed or _report, e), Qt.ConnectionType.QueuedConnection)
    (pool or QThreadPool.globalInstance()).start(_Job(fn, signals))


def _report(error):
    traceback.print_exception(error)


class AppState(QObject):
    devices_changed = Signal()        # the list, or free space
    device_changed = Signal()         # a different PSP is selected, or none
    library_changed = Signal(str)     # audio | video | photo
    playlists_changed = Signal(str)
    queue_changed = Signal()
    item_changed = Signal(object)
    transfer_finished = Signal(object)
    logged = Signal(str)
    toast = Signal(str, str)          # message, tone: "" | "good" | "bad"
    developer_changed = Signal()

    def __init__(self, settings=None, queue_path=None):
        super().__init__()
        self.settings = settings or Settings.load()
        theme.apply(self.settings.theme, self.settings.accent, notify=False)
        self.log_lines = []
        self.devices = []
        self.device = None
        self.library = {"audio": [], "video": [], "photo": []}
        self.loading = set()
        self._names = {}
        self._polling = False
        self._want_demo = False
        extra = {"queue_path": queue_path} if queue_path else {}
        self.engine = TransferEngine(
            self.settings,
            on_change=lambda item: self.queue_changed.emit() if item is None else self.item_changed.emit(item),
            on_finished=self.transfer_finished.emit, on_log=self.logged.emit, **extra)
        self.server = PSPWebServer(self.settings, on_log=self.logged.emit)
        self.logged.connect(self._remember_log)
        self.transfer_finished.connect(self._after_transfer)
        self.engine.restore()
        self._timer = QTimer(self, interval=2000)
        self._timer.timeout.connect(self.poll_devices)

    def start(self):
        self.poll_devices()
        self._timer.start()

    # ── Settings and log ──

    def save_settings(self):
        try:
            self.settings.save()
        except OSError as e:
            self.toast.emit(f"Could not save your settings: {e}", "bad")

    def set_theme(self, name=None, accent=None):
        if name is not None:
            self.settings.theme = name
        if accent is not None:
            self.settings.accent = accent
        self.save_settings()
        theme.apply(self.settings.theme, self.settings.accent)

    def log(self, message):
        self.logged.emit(message)

    def _remember_log(self, message):
        self.log_lines = [*self.log_lines[-999:], message]

    # ── Devices ──

    def poll_devices(self):
        if self._polling:  # a slow card reader must not pile up scans
            return
        self._polling = True
        folders = list(self.settings.custom_folders)

        def failed(error):
            self._polling = False
        run_async(lambda: self._find_devices(folders), self._got_devices, failed)

    @staticmethod
    def _find_devices(folders):
        return demo.devices() + list_devices(folders)

    def _got_devices(self, devices):
        self._polling = False
        if devices != self.devices:
            self.devices = devices
            path = self.device.path if self.device else None
            current = next((d for d in devices if d.path == path), None)
            if self._want_demo and devices and devices[0].demo:  # show the demo PSP as soon as it is plugged in
                self._want_demo = False
                self._select(devices[0])
            elif current:
                self.device = current
            else:
                self._select(devices[0] if devices else None)
            self.devices_changed.emit()

    def select_device(self, path):
        device = next((d for d in self.devices if d.path == path), None)
        if device and device != self.device:
            self._select(device)
            self.devices_changed.emit()

    def _select(self, device):
        self.device = device
        self.log(f"Connected: {device.label}" if device else "No PSP connected")
        self.library = {k: [] for k in self.library}
        self.device_changed.emit()
        self.refresh()

    def add_folder(self, path):
        if path not in self.settings.custom_folders:
            self.settings.custom_folders.append(path)
            self.save_settings()

        def done(devices):
            self._got_devices(devices)
            real = os.path.realpath(path)
            match = next((d for d in self.devices if os.path.realpath(d.path) == real), None)
            if match:
                self.select_device(match.path)
        run_async(lambda: self._find_devices(self.settings.custom_folders), done)

    def forget_folder(self, path):
        self.settings.custom_folders = [f for f in self.settings.custom_folders if f != path]
        self.save_settings()
        self.poll_devices()

    # ── Developer mode ──

    def set_developer(self, on):
        self.settings.developer = on
        self.save_settings()
        if not on:
            self.connect_demo(None)
        self.developer_changed.emit()

    def connect_demo(self, model, done=None):
        """Plug in a pretend PSP, or unplug it with None."""
        def finished(_):
            self._want_demo = bool(model)
            self.poll_devices()
            if done:
                done()
        run_async(lambda: demo.connect(model) if model else demo.disconnect(), finished,
                  lambda e: self.toast.emit(f"Demo PSP: {e}", "bad"))

    # ── Library ──

    def refresh(self, *kinds):
        """Read the PSP's folders again in the background."""
        drive = self.device.path if self.device else None
        for kind in kinds or tuple(self.library):
            if not drive:
                self._got_library(kind, [], drive)
                continue
            self.loading.add(kind)
            run_async(lambda k=kind: media_manager.scan_media(drive, k),
                      lambda files, k=kind: self._got_library(k, files, drive))

    def _got_library(self, kind, files, drive):
        if drive != (self.device.path if self.device else None):
            return  # the PSP was swapped while we were reading
        self.loading.discard(kind)
        self.library[kind] = files
        self._names[kind] = {f.stem.lower() for f in files}
        self.library_changed.emit(kind)
        if kind in media_manager.PLAYLIST_FOLDERS:
            self.playlists_changed.emit(kind)

    def is_on_psp(self, title, kind):
        return clean_filename(title).lower() in self._names.get(kind, ())

    # ── Queue ──

    def queue(self, items):
        added = self.engine.add(items)
        if not added:
            self.toast.emit("Already in the queue", "")
        elif added > 1:
            self.toast.emit(f"Added {added} items to the queue", "good")
        return added

    def queue_files(self, paths):
        """Add files and folders dropped on the window or picked by hand."""
        def collect():
            items, ignored = [], 0
            for path in paths:
                files = [path]
                if os.path.isdir(path):
                    files = [os.path.join(d, n) for d, _, names in os.walk(path) for n in sorted(names)
                             if not n.startswith(".")]
                for f in files:
                    kind = media_manager.import_kind(f)
                    if kind:
                        items.append(item_from_file(f, kind))
                    elif not os.path.isdir(path):
                        ignored += 1
            return items, ignored

        def done(result):
            items, ignored = result
            if items:
                self.queue(items)
            elif ignored or paths:
                self.toast.emit("Those files are not music, videos or photos", "bad")
        run_async(collect, done)

    def sync(self):
        if not self.device:
            self.toast.emit("Connect your PSP first", "bad")
            return
        self.engine.start(self.device.path)

    def _after_transfer(self, summary):
        self.refresh()
        self.poll_devices()

    def shutdown(self):
        self._timer.stop()
        self.engine.stop()
        self.engine.save()
        self.server.stop()
