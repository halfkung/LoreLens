from math import ceil, floor

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QGraphicsScene, QGraphicsView, QLabel, QVBoxLayout


class CropPreview(QGraphicsView):
    crop_selected = Signal(object)

    def __init__(self, pixmap, image_size, previous_crop, parent):
        super().__init__(parent)
        scene = QGraphicsScene(self)
        self.setScene(scene)
        self.frame = scene.addPixmap(pixmap).sceneBoundingRect()
        self.setSceneRect(self.frame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.image_width, self.image_height = image_size
        self.anchor = None

        pen = QPen(QColor('#54e6ff'), 2)
        pen.setCosmetic(True)
        self.border = scene.addRect(QRectF(), pen)
        self.border.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        if previous_crop is not None:
            left, top, right, bottom = previous_crop
            scale_x = self.frame.width() / self.image_width
            scale_y = self.frame.height() / self.image_height
            self.border.setRect(left * scale_x, top * scale_y, (right - left) * scale_x, (bottom - top) * scale_y)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fitInView(self.frame, Qt.AspectRatioMode.KeepAspectRatio)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.anchor = event.position().toPoint()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.anchor is not None:
            self.select_crop(event.position().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.anchor is not None:
            self.select_crop(event.position().toPoint())
            self.anchor = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def select_crop(self, position):
        if abs(position.x() - self.anchor.x()) < 3 or abs(position.y() - self.anchor.y()) < 3:
            return
        selection = QRectF(self.mapToScene(self.anchor), self.mapToScene(position)).normalized().intersected(self.frame)
        if selection.isEmpty():
            self.border.setRect(QRectF())
            self.crop_selected.emit(None)
            return
        self.border.setRect(selection)
        scale_x = self.image_width / self.frame.width()
        scale_y = self.image_height / self.frame.height()
        self.crop_selected.emit((
            max(0, floor(selection.left() * scale_x)),
            max(0, floor(selection.top() * scale_y)),
            min(self.image_width, ceil(selection.right() * scale_x)),
            min(self.image_height, ceil(selection.bottom() * scale_y)),
        ))


class CropDialog(QDialog):
    def __init__(self, parent, pixmap, image_size, previous_crop,
                 hint='ลากกรอบรอบบริเวณซับ LoreLens จะจำบริเวณนี้ไว้ใช้กับภาพถัดไปของเกมนี้'):
        super().__init__(parent)
        self.setWindowTitle('เลือกบริเวณซับ')
        self.resize(870, 560)
        self.crop = previous_crop
        layout = QVBoxLayout(self)
        message = QLabel(hint)
        message.setWordWrap(True)
        layout.addWidget(message)
        self.preview = CropPreview(pixmap, image_size, previous_crop, self)
        layout.addWidget(self.preview)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.apply = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply.setText('ใช้บริเวณนี้')
        self.apply.setEnabled(self.crop is not None)
        full = buttons.addButton('ใช้ภาพเต็ม', QDialogButtonBox.ButtonRole.ActionRole)
        full.clicked.connect(self.use_full_image)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self.preview.crop_selected.connect(self.set_crop)
        layout.addWidget(buttons)

    def set_crop(self, crop):
        self.crop = crop
        self.apply.setEnabled(crop is not None)

    def use_full_image(self):
        self.crop = None
        self.accept()
