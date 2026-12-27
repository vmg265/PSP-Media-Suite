"""Small building blocks shared by every page."""

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from ui import icons
from ui.theme import ink_on, theme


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


def draw_placeholder(painter, rect, icon_name, radius=6, size=24, ground=None, ink=None):
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(ground or theme.raised))
    painter.drawRoundedRect(QRectF(rect), radius, radius)
    pix = icons.pixmap(icon_name, ink or theme.muted, size)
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
    """A button whose icon follows the theme. style: "" | primary | danger | quiet | icononly | chip

    `color` fixes the icon's colour, for buttons that always sit on a dark ground.
    """

    def __init__(self, text="", icon=None, style="", tip="", on_click=None, checkable=False, color=None):
        super().__init__()
        self._icon = icon
        self._color = color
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

    def set_icon(self, name):
        self._icon = name
        self.refresh_icon()

    def refresh_icon(self):
        if not self._icon:
            return
        color = {"primary": theme.on_accent, "danger": ink_on(theme.bad)}.get(self.objectName(), theme.text)
        if self._color:
            color = self._color if self._color.startswith("#") else getattr(theme, self._color)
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
        self.setPixmap(icons.pixmap(self._name, self._color if self._color.startswith("#") else getattr(theme, self._color), self._size))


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

    def __init__(self, icon, width, height, on_dock=False):
        super().__init__()
        self.icon, self.image, self.on_dock = icon, None, on_dock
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
            colors = (theme.dock_raised, theme.dock_muted) if self.on_dock else (None, None)
            draw_placeholder(p, self.rect(), self.icon, 5, min(20, self.height() - 12), *colors)


def paint_wave(painter, w, h, phase=0.6, level=0.62, strength=1.0):
    """The PSP menu's ribbons over the month's colour. `level` is their height in the picture."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    bright, middle, deep = theme.wave
    ground = QLinearGradient(0, 0, w, h)
    ground.setColorAt(0, QColor(bright))
    ground.setColorAt(0.5, QColor(middle))
    ground.setColorAt(1, QColor(deep))
    painter.fillRect(QRectF(0, 0, w, h), ground)
    painter.setPen(Qt.PenStyle.NoPen)
    reach = min(h, w * 0.6)
    for n in range(4):
        top, bottom = [], []
        for x in range(0, int(w) + 13, 12):
            t = x / max(1, w)
            y = h * level + reach * (0.055 * n + 0.13 * math.sin(t * 4.4 + phase + n * 0.8))
            top.append(QPointF(x, y))
            bottom.append(QPointF(x, y + reach * (0.045 + 0.08 * math.sin(t * 3.0 - phase * 0.7 + n * 1.5))))
        ribbon = QPainterPath(top[0])
        for point in top[1:] + bottom[::-1]:
            ribbon.lineTo(point)
        shine = QLinearGradient(0, 0, w, 0)
        shine.setColorAt(0, QColor(255, 255, 255, 0))
        shine.setColorAt(0.35 + 0.12 * n, QColor(255, 255, 255, round((44 - 8 * n) * strength)))
        shine.setColorAt(1, QColor(255, 255, 255, 6))
        painter.setBrush(shine)
        painter.drawPath(ribbon)


class Backdrop(QWidget):
    """Paints the window's background: the wave everywhere, or only behind the top bar."""

    def __init__(self, header):
        super().__init__()
        self._header = header
        self._picture = None
        theme.changed.connect(self._repaint)

    def _repaint(self):
        self._picture = None
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._picture = None

    def paintEvent(self, event):
        if self._picture is None:  # drawn once per size, so scrolling over it stays cheap
            ratio = self.devicePixelRatioF()
            everywhere = theme.name == "wave"
            self._picture = QPixmap(self.size() * ratio)
            self._picture.setDevicePixelRatio(ratio)
            self._picture.fill(QColor(theme.bg))
            p = QPainter(self._picture)
            paint_wave(p, self.width(), self.height() if everywhere else self._header,
                       level=0.6 if everywhere else 0.5, strength=0.8 if everywhere else 1.0)
            p.end()
        QPainter(self).drawPixmap(0, 0, self._picture)


class Wave(QWidget):
    """A rounded piece of wave that is still, and moves only while something is being copied."""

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
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 12, 12)
        p.setClipPath(clip)
        p.translate(0, -self.height() * 0.25)
        paint_wave(p, self.width(), self.height() * 1.5, self._phase, 0.5, 1.7)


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
        # Above the dock and the library's selection bar, which should stay usable.
        area = self.parentWidget().rect()
        self.move((area.width() - self.width()) // 2, area.height() - self.height() - 176)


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
