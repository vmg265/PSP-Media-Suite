from PySide6.QtCore import Qt
from PySide6.QtWidgets import QScrollArea, QWidget

from ui.scale import HBox, VBox, sized
from ui.theme import px, theme
from ui.widgets import BigTitle, label


class Page(QWidget):
    """A page: its name in large letters on the left, its contents on the right.

    Pages put their controls in self.side, which ends in a stretch, and their contents in self.body.
    `limit` keeps rows from growing so wide that their buttons end up far from their names.
    """

    def __init__(self, state, title, about="", limit=None):
        super().__init__()
        self.state = state
        self.setObjectName("page")
        row = HBox(self)
        row.setContentsMargins(40, 20, 40, 24)
        row.setSpacing(48)
        self._side = QWidget(objectName="side")
        self.side = VBox(self._side)
        self.side.setContentsMargins(0, 0, 0, 0)
        self.side.setSpacing(10)
        self.title = BigTitle(title)
        self.about = label(about, "lead", wrap=True)
        self.side.addWidget(self.title)
        self.side.addWidget(self.about)
        row.addWidget(self._side)
        holder = QWidget(objectName="side")
        self.body = VBox(holder)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(14)
        row.addWidget(holder, 1000)
        if limit:
            sized(holder, max_width=limit)
            row.addStretch(1)
        theme.changed.connect(self._fit_side)

    def shown(self):
        """Called each time the page comes into view."""
        self.setFocus()  # not on the first button, which would look marked

    def _fit_side(self):
        self._side.setFixedWidth(max(264, min(px(380), round(self.width() * 0.27))))
        self.title.set_limit(px(150) if self.height() > px(560) else px(116))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_side()

    def scrolling_column(self):
        """A place for cards that scrolls. Where there is room they stand in two columns."""
        scroll = QScrollArea(widgetResizable=True)
        cards = Columns()
        scroll.setWidget(cards)
        self.body.addWidget(scroll, 1)
        return cards


class Columns(QWidget):
    """Cards below each other, or in two columns when the window is wide enough."""
    WIDE, CARD = 1000, 720

    def __init__(self):
        super().__init__()
        self._items, self._count = [], 0
        row = HBox(self)
        row.setContentsMargins(0, 4, 14, 12)
        row.setSpacing(20)
        self._columns = []
        for _ in range(2):
            holder = sized(QWidget(), max_width=self.CARD)
            col = VBox(holder)
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(14)
            col.addStretch(1)
            self._columns.append((holder, col))
            row.addWidget(holder, 1000)
        row.addStretch(1)
        theme.changed.connect(self._arrange)

    def addWidget(self, widget, new_column=False):
        """`new_column` marks the first card of the second column."""
        self._items.append((widget, new_column))
        self._count = 0
        self._arrange()

    def addLayout(self, layout):
        holder = QWidget()
        holder.setLayout(layout)
        self.addWidget(holder)

    def _arrange(self):
        count = 2 if self.width() >= px(self.WIDE) else 1
        if count == self._count:
            return
        self._count = count
        at = 0
        places = [0, 0]
        for widget, new_column in self._items:
            at = 1 if count == 2 and (at or new_column) else 0
            # Changing its column would show a card that the page has hidden.
            hidden = widget.isHidden() and widget.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide)
            self._columns[at][1].insertWidget(places[at], widget)
            widget.setVisible(not hidden)
            places[at] += 1
        self._columns[1][0].setVisible(count == 2)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._arrange()
