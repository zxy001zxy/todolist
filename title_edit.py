"""Wrapping title editor shared by the quick entry and task dialog."""

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtGui import QTextCursor, QTextOption

from attachments import ImagePasteEdit
from widgets import font


class TitleEdit(ImagePasteEdit):
    returnPressed = pyqtSignal()

    def __init__(self, text="", *, quick=False, placeholder=""):
        super().__init__()
        if quick:
            self.setObjectName("input")
            self.document().setDocumentMargin(7)
        self.setFont(font(15))
        self.setTabChangesFocus(True)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._single_height = 38 if quick else 42
        self.document().documentLayout().documentSizeChanged.connect(self._fit_height)
        self.setPlaceholderText(placeholder)
        self.setText(text)
        self._fit_height()

    def _fit_height(self):
        # QPlainTextDocumentLayout counts visual lines, including soft wraps.
        lines = min(4, self.document().lineCount())
        height = self._single_height + (lines - 1) * self.fontMetrics().height()
        if self.minimumHeight() != height:
            self.setFixedHeight(height)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._fit_height()

    def text(self):
        return self.toPlainText()

    def task_title(self, images):
        return self.text().strip() or ("图片任务" if images else "")

    def setText(self, text):
        self.setPlainText(text)
        self.moveCursor(QTextCursor.End)

    def keyPressEvent(self, event):
        if not self.isReadOnly() and event.key() in (Qt.Key_Return, Qt.Key_Enter):
            modifiers = event.modifiers() & ~Qt.KeypadModifier
            if modifiers == Qt.NoModifier:
                self.returnPressed.emit()
                return
            if modifiers == Qt.ShiftModifier:
                self.insertPlainText("\n")
                return
        super().keyPressEvent(event)
