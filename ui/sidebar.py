"""Left column: the connected PSP, then where to go."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QActionGroup, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel, QMenu, QProgressBar, QVBoxLayout, QWidget,
)

from core.config import format_size, get_resource_path
from core.device import eject_device
from ui.state import run_async
from ui.widgets import Button, ElidedLabel, Wave, label

PAGES = [
    ("discover", "Find music & videos", "search"),
    (None, "On your PSP", None),
    ("audio", "Music", "music"),
    ("video", "Videos", "film"),
    ("photo", "Photos", "image"),
    ("playlists", "Playlists", "list-music"),
    (None, "Tools", None),
    ("backup", "Backup", "archive"),
    ("wireless", "Wireless", "wifi"),
]

ON_WAVE = "color: #ffffff; background: transparent;"
ON_WAVE_SOFT = "color: rgba(255,255,255,0.82); background: transparent; font-size: 12px;"


class DeviceCard(QWidget):
    """The connected PSP: its name, how full it is, and switching or ejecting."""

    def __init__(self, state):
        super().__init__()
        self.state = state
        self.setFixedHeight(128)
        self.wave = Wave(self)
        col = QVBoxLayout(self)
        col.setContentsMargins(14, 11, 8, 13)
        col.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(0)
        self.name = ElidedLabel()
        self.name.setStyleSheet(ON_WAVE + "font-size: 16px; font-weight: 700;")
        top.addWidget(self.name, 1)
        self.eject = self._button("log-out", "Eject safely", self._eject)
        self.switch = self._button("chevron-down", "Choose a PSP or folder", self._menu)
        top.addWidget(self.eject)
        top.addWidget(self.switch)
        col.addLayout(top)
        self.detail = label(wrap=True)
        self.detail.setStyleSheet(ON_WAVE_SOFT)
        col.addWidget(self.detail)
        col.addStretch(1)
        self.space = QProgressBar(textVisible=False, maximum=1000)
        self.space.setAccessibleName("Storage used")
        self.space.setStyleSheet("QProgressBar { background: rgba(0,0,0,0.35); margin-right: 6px; }"
                                 "QProgressBar::chunk { background: #ffffff; border-radius: 3px; }")
        col.addWidget(self.space)
        state.devices_changed.connect(self.refresh)
        state.device_changed.connect(self.refresh)
        state.queue_changed.connect(self.refresh)
        self.refresh()

    def _button(self, icon, tip, action):
        b = Button(icon=icon, style="icononly", tip=tip, on_click=action)
        b.refresh_icon = lambda: None  # always white: it sits on the wave, not on the theme
        from ui import icons
        b.setIcon(icons.icon(icon, "#ffffff", 18, disabled="#8892a3"))
        b.setStyleSheet("QPushButton:hover { background: rgba(255,255,255,0.18); }"
                        "QPushButton:focus { border-color: #ffffff; }")
        return b

    def resizeEvent(self, event):
        self.wave.setGeometry(self.rect())
        self.wave.lower()

    def refresh(self):
        device, running = self.state.device, self.state.engine.running
        self.wave.set_active(running)
        self.eject.setVisible(bool(device) and not device.custom)
        self.eject.setEnabled(not running)
        self.switch.setEnabled(not running)
        self.space.setVisible(bool(device and device.total))
        if not device:
            self.name.setText("No PSP connected")
            self.detail.setText("Plug it in and choose Settings → USB Connection on the PSP.")
            return
        self.name.setText(device.label)
        if device.total:
            self.detail.setText(f"{format_size(device.free)} free of {format_size(device.total)}")
            self.space.setValue(round(1000 * device.used / device.total))
        else:
            self.detail.setText("Connected")

    def _menu(self):
        menu = QMenu(self)
        group = QActionGroup(menu)
        for d in self.state.devices:
            action = menu.addAction(f"{d.label}   {format_size(d.free)} free")
            action.setCheckable(True)
            action.setChecked(d == self.state.device)
            action.triggered.connect(lambda _=False, p=d.path: self.state.select_device(p))
            group.addAction(action)
        if self.state.devices:
            menu.addSeparator()
        menu.addAction("Choose a folder…").triggered.connect(self.choose_folder)
        if self.state.device and self.state.device.custom:
            path = self.state.device.path
            menu.addAction("Forget this folder").triggered.connect(lambda: self.state.forget_folder(path))
        menu.exec(self.switch.mapToGlobal(self.switch.rect().bottomLeft()))

    def choose_folder(self):
        path = QFileDialog.getExistingDirectory(self.window(), "Choose the PSP's memory card or a folder")
        if path:
            self.state.add_folder(path)

    def _eject(self):
        device = self.state.device
        self.eject.setEnabled(False)

        def done(_):
            self.state.toast.emit("Safe to unplug your PSP", "good")
            self.state.poll_devices()

        def failed(error):
            self.eject.setEnabled(True)
            self.state.toast.emit(f"Could not eject: {error}", "bad")
        run_async(lambda: eject_device(device.path), done, failed)


class Sidebar(QFrame):
    navigated = Signal(str)

    def __init__(self, state):
        super().__init__()
        self.state = state
        self.setObjectName("sidebar")
        self.setFixedWidth(244)
        col = QVBoxLayout(self)
        col.setContentsMargins(12, 14, 12, 12)
        col.setSpacing(2)

        brand = QHBoxLayout()
        brand.setContentsMargins(4, 0, 0, 0)
        logo = QLabel()
        pix = QPixmap(get_resource_path("Icon.png")).scaled(
            52, 52, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        pix.setDevicePixelRatio(2)
        logo.setPixmap(pix)
        brand.addWidget(logo)
        brand.addSpacing(4)
        brand.addWidget(label("PSP Media Suite", "heading"), 1)
        col.addLayout(brand)
        col.addSpacing(12)
        self.card = DeviceCard(state)
        col.addWidget(self.card)
        col.addSpacing(12)

        self._group = QButtonGroup(self)
        self._buttons = {}
        for key, text, icon in PAGES:
            if key is None:
                section = label(text, "small")
                section.setContentsMargins(12, 12, 0, 4)
                col.addWidget(section)
            else:
                self._add(col, key, text, icon)
        col.addStretch(1)
        self._add(col, "settings", "Settings", "settings")

    def _add(self, col, key, text, icon):
        b = Button(text, icon, "nav", checkable=True, on_click=lambda: self.navigated.emit(key))
        self._group.addButton(b)
        self._buttons[key] = b
        col.addWidget(b)

    def select(self, key):
        self._buttons[key].setChecked(True)
