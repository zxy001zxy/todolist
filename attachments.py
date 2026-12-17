"""Paste images into a task, browse thumbnails and open the full image on demand."""

from pathlib import Path

from PyQt5.QtCore import QBuffer, QIODevice, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QIcon, QImage, QImageReader, QPainter, QPixmap
from PyQt5.QtWidgets import (
    QDialog, QGraphicsScene, QGraphicsView, QHBoxLayout, QLayout, QMessageBox,
    QPlainTextEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from task_store import TaskImage
from widgets import MUTED, button, icon, label


def _png(image):
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    if image.isNull() or not image.save(buffer, "PNG"):
        raise ValueError("无法读取这张图片，请重新复制后再试。")
    return bytes(buffer.data())


def _attachment(image):
    data = _png(image)
    small = image.scaled(168, 112, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return TaskImage(data, _png(small))


def _image_files(source):
    # File managers supply a URI list. Leave links and mixed selections as text.
    urls = source.urls()
    if urls and all(url.isLocalFile() and not url.host() and
                    Path(url.toLocalFile()).suffix.lower() in {".png", ".jpg", ".jpeg", ".bmp"}
                    for url in urls):
        return [url.toLocalFile() for url in urls]
    return []


def _raw_format(source):
    # Some clipboard providers offer encoded data without Qt's image format.
    return next((fmt for fmt in ("image/png", "image/jpeg", "image/bmp")
                 if source.hasFormat(fmt)), None)


class ImagePasteEdit(QPlainTextEdit):
    """Keep plain text editing, including the standard Paste context menu."""

    imagesPasted = pyqtSignal(list)

    def canInsertFromMimeData(self, source):
        return (source.hasImage() or bool(_raw_format(source)) or bool(_image_files(source))
                or super().canInsertFromMimeData(source))

    def insertFromMimeData(self, source):
        if self.isReadOnly():
            return
        try:
            raw = _raw_format(source)
            if source.hasImage() or raw:
                image = source.imageData()
                if isinstance(image, QPixmap):
                    image = image.toImage()
                if raw and (not isinstance(image, QImage) or image.isNull()):
                    image = QImage.fromData(source.data(raw))
                if not isinstance(image, QImage) or image.isNull():
                    raise ValueError("剪贴板中的图片无法读取，请重新复制后再试。")
                images = [_attachment(image)]
            elif paths := _image_files(source):
                images = []
                for path in paths:
                    if not Path(path).is_file():
                        raise ValueError("找不到图片文件，请重新复制后再试。")
                    reader = QImageReader(path)
                    reader.setAutoTransform(True)
                    images.append(_attachment(reader.read()))
            else:
                super().insertFromMimeData(source)
                return
        except ValueError as error:
            QMessageBox.warning(self, "无法粘贴图片", str(error))
            return
        self.imagesPasted.emit(images)


class ImagePreview(QDialog):
    def __init__(self, parent, pixmap):
        super().__init__(parent)
        self.setWindowTitle("图片预览")
        available = parent.screen().availableGeometry().size()
        desired = pixmap.size() + QSize(32, 84)
        self.resize(desired.expandedTo(QSize(360, 240)).boundedTo(available * 0.8))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        self.view = QGraphicsView()
        self.view.setObjectName("preview")
        scene = QGraphicsScene(self.view)
        scene.addPixmap(pixmap).setTransformationMode(Qt.SmoothTransformation)
        self.view.setScene(scene)
        self.view.setRenderHint(QPainter.SmoothPixmapTransform)
        layout.addWidget(self.view)
        actions = QHBoxLayout()
        actions.addWidget(label(f"{pixmap.width()} × {pixmap.height()}", 13, MUTED))
        actions.addStretch()
        self.zoom = button("原始大小", "outline")
        self.zoom.setCheckable(True)
        self.zoom.toggled.connect(self.update_zoom)
        close = button("关闭", "primary")
        close.clicked.connect(self.accept)
        for control in (self.zoom, close):
            control.setFixedHeight(34)
            actions.addWidget(control)
        layout.addLayout(actions)
        self.update_zoom()

    def update_zoom(self):
        original = self.zoom.isChecked()
        self.zoom.setText("适应窗口" if original else "原始大小")
        self.view.setDragMode(QGraphicsView.ScrollHandDrag if original else QGraphicsView.NoDrag)
        policy = Qt.ScrollBarAsNeeded if original else Qt.ScrollBarAlwaysOff
        self.view.setHorizontalScrollBarPolicy(policy)
        self.view.setVerticalScrollBarPolicy(policy)
        self.view.resetTransform()
        if not original:
            self.view.fitInView(self.view.sceneRect(), Qt.KeepAspectRatio)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self.zoom.isChecked():
            self.update_zoom()


def preview_image(parent, data):
    pixmap = QPixmap()
    if not pixmap.loadFromData(data):
        QMessageBox.warning(parent, "无法预览", "这张图片无法读取。")
        return
    dialog = ImagePreview(parent, pixmap)
    dialog.exec_()
    dialog.deleteLater()


class ImageStrip(QScrollArea):
    """Editable draft, or a read-only row of thumbnails without the original data."""

    changed = pyqtSignal()
    previewRequested = pyqtSignal(int)

    def __init__(self, images=(), *, thumbnails=None):
        super().__init__()
        self.setObjectName("imageStrip")
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFixedHeight(74)
        self.setFocusPolicy(Qt.NoFocus)
        host = QWidget()
        self.row = QHBoxLayout(host)
        self.row.setSizeConstraint(QLayout.SetMinAndMaxSize)
        self.row.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.row.setContentsMargins(0, 2, 0, 0)
        self.row.setSpacing(8)
        self.setWidget(host)
        host.setAutoFillBackground(False)
        self.viewport().setAutoFillBackground(False)
        self.images = list(images)
        if thumbnails is None:
            self.previewRequested.connect(self._preview_draft)
            for image in self.images:
                self._add_button(image.thumbnail, editable=True)
            if not self.images:
                self.hide()
        else:
            for data in thumbnails:
                self._add_button(data, editable=False)

    def _preview_draft(self, index):
        preview_image(self, self.images[index].data)

    def _add_button(self, data, *, editable):
        index = self.row.count()
        thumb = button(kind="thumbnail", tip=f"预览第 {index + 1} 张图片")
        thumb.setFocusPolicy(Qt.TabFocus)
        thumb.setFixedSize(92, 64)
        pixmap = QPixmap()
        pixmap.loadFromData(data)
        thumb.setIcon(QIcon(pixmap))
        thumb.setIconSize(QSize(84, 56))
        thumb.clicked.connect(lambda: self.previewRequested.emit(index))
        self.row.addWidget(thumb)
        if editable:
            remove = button(kind="removeImage", tip=f"移除第 {index + 1} 张图片")
            remove.setParent(thumb)
            remove.setFocusPolicy(Qt.TabFocus)
            remove.setIcon(icon("close", "white", 14))
            remove.setFixedSize(20, 20)
            remove.move(70, 2)
            remove.clicked.connect(lambda: self.remove(index))

    def _refresh(self):
        while self.row.count():
            thumb = self.row.takeAt(0).widget()
            thumb.hide()
            thumb.deleteLater()
        for image in self.images:
            self._add_button(image.thumbnail, editable=True)
        self.setVisible(bool(self.images))
        self.changed.emit()

    def add_images(self, images):
        self.images.extend(images)
        for image in images:
            self._add_button(image.thumbnail, editable=True)
        self.show()
        # The new range is available after the layout processes the added buttons.
        QTimer.singleShot(0, self._show_latest)
        self.changed.emit()

    def _show_latest(self):
        bar = self.horizontalScrollBar()
        bar.setValue(bar.maximum())

    def remove(self, index):
        del self.images[index]
        self._refresh()

    def clear(self):
        self.images.clear()
        self._refresh()
