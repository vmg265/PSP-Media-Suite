"""The grid and list of media on the PSP, with covers and tags loaded as they are needed."""

from PySide6.QtCore import QAbstractListModel, QModelIndex, QRect, QRectF, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractItemView, QListView, QStyle, QStyledItemDelegate

from core.config import format_size, format_time
from core.media_manager import load_cover, read_tags
from ui.state import run_async
from ui.theme import font, theme
from ui.widgets import draw_cover, draw_placeholder, to_qimage

KIND_ICONS = {"audio": "music", "video": "film", "photo": "image"}
SHAPES = {"audio": 1.0, "video": 0.75, "photo": 0.75}  # height / width of a tile's picture
COVER_PIXELS = 360
MAX_COVERS = 600

MEDIA = Qt.ItemDataRole.UserRole + 1


class MediaCache:
    """Covers and tags by file and modification time, so an edited file is read again."""

    def __init__(self):
        self.covers, self.tags = {}, {}
        self._waiting = set()
        # USB 2 and card readers get slower, not faster, with many readers at once.
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(2)

    @staticmethod
    def key(media):
        return media.path, media.mtime

    def cover(self, media, ready):
        """The cover, None when there is none, or False while it is loading."""
        key = self.key(media)
        if key in self.covers:
            return self.covers[key]

        def load():
            image = load_cover(media.path, media.kind)
            return to_qimage(image, COVER_PIXELS) if image else None

        def store(image):
            if len(self.covers) >= MAX_COVERS:
                for old in list(self.covers)[:MAX_COVERS // 4]:
                    del self.covers[old]
            self.covers[key] = image
        self._load(("cover", *key), load, store, ready)
        return False

    def tag(self, media, ready):
        key = self.key(media)
        if key in self.tags:
            return self.tags[key]
        self._load(("tags", *key), lambda: read_tags(media.path), lambda t: self.tags.__setitem__(key, t), ready)
        return {}

    def _load(self, job, fn, store, ready):
        if job in self._waiting:
            return
        self._waiting.add(job)

        def done(value):
            self._waiting.discard(job)
            store(value)
            ready()
        run_async(fn, done, pool=self.pool)

    def forget(self, path):
        for store in (self.covers, self.tags):
            for key in [k for k in store if k[0] == path]:
                del store[key]


cache = MediaCache()


class MediaModel(QAbstractListModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.files = []

    def set_files(self, files):
        self.beginResetModel()
        self.files = files
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.files)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        media = self.files[index.row()]
        if role == MEDIA:
            return media
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            return media.stem
        if role == Qt.ItemDataRole.ToolTipRole:
            where = f"\nIn {media.folder}" if media.folder else ""
            return f"{media.name}\n{format_size(media.size)}{where}"
        return None


class MediaDelegate(QStyledItemDelegate):
    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def sizeHint(self, option, index):
        return self.view.cell_size()

    def _ready(self):
        self.view.viewport().update()

    def _texts(self, media):
        tags = cache.tag(media, self._ready) if media.kind == "audio" else {}
        return media.stem, tags.get("artist") or "", format_time(tags.get("duration")), format_size(media.size)

    def paint(self, painter, option, index):
        media = index.data(MEDIA)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        focused = bool(option.state & QStyle.StateFlag.State_HasFocus) and self.view.keyboard and self.view.hasFocus()
        painter.save()
        painter.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        box = QRectF(option.rect).adjusted(3, 2, -3, -2)
        if self.view.grid:
            self._paint_tile(painter, box.toRect(), media, selected, hovered, focused)
        else:
            if selected or hovered or focused:
                painter.setPen(QPen(QColor(theme.focus), 1.6) if focused else Qt.PenStyle.NoPen)
                painter.setBrush(QColor(theme.accent_soft if selected else theme.raised))
                painter.drawRoundedRect(box, 9, 9)
            self._paint_row(painter, box.toRect(), media)
        painter.restore()

    def _picture(self, painter, rect, media, radius, size):
        image = cache.cover(media, self._ready)
        if image:
            draw_cover(painter, rect, image, radius)
        else:
            draw_placeholder(painter, rect, KIND_ICONS[media.kind], radius, size)

    @staticmethod
    def _text(painter, rect, text, size=14, color=None, weight=500, align=Qt.AlignmentFlag.AlignLeft):
        painter.setFont(font(size, weight))
        painter.setPen(QColor(color or theme.text))
        shown = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, rect.width())
        painter.drawText(rect, align | Qt.AlignmentFlag.AlignVCenter, shown)

    def _paint_tile(self, painter, box, media, selected, hovered, focused):
        name, artist, length, size = self._texts(media)
        inner = box.adjusted(8, 8, -8, -8)
        picture = QRect(inner.left(), inner.top(), inner.width(), round(inner.width() * SHAPES[media.kind]))
        self._picture(painter, picture, media, 5, 34)
        if selected or hovered or focused:  # a frame around the cover, like a sleeve pulled from the shelf
            painter.setBrush(Qt.BrushStyle.NoBrush)
            color = theme.accent if selected else theme.focus if focused else theme.muted
            painter.setPen(QPen(QColor(color), 4 if selected else 2))
            painter.drawRoundedRect(QRectF(picture).adjusted(-4, -4, 4, 4), 8, 8)
            if selected and focused:  # yellow alone is too faint on white
                painter.setPen(QPen(QColor(theme.focus), 1.2))
                painter.drawRoundedRect(QRectF(picture).adjusted(-6.5, -6.5, 6.5, 6.5), 10, 10)
        line = QRect(inner.left(), picture.bottom() + 10, inner.width(), 21)
        self._text(painter, line, name, 15, weight=700)
        self._text(painter, line.translated(0, 20), artist or size, 13, theme.muted)

    def _paint_row(self, painter, box, media):
        name, artist, length, size = self._texts(media)
        h = box.height() - 10
        w = h if media.kind == "audio" else round(h * 4 / 3)
        picture = QRect(box.left() + 8, box.top() + 5, w, h)
        self._picture(painter, picture, media, 5, 18)
        right = box.right() - 12
        size_rect = QRect(right - 74, box.top(), 74, box.height())
        self._text(painter, size_rect, size, 13, theme.muted, align=Qt.AlignmentFlag.AlignRight)
        length_rect = size_rect.translated(-70, 0)
        self._text(painter, length_rect, length, 13, theme.muted, align=Qt.AlignmentFlag.AlignRight)
        left = picture.right() + 13
        width = length_rect.left() - left
        if media.kind == "audio" and width > 360:
            self._text(painter, QRect(left, box.top(), int(width * 0.6) - 16, box.height()), name, 14, weight=600)
            self._text(painter, QRect(left + int(width * 0.6), box.top(), int(width * 0.4), box.height()), artist, 13, theme.muted)
        else:
            self._text(painter, QRect(left, box.top(), width, box.height()), name, 14, weight=600)


