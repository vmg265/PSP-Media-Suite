"""Music, videos or photos on the PSP."""

import os

from PySide6.QtCore import QPoint, QUrl, Qt
from PySide6.QtGui import QActionGroup, QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import QLineEdit, QMenu, QStackedWidget, QWidget

from core import media_manager
from core.config import format_size
from core.device import get_media_dir
from ui.cover_editor import CoverEditor
from ui.media_view import MediaView, cache
from ui.pages.base import Page
from ui.scale import HBox, VBox
from ui.state import run_async
from ui.widgets import Button, ElidedLabel, EmptyState, ask_text, confirm, label

TITLES = {"audio": "Music", "video": "Videos", "photo": "Photos"}
NOUNS = {"audio": ("song", "songs"), "video": ("video", "videos"), "photo": ("photo", "photos")}
SORTS = {
    "Name": (lambda f: f.name.lower(), False),
    "Newest first": (lambda f: f.mtime, True),
    "Oldest first": (lambda f: f.mtime, False),
    "Largest first": (lambda f: f.size, True),
}


def count(n, kind):
    return f"{n} {NOUNS[kind][n != 1]}"


class LibraryPage(Page):
    def __init__(self, state, kind):
        super().__init__(state, TITLES[kind])
        self.kind = kind
        self.sort_by = next(iter(SORTS))

        tools = HBox()
        tools.setSpacing(4)
        self.find = QLineEdit(placeholderText="Filter")
        self.find.setAccessibleName(f"Filter {TITLES[kind].lower()}")
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(self.refresh)
        self.options = Button(icon="sliders-horizontal", style="icononly", tip="Sort and view", on_click=self._open_options)
        tools.addWidget(self.find, 1)
        tools.addWidget(self.options)
        self.side.addSpacing(6)
        self.side.addLayout(tools)
        self.side.addStretch(1)

        self.stack = QStackedWidget()
        self.view = MediaView(kind, state.settings.library_view == "grid")
        self.view.setAccessibleName(TITLES[kind])
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._context_menu)
        self.view.activated_media.connect(self._open)
        self.view.selectionModel().selectionChanged.connect(self._selection_changed)
        self.empty = EmptyState()
        self.stack.addWidget(self.view)
        self.stack.addWidget(self.empty)
        self.body.addWidget(self.stack, 1)

        # What is selected, and what can be done with it
        self.actions = QWidget()
        col = VBox(self.actions)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        self.selected_text = label(name="name", wrap=True)
        self.selected_about = ElidedLabel(name="lead")
        col.addWidget(self.selected_text)
        col.addWidget(self.selected_about)
        col.addSpacing(10)
        self.b_playlist = Button("Add to playlist", on_click=self._playlist_menu)
        self.b_cover = Button("Cover", tip="Change the cover", on_click=self.edit_cover)
        self.b_rename = Button("Rename", on_click=self.rename)
        self.b_delete = Button("Delete", on_click=self.delete)
        for pair in ((self.b_playlist, self.b_cover), (self.b_rename, self.b_delete)):
            row = HBox()
            row.setSpacing(8)
            for b in pair:
                row.addWidget(b)
            row.addStretch(1)
            col.addLayout(row)
            col.addSpacing(6)
        self.b_playlist.setVisible(kind != "photo")
        self.b_cover.setVisible(kind != "photo")
        self.actions.hide()
        self.side.addWidget(self.actions)

        for keys, action in ((QKeySequence.StandardKey.Delete, self.delete), (Qt.Key.Key_F2, self.rename)):
            QShortcut(QKeySequence(keys), self.view, action, context=Qt.ShortcutContext.WidgetShortcut)
        QShortcut(QKeySequence.StandardKey.Find, self, self.find.setFocus, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)

        state.library_changed.connect(self._library_changed)
        state.device_changed.connect(self.refresh)
        self.refresh()

    def shown(self):
        grid = self.state.settings.library_view == "grid"
        if grid != self.view.grid:  # changed on another page
            self.view.set_grid(grid)
        (self.view if self.view.isVisibleTo(self) else self).setFocus(Qt.FocusReason.OtherFocusReason)

    def _fit_side(self):
        super()._fit_side()
        if hasattr(self, "b_delete"):
            self._selection_changed()  # how much of a long name fits has changed

    def _library_changed(self, kind):
        if kind == self.kind:
            self.refresh()

    def refresh(self, *_):
        files = self.state.library[self.kind]
        words = self.find.text().lower().split()
        shown = [f for f in files if all(w in self._search_text(f) for w in words)]
        key, reverse = SORTS[self.sort_by]
        chosen = {f.path for f in self.view.selected_media()}
        self.view.media_model.set_files(sorted(shown, key=key, reverse=reverse))
        for row, f in enumerate(self.view.media_model.files):
            if f.path in chosen:
                self.view.selectionModel().select(self.view.media_model.index(row, 0),
                                                  self.view.selectionModel().SelectionFlag.Select)
        self._selection_changed()
        size = format_size(sum(f.size for f in files))
        self.about.setText(f"{count(len(files), self.kind)}, {size}" if files else "")
        self._refresh_empty(files, shown)

    def _search_text(self, media):
        tags = cache.tags.get(cache.key(media)) or {}
        return f"{media.name} {media.folder} {tags.get('artist', '')} {tags.get('title', '')}".lower()

    def _refresh_empty(self, files, shown):
        noun = NOUNS[self.kind][1]
        for w in (self.find, self.options):
            w.setVisible(bool(files))
        self.stack.setCurrentWidget(self.view if shown else self.empty)
        if shown:
            return
        if not self.state.device:
            self.empty.set("Connect your PSP",
                           "Plug in the USB cable, then choose Settings → USB Connection on the PSP. "
                           "A memory card in a card reader works too.")
        elif self.kind in self.state.loading:
            self.empty.set("Reading your PSP…", "")
        elif files:
            self.empty.set("No matches", f"None of your {noun} match “{self.find.text().strip()}”.")
        else:
            self.empty.set(f"No {noun} yet",
                           f"Drop {noun} onto this window" + (
                               " and press Sync." if self.kind == "photo" else ", or find some, and press Sync."))

    def options_menu(self):
        """How the files are sorted and shown."""
        menu = QMenu(self)
        for choices, current, pick in (
                ({name: name for name in SORTS}, self.sort_by, self._sort),
                ({"grid": "Grid", "list": "List"}, "grid" if self.view.grid else "list", self._set_layout)):
            group = QActionGroup(menu)
            for key, text in choices.items():
                action = menu.addAction(text)
                action.setCheckable(True)
                action.setChecked(key == current)
                action.triggered.connect(lambda _=False, k=key, p=pick: p(k))
                group.addAction(action)
            menu.addSeparator()
        menu.addAction("Show folder", self._open_folder)
        menu.addAction("Refresh", lambda: self.state.refresh(self.kind))
        return menu

    def _open_options(self):
        menu = self.options_menu()
        corner = self.options.mapToGlobal(self.options.rect().bottomRight())
        menu.exec(corner - QPoint(menu.sizeHint().width(), 0))

    def _sort(self, name):
        self.sort_by = name
        self.refresh()

    def _set_layout(self, layout):
        self.state.settings.library_view = layout
        self.state.save_settings()
        self.view.set_grid(layout == "grid")

    # ── Working on the selection ──

    def _selection_changed(self, *_):
        files = self.view.selected_media()
        self.actions.setVisible(bool(files))
        size = format_size(sum(f.size for f in files))
        if len(files) == 1:
            # Two lines at most; words rarely fill a line, hence less than twice the width.
            room = round(self._side.width() * 1.7)
            self.selected_text.setText(self.selected_text.fontMetrics().elidedText(
                files[0].stem, Qt.TextElideMode.ElideRight, room))
            artist = self.kind == "audio" and cache.tag(files[0], self._selection_changed).get("artist")
            self.selected_about.setText(artist or size)
        elif files:
            self.selected_text.setText(f"{len(files)} selected")
            self.selected_about.setText(size)
        self.b_rename.setEnabled(len(files) == 1)
        self.b_cover.setEnabled(len(files) == 1 and (self.kind == "video" or files[0].name.lower().endswith(".mp3")))

    def _busy(self):
        if self.state.engine.running:
            self.state.toast.emit("Wait for the sync to finish first", "")
            return True
        return False

    def _changed(self, message=None):
        self.state.refresh(self.kind)
        self.state.poll_devices()
        if message:
            self.state.toast.emit(message, "good")

    def _failed(self, error):
        self.state.refresh(self.kind)
        self.state.toast.emit(str(error), "bad")

    def rename(self):
        files = self.view.selected_media()
        if len(files) != 1 or self._busy():
            return
        name = ask_text(self, f"Rename “{files[0].stem}”", "Rename", files[0].stem)
        if name:
            drive = self.state.device.path
            run_async(lambda: media_manager.rename_media(drive, files[0], name), lambda _: self._changed(), self._failed)

    def delete(self):
        files = self.view.selected_media()
        if not files or self._busy():
            return
        one = len(files) == 1
        title = f"Delete “{files[0].stem}”?" if one else f"Delete {count(len(files), self.kind)}?"
        extra = " and from any playlists" if self.kind != "photo" else ""
        if confirm(self, title, f"This removes {'it' if one else 'them'} from the PSP{extra}. It cannot be undone.", "Delete"):
            drive = self.state.device.path
            run_async(lambda: media_manager.delete_media(drive, files),
                      lambda _: self._changed(f"Deleted {count(len(files), self.kind)}"), self._failed)

    def edit_cover(self):
        files = self.view.selected_media()
        if len(files) != 1 or self._busy():
            return
        image = CoverEditor(self, files[0]).choose()
        if image:
            def done(_):
                cache.forget(files[0].path)
                self._changed("Cover changed")
            run_async(lambda: media_manager.set_cover(files[0].path, self.kind, image), done, self._failed)

    def _playlist_menu(self):
        menu = QMenu(self)
        self._fill_playlists(menu)
        menu.exec(self.b_playlist.mapToGlobal(self.b_playlist.rect().topLeft()))

    def _fill_playlists(self, menu):
        for name in media_manager.list_playlists(self.state.device.path, self.kind):
            menu.addAction(name).triggered.connect(lambda _=False, n=name: self._add_to_playlist(n))
        if not menu.isEmpty():
            menu.addSeparator()
        menu.addAction("New playlist…").triggered.connect(lambda: self._add_to_playlist(None))

    def _add_to_playlist(self, name):
        files, drive = self.view.selected_media(), self.state.device.path
        try:
            if name is None:
                name = ask_text(self, "New playlist", "Create", placeholder="Name")
                if not name:
                    return
                name = media_manager.create_playlist(drive, self.kind, name)
            lines = media_manager.read_playlist(drive, self.kind, name)
            new = [media_manager.playlist_line(drive, self.kind, f.path) for f in files]
            new = [line for line in new if line not in lines]
            media_manager.write_playlist(drive, self.kind, name, lines + new)
        except OSError as e:
            self._failed(e)
            return
        self.state.playlists_changed.emit(self.kind)
        self.state.toast.emit(f"Added {count(len(new), self.kind)} to “{name}”" if new else f"Already in “{name}”", "good")

    def _context_menu(self, pos):
        files = self.view.selected_media()
        menu = QMenu(self)
        if files:
            menu.addAction("Open").triggered.connect(lambda: self._open(files[0]))
            if self.kind != "photo":
                self._fill_playlists(menu.addMenu("Add to playlist"))
                menu.addAction("Change cover…", self.edit_cover).setEnabled(self.b_cover.isEnabled())
            menu.addAction("Rename…", self.rename).setEnabled(len(files) == 1)
            menu.addAction("Delete…", self.delete)
            menu.addSeparator()
        if self.state.device:
            menu.addAction("Show folder", self._open_folder)
            menu.addAction("Refresh", lambda: self.state.refresh(self.kind))
            menu.exec(self.view.viewport().mapToGlobal(pos))

    @staticmethod
    def _open(media):
        QDesktopServices.openUrl(QUrl.fromLocalFile(media.path))

    def _open_folder(self):
        folder = get_media_dir(self.state.device.path, self.kind)
        os.makedirs(folder, exist_ok=True)
        media_manager.open_system_folder(folder)
