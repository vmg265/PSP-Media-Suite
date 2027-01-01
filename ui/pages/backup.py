"""Copy the PSP's library to this computer, or from here to a PSP."""

import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QFileDialog, QHBoxLayout, QProgressBar

from core.backup import SECTIONS, make_plan, run_plan
from core.config import format_size
from core.transcoder import Cancelled
from ui.nav import SettingsLinks
from ui.pages.base import Page
from ui.state import run_async
from ui.widgets import Button, Card, ElidedLabel, confirm, label


class BackupPage(Page):
    _progress = Signal(float, int, str)

    def __init__(self, state):
        super().__init__(state, "Backup")
        self._cancel = False
        self.running = False
        self.side.addWidget(SettingsLinks(state, "backup"))
        self.side.addStretch(1)
        col = self.scrolling_column()
        intro = "Keep a copy of your PSP on this computer, or move your library to another PSP. " \
                "Files that are already there are skipped, and nothing is ever deleted."
        col.addWidget(label(intro, "muted", wrap=True))

        where = Card()
        where.body.addWidget(label("Backup folder on this computer", "heading"))
        row = QHBoxLayout()
        self.folder = ElidedLabel(name="muted")
        row.addWidget(self.folder, 1)
        self.choose_button = Button("Choose…", "folder", on_click=self.choose)
        row.addWidget(self.choose_button)
        where.body.addLayout(row)
        col.addWidget(where)

        what = Card(spacing=4)
        what.body.addWidget(label("What to include", "heading"))
        what.body.addSpacing(4)
        self.sections = {}
        for key, (name, _) in SECTIONS.items():
            box = QCheckBox(name)
            box.setChecked(True)
            box.toggled.connect(self.refresh)
            self.sections[key] = box
            what.body.addWidget(box)
        col.addWidget(what)

        buttons = QHBoxLayout()
        self.save_button = Button("Back up to computer", "download", "primary", on_click=lambda: self._check(True))
        self.restore_button = Button("Restore to PSP", "upload", on_click=lambda: self._check(False))
        for b in (self.save_button, self.restore_button):
            b.setMinimumHeight(44)
            buttons.addWidget(b)
        buttons.addStretch(1)
        col.addLayout(buttons)
        self.status_card = Card()
        self.status = ElidedLabel(name="strong")
        self.bar = QProgressBar(textVisible=False, maximum=1000)
        self.bar.setAccessibleName("Backup progress")
        line = QHBoxLayout()
        line.addWidget(self.status, 1)
        self.stop_button = Button("Stop", "square", "link", on_click=self._stop)
        line.addWidget(self.stop_button)
        self.status_card.body.addLayout(line)
        self.status_card.body.addWidget(self.bar)
        self.status_card.hide()
        col.addWidget(self.status_card)
        col.addStretch(1)

        self._progress.connect(self._show_progress)
        state.device_changed.connect(self.refresh)
        state.queue_changed.connect(self.refresh)
        self.refresh()

    def refresh(self, *_):
        folder = self.state.settings.backup_dir
        self.folder.setText(folder or "No folder chosen yet")
        ready = bool(folder and self.state.device and not self.running and not self.state.engine.running
                     and any(b.isChecked() for b in self.sections.values()))
        self.save_button.setEnabled(ready)
        self.restore_button.setEnabled(ready and os.path.isdir(folder))
        self.choose_button.setEnabled(not self.running)
        why = "" if self.state.device else "Connect your PSP first"
        self.save_button.setToolTip(why)
        self.restore_button.setToolTip(why)

    def choose(self):
        path = QFileDialog.getExistingDirectory(self.window(), "Choose a folder for backups", self.state.settings.backup_dir)
        if path:
            self.state.settings.backup_dir = path
            self.state.save_settings()
            self.refresh()

    def _check(self, saving):
        """Work out what is missing, then ask before copying."""
        psp, computer = self.state.device.path, self.state.settings.backup_dir
        source, target = (psp, computer) if saving else (computer, psp)
        keys = [k for k, box in self.sections.items() if box.isChecked()]
        self._set_running("Comparing files…")
        run_async(lambda: make_plan(source, target, keys), lambda plan: self._offer(plan, saving), self._failed)

    def _offer(self, plan, saving):
        place = "this computer" if saving else "your PSP"
        if not plan.files:
            self._finish(f"Nothing to copy: all {plan.present} files are already on {place}." if plan.present
                         else "There is nothing to copy yet.")
            return
        details = f"{plan.present} are already there." if plan.present else ""
        if plan.changed:
            details += f" {plan.changed} replace an older copy."
        files = f"{len(plan.files)} file{'s' * (len(plan.files) != 1)}"
        if not confirm(self, f"Copy {files} ({format_size(plan.size)}) to {place}?",
                       details.strip() or f"They go to {plan.target}.", "Copy", danger=False):
            self._set_idle()
            return
        self._cancel = False
        run_async(lambda: run_plan(plan, self._progress.emit, lambda: self._cancel),
                  lambda n: self._finish(f"Done. {files} copied to {place}."), self._failed)

    def _set_running(self, text):
        self.running = True
        self.status_card.show()
        self.status.setText(text)
        self.bar.setMaximum(0)
        self.bar.show()
        self.stop_button.hide()
        self.refresh()

    def _show_progress(self, fraction, number, name):
        if self.running:
            self.stop_button.show()
            self.bar.setMaximum(1000)
            self.bar.setValue(round(fraction * 1000))
            self.status.setText(f"{round(fraction * 100)}%  {name}")

    def _stop(self):
        self._cancel = True

    def _finish(self, text):
        self.running = False
        self.bar.hide()
        self.stop_button.hide()
        self.status.setText(text)
        self.state.log(f"Backup: {text}")
        self.state.refresh()
        self.state.poll_devices()
        self.refresh()

    def _failed(self, error):
        self._finish("Stopped. Run it again to copy the rest." if isinstance(error, Cancelled) else f"Stopped: {error}")

    def _set_idle(self):
        self.running = False
        self.status_card.hide()
        self.refresh()
