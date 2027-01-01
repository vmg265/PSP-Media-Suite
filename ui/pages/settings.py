"""Appearance, conversion defaults, YouTube cookies, and help."""

import time

import requests
from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QCheckBox, QComboBox, QPlainTextEdit, QSizePolicy

from core.config import APP_VERSION
from core.transcoder import VIDEO_FITS, VIDEO_QUALITIES
from ui.nav import SettingsLinks
from ui.pages.base import Page
from ui.scale import HBox, sized
from ui.state import run_async
from ui.theme import COLOURS, accent_colors, ground_colors, px, theme
from ui.widgets import Button, Card, Dialog, label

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
        self.setToolTip(COLOURS[key][0])
        self.setAccessibleName(COLOURS[key][0])
        theme.changed.connect(self.updateGeometry)

    def sizeHint(self):
        return QSize(px(32), px(32))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(accent_colors(self.key)[0]), px(2)))
        p.setBrush(QColor(ground_colors(self.key)[0]))
        inset = px(6)
        p.drawEllipse(self.rect().adjusted(inset, inset, -inset, -inset))
        if self.isChecked() or self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(theme.text if self.isChecked() else theme.muted), 2))
            p.drawEllipse(self.rect().adjusted(2, 2, -3, -3))


class VersionButton(Button):
    """The app's version. Seven clicks in a row unlock developer mode."""
    unlocked = Signal()
    counting = Signal(int)

    def __init__(self):
        super().__init__(f"PSP Media Suite {APP_VERSION}", style="link", on_click=self._count)
        self._clicks, self._last = 0, 0.0

    def _count(self):
        now = time.monotonic()
        self._clicks = self._clicks + 1 if now - self._last < 1.5 else 1
        self._last = now
        if self._clicks == 7:
            self._clicks = 0
            self.unlocked.emit()
        elif self._clicks >= 4:
            self.counting.emit(7 - self._clicks)


class SettingsPage(Page):
    def __init__(self, state):
        super().__init__(state, "Settings")
        self.side.addWidget(SettingsLinks(state, "settings"))
        self.side.addStretch(1)
        s = state.settings
        col = self.scrolling_column()

        look = self._card(col, "Appearance")
        swatches = HBox()
        swatches.setSpacing(0)
        self.swatches = QButtonGroup(self)
        for key in COLOURS:
            b = Swatch(key)
            b.setChecked(s.wave_colour == key)
            b.clicked.connect(lambda _=False, k=key: self._pick_colour(k))
            self.swatches.addButton(b)
            swatches.addWidget(b)
        swatches.addStretch(1)
        look.addWidget(label("Background colour"))
        look.addLayout(swatches)
        self.month = QCheckBox("Change with the month, like the PSP")
        self.month.setChecked(s.wave_colour == "month")
        self.month.toggled.connect(self._month_toggled)
        look.addWidget(self.month)
        self._choice(look, "Text and button size", "interface_size", {0.9: "Smaller", 1.0: "Normal", 1.15: "Larger", 1.3: "Largest"},
                     state.interface_size_changed.emit)

        convert = self._card(col, "Copying to the PSP")
        self._choice(convert, "Video quality", "video_quality",
                     {k: f"{name} ({kbps} kbps)" for k, (name, kbps, _) in VIDEO_QUALITIES.items()})
        self._choice(convert, "Videos that are not widescreen", "video_fit", VIDEO_FITS)
        self._choice(convert, "Music quality", "audio_bitrate", {128: "128 kbps", 192: "192 kbps", 256: "256 kbps", 320: "320 kbps"})
        self._choice(convert, "When a file is already there", "on_conflict", CONFLICTS)
        self._choice(convert, "Items to prepare at once", "parallel_jobs", {1: "1", 2: "2", 3: "3", 4: "4"})
        convert.addWidget(label("MP3s and videos the PSP can already play are copied as they are.", "small", wrap=True))

        youtube = self._card(col, "YouTube cookies", new_column=True)
        self._choice(youtube, "Use the sign-in from", "browser", {b: "No browser" if b == "None" else b for b in BROWSERS})
        youtube.addWidget(label("Helps when YouTube asks you to confirm you are not a bot, or for age-restricted videos. "
                                "The cookies are only sent to YouTube.", "small", wrap=True))

        wireless = self._card(col, "Wireless")
        self._choice(wireless, "Port", "server_port", {p: str(p) for p in sorted({8080, 8000, 8888, 9090, s.server_port})})
        wireless.addWidget(label("Takes effect the next time you turn Wireless on.", "small"))

        about = self._card(col, "Help")
        self.version = VersionButton()
        about.addWidget(self.version, 0, Qt.AlignmentFlag.AlignLeft)
        for pair in ((("Tips and release notes", self._show_notes), ("Activity log", self.show_log)),
                     (("Support group", lambda: self._open("https://t.me/psp_mediasuite")), ("GitHub", lambda: self._open(REPO)))):
            links = HBox()
            links.setSpacing(22)
            for text, action in pair:
                links.addWidget(Button(text, style="link", on_click=action))
            links.addStretch(1)
            about.addLayout(links)

    @staticmethod
    def _card(col, title, new_column=False):
        card = Card(spacing=12)
        card.body.addWidget(label(title, "heading"))
        col.addWidget(card, new_column)
        return card.body

    @staticmethod
    def _row(body, text, control):
        row = HBox()
        row.setSpacing(14)
        row.addWidget(label(text, wrap=True), 1)
        row.addWidget(control, 1)
        body.addLayout(row)

    def _choice(self, body, text, setting, options, then=None):
        box = QComboBox()
        sized(box, min_width=264, max_width=290)
        box.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)  # all the same width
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
            if then:
                then()
        box.currentIndexChanged.connect(changed)
        self._row(body, text, box)

    def _pick_colour(self, key):
        self.month.blockSignals(True)
        self.month.setChecked(False)
        self.month.blockSignals(False)
        self.state.set_wave_colour(key)

    def _month_toggled(self, on):
        self.swatches.setExclusive(not on)
        if on:
            for b in self.swatches.buttons():
                b.setChecked(False)
        else:
            self.swatches.buttons()[list(COLOURS).index("blue")].setChecked(True)
        self.state.set_wave_colour("month" if on else "blue")

    @staticmethod
    def _open(url):
        QDesktopServices.openUrl(QUrl(url))

    def _text_dialog(self, title, text):
        d = Dialog(self, title, 640)
        d.body.addWidget(label(title, "heading"))
        box = QPlainTextEdit(text, readOnly=True)
        sized(box, min_height=380)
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
