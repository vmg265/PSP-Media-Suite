"""Small building blocks shared by every page."""

import math

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QFrame, QLabel, QLineEdit, QPushButton, QSizePolicy, QWidget,
)

from ui import icons
from ui.scale import HBox, VBox, sized
from ui.theme import font, px, theme


SEPARATOR = "  \u2022  "


def to_qimage(pil_image, max_size=None):
    if max_size:
        pil_image = pil_image.copy()
        pil_image.thumbnail((max_size, max_size))
    rgba = pil_image.convert("RGBA")
    return QImage(rgba.tobytes(), rgba.width, rgba.height, rgba.width * 4, QImage.Format.Format_RGBA8888).copy()


def draw_cover(painter, rect, image, radius=4):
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


def draw_placeholder(painter, rect, icon_name, radius=4, size=24):
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(theme.deep))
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
    """A button whose icon follows the theme. style: "" | primary | danger | white | link | icononly | nav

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
        self.refresh_icon()

    def set_icon(self, name):
        self._icon = name
        self.refresh_icon()

    def refresh_icon(self):
        self.setIconSize(QSize(px(23 if self.text() else 18), px(18)))
        if not self._icon:
            return
        color = {"primary": theme.on_accent, "white": theme.dark}.get(self.objectName(), theme.text)
        if self._color:
            color = self._color if self._color.startswith("#") else getattr(theme, self._color)
        self.setIcon(icons.icon(self._icon, color, px(18), disabled=theme.muted, gap=px(5) if self.text() else 0))


class IconLabel(QLabel):
    def __init__(self, name, color="muted", size=18):
        super().__init__()
        self._name, self._color, self._size = name, color, size
        sized(self, size, size)
        theme.changed.connect(self.refresh_icon)
        self.refresh_icon()

    def set_icon(self, name, color=None):
        self._name, self._color = name, color or self._color
        self.refresh_icon()

    def refresh_icon(self):
        self.setPixmap(icons.pixmap(self._name, self._color if self._color.startswith("#") else getattr(theme, self._color), px(self._size)))


class Segments(QFrame):
    """A small row of choices where exactly one is on."""
    picked = Signal(str)

    def __init__(self, options, current=None):
        super().__init__()
        self.setObjectName("segments")
        row = HBox(self)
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
    def __init__(self, spacing=12, margins=(22, 18, 22, 20)):
        super().__init__()
        self.setObjectName("card")
        self.body = VBox(self)
        self.body.setContentsMargins(*margins)
        self.body.setSpacing(spacing)


class EmptyState(QWidget):
    """What a page shows when there is nothing in it yet, and what to do about it."""

    def __init__(self, title="", text=""):
        super().__init__()
        col = VBox(self)
        col.setContentsMargins(0, 8, 0, 0)
        col.setSpacing(6)
        self.title = label(title, "name", wrap=True)
        self.text = label(text, "lead", wrap=True)
        sized(self.text, max_width=520)
        col.addWidget(self.title)
        col.addWidget(self.text)
        col.addStretch(1)

    def set(self, title, text):
        self.title.setText(title)
        self.text.setText(text)


class Thumb(QWidget):
    """A small picture with an icon until it has loaded."""

    def __init__(self, icon, width, height):
        super().__init__()
        self.icon, self.image = icon, None
        sized(self, width, height)

    def set_image(self, image):
        self.image = image
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        if self.image:
            draw_cover(p, self.rect(), self.image, 4)
        else:
            draw_placeholder(p, self.rect(), self.icon, 4, px(22))


class BigTitle(QLabel):
    """A page's name, as large as its column allows."""

    def __init__(self, text):
        super().__init__(text)
        self._limit = 150
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        theme.changed.connect(self.update)
        self._fit()

    def set_limit(self, pixels):
        self._limit = pixels
        self._fit()

    def setText(self, text):
        super().setText(text)
        self._fit()

    def _fit(self):
        wide = QFontMetricsF(font(100, 700, display=True)).horizontalAdvance(self.text())
        self._size = max(40, min(self._limit, int(100 * self.width() / max(1, wide))))
        # Only as tall as the letters themselves, tails included.
        self._ink = QFontMetricsF(font(self._size, 700, display=True)).tightBoundingRect(self.text())
        self.setFixedHeight(math.ceil(self._ink.height()) + 2)
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._fit()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(font(self._size, 700, display=True))
        p.setPen(QColor(theme.text))
        p.drawText(QPointF(-self._ink.left(), 1 - self._ink.top()), self.text())


class Blocks(QWidget):
    """Progress as a row of flat blocks."""
    COUNT, GAP = 24, 4

    def __init__(self):
        super().__init__()
        self._value = 0.0
        sized(self, height=18)

    def set_value(self, value):
        if round(value * self.COUNT) != round(self._value * self.COUNT):
            self.update()
        self._value = value

    def paintEvent(self, event):
        p = QPainter(self)
        gap = px(self.GAP)
        filled, step = round(self._value * self.COUNT), (self.width() + gap) / self.COUNT
        for n in range(self.COUNT):
            left, right = round(n * step), round((n + 1) * step) - gap
            p.fillRect(left, 0, right - left, self.height(), QColor(theme.accent if n < filled else theme.deep))


class Toast(QFrame):
    """A short message over the bottom of the window that leaves by itself."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("toast")
        row = HBox(self)
        row.setContentsMargins(16, 12, 20, 12)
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
        area = self.parentWidget().rect()
        self.move((area.width() - self.width()) // 2, area.height() - self.height() - px(104))  # just above the dock


# ── Dialogs ──

class Dialog(QDialog):
    """A titled dialog with its buttons at the bottom right."""

    def __init__(self, parent, title, width=420):
        super().__init__(parent.window() if parent else None)
        self.setWindowTitle(title)
        sized(self, min_width=width)
        outer = VBox(self)
        outer.setContentsMargins(22, 20, 22, 18)
        outer.setSpacing(14)
        self.body = VBox()
        self.body.setSpacing(10)
        outer.addLayout(self.body, 1)
        self.buttons = HBox()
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
