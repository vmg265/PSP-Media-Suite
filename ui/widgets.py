"""Small building blocks shared by every page."""

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from ui import icons
from ui.theme import theme


SEPARATOR = "  \u2022  "


def to_qimage(pil_image, max_size=None):
    if max_size:
        pil_image = pil_image.copy()
        pil_image.thumbnail((max_size, max_size))
    rgba = pil_image.convert("RGBA")
    return QImage(rgba.tobytes(), rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888).copy()


def draw_cover(painter, rect, image, radius=6):
    """Paint an image so it fills the rounded rect, cropping what sticks out."""
    rect = QRectF(rect)
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    painter.save()
    painter.setClipPath(path)
    scale = max(rect.width() / image.width(), rect.height() / image.height())
    w, h = rect.width() / scale, rect.height() / scale
    source = QRectF((image.width() - w) / 2, (image.height() - h) / 2, w, h)
    painter.drawImage(rect, image, source)
    painter.restore()


def draw_placeholder(painter, rect, icon_name, radius=6, size=24):
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(theme.raised))
    painter.drawRoundedRect(QRectF(rect), radius, radius)
    pix = icons.pixmap(icon_name, theme.muted, size)
    painter.drawPixmap(QPointF(rect.center().x() - size / 2, rect.center().y() - size / 2), pix)


def label(text="", name="", wrap=False, selectable=False):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)  # titles come from the internet
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    if selectable:
        w.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return w


class ElidedLabel(QLabel):
    """One line of text that ends in … instead of pushing the layout wider."""

    def __init__(self, text="", name=""):
        super().__init__()
        self._full = ""
        if name:
            self.setObjectName(name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text):
        self._full = text
        self._elide()

    def full_text(self):
        return self._full

    def _elide(self):
        shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, max(20, self.width()))
        super().setText(shown)
        self.setToolTip(self._full if shown != self._full else "")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._elide()


class Button(QPushButton):
    """A button whose icon follows the theme. style: "" | primary | danger | quiet | icononly | nav | chip"""

    def __init__(self, text="", icon=None, style="", tip="", on_click=None, checkable=False):
        super().__init__()
        self._icon = icon
        self._color = None
        if style:
            self.setObjectName(style)
        if tip:
            self.setToolTip(tip)
            if not text:
                self.setAccessibleName(tip)
        self.setCheckable(checkable)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setText(text)
        if on_click:
            self.clicked.connect(lambda: on_click())
        theme.changed.connect(self.refresh_icon)
        self.refresh_icon()

    def setText(self, text):
        super().setText(text.replace("&", "&&"))  # a single & would underline the next letter
        # With text beside it the icon gets some empty space on its right as a gap.
        self.setIconSize(QSize(23 if text else 18, 18))

    def set_icon(self, name, color=None):
        self._icon, self._color = name, color
        self.refresh_icon()

    def refresh_icon(self):
        if not self._icon:
            return
        color = {"primary": theme.on_accent, "danger": theme.side}.get(self.objectName(), theme.text)
        if self._color:
            color = getattr(theme, self._color)
        self.setIcon(icons.icon(self._icon, color, 18, disabled=theme.muted, gap=5 if self.text() else 0))


class IconLabel(QLabel):
    def __init__(self, name, color="muted", size=18):
        super().__init__()
        self._name, self._color, self._size = name, color, size
        self.setFixedSize(size, size)
        theme.changed.connect(self.refresh_icon)
        self.refresh_icon()

    def set_icon(self, name, color=None):
        self._name, self._color = name, color or self._color
        self.refresh_icon()

    def refresh_icon(self):
        self.setPixmap(icons.pixmap(self._name, getattr(theme, self._color), self._size))


class Segments(QFrame):
    """A small row of choices where exactly one is on."""
    picked = Signal(str)

    def __init__(self, options, current=None):
        super().__init__()
        self.setObjectName("segments")
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self._group = QButtonGroup(self)
        self._buttons = {}
        for key, text in options:
            b = QPushButton(text, objectName="segment", checkable=True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self.picked.emit(k))
            self._group.addButton(b)
            self._buttons[key] = b
            row.addWidget(b)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.select(current or options[0][0])

    def select(self, key):
        if key in self._buttons:
            self._buttons[key].setChecked(True)

    def current(self):
        return next(k for k, b in self._buttons.items() if b.isChecked())


class Card(QFrame):
    def __init__(self, spacing=10, margins=(18, 16, 18, 16)):
        super().__init__()
        self.setObjectName("card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(*margins)
        self.body.setSpacing(spacing)


class EmptyState(QWidget):
    """What a page shows when there is nothing in it yet, and what to do about it."""

    def __init__(self, icon, title, text, *buttons):
        super().__init__()
        col = QVBoxLayout(self)
        col.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col.setSpacing(8)
        self.icon = IconLabel(icon, "muted", 40)
        col.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignHCenter)
        col.addSpacing(6)
        self.title = label(title, "heading")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col.addWidget(self.title)
        self.text = label(text, "muted", wrap=True)
        self.text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text.setFixedWidth(400)
        col.addWidget(self.text, 0, Qt.AlignmentFlag.AlignHCenter)
        if buttons:
            row = QHBoxLayout()
            row.setAlignment(Qt.AlignmentFlag.AlignCenter)
            for b in buttons:
                row.addWidget(b)
            col.addSpacing(10)
            col.addLayout(row)

    def set(self, icon, title, text):
        self.icon.set_icon(icon)
        self.title.setText(title)
        self.text.setText(text)


