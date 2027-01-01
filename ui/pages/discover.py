"""Search YouTube, or paste a link, and queue music or videos."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QLineEdit, QProgressBar, QScrollArea, QSizePolicy, QStackedWidget, QWidget,
)

from core import downloader
from core.config import format_time
from core.transfer import item_from_entry
from ui.pages.base import Page
from ui.scale import HBox, VBox, sized
from ui.state import run_async
from ui.theme import px, theme
from ui.widgets import SEPARATOR, Button, ElidedLabel, EmptyState, Thumb, clear_layout, label, to_qimage

PAGE_SIZE = 20
MAX_RESULTS = 100


class ResultRow(QFrame):
    """One result, which can be saved as music or as a video."""

    def __init__(self, state, entry, big=False):
        super().__init__()
        self.state, self.entry = state, entry
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)  # a few results stay at the top
        row = HBox(self)
        row.setContentsMargins(0, 6, 4, 6)
        row.setSpacing(10)
        playlist = entry["is_playlist"]
        self.thumb = Thumb("list-music" if playlist else "music", 144 if big else 112, 81 if big else 63)
        row.addWidget(self.thumb)
        text = VBox()
        text.setSpacing(3)
        text.addStretch(1)
        text.addWidget(ElidedLabel(entry["title"], "name" if big else "strong"))
        about = [entry["artist"], f"{entry['count']} items" if playlist and entry["count"] else
                 "Playlist" if playlist else format_time(entry["duration"])]
        below = HBox()
        below.setSpacing(12)
        below.addWidget(ElidedLabel(SEPARATOR.join(filter(None, about)), "muted"), 1)
        self.there = label(name="good")
        below.addWidget(self.there)
        text.addLayout(below)
        text.addStretch(1)
        row.addLayout(text, 1)
        self.buttons = {}
        for kind, name in (("audio", "Music"), ("video", "Video")):
            tip = f"Save {'the whole playlist' if playlist else 'this'} as {name.lower()}"
            b = self.buttons[kind] = Button(name, style="white", tip=tip, on_click=lambda k=kind: self._add(k))
            sized(b, width=92)  # the same for every row, so the buttons line up
            b.kind_name = name
            row.addWidget(b)
        if entry["thumb"]:
            run_async(lambda: self._load(entry["thumb"]), self._show_thumb, lambda e: None)
        self.refresh()

    @staticmethod
    def _load(url):
        image = downloader.fetch_image(url)
        return to_qimage(image, 320) if image else None

    def _show_thumb(self, image):
        try:
            self.thumb.set_image(image)
        except RuntimeError:
            pass  # a new search replaced this row while its picture loaded

    def refresh(self):
        """Show what is already queued or on the PSP."""
        queued = {i.kind for i in self.state.engine.items if i.source == self.entry["url"] and not i.finished}
        for kind, button in self.buttons.items():
            button.setEnabled(kind not in queued)
            button.setText("Added" if kind in queued else button.kind_name)
        there = [name for kind, name in (("audio", "Music"), ("video", "Video"))
                 if not self.entry["is_playlist"] and self.state.is_on_psp(self.entry["title"], kind)]
        self.there.setText("On your PSP" if there else "")
        self.there.setToolTip(f"Saved as {' and '.join(there).lower()}" if there else "")
        self.there.setVisible(bool(there))

    def _add(self, kind):
        self.state.queue([item_from_entry(self.entry, kind)])


class DiscoverPage(Page):
    def __init__(self, state):
        super().__init__(state, "Find", "Search YouTube or paste a link", limit=1100)
        self._search_id = 0
        self._query = ""
        self._limit = PAGE_SIZE
        self._entries = []
        self._shown = 0

        self.recent_title = label("Recent searches", "muted")
        self.recent = VBox()
        self.recent.setSpacing(0)
        self.side.addSpacing(14)
        self.side.addWidget(self.recent_title)
        self.side.addLayout(self.recent)
        self.side.addStretch(1)

        self.field = QLineEdit(placeholderText="Song, artist, video or link", objectName="search")
        self.field.setAccessibleName("Search YouTube")
        self.field.returnPressed.connect(self.search)
        self.go = Button(icon="search", style="insearch", tip="Search", on_click=self.search, color="dark")
        inside = HBox(self.field)
        inside.setContentsMargins(0, 0, 9, 0)
        inside.addStretch(1)
        inside.addWidget(self.go)
        self._make_room()
        theme.changed.connect(self._make_room)
        self.body.addWidget(self.field)
        self.busy = QProgressBar(textVisible=False, maximum=0)
        self.busy.setAccessibleName("Searching")
        policy = self.busy.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.busy.setSizePolicy(policy)
        self.busy.hide()
        self.body.addWidget(self.busy)

        self.stack = QStackedWidget()
        self.body.addWidget(self.stack, 1)
        self.start = EmptyState("", "A playlist link copies the whole playlist. You can fill the queue now and connect your PSP later.")
        self.start.title.hide()
        self.stack.addWidget(self.start)

        self.scroll = QScrollArea(widgetResizable=True)
        holder = QWidget()
        self.results = VBox(holder)
        self.results.setContentsMargins(0, 0, 10, 24)
        self.results.setSpacing(0)
        self.results.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(holder)
        self.stack.addWidget(self.scroll)
        self.message = EmptyState()
        self.stack.addWidget(self.message)

        state.queue_changed.connect(self._refresh_rows)
        state.library_changed.connect(self._refresh_rows)
        self._show_recent()

    def _make_room(self):
        self.field.setTextMargins(0, 0, px(44), 0)  # for the button inside the field

    def shown(self):
        self.field.setFocus()

    def _show_recent(self):
        clear_layout(self.recent)
        searches = self.state.settings.recent_searches[:5]
        self.recent_title.setVisible(bool(searches))
        for query in searches:
            text = query if len(query) <= 26 else query[:25] + "…"
            self.recent.addWidget(Button(text, style="link", on_click=lambda q=query: self.search(q)))

    def search(self, query=None):
        query = (query or self.field.text()).strip()
        if not query:
            self.stack.setCurrentWidget(self.start)
            return
        self.field.setText(query)
        self.field.setCursorPosition(0)  # show the start of a long link
        self._query, self._limit = query, PAGE_SIZE
        self.state.settings.remember_search(query)
        self.state.save_settings()
        self._show_recent()
        self._fetch(more=False)

    def _fetch(self, more):
        self._search_id += 1
        search_id, query, limit = self._search_id, self._query, self._limit
        self.busy.show()

        def done(found):
            if search_id == self._search_id:
                self.busy.hide()
                self._show(found, more)

        def failed(error):
            if search_id == self._search_id:
                self.busy.hide()
                message = downloader.friendly_error(error)
                self.state.log(f"Search failed: {message}")
                self.message.set("The search did not work", message)
                self.stack.setCurrentWidget(self.message)
        run_async(lambda: downloader.search(query, self.state.settings.browser, limit), done, failed)

    def _show(self, found, more):
        if not more:
            clear_layout(self.results)
            self._entries, self._shown = [], 0
            self.scroll.verticalScrollBar().setValue(0)
            if found["playlist"]:
                self.results.addWidget(ResultRow(self.state, found["playlist"], big=True))
        self._entries, self._more_online = found["entries"], found["more"]
        if not self._entries:
            self.message.set("Nothing found", "Try fewer words, or paste the link instead.")
            self.stack.setCurrentWidget(self.message)
            return
        self._add_rows()
        self.stack.setCurrentWidget(self.scroll)

    def _add_rows(self):
        self._drop_more_button()
        for entry in self._entries[self._shown:self._shown + PAGE_SIZE]:
            if entry["url"]:
                self.results.addWidget(ResultRow(self.state, entry))
        self._shown = min(len(self._entries), self._shown + PAGE_SIZE)
        if self._shown < len(self._entries) or (self._more_online and self._limit < MAX_RESULTS):
            self.more = Button("Show more", on_click=self._load_more)
            self.results.addSpacing(14)
            self.results.addWidget(self.more, 0, Qt.AlignmentFlag.AlignHCenter)

    def _drop_more_button(self):
        if getattr(self, "more", None):
            self.results.removeWidget(self.more)
            self.more.deleteLater()
            self.more = None

    def _load_more(self):
        if self._shown < len(self._entries):
            self._add_rows()
        else:
            self.more.setEnabled(False)
            self._limit += PAGE_SIZE
            self._fetch(more=True)

    def _refresh_rows(self, *_):
        for n in range(self.results.count()):
            row = self.results.itemAt(n).widget()
            if isinstance(row, ResultRow):
                row.refresh()
