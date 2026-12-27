"""The window: the crossbar on top, the current page, and the dock below."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import QApplication, QMainWindow, QStackedWidget, QVBoxLayout, QWidget

from core.config import APP_NAME, get_resource_path
from ui import theme as theming
from ui.crossbar import HEIGHT as HEADER_HEIGHT, Crossbar
from ui.dock import Dock
from ui.pages.backup import BackupPage
from ui.pages.developer import DeveloperPage
from ui.pages.discover import DiscoverPage
from ui.pages.library import LibraryPage
from ui.pages.playlists import PlaylistsPage
from ui.pages.settings import SettingsPage
from ui.pages.wireless import WirelessPage
from ui.theme import theme
from ui.transfers import QueuePanel, add_files
from ui.widgets import Backdrop, Toast, confirm


class DropOverlay(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        veil = QColor(theme.bg)
        veil.setAlpha(225)
        p.fillRect(self.rect(), veil)
        p.setPen(QPen(QColor(theme.accent), 2, Qt.PenStyle.DashLine))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(18, 18, -18, -18), 14, 14)
        p.setPen(QColor(theme.text))
        p.setFont(theming.font(52, 700, display=True))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Drop to add to the queue")


class MainWindow(QMainWindow):
    def __init__(self, state):
        super().__init__()
        self.state = state
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(get_resource_path("Icon.png")))
        self.setMinimumSize(900, 620)
        self.resize(1320, 820)
        self.setAcceptDrops(True)

        root = Backdrop(HEADER_HEIGHT)
        self.setCentralWidget(root)
        col = QVBoxLayout(root)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        self.crossbar = Crossbar(state)
        self.stack = QStackedWidget()
        self.dock = Dock(state)
        col.addWidget(self.crossbar)
        col.addWidget(self.stack, 1)
        col.addWidget(self.dock)

        self.pages = {
            "discover": DiscoverPage(state),
            "audio": LibraryPage(state, "audio"),
            "video": LibraryPage(state, "video"),
            "photo": LibraryPage(state, "photo"),
            "playlists": PlaylistsPage(state),
            "backup": BackupPage(state),
            "wireless": WirelessPage(state),
            "settings": SettingsPage(state),
            "developer": DeveloperPage(state),
        }
        for page in self.pages.values():
            self.stack.addWidget(page)

        self.queue = QueuePanel(state, root)
        self.toast = Toast(root)
        self.overlay = DropOverlay(root)
        self.crossbar.navigated.connect(self.go)
        self.crossbar.logo.counting.connect(self._count_down)
        self.crossbar.logo.unlocked.connect(self._unlock)
        self.dock.toggle_queue.connect(self._toggle_queue)
        state.developer_changed.connect(self._developer_changed)
        state.toast.connect(self.toast.show_message)
        theme.changed.connect(self.apply_theme)
        for n, key in enumerate(list(self.pages)[:8], 1):
            QShortcut(QKeySequence(f"Ctrl+{n}"), self, lambda k=key: self.go(k))
        QShortcut(QKeySequence("Ctrl+O"), self, lambda: add_files(self))
        QShortcut(QKeySequence("Ctrl+Return"), self, self.state.sync)
        self.apply_theme()
        self.go("discover")

    def apply_theme(self):
        QApplication.instance().setStyleSheet(theming.stylesheet())

    def go(self, key):
        self.crossbar.select(key)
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

    def _toggle_queue(self):
        self.queue.setVisible(not self.queue.isVisible())
        self._place()
        if self.queue.isVisible():
            self.queue.raise_()
            self.queue.setFocus()

    def _place(self):
        root = self.centralWidget()
        height = min(520, root.height() - HEADER_HEIGHT - self.dock.height() - 24)
        self.queue.setGeometry(root.width() - 420 - 24, root.height() - self.dock.height() - height - 12, 420, height)
        self.overlay.setGeometry(root.rect())
        self.toast.place()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place()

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