class Thumb(QWidget):
    """A small picture with an icon until it has loaded."""

    def __init__(self, icon, width, height):
        super().__init__()
        self.icon, self.image = icon, None
        self.setFixedSize(width, height)

    def set_image(self, image):
        self.image = image
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if self.image:
            draw_cover(p, self.rect(), self.image, 5)
        else:
            draw_placeholder(p, self.rect(), self.icon, 5, min(20, self.height() - 12))


class Wave(QWidget):
    """The XMB's ribbon. It is still, and moves only while something is being copied."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._phase = 0.6
        self._timer = QTimer(self, interval=40)
        self._timer.timeout.connect(self._tick)
        theme.changed.connect(self.update)

    def set_active(self, active):
        self._timer.start() if active else self._timer.stop()

    def _tick(self):
        self._phase += 0.035
        if self.isVisible():
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, w, h), 10, 10)
        p.setClipPath(clip)
        base = QColor(theme.accent)
        hue, sat = max(0, base.hslHue()), base.hslSaturation()
        ground = QLinearGradient(0, 0, w, h)
        ground.setColorAt(0, QColor.fromHsl(hue, min(sat, 170), 74))
        ground.setColorAt(1, QColor.fromHsl(hue, min(sat, 190), 38))
        p.fillRect(self.rect(), ground)
        p.setPen(Qt.PenStyle.NoPen)
        for n in range(3):
            ribbon = QPainterPath()
            top, bottom = [], []
            for x in range(0, w + 9, 8):
                t = x / max(1, w)
                y = h * (0.56 + 0.1 * n) + math.sin(t * 4.2 + self._phase + n * 0.9) * h * 0.17
                thick = h * (0.10 + 0.09 * math.sin(t * 3.1 - self._phase * 0.7 + n * 1.7))
                top.append(QPointF(x, y))
                bottom.append(QPointF(x, y + thick))
            ribbon.moveTo(top[0])
            for point in top[1:] + bottom[::-1]:
                ribbon.lineTo(point)
            shine = QLinearGradient(0, 0, w, 0)
            shine.setColorAt(0, QColor(255, 255, 255, 12))
            shine.setColorAt(0.55 + 0.1 * n, QColor(255, 255, 255, 70 - 14 * n))
            shine.setColorAt(1, QColor(255, 255, 255, 14))
            p.setBrush(shine)
            p.drawPath(ribbon)


class Toast(QFrame):
    """A short message over the bottom of the window that leaves by itself."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("card")
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 10, 16, 10)
        self._icon = IconLabel("info", "muted", 18)
        self._text = label()
        row.addWidget(self._icon)
        row.addWidget(self._text)
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, text, tone=""):
        self._icon.set_icon({"good": "circle-check", "bad": "circle-alert"}.get(tone, "info"), tone or "muted")
        self._text.setText(text)
        self.adjustSize()
        self.place()
        self.show()
        self.raise_()
        self._timer.start(6000 if tone == "bad" else 3200)

    def place(self):
        # High enough to leave the selection bar at the bottom of the library usable.
        area = self.parentWidget().rect()
        self.move((area.width() - self.width()) // 2, area.height() - self.height() - 86)


# ── Dialogs ──

class Dialog(QDialog):
    """A titled dialog with its buttons at the bottom right."""

    def __init__(self, parent, title, width=420):
        super().__init__(parent.window() if parent else None)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 20, 22, 18)
        outer.setSpacing(14)
        self.body = QVBoxLayout()
        self.body.setSpacing(10)
        outer.addLayout(self.body, 1)
        self.buttons = QHBoxLayout()
        self.buttons.addStretch(1)
        outer.addLayout(self.buttons)

    def add_buttons(self, action, style="primary", cancel="Cancel", on_accept=None):
        if cancel:
            self.buttons.addWidget(Button(cancel, on_click=self.reject))
        self.action = Button(action, style=style, on_click=on_accept or self.accept)
        self.action.setDefault(True)
        self.buttons.addWidget(self.action)


def confirm(parent, title, text, action, danger=True):
    d = Dialog(parent, title)
    d.body.addWidget(label(title, "heading", wrap=True))
    d.body.addWidget(label(text, "muted", wrap=True))
    d.add_buttons(action, "danger" if danger else "primary")
    return d.exec() == QDialog.DialogCode.Accepted


def ask_text(parent, title, action, value="", placeholder=""):
    """Returns the trimmed text, or None when cancelled or empty."""
    d = Dialog(parent, title)
    d.body.addWidget(label(title, "heading", wrap=True))
    field = QLineEdit(value, placeholderText=placeholder)
    field.setAccessibleName(title)
    field.selectAll()
    d.body.addWidget(field)
    d.add_buttons(action)
    d.action.setEnabled(bool(value.strip()))
    field.textChanged.connect(lambda t: d.action.setEnabled(bool(t.strip())))
    if d.exec() != QDialog.DialogCode.Accepted:
        return None
    return field.text().strip() or None


def clear_layout(layout):
    while layout.count():
        entry = layout.takeAt(0)
        if entry.widget():
            entry.widget().hide()
            entry.widget().deleteLater()
        elif entry.layout():
            clear_layout(entry.layout())
