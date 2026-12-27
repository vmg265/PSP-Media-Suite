"""Appearance, conversion defaults, YouTube cookies, and help."""

import requests
from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QCheckBox, QComboBox, QHBoxLayout, QPlainTextEdit

from core.config import APP_VERSION
from core.transcoder import VIDEO_FITS, VIDEO_QUALITIES
from ui.pages.base import Page
from ui.state import run_async
from ui.theme import ACCENTS, theme
from ui.widgets import Button, Card, Dialog, Segments, label

REPO = "https://github.com/vmg265/PSP-Media-Suite"
NOTES_URL = "https://raw.githubusercontent.com/vmg265/PSP-Media-Suite/main/troubleshooter_box.txt"
BROWSERS = ["None", "Chrome", "Firefox", "Edge", "Brave", "Opera", "Vivaldi", "Chromium", "Safari"]
CONFLICTS = {"skip": "Keep the one on the PSP", "replace": "Replace it", "keep_both": "Keep both"}


class Swatch(QAbstractButton):
    def __init__(self, key):
        super().__init__()
        self.key = key
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(ACCENTS[key][0])
        self.setAccessibleName(ACCENTS[key][0])

    def sizeHint(self):
        return QSize(32, 32)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACCENTS[self.key][1 if theme.dark else 2]))
        p.drawEllipse(self.rect().adjusted(6, 6, -6, -6))
        if self.isChecked() or self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(theme.text if self.isChecked() else theme.muted), 2))
            p.drawEllipse(self.rect().adjusted(2, 2, -2, -2))


class SettingsPage(Page):
    def __init__(self, state):
        super().__init__(state, "Settings")
        self.header.addStretch(1)
        s = state.settings
        col = self.scrolling_column()

        look = self._card(col, "Appearance")
        shell = Segments([("dark", "Piano Black"), ("light", "Ceramic White")], "dark" if s.dark_mode else "light")
        shell.picked.connect(lambda k: state.set_theme(dark=k == "dark"))
        self._row(look, "Theme", shell)
        swatches = QHBoxLayout()
        swatches.setSpacing(0)
        self.swatches = QButtonGroup(self)
        for key in ACCENTS:
            b = Swatch(key)
            b.setChecked(s.accent == key)
            b.clicked.connect(lambda _=False, k=key: self._pick_accent(k))
            self.swatches.addButton(b)
            swatches.addWidget(b)
        self._row(look, "Colour", swatches)
        self.month = QCheckBox("Change with the month, like the PSP menu")
        self.month.setChecked(s.accent == "month")
        self.month.toggled.connect(self._month_toggled)
        look.addWidget(self.month)

        convert = self._card(col, "Copying to the PSP")
        self._choice(convert, "Video quality", "video_quality",
                     {k: f"{name} ({kbps} kbps)" for k, (name, kbps, _) in VIDEO_QUALITIES.items()})
        self._choice(convert, "Videos that are not widescreen", "video_fit", VIDEO_FITS)
        self._choice(convert, "Music quality", "audio_bitrate", {128: "128 kbps", 192: "192 kbps", 256: "256 kbps", 320: "320 kbps"})
        self._choice(convert, "When a file is already there", "on_conflict", CONFLICTS)
        self._choice(convert, "Items to prepare at once", "parallel_jobs", {1: "1", 2: "2", 3: "3", 4: "4"})
        convert.addWidget(label("MP3s and videos the PSP can already play are copied as they are.", "small", wrap=True))

        youtube = self._card(col, "YouTube cookies")
        self._choice(youtube, "Use the sign-in from", "browser", {b: "No browser" if b == "None" else b for b in BROWSERS})
        youtube.addWidget(label("Helps when YouTube asks you to confirm you are not a bot, or for age-restricted videos. "
                                "The cookies are only sent to YouTube.", "small", wrap=True))

        wireless = self._card(col, "Wireless")
        self._choice(wireless, "Port", "server_port", {p: str(p) for p in sorted({8080, 8000, 8888, 9090, s.server_port})})
        wireless.addWidget(label("Takes effect the next time you turn Wireless on.", "small"))

        about = self._card(col, "Help")
        about.addWidget(label(f"PSP Media Suite {APP_VERSION}", "muted"))
        links = QHBoxLayout()
        links.addWidget(Button("Tips and release notes", "file-text", on_click=self._show_notes))
        links.addWidget(Button("Activity log", "list", on_click=self.show_log))
        links.addWidget(Button("Support group", "external-link", on_click=lambda: self._open("https://t.me/psp_mediasuite")))
        links.addWidget(Button("GitHub", "external-link", on_click=lambda: self._open(REPO)))
        links.addStretch(1)
        about.addLayout(links)
        col.addStretch(1)

    @staticmethod
    def _card(col, title):
        card = Card(spacing=12)
        card.body.addWidget(label(title, "heading"))
        col.addWidget(card)
        return card.body

    @staticmethod
    def _row(body, text, control):
        row = QHBoxLayout()
        row.addWidget(label(text), 1)
        row.addLayout(control) if isinstance(control, QHBoxLayout) else row.addWidget(control)
        body.addLayout(row)

    def _choice(self, body, text, setting, options):
        box = QComboBox()
        box.setMinimumWidth(230)
        box.setAccessibleName(text)
        for value, name in options.items():
            box.addItem(name, value)
        box.setCurrentIndex(max(0, box.findData(getattr(self.state.settings, setting))))
        # Scrolling the page must not change a setting under the pointer.
        box.wheelEvent = lambda event: event.ignore()

        def changed():
            setattr(self.state.settings, setting, box.currentData())
            self.state.save_settings()
            self.state.queue_changed.emit()  # queued videos show the default quality
        box.currentIndexChanged.connect(changed)
        self._row(body, text, box)

    def _pick_accent(self, key):
        self.month.blockSignals(True)
        self.month.setChecked(False)
        self.month.blockSignals(False)
        self.state.set_theme(accent=key)

    def _month_toggled(self, on):
        self.swatches.setExclusive(not on)
        if on:
            for b in self.swatches.buttons():
                b.setChecked(False)
        else:
            self.swatches.buttons()[list(ACCENTS).index("blue")].setChecked(True)
        self.state.set_theme(accent="month" if on else "blue")

    @staticmethod
    def _open(url):
        QDesktopServices.openUrl(QUrl(url))

    def _text_dialog(self, title, text):
        d = Dialog(self, title, 640)
        d.body.addWidget(label(title, "heading"))
        box = QPlainTextEdit(text, readOnly=True)
        box.setMinimumHeight(380)
        d.body.addWidget(box)
        d.add_buttons("Close", cancel=None)
        return d, box

    def _show_notes(self):
        d, box = self._text_dialog("Tips and release notes", "Loading…")

        def fetch():
            r = requests.get(NOTES_URL, timeout=8)
            r.raise_for_status()
            return r.text

        def show(text):
            try:
                box.setPlainText(text)
            except RuntimeError:
                pass  # closed before it loaded
        run_async(fetch, show, lambda e: show("Could not load the notes. Check your internet connection."))
        d.exec()

    def show_log(self):
        lines = self.state.log_lines
        d, box = self._text_dialog("Activity log", "\n".join(lines) or "Nothing has happened yet.")
        box.verticalScrollBar().setValue(box.verticalScrollBar().maximum())
        d.buttons.insertWidget(1, Button("Copy", "copy", on_click=lambda: QGuiApplication.clipboard().setText("\n".join(lines))))
        d.exec()
