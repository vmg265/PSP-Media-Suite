"""Search YouTube, or paste a link, and queue music or videos."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QProgressBar, QScrollArea, QStackedWidget, QVBoxLayout, QWidget

from core import downloader
from core.config import format_time
from core.transfer import item_from_entry
from ui.pages.base import Page
from ui.state import run_async
from ui.widgets import SEPARATOR, Button, Card, ElidedLabel, EmptyState, Thumb, clear_layout, label, to_qimage

PAGE_SIZE = 20
MAX_RESULTS = 100


class ResultRow(QFrame):
    """One result, which can be saved as music or as a video."""

    def __init__(self, state, entry, big=False):
        super().__init__()
        self.state, self.entry = state, entry
        self.setObjectName("rowline")
        row = QHBoxLayout(self)
        row.setContentsMargins(4, 10, 4, 10)
        row.setSpacing(14)
        playlist = entry["is_playlist"]
        self.thumb = Thumb("list-music" if playlist else "music", 128 if big else 96, 72 if big else 54)
        row.addWidget(self.thumb)
        text = QVBoxLayout()
        text.setSpacing(3)
        text.addStretch(1)
        text.addWidget(ElidedLabel(entry["title"], "heading" if big else "strong"))
        about = [entry["artist"], f"{entry['count']} items" if playlist and entry["count"] else
                 "Playlist" if playlist else format_time(entry["duration"])]
        text.addWidget(ElidedLabel(SEPARATOR.join(filter(None, about)), "small"))
        text.addStretch(1)
        row.addLayout(text, 1)
        self.there = label(name="good")
        row.addWidget(self.there)
        self.buttons = {}
        for kind, name, icon in (("audio", "Music", "music"), ("video", "Video", "film")):
            tip = f"Save {'the whole playlist' if playlist else 'this'} as {name.lower()}"
            b = Button(name, icon, tip=tip, on_click=lambda k=kind: self._add(k))
            self.buttons[kind] = (b, icon)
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
        for kind, (button, icon) in self.buttons.items():
            button.setEnabled(kind not in queued)
            button.set_icon("check" if kind in queued else icon)
        there = [name for kind, name in (("audio", "Music"), ("video", "Video"))
                 if not self.entry["is_playlist"] and self.state.is_on_psp(self.entry["title"], kind)]
        self.there.setText("On your PSP" if there else "")
        self.there.setToolTip(f"Saved as {' and '.join(there).lower()}" if there else "")
        self.there.setVisible(bool(there))

    def _add(self, kind):
        self.state.queue([item_from_entry(self.entry, kind)])


class DiscoverPage(Page):
    def __init__(self, state):
        super().__init__(state, "Find music and videos")
        self._search_id = 0
        self._query = ""
        self._limit = PAGE_SIZE
        self._entries = []
        self._shown = 0

        bar = QHBoxLayout()
        self.field = QLineEdit(placeholderText="Song, artist, video, or a YouTube link", objectName="big")
        self.field.setClearButtonEnabled(True)
        self.field.returnPressed.connect(self.search)
        self.go = Button("Search", "search", "primary", on_click=self.search)
        self.go.setMinimumHeight(44)
        bar.addWidget(self.field, 1)
        bar.addWidget(self.go)
        self.body.addLayout(bar)
        self.busy = QProgressBar(textVisible=False, maximum=0)
        self.busy.setAccessibleName("Searching")
        policy = self.busy.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.busy.setSizePolicy(policy)
        self.busy.hide()
        self.body.addWidget(self.busy)

        self.stack = QStackedWidget()
        self.body.addWidget(self.stack, 1)
        self.start = QWidget()
        start = QVBoxLayout(self.start)
        start.setContentsMargins(0, 4, 0, 28)
        start.setSpacing(14)
        self.recent_title = label("Recent searches", "muted")
        start.addWidget(self.recent_title)
        self.recent = QHBoxLayout()
        self.recent.setSpacing(8)
        start.addLayout(self.recent)
        tips = Card(spacing=8)
        tips.body.addWidget(label("Good to know", "heading"))
        for text in ("Paste a playlist link to copy the whole playlist. It shows up on the PSP under Music → Playlists.",
                     "Already have the files? Drop them anywhere on this window, folders included.",
                     "You can fill the queue without a PSP connected and sync later."):
            tips.body.addWidget(label(text, "muted", wrap=True))
        start.addWidget(tips)
        start.addStretch(1)
        self.stack.addWidget(self.start)

        self.scroll = QScrollArea(widgetResizable=True)
        holder = QWidget()
        self.results = QVBoxLayout(holder)
        self.results.setContentsMargins(0, 0, 10, 24)
        self.results.setSpacing(0)
        self.results.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(holder)
        self.stack.addWidget(self.scroll)
        self.message = EmptyState("search", "", "")
        self.stack.addWidget(self.message)

        state.queue_changed.connect(self._refresh_rows)
        state.library_changed.connect(self._refresh_rows)
        self._show_recent()

    def shown(self):
        self.field.setFocus()

    def _show_recent(self):
        clear_layout(self.recent)
        searches = self.state.settings.recent_searches[:5]
        self.recent_title.setVisible(bool(searches))
        for query in searches:
            text = query if len(query) <= 26 else query[:25] + "…"
            self.recent.addWidget(Button(text, "clock", "chip", on_click=lambda q=query: self.search(q)))
        self.recent.addStretch(1)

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
                self.message.set("circle-alert", "The search did not work", message)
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
            self.message.set("search", "Nothing found", "Try fewer words, or paste the link instead.")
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
            self.more = Button("Show more", "chevron-down", on_click=self._load_more)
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
