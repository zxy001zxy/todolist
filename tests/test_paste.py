import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QMimeData, Qt, QTimer, QUrl
from PyQt5.QtGui import QColor, QImage
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QPushButton

from attachments import ImagePreview
from task_store import TaskStore
from todo import MainWindow, TaskDialog


class ImagePasteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        # Never overwrite a desktop clipboard during normal test discovery.
        if cls.app.platformName() != "offscreen" and os.getenv("RIJIAN_TEST_CLIPBOARD") != "1":
            raise unittest.SkipTest("图片粘贴测试需要 offscreen 或独立的 Xvfb 剪贴板")

    def setUp(self):
        self.store = TaskStore(":memory:")
        self.addCleanup(self.store.close)
        self.window = MainWindow(self.store)
        self.addCleanup(self.window.close)
        self.addCleanup(self.app.clipboard().clear)
        self.window.show()
        self.app.processEvents()

    def paste_image(self, field, color):
        image = QImage(480, 320, QImage.Format_ARGB32)
        image.fill(QColor(color))
        self.app.clipboard().setImage(image)
        field.setFocus()
        self.assertTrue(field.canPaste())
        QTest.keyClick(field, Qt.Key_V, Qt.ControlModifier)
        self.app.processEvents()

    def click_modal(self, button, dialog_type, action):
        # A failed assertion inside a Qt callback must not escape into the event loop.
        errors = []

        def interact():
            dialog = self.app.activeModalWidget()
            try:
                self.assertIsInstance(dialog, dialog_type)
                action(dialog)
            except Exception as error:
                errors.append(error)
            finally:
                if dialog is not None and dialog.isVisible():
                    dialog.reject()

        QTimer.singleShot(0, interact)
        button.click()
        self.app.processEvents()
        if errors:
            raise errors[0]

    def test_image_only_quick_add_and_preview(self):
        win = self.window
        self.paste_image(win.input, "red")
        self.assertEqual(win.input.text(), "")
        self.assertTrue(win.attachments.isVisible())
        QTest.keyClick(win.input, Qt.Key_Return)
        self.app.processEvents()
        task, = self.store.for_day(win.day)
        self.assertEqual(task.title, "图片任务")
        image, = self.store.images(task.id)
        self.assertEqual(QImage.fromData(image.data).width(), 480)
        self.assertFalse(QImage.fromData(image.thumbnail).isNull())
        self.assertFalse(win.attachments.images)
        self.assertFalse(win.attachments.isVisible())
        row = win.rows.itemAt(0).widget()
        preview = row.attachments.findChild(QPushButton, "thumbnail")
        self.assertTrue(preview.isVisible())
        self.click_modal(preview, ImagePreview, lambda dialog: QTest.keyClick(dialog, Qt.Key_Escape))

    def test_raw_png_with_text_and_pasting_files_in_a_narrow_window(self):
        win = self.window
        win.resize(600, 500)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "测试 图片.png"
            pic = QImage(320, 240, QImage.Format_ARGB32)
            pic.fill(QColor(23, 45, 67, 128))
            self.assertTrue(pic.save(str(path)))
            raw = QMimeData()
            raw.setData("image/png", path.read_bytes())
            raw.setText("图片来源网址")
            win.input.insertFromMimeData(raw)
            self.assertEqual(win.input.text(), "")
            self.assertEqual(len(win.attachments.images), 1)
            files = QMimeData()
            files.setUrls([QUrl.fromLocalFile(str(path))] * 6)
            win.input.insertFromMimeData(files)
            QTest.qWait(20)
        bar = win.attachments.horizontalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        self.assertEqual(bar.value(), bar.maximum())
        win.add.click()
        self.app.processEvents()
        task, = self.store.for_day(win.day)
        self.assertEqual(task.title, "图片任务")
        self.assertEqual(len(self.store.images(task.id)), 7)
        saved = QImage.fromData(self.store.image(task.id, 6))
        self.assertEqual(saved.pixelColor(0, 0), pic.pixelColor(0, 0))
        self.assertEqual(win.width(), 600)
        self.assertEqual(win.scroll.horizontalScrollBar().maximum(), 0)

    def test_expand_cancel_preserves_quick_draft_and_text_paste(self):
        win = self.window
        self.app.clipboard().setText("整理资料\n补充截图")
        QTest.keyClick(win.input, Qt.Key_V, Qt.ControlModifier)
        self.paste_image(win.input, "red")
        self.assertEqual(win.input.text(), "整理资料\n补充截图")
        draft = list(win.attachments.images)

        def cancel(dialog):
            self.assertEqual(dialog.attachments.images, draft)
            dialog.attachments.findChild(QPushButton, "removeImage").click()
            self.assertFalse(dialog.attachments.images)
            self.paste_image(dialog.notes, "blue")
            dialog.reject()

        self.click_modal(win.expand, TaskDialog, cancel)
        self.assertEqual(win.attachments.images, draft)
        self.assertEqual(self.store.for_day(win.day), [])
        win.add.click()
        task, = self.store.for_day(win.day)
        self.assertEqual(task.title, "整理资料\n补充截图")
        self.assertEqual(self.store.images(task.id), draft)

    def test_multiple_pastes_in_dialog_and_removal(self):
        win = self.window

        def create(dialog):
            self.assertFalse(dialog.save.isEnabled())
            self.paste_image(dialog.title, "red")
            self.assertTrue(dialog.save.isEnabled())
            dialog.title.setText("现场截图")
            dialog.notes.setPlainText("待核对")
            self.paste_image(dialog.notes, "blue")
            dialog.save.click()

        self.click_modal(win.expand, TaskDialog, create)
        task, = self.store.for_day(win.day)
        self.assertEqual((task.title, task.notes), ("现场截图", "待核对"))
        images = self.store.images(task.id)
        colors = [QImage.fromData(item.data).pixelColor(0, 0) for item in images]
        self.assertEqual(colors, [QColor("red"), QColor("blue")])

        def remove_first(dialog):
            dialog.attachments.findChild(QPushButton, "removeImage").click()
            dialog.save.click()

        for remaining in (images[1:], []):
            row = win.rows.itemAt(0).widget()
            self.click_modal(row.edit, TaskDialog, remove_first)
            self.assertEqual(self.store.images(task.id), remaining)
        self.assertIsNone(win.rows.itemAt(0).widget().attachments)