class MediaView(QListView):
    activated_media = Signal(object)

    def __init__(self, kind, grid=True):
        super().__init__()
        self.kind, self.grid = kind, grid
        self.keyboard = False  # the focus ring only helps while someone uses the keys
        self.media_model = MediaModel(self)
        self.setModel(self.media_model)
        self.setItemDelegate(MediaDelegate(self))
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.verticalScrollBar().setSingleStep(28)
        self.doubleClicked.connect(lambda i: self.activated_media.emit(i.data(MEDIA)))
        theme.changed.connect(self.viewport().update)
        self.set_grid(grid)

    def set_grid(self, grid):
        self.grid = grid
        self.setViewMode(QListView.ViewMode.IconMode if grid else QListView.ViewMode.ListMode)
        self.setMovement(QListView.Movement.Static)  # IconMode switches dragging back on
        self.setWrapping(grid)
        self._relayout()

    def cell_size(self):
        width = max(200, self.viewport().width())
        if not self.grid:
            return QSize(width, 52)
        columns = max(2, (width - 2) // (196 if self.kind == "audio" else 230))
        cell = (width - 2) // columns
        return QSize(cell, round((cell - 22) * SHAPES[self.kind]) + 74)

    def _relayout(self):
        self.setGridSize(self.cell_size())
        self.scheduleDelayedItemsLayout()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._relayout()

    def _use_keyboard(self, on):
        if on != self.keyboard:
            self.keyboard = on
            self.viewport().update()

    def keyPressEvent(self, event):
        self._use_keyboard(True)
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        self._use_keyboard(False)
        super().mousePressEvent(event)

    def focusInEvent(self, event):
        if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
            self._use_keyboard(True)
        super().focusInEvent(event)

    def selected_media(self):
        return [i.data(MEDIA) for i in sorted(self.selectedIndexes(), key=lambda i: i.row())]
