"""The words along the top: one for each part of the library, Find, and Settings."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ui.widgets import Button

HEIGHT = 72
PAGES = {"audio": "Music", "video": "Videos", "photo": "Photos", "playlists": "Playlists", "discover": "Find"}
# These share the word Settings, and link to each other beside it.
SETTINGS = {"settings": "General", "backup": "Backup", "wireless": "Wireless", "developer": "Developer"}


class Nav(QWidget):
    navigated = Signal(str)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(HEIGHT)
        row = QHBoxLayout(self)
        row.setContentsMargins(22, 18, 22, 0)
        row.setSpacing(2)
        self.items = {}
        for key, text in {**PAGES, "settings": "Settings"}.items():
            if key == "settings":
                row.addStretch(1)
            b = self.items[key] = Button(text, style="nav", checkable=True, on_click=lambda k=key: self._clicked(k))
            row.addWidget(b)
        self._current = ""

    def _clicked(self, key):
        self.select(self._current)  # the page that opens decides what is marked
        self.navigated.emit(key)

    def select(self, key):
        """Mark the word for a page. The queue has none."""
        self._current = key
        shown = "settings" if key in SETTINGS else key
        for name, b in self.items.items():
            b.setChecked(name == shown)


class SettingsLinks(QWidget):
    """The pages behind Settings, listed under the title of each of them."""

    def __init__(self, state, current):
        super().__init__()
        self.state, self.current = state, current
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        self.items = {}
        for key, text in SETTINGS.items():
            b = self.items[key] = Button(text, style="nav", checkable=True, on_click=lambda k=key: self._clicked(k))
            b.setChecked(key == current)
            col.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
        state.developer_changed.connect(self._show_developer)
        self._show_developer()

    def _clicked(self, key):
        self.items[key].setChecked(key == self.current)  # each page keeps its own name marked
        self.state.open_page.emit(key)

    def _show_developer(self):
        self.items["developer"].setVisible(self.state.settings.developer)
