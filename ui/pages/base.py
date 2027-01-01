from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from ui.widgets import label


class Page(QWidget):
    """A page with a row for its controls. Pages use self.header and self.body.

    Only pages behind More need a title; the others are named by the bar above them.
    """

    def __init__(self, state, title=""):
        super().__init__()
        self.state = state
        self.setObjectName("page")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(34, 6, 34, 0)
        self.body.setSpacing(12)
        self.header = QHBoxLayout()
        self.header.setSpacing(8)
        if title:
            self.header.addWidget(label(title, "title"))
        self.body.addLayout(self.header)

    def shown(self):
        """Called each time the page comes into view."""

    def scrolling_column(self, width=680):
        """A centred-width column that scrolls, for pages made of cards."""
        scroll = QScrollArea(widgetResizable=True)
        holder = QWidget()
        col = QVBoxLayout(holder)
        col.setContentsMargins(0, 4, 12, 28)
        col.setSpacing(14)
        holder.setMaximumWidth(width)
        scroll.setWidget(holder)
        self.body.addWidget(scroll, 1)
        return col
