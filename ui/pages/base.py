from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from ui.widgets import BigTitle, label


class Page(QWidget):
    """A page: its name in large letters on the left, its contents on the right.

    Pages put their controls in self.side, which ends in a stretch, and their contents in self.body.
    """

    def __init__(self, state, title, about=""):
        super().__init__()
        self.state = state
        self.setObjectName("page")
        row = QHBoxLayout(self)
        row.setContentsMargins(40, 20, 40, 24)
        row.setSpacing(48)
        self._side = QWidget(objectName="side")
        self.side = QVBoxLayout(self._side)
        self.side.setContentsMargins(0, 0, 0, 0)
        self.side.setSpacing(10)
        self.title = BigTitle(title)
        self.about = label(about, "lead", wrap=True)
        self.side.addWidget(self.title)
        self.side.addWidget(self.about)
        row.addWidget(self._side)
        self.body = QVBoxLayout()
        self.body.setSpacing(14)
        row.addLayout(self.body, 1)

    def shown(self):
        """Called each time the page comes into view."""
        self.setFocus()  # not on the first button, which would look marked

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._side.setFixedWidth(max(264, min(380, round(self.width() * 0.27))))
        self.title.set_limit(176 if self.height() > 560 else 116)

    def scrolling_column(self, width=720):
        """A column that scrolls, for pages made of cards."""
        scroll = QScrollArea(widgetResizable=True)
        holder = QWidget()
        col = QVBoxLayout(holder)
        col.setContentsMargins(0, 4, 14, 12)
        col.setSpacing(14)
        holder.setMaximumWidth(width)
        scroll.setWidget(holder)
        self.body.addWidget(scroll, 1)
        return col
