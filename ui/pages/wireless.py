"""The page the PSP opens in its own browser."""

import os

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout

from core.config import get_local_ip
from ui.nav import SettingsLinks
from ui.pages.base import Page
from ui.widgets import Button, Card, label

STEPS = (
    "Connect the PSP to the same Wi-Fi network as this computer.",
    "On the PSP, open Network → Internet Browser.",
    "Press Triangle, choose the address bar, and enter the address above.",
    "Search, pick Music or Video, and save the file in the folder the page names.",
)


class WirelessPage(Page):
    def __init__(self, state):
        super().__init__(state, "Wireless")
        self.side.addWidget(SettingsLinks(state, "wireless"))
        self.side.addStretch(1)
        col = self.scrolling_column()
        col.addWidget(label("Search and download straight from the PSP's web browser, without a cable. "
                            "This computer does the converting, so leave the app open.", "muted", wrap=True))
        card = Card(spacing=12)
        row = QHBoxLayout()
        self.status = label(name="heading", wrap=True)
        row.addWidget(self.status, 1)
        self.toggle = Button(style="primary", on_click=self._toggle)
        self.copy = Button("Copy", on_click=self._copy)
        row.addWidget(self.copy)
        row.addWidget(self.toggle)
        card.body.addLayout(row)
        self.address = label(name="address", selectable=True)
        card.body.addWidget(self.address)
        self.problem = label(name="bad", wrap=True)
        card.body.addWidget(self.problem)
        col.addWidget(card)

        steps = Card()
        steps.body.addWidget(label("On your PSP", "heading"))
        for n, text in enumerate(STEPS, 1):
            steps.body.addWidget(label(f"{n}.  {text}", wrap=True))
        steps.body.addWidget(label("Bookmark the page on the PSP so you only type the address once.", "muted", wrap=True))
        if os.path.exists("/mnt/chromeos"):
            steps.body.addWidget(label(
                "On a Chromebook: turn on port forwarding for this port in the Linux settings, and use the "
                "Chromebook's own Wi-Fi address instead of the one above.", "muted", wrap=True))
        col.addWidget(steps)
        col.addStretch(1)
        self.refresh()

    def refresh(self, problem=""):
        on = self.state.server.running
        self.status.setText("On. Enter this on the PSP:" if on else "Off")
        self.address.setText(f"http://{get_local_ip()}:{self.state.server.port}" if on else "")
        self.address.setVisible(on)
        self.copy.setVisible(on)
        self.toggle.setText("Turn off" if on else "Turn on")
        self.problem.setText(problem)
        self.problem.setVisible(bool(problem))

    def _toggle(self):
        server = self.state.server
        try:
            server.stop() if server.running else server.start()
        except OSError:
            self.refresh(f"Port {server.port} is used by another program. Close it, or pick another port in Settings.")
            return
        self.refresh()

    def _copy(self):
        QGuiApplication.clipboard().setText(self.address.text())
        self.state.toast.emit("Address copied", "good")
