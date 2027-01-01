"""Create playlists and arrange what is in them. Every change is saved right away."""

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QMenu, QStackedWidget, QVBoxLayout, QWidget,
)

from core import media_manager as mm
from ui import icons
from ui.pages.base import Page
from ui.pages.library import NOUNS, count
from ui.theme import theme
from ui.widgets import Button, Dialog, ElidedLabel, EmptyState, Segments, ask_text, confirm, label

LINE = Qt.ItemDataRole.UserRole


class PickMedia(Dialog):
    """Tick songs or videos from the PSP to add."""

    def __init__(self, parent, kind, files):
        super().__init__(parent, "Add to playlist", 520)
        self.kind = kind
        self.body.addWidget(label(f"Add {NOUNS[kind][1]}", "heading"))
        self.find = QLineEdit(placeholderText="Search")
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self._filter)
        self.body.addWidget(self.find)
        self.list = QListWidget(objectName="plain")
        self.list.setMinimumHeight(340)
        for f in files:
            item = QListWidgetItem(f.stem)
            item.setData(LINE, f)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsSelectable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.list.addItem(item)
        self.list.itemChanged.connect(self._count)
        self.list.itemClicked.connect(self._clicked)
        self.body.addWidget(self.list, 1)
        self.add_buttons("Add")
        self._count()

    def _clicked(self, item):
        # A click on the box itself has already ticked it; this makes the rest of the row work too.
        pos = self.list.viewport().mapFromGlobal(self.list.cursor().pos())
        if pos.x() - self.list.visualItemRect(item).x() > 34:
            on = item.checkState() == Qt.CheckState.Checked
            item.setCheckState(Qt.CheckState.Unchecked if on else Qt.CheckState.Checked)

    def _filter(self, text):
        for n in range(self.list.count()):
            item = self.list.item(n)
            item.setHidden(text.lower() not in item.text().lower())

    def picked(self):
        items = (self.list.item(n) for n in range(self.list.count()))
        return [i.data(LINE) for i in items if i.checkState() == Qt.CheckState.Checked]

    def _count(self, *_):
        n = len(self.picked())
        self.action.setText(f"Add {count(n, self.kind)}" if n else "Add")
        self.action.setEnabled(bool(n))


