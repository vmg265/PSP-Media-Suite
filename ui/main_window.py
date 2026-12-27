"""The window: sidebar, current page, and transfer panel."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QStackedWidget, QWidget

from core.config import APP_NAME, get_resource_path
from ui import theme as theming
from ui.pages.backup import BackupPage
from ui.pages.discover import DiscoverPage
from ui.pages.library import LibraryPage
from ui.pages.playlists import PlaylistsPage
from ui.pages.settings import SettingsPage
from ui.pages.wireless import WirelessPage
from ui.sidebar import Sidebar
from ui.theme import theme
from ui.transfers import TransferPanel
from ui.widgets import Button, Toast, confirm

# Below this width the transfer panel slides over the page instead of squeezing it.
WIDE = 1140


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
        p.setFont(theming.font(22, 700))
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

        root = QWidget()
        self.setCentralWidget(root)
        row = QHBoxLayout(root)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.sidebar = Sidebar(state)
        self.stack = QStackedWidget()
        self.transfers = TransferPanel(state)
        row.addWidget(self.sidebar)
        row.addWidget(self.stack, 1)
        row.addWidget(self.transfers)
        self._row = row
        self._panel_open = False

        self.pages = {
            "discover": DiscoverPage(state),
            "audio": LibraryPage(state, "audio"),
            "video": LibraryPage(state, "video"),
            "photo": LibraryPage(state, "photo"),
            "playlists": PlaylistsPage(state),
            "backup": BackupPage(state),
            "wireless": WirelessPage(state),
            "settings": SettingsPage(state),
        }
        self._queue_buttons = []
        for page in self.pages.values():
            self.stack.addWidget(page)
            b = Button("Queue", "panel-right", on_click=self._toggle_panel)
            page.header.addWidget(b)
            self._queue_buttons.append(b)

        self.toast = Toast(root)
        self.overlay = DropOverlay(root)
        self.sidebar.navigated.connect(self.go)
        state.show_page.connect(self.go)
        state.toast.connect(self.toast.show_message)
        state.queue_changed.connect(self._refresh_queue_buttons)
        theme.changed.connect(self.apply_theme)
        for n, key in enumerate(self.pages, 1):
            QShortcut(QKeySequence(f"Ctrl+{n}"), self, lambda k=key: self.go(k))
        QShortcut(QKeySequence("Ctrl+O"), self, self.transfers.add_files)
        QShortcut(QKeySequence("Ctrl+Return"), self, self.state.sync)
        self.apply_theme()
        self.go("discover")

    def apply_theme(self):
        QApplication.instance().setStyleSheet(theming.stylesheet())

    def go(self, key):
        self.sidebar.select(key)
        self.stack.setCurrentWidget(self.pages[key])
        self.pages[key].shown()

    # ── Layout ──

    def _toggle_panel(self):
        self._panel_open = not self._panel_open
        self._place()

    def _refresh_queue_buttons(self):
        n = sum(not i.finished for i in self.state.engine.items)
        for b in self._queue_buttons:
            b.setText(f"Queue ({n})" if n else "Queue")

    def _place(self):
        root = self.centralWidget()
        wide = self.width() >= WIDE
        for b in self._queue_buttons:
            b.setVisible(not wide)
        docked = self._row.indexOf(self.transfers) >= 0
        if wide:
            self._panel_open = False
            if not docked:
                self._row.addWidget(self.transfers)
            self.transfers.show()
        else:
            if docked:
                self._row.removeWidget(self.transfers)
            self.transfers.setVisible(self._panel_open)
            # Leave the header clear so the button that opened the panel can close it.
            self.transfers.setGeometry(root.width() - 328, 74, 328, root.height() - 74)
            self.transfers.raise_()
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
