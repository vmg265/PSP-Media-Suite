"""Everything grows with the window, so a large screen gets larger text and covers, not more emptiness.

`px` turns a size in the code into the one to use now, and the layouts and `sized` below follow
along when that changes. On a laptop things are drawn at 80% of the sizes in the code; a 2560 x 1440
window comes close to 100%.
"""

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QSpacerItem, QVBoxLayout

from ui.theme import px, theme

LAPTOP = 1320, 820
SMALLEST, LARGEST = 0.8, 1.5
NEEDED = 890, 605  # the least room, at 100%, in which every page fits


def scale_for(width, height, size=1.0):
    """Grows much slower than the window does, so larger windows mostly show more.

    `size` is the user's own preference, followed as far as everything still fits.
    """
    fit = max(1.0, min(width / LAPTOP[0], height / LAPTOP[1]))
    usual = min(LARGEST, round(SMALLEST * fit ** 0.5 * 20) / 20)
    return min(usual * size, width / NEEDED[0], height / NEEDED[1])


class _Scaled:
    """Remembers margins and spacing as written, and applies them at the current scale."""
    _margins = _space = None

    def _start(self):
        self._gaps = []
        theme.changed.connect(self._rescale)

    def setContentsMargins(self, *margins):
        self._margins = margins
        super().setContentsMargins(*map(px, margins))

    def setSpacing(self, space):
        self._space = space
        super().setSpacing(px(space))

    def insertSpacing(self, index, size):
        gap = QSpacerItem(0, 0)
        self._gaps.append((gap, size))
        self._set_gap(gap, size)
        self.insertItem(index, gap)

    def addSpacing(self, size):
        self.insertSpacing(-1, size)

    def _rescale(self):
        if self._margins is not None:
            super().setContentsMargins(*map(px, self._margins))
        if self._space is not None:
            super().setSpacing(px(self._space))
        for gap in self._gaps:
            self._set_gap(*gap)
        self.invalidate()


class HBox(_Scaled, QHBoxLayout):
    def __init__(self, *parent):
        QHBoxLayout.__init__(self, *parent)
        self._start()

    @staticmethod
    def _set_gap(gap, size):
        gap.changeSize(px(size), 0, QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Minimum)


class VBox(_Scaled, QVBoxLayout):
    def __init__(self, *parent):
        QVBoxLayout.__init__(self, *parent)
        self._start()

    @staticmethod
    def _set_gap(gap, size):
        gap.changeSize(0, px(size), QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)


class _Sizer(QObject):
    def __init__(self, widget, sizes):
        super().__init__(widget)
        self._widget, self._sizes = widget, sizes
        theme.changed.connect(self.apply)
        self.apply()

    def apply(self):
        for name, size in self._sizes.items():
            getattr(self._widget, name)(px(size))


def sized(widget, width=None, height=None, min_width=None, max_width=None, min_height=None):
    """Give a widget sizes that follow the scale. Returns the widget."""
    sizes = {"setFixedWidth": width, "setFixedHeight": height, "setMinimumWidth": min_width,
             "setMaximumWidth": max_width, "setMinimumHeight": min_height}
    _Sizer(widget, {k: v for k, v in sizes.items() if v is not None})
    return widget