class PlaylistsPage(Page):
    def __init__(self, state):
        super().__init__(state)
        self.kind, self.name = "audio", None
        self.kinds = Segments([("audio", "Music"), ("video", "Video")])
        self.kinds.picked.connect(self._pick_kind)
        self.header.addWidget(self.kinds)
        self.header.addStretch(1)
        self.new_button = Button("New playlist", "plus", "quiet", on_click=self.create)
        self.header.addWidget(self.new_button)

        self.stack = QStackedWidget()
        self.body.addWidget(self.stack, 1)
        self.empty = EmptyState("list-music", "", "")
        self.stack.addWidget(self.empty)
        main = QWidget()
        self.stack.addWidget(main)
        row = QHBoxLayout(main)
        row.setContentsMargins(0, 4, 0, 16)
        row.setSpacing(20)
        self.names = QListWidget(objectName="plain")
        self.names.setAccessibleName("Playlists")
        self.names.setFixedWidth(210)
        self.names.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.names.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.names.currentItemChanged.connect(self._open_current)
        row.addWidget(self.names)

        right = QVBoxLayout()
        right.setSpacing(8)
        head = QHBoxLayout()
        text = QVBoxLayout()
        text.setSpacing(1)
        self.playlist_title = ElidedLabel(name="heading")
        self.playlist_info = label(name="muted")
        text.addWidget(self.playlist_title)
        text.addWidget(self.playlist_info)
        head.addLayout(text, 1)
        self.add_button = Button("Add", "plus", on_click=self.add_media)
        head.addWidget(self.add_button)
        self.more = Button(icon="ellipsis", style="icononly", tip="Rename or delete", on_click=self._open_more)
        head.addWidget(self.more)
        right.addLayout(head)
        self.tracks = QListWidget(objectName="plain")
        self.tracks.setAccessibleName("Playlist contents")
        self.tracks.setToolTip("Drag to change the order")
        self.tracks.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.tracks.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tracks.setIconSize(QSize(16, 16))
        self.tracks.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tracks.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.tracks.model().rowsMoved.connect(self._reordered)
        self.tracks.itemSelectionChanged.connect(self._selection_changed)
        right.addWidget(self.tracks, 1)
        # Only there while something is selected
        self.actions = QWidget()
        foot = QHBoxLayout(self.actions)
        foot.setContentsMargins(0, 0, 0, 0)
        foot.addStretch(1)
        self.up = Button(icon="arrow-up", style="icononly", tip="Move up", on_click=lambda: self._move(-1))
        self.down = Button(icon="arrow-down", style="icononly", tip="Move down", on_click=lambda: self._move(1))
        self.remove_button = Button("Remove", style="quiet", on_click=self.remove_tracks)
        for b in (self.up, self.down, self.remove_button):
            foot.addWidget(b)
        right.addWidget(self.actions)
        row.addLayout(right, 1)

        QShortcut(QKeySequence(QKeySequence.StandardKey.Delete), self.tracks, self.remove_tracks,
                  context=Qt.ShortcutContext.WidgetShortcut)
        state.playlists_changed.connect(self._changed)
        state.device_changed.connect(self.refresh)
        theme.changed.connect(self._show_tracks)
        self.refresh()

    @property
    def drive(self):
        return self.state.device.path if self.state.device else None

    def _pick_kind(self, kind):
        self.kind, self.name = kind, None
        self.refresh()

    def _changed(self, kind):
        if kind == self.kind:
            self.refresh()

    def _attempt(self, action):
        """Run a change on the PSP; say what went wrong instead of failing silently."""
        try:
            return action()
        except OSError as e:
            self.state.toast.emit(e.strerror or str(e), "bad")
            return None

    def refresh(self):
        names = mm.list_playlists(self.drive, self.kind) if self.drive else []
        self.new_button.setEnabled(bool(self.drive))
        self.stack.setCurrentIndex(1 if names else 0)
        if not self.drive:
            self.empty.set("usb", "Connect your PSP", "Your playlists show up here once it is plugged in.")
        else:
            self.empty.set("list-music", "No playlists yet",
                           f"Create one here, or paste a YouTube playlist link to copy it with all its {NOUNS[self.kind][1]}.")
        self.names.blockSignals(True)
        self.names.clear()
        self.names.addItems(names)
        if self.name not in names:
            self.name = names[0] if names else None
        if self.name:
            self.names.setCurrentRow(names.index(self.name))
        self.names.blockSignals(False)
        self._show_tracks()

    def _open_current(self, item, _=None):
        self.name = item.text() if item else None
        self._show_tracks()

    def _show_tracks(self):
        self.tracks.clear()
        if not self.name or not self.drive:
            return
        found = self._attempt(lambda: mm.resolve_playlist(self.drive, self.kind, self.name, self.state.library[self.kind])) or []
        reading = self.kind in self.state.loading
        missing = 0
        for line, media in found:
            gone = media is None and not reading
            missing += gone
            text = media.stem if media else line.replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
            item = QListWidgetItem(text + ("   (not on the PSP any more)" if gone else ""))
            item.setIcon(icons.icon("circle-alert" if gone else "grip-vertical", theme.bad if gone else theme.muted, 16))
            if gone:
                item.setForeground(QColor(theme.bad))
            item.setData(LINE, line)
            self.tracks.addItem(item)
        self.playlist_title.setText(self.name)
        self.playlist_info.setText(count(len(found), self.kind) + (f", {missing} missing" if missing else ""))
        self._selection_changed()

    def _lines(self):
        return [self.tracks.item(n).data(LINE) for n in range(self.tracks.count())]

    def _save(self, lines):
        self._attempt(lambda: mm.write_playlist(self.drive, self.kind, self.name, lines))

    def _reordered(self, *_):
        self._save(self._lines())

    def _selection_changed(self):
        rows = [i.row() for i in self.tracks.selectedIndexes()]
        self.actions.setVisible(bool(rows))
        self.up.setEnabled(bool(rows) and min(rows) > 0)
        self.down.setEnabled(bool(rows) and max(rows) < self.tracks.count() - 1)

    def _move(self, step):
        rows = sorted((i.row() for i in self.tracks.selectedIndexes()), reverse=step > 0)
        lines = self._lines()
        for r in rows:
            lines[r], lines[r + step] = lines[r + step], lines[r]
        self._save(lines)
        self._show_tracks()
        for r in rows:
            self.tracks.item(r + step).setSelected(True)

    def remove_tracks(self):
        rows = {i.row() for i in self.tracks.selectedIndexes()}
        if rows:
            self._save([line for n, line in enumerate(self._lines()) if n not in rows])
            self._show_tracks()

    def create(self):
        name = ask_text(self, "New playlist", "Create", placeholder="Name")
        if name:
            made = self._attempt(lambda: mm.create_playlist(self.drive, self.kind, name))
            if made:
                self.name = made
                self.refresh()

    def more_menu(self):
        menu = QMenu(self)
        menu.addAction("Rename…", self.rename)
        menu.addAction("Delete…", self.delete)
        return menu

    def _open_more(self):
        menu = self.more_menu()
        corner = self.more.mapToGlobal(self.more.rect().bottomRight())
        menu.exec(corner - QPoint(menu.sizeHint().width(), 0))

    def rename(self):
        name = ask_text(self, f"Rename “{self.name}”", "Rename", self.name)
        if name:
            self.name = self._attempt(lambda: mm.rename_playlist(self.drive, self.kind, self.name, name)) or self.name
            self.refresh()

    def delete(self):
        if confirm(self, f"Delete “{self.name}”?", f"The {NOUNS[self.kind][1]} in it stay on the PSP.", "Delete playlist"):
            self._attempt(lambda: mm.delete_playlist(self.drive, self.kind, self.name))
            self.refresh()

    def add_media(self):
        there = set(self._lines())
        files = [f for f in self.state.library[self.kind] if mm.playlist_line(self.drive, self.kind, f.path) not in there]
        if not files:
            self.state.toast.emit(f"All your {NOUNS[self.kind][1]} are already in this playlist", "")
            return
        dialog = PickMedia(self, self.kind, files)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._save(self._lines() + [mm.playlist_line(self.drive, self.kind, f.path) for f in dialog.picked()])
            self._show_tracks()
