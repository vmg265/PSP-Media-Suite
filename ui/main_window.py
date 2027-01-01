"""The window: the words along the top, the current page, and the dock below."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import QApplication, QMainWindow, QStackedWidget, QWidget

from core.config import APP_NAME, get_resource_path
from ui import theme as theming
from ui.dock import Dock
from ui.nav import Nav
from ui.pages.backup import BackupPage
from ui.pages.developer import DeveloperPage
from ui.pages.discover import DiscoverPage
from ui.pages.library import LibraryPage
from ui.pages.playlists import PlaylistsPage
from ui.pages.queue import QueuePage, add_files
from ui.pages.settings import SettingsPage
from ui.pages.wireless import WirelessPage
from ui.scale import LAPTOP, VBox, scale_for
from ui.theme import px, theme
from ui.widgets import Toast, confirm


class DropOverlay(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(theme.accent))
        p.setPen(QColor(theme.on_accent))
        p.setFont(theming.font(px(72), 700, display=True))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Drop to add")


class MainWindow(QMainWindow):
    def __init__(self, state):
        super().__init__()
        self.state = state
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(get_resource_path("Icon.png")))
        self.setMinimumSize(820, 560)
        screen = QApplication.primaryScreen().availableSize()
        self.resize(*(min(room, max(least, round(room * 0.75))) for room, least in
                      zip((screen.width(), screen.height()), LAPTOP)))
        # Redrawing everything at a new size takes a moment, so it waits for the dragging to pause.
        self._rescale = QTimer(self, singleShot=True, interval=90)
        self._rescale.timeout.connect(self._follow_size)
        self._follow_size()
        self.setAcceptDrops(True)

        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        col = VBox(root)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        self.nav = Nav()
        self.stack = QStackedWidget()
        self.dock = Dock(state)
        col.addWidget(self.nav)
        col.addWidget(self.stack, 1)
        col.addWidget(self.dock)

        self.pages = {
            "audio": LibraryPage(state, "audio"),
            "video": LibraryPage(state, "video"),
            "photo": LibraryPage(state, "photo"),
            "playlists": PlaylistsPage(state),
            "discover": DiscoverPage(state),
            "settings": SettingsPage(state),
            "backup": BackupPage(state),
            "wireless": WirelessPage(state),
            "developer": DeveloperPage(state),
            "queue": QueuePage(state),
        }
        for page in self.pages.values():
            self.stack.addWidget(page)

        self.toast = Toast(root)
        self.overlay = DropOverlay(root)
        self.nav.navigated.connect(self.go)
        state.open_page.connect(self.go)
        state.interface_size_changed.connect(self._follow_size)
        version = self.pages["settings"].version
        version.counting.connect(self._count_down)
        version.unlocked.connect(self._unlock)
        self.dock.show_queue.connect(lambda: self.go("queue"))
        state.developer_changed.connect(self._developer_changed)
        state.toast.connect(self.toast.show_message)
        theme.changed.connect(self.apply_theme)
        for n, key in enumerate(list(self.pages)[:8], 1):
            QShortcut(QKeySequence(f"Ctrl+{n}"), self, lambda k=key: self.go(k))
        QShortcut(QKeySequence("Ctrl+O"), self, lambda: add_files(self))
        QShortcut(QKeySequence("Ctrl+Return"), self, self.state.sync)
        self.apply_theme()
        self.go("audio")

    def apply_theme(self):
        QApplication.instance().setStyleSheet(theming.stylesheet())
        self._place()

    def go(self, key):
        self.nav.select(key)
        self.stack.setCurrentWidget(self.pages[key])
        self.pages[key].shown()

    # ── Developer mode ──

    def _count_down(self, left):
        if not self.state.settings.developer:
            self.toast.show_message(f"{left} more click{'s' * (left != 1)} to turn on developer mode")

    def _unlock(self):
        if not self.state.settings.developer:
            self.state.set_developer(True)
            self.toast.show_message("Developer mode is on", "good")
        self.go("developer")

    def _developer_changed(self):
        if not self.state.settings.developer and self.stack.currentWidget() is self.pages["developer"]:
            self.go("settings")

    # ── Layout ──

    def _place(self):
        root = self.centralWidget()
        self.overlay.setGeometry(root.rect())
        self.toast.place()

    def _wanted_scale(self):
        return scale_for(self.width(), self.height(), self.state.settings.interface_size)

    def _follow_size(self):
        theme.set_scale(self._wanted_scale())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place()
        if self._wanted_scale() != theme.scale:
            self._rescale.start()

    # ── Dropping files ──

    def dragEnterEvent(self, event):
        if any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()
            self.overlay.show()
            self.overlay.raise_()

    def dragLeaveEvent(self, event):
        self.overlay.hide()

    def dropEvent(self, event):
        self.overlay.hide()
        event.acceptProposedAction()
        self.state.queue_files([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])

    def closeEvent(self, event):
        busy = self.state.engine.running or self.pages["backup"].running
        if busy and not confirm(self, "Stop and quit?", "Files are still being copied. "
                                "Unfinished items stay in the queue for next time.", "Stop and quit"):
            event.ignore()
            return
        self.pages["backup"]._stop()
        self.state.shutdown()
        event.accept()
