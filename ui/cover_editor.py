"""Pick, zoom and position a picture for a song or video."""

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QDialog, QFileDialog, QSlider, QWidget

from core.media_manager import IMPORT_EXTS, load_cover
from ui.state import run_async
from ui.scale import HBox, sized
from ui.theme import px, theme
from ui.widgets import Button, Dialog, label, to_qimage


class CropView(QWidget):
    zoomed = Signal(float)

    def __init__(self, ratio):
        super().__init__()
        sized(self, 500, 340)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Picture position. Arrow keys move it, plus and minus zoom.")
        h = px(280)
        w = h * ratio
        self.frame = QRectF((px(500) - w) / 2, (px(340) - h) / 2, w, h)
        self.source = self.image = None
        self.zoom, self.offset, self._drag = 1.0, QPointF(), None

    def set_picture(self, pil_image):
        self.source = pil_image.convert("RGB")
        self.image = to_qimage(self.source, 1600)
        self.offset = QPointF()
        self.set_zoom(1.0)

    def _scale(self):
        """Screen pixels per picture pixel. Zoom 1 just fills the frame."""
        return self.zoom * max(self.frame.width() / self.source.width, self.frame.height() / self.source.height)

    def _picture_rect(self):
        s = self._scale()
        w, h = self.source.width * s, self.source.height * s
        center = self.frame.center() + self.offset
        return QRectF(center.x() - w / 2, center.y() - h / 2, w, h)

    def _keep_inside(self):
        """The frame is always covered, so covers never get empty edges."""
        s = self._scale()
        slack_x = max(0.0, (self.source.width * s - self.frame.width()) / 2)
        slack_y = max(0.0, (self.source.height * s - self.frame.height()) / 2)
        self.offset = QPointF(min(slack_x, max(-slack_x, self.offset.x())), min(slack_y, max(-slack_y, self.offset.y())))
        self.update()

    def set_zoom(self, zoom):
        if self.source:
            zoom = min(5.0, max(1.0, zoom))
            self.offset *= zoom / self.zoom
            self.zoom = zoom
            self._keep_inside()
            self.zoomed.emit(zoom)

    def result(self):
        r, s = self._picture_rect(), self._scale()
        left, top = (self.frame.left() - r.left()) / s, (self.frame.top() - r.top()) / s
        box = (round(left), round(top), round(left + self.frame.width() / s), round(top + self.frame.height() / s))
        return self.source.crop(box)

    def mousePressEvent(self, event):
        self._drag = event.position()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._drag is not None and self.source:
            self.offset += event.position() - self._drag
            self._drag = event.position()
            self._keep_inside()

    def mouseReleaseEvent(self, event):
        self._drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def wheelEvent(self, event):
        self.set_zoom(self.zoom * 1.0015 ** event.angleDelta().y())

    def keyPressEvent(self, event):
        moves = {Qt.Key.Key_Left: (-12, 0), Qt.Key.Key_Right: (12, 0), Qt.Key.Key_Up: (0, -12), Qt.Key.Key_Down: (0, 12)}
        if event.key() in moves and self.source:
            self.offset += QPointF(*moves[event.key()])
            self._keep_inside()
        elif event.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.set_zoom(self.zoom * 1.1)
        elif event.key() == Qt.Key.Key_Minus:
            self.set_zoom(self.zoom / 1.1)
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        everything = QPainterPath()
        everything.addRoundedRect(QRectF(self.rect()), 9, 9)
        p.setClipPath(everything)
        p.fillRect(self.rect(), QColor("#0c0d10"))
        if self.image:
            p.drawImage(self._picture_rect(), self.image)
            hole = QPainterPath()
            hole.addRect(self.frame)
            p.fillPath(everything - hole, QColor(8, 9, 12, 170))
        p.setPen(QPen(QColor("#ffffff"), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(self.frame)
        if self.hasFocus():
            p.setPen(QPen(QColor(theme.accent), 2))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 9, 9)


class CoverEditor(Dialog):
    def __init__(self, parent, media):
        super().__init__(parent, "Change cover", 544)
        self.media = media
        self.body.addWidget(label(f"Cover for “{media.stem}”", "heading", wrap=True))
        self.view = CropView(1.0 if media.kind == "audio" else 4 / 3)
        self.body.addWidget(self.view)
        row = HBox()
        row.addWidget(label("Zoom", "muted"))
        self.slider = QSlider(Qt.Orientation.Horizontal, minimum=100, maximum=500)
        self.slider.setAccessibleName("Zoom")
        self.slider.valueChanged.connect(lambda v: self.view.set_zoom(v / 100) if abs(self.view.zoom - v / 100) > 0.006 else None)
        self.view.zoomed.connect(lambda z: self.slider.setValue(round(z * 100)))
        row.addWidget(self.slider, 1)
        row.addWidget(Button("Choose picture…", "folder", on_click=self._choose_file))
        self.body.addLayout(row)
        self.note = label("Drag to move, scroll to zoom.", "small")
        self.body.addWidget(self.note)
        self.add_buttons("Save cover")
        self.action.setEnabled(False)
        run_async(lambda: load_cover(media.path, media.kind), self._loaded, lambda e: None)

    def _loaded(self, image):
        try:
            if image and not self.view.source:
                self._set(image)
        except RuntimeError:
            pass  # closed before the current cover was read

    def _set(self, image):
        self.view.set_picture(image)
        self.action.setEnabled(True)

    def _choose_file(self):
        pattern = " ".join(f"*{e}" for e in IMPORT_EXTS["photo"])
        path, _ = QFileDialog.getOpenFileName(self, "Choose a picture", "", f"Pictures ({pattern})")
        if path:
            try:
                with Image.open(path) as image:
                    self._set(image.copy())
                self.note.setText("Drag to move, scroll to zoom.")
            except OSError:
                self.note.setText("That file could not be opened as a picture.")

    def choose(self):
        """The cropped picture, or None when cancelled."""
        return self.view.result() if self.exec() == QDialog.DialogCode.Accepted else None
