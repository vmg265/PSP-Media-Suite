"""Developer mode: a pretend PSP, and ways to make things go wrong on purpose."""

import os
import platform

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QHBoxLayout

from core import media_manager
from core.config import APP_VERSION, CONFIG_PATH, LOG_PATH
from core.demo import MODELS, demo
from core.transcoder import get_ffmpeg_path
from ui.nav import SettingsLinks
from ui.pages.base import Page
from ui.state import run_async
from ui.widgets import Button, Card, Segments, confirm, label


class DeveloperPage(Page):
    def __init__(self, state):
        super().__init__(state, "Developer")
        self.side.addWidget(SettingsLinks(state, "developer"))
        self.side.addStretch(1)
        self.side.addWidget(Button("Turn off developer mode", on_click=lambda: state.set_developer(False)),
                            0, Qt.AlignmentFlag.AlignLeft)
        col = self.scrolling_column()

        card = Card(spacing=12)
        card.body.addWidget(label("Demo PSP", "heading"))
        card.body.addWidget(label("A pretend PSP with sample music, videos, photos and playlists. It is a real folder on this "
                                  "computer, so syncing, renaming, backups and everything else really happen.", "muted", wrap=True))
        self.models = Segments([("off", "Unplugged"), *((k, v[0]) for k, v in MODELS.items())], "off")
        self.models.picked.connect(self._pick)
        card.body.addWidget(self.models)
        self.status = label(name="muted")
        card.body.addWidget(self.status)
        self.full = QCheckBox("Pretend the memory card is nearly full")
        self.full.toggled.connect(self._set_full)
        card.body.addWidget(self.full)
        self.files = Button("Queue sample files", style="primary", on_click=self._queue_samples)
        self.pull = Button("Pull the cable", tip="Unplug the demo PSP without ejecting, even during a sync",
                           on_click=lambda: self._pick("off"))
        self.folder = Button("Show folder", on_click=self._open_folder)
        self.reset = Button("Start over", tip="Delete the demo PSP and its samples", on_click=self._reset)
        for pair in ((self.files, self.pull), (self.folder, self.reset)):
            row = QHBoxLayout()
            row.setSpacing(8)
            for b in pair:
                row.addWidget(b)
            row.addStretch(1)
            card.body.addLayout(row)
        card.body.addWidget(label("The sample files cover each kind of media, a 4:3 video at 60 fps, a FLAC, and one damaged "
                                  "file that is meant to fail.", "small", wrap=True))
        col.addWidget(card)

        about = Card(spacing=6)
        about.body.addWidget(label("This installation", "heading"))
        for name, value in (("Version", APP_VERSION), ("System", platform.platform()), ("Python", platform.python_version()),
                            ("FFmpeg", get_ffmpeg_path()), ("Settings", CONFIG_PATH), ("Error log", LOG_PATH), ("Demo PSP", demo.root)):
            line = QHBoxLayout()
            title = label(name, "muted")
            title.setFixedWidth(100)
            line.addWidget(title)
            line.addWidget(label(value.replace(os.sep, os.sep + "\u200b"), selectable=True, wrap=True), 1)  # may wrap after a slash
            about.body.addLayout(line)
        col.addWidget(about)
        col.addStretch(1)
        state.devices_changed.connect(self.refresh)
        state.queue_changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        on, running = bool(demo.model), self.state.engine.running
        self.models.select(demo.model or "off")
        self.models.setEnabled(not running)
        self.pull.setEnabled(on)
        self.folder.setEnabled(on)
        self.reset.setEnabled(not running)
        self.status.setText("Plugged in" if on else "Not plugged in")

    def _pick(self, model):
        if model == "off":
            self.state.connect_demo(None)
            return
        self.status.setText("Getting the demo PSP ready. The first time takes a few seconds…")
        self.models.setEnabled(False)
        self.state.connect_demo(model)

    def _set_full(self, on):
        demo.nearly_full = on
        self.state.poll_devices()

    def _queue_samples(self):
        self.files.setEnabled(False)
        self.files.setText("Making samples…")

        def done(paths):
            self.files.setEnabled(True)
            self.files.setText("Queue sample files")
            if paths:
                self.state.queue_files(paths)

        def failed(error):
            done([])
            self.state.toast.emit(f"Could not make the samples: {error}", "bad")
        run_async(demo.sample_files, done, failed)

    def _open_folder(self):
        media_manager.open_system_folder(os.path.join(demo.root, "connected"))

    def _reset(self):
        if confirm(self, "Delete the demo PSP?", "Its sample files and anything you copied to it are deleted. "
                   "Your own files are not touched.", "Delete demo PSP"):
            run_async(demo.reset, lambda _: self.state.poll_devices())
