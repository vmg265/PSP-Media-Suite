"""The row of icons along the top, after the PSP's own menu."""

import time

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QHBoxLayout, QMenu, QWidget

from core.config import get_resource_path
from ui import icons
from ui.theme import font, theme

HEIGHT = 88
PAGES = [
    ("discover", "Find", "search"),
    ("audio", "Music", "music"),
    ("video", "Videos", "film"),
    ("photo", "Photos", "image"),
    ("playlists", "Playlists", "list-music"),
]
# Pages that are not part of everyday copying share one button.
MORE = [
    ("backup", "Backup", "archive"),
    ("wireless", "Wireless", "wifi"),
    ("settings", "Settings", "settings"),
    ("developer", "Developer", "flask-conical"),
]


class CrossItem(QAbstractButton):
    """An icon that grows when it is chosen."""

    def __init__(self, text, icon):
        super().__init__()
        self.setText(text)
        self._icon = icon
        self._grown = 0.0
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self._grow = QVariantAnimation(self, duration=160)
        self._grow.valueChanged.connect(self._step)
        self.toggled.connect(self._toggled)

    def sizeHint(self):
        return QSize(86, HEIGHT)

    def minimumSizeHint(self):
        return QSize(70, HEIGHT)

    def _toggled(self, on):
        self._grow.stop()
        self._grow.setStartValue(self._grown)
        self._grow.setEndValue(1.0 if on else 0.0)
        self._grow.start()

    def _step(self, value):
        self._grown = value
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        g, w = self._grown, self.width()
        p.setOpacity(1.0 if self.underMouse() else 0.8 + 0.2 * g)
        size = 24 + 8 * g
        # Drawn from the large icon and scaled, so it stays sharp while it grows.
        p.drawPixmap(QRectF((w - size) / 2, 32 - size / 2, size, size),
                     icons.pixmap(self._icon, "#ffffff", 42, stroke=1.6), QRectF(0, 0, 84, 84))
        p.setPen(QColor("#ffffff"))
        p.setFont(font(15 if self.isChecked() else 13, 700 if self.isChecked() else 500))
        p.drawText(QRectF(0, 52, w, 20), Qt.AlignmentFlag.AlignCenter, self.text())
        if g:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.accent))
            p.drawRoundedRect(QRectF(w / 2 - 13 * g, 76, 26 * g, 3), 1.5, 1.5)
        if self.hasFocus():
            p.setPen(QPen(QColor(255, 255, 255, 200), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(3, 6, w - 6, HEIGHT - 8), 12, 12)


class Logo(QAbstractButton):
    """The app icon. Seven clicks in a row unlock developer mode."""
    unlocked = Signal()
    counting = Signal(int)

    def __init__(self):
        super().__init__()
        self.setFixedSize(36, 36)
        self.setAccessibleName("PSP Media Suite")
        self.setToolTip("PSP Media Suite")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._picture = QPixmap(get_resource_path("Icon.png")).scaled(
            96, 96, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self._clicks, self._last = 0, 0.0
        self.clicked.connect(self._count)

    def _count(self):
        now = time.monotonic()
        self._clicks = self._clicks + 1 if now - self._last < 1.5 else 1
        self._last = now
        if self._clicks == 7:
            self._clicks = 0
            self.unlocked.emit()
        elif self._clicks >= 4:
            self.counting.emit(7 - self._clicks)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        inset = 2 if self.isDown() else 0
        p.drawPixmap(self.rect().adjusted(inset, inset, -inset, -inset), self._picture)


class Crossbar(QWidget):
    navigated = Signal(str)

    def __init__(self, state):
        super().__init__()
        self.setFixedHeight(HEIGHT)
        row = QHBoxLayout(self)
        row.setContentsMargins(34, 0, 20, 0)
        row.setSpacing(0)
        self.logo = Logo()
        row.addWidget(self.logo)
        row.addSpacing(18)
        self._group = QButtonGroup(self)
        self.items = {}
        for key, text, icon in PAGES:
            b = CrossItem(text, icon)
            b.clicked.connect(lambda _=False, k=key: self.navigated.emit(k))
            self._group.addButton(b)
            self.items[key] = b
            row.addWidget(b)
        row.addStretch(1)
        self.more = CrossItem("More", "ellipsis")
        self.more.clicked.connect(self._open_more)
        self._group.addButton(self.more)
        row.addWidget(self.more)
        self.state = state
        self._current = PAGES[0][0]

    def more_menu(self):
        menu = QMenu(self)
        for key, text, icon in MORE:
            if key != "developer" or self.state.settings.developer:
                action = menu.addAction(icons.icon(icon, theme.text, 18), text)
                action.triggered.connect(lambda _=False, k=key: self.navigated.emit(k))
        return menu

    def _open_more(self):
        menu = self.more_menu()
        corner = self.more.mapToGlobal(self.more.rect().bottomRight())
        menu.exec(corner - QPoint(menu.sizeHint().width(), 0))
        self.select(self._current)  # closing the menu without a choice leaves the page as it was

    def select(self, key):
        self._current = key
        self.items.get(key, self.more).setChecked(True)
