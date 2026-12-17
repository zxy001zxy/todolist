import os
import unittest
from datetime import date, timedelta
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QAbstractAnimation, QDate, QEvent, QSize, Qt, QTimer
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from task_store import Task, TaskStore
from todo import DeleteDialog, MainWindow, TaskDialog, TaskRow
from widgets import WEEKLY_THEMES, weekly_theme


class TodoGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.store = TaskStore(":memory:")
        self.addCleanup(self.store.close)
        self.window = MainWindow(self.store)
        self.addCleanup(self.window.close)
        self.window.show()
        self.app.processEvents()

    def rows(self):
        self.app.processEvents()
        self.app.sendPostedEvents(None, QEvent.DeferredDelete)
        return [r for r in self.window.findChildren(TaskRow) if r.isVisible()]

    def add_task(self, title):
        self.window.input.setText(title)
        QTest.keyClick(self.window.input, Qt.Key_Return)
        self.assertEqual(self.window.input.text(), "")

    def test_quick_input_wraps_without_changing_saved_text(self):
        entry = self.window.input
        small = entry.height()
        text = "会议纪要" * 15
        entry.setText(text)
        self.app.processEvents()
        self.assertGreater(entry.height(), small)
        self.assertEqual(entry.horizontalScrollBar().maximum(), 0)
        QTest.keyClick(entry, Qt.Key_Return, Qt.ShiftModifier)
        self.assertEqual(self.store.for_day(self.window.day), [])
        url = "https://example.org/" + "A" * 250
        entry.insertPlainText(url)
        self.app.processEvents()
        self.assertGreater(entry.verticalScrollBar().maximum(), 0)
        QTest.keyClick(entry, Qt.Key_Return)
        self.assertEqual(self.rows()[0].task.title, text + "\n" + url)
        self.assertEqual(entry.height(), small)

    def test_list_reflows_title_and_notes_across_widths_and_filters(self):
        win = self.window
        title = "确认项目进度" * 15
        notes = "第一项\n\n第二项\nhttps://example.org/" + "w" * 140
        self.store.create(title, win.day, notes)
        win.resize(600, 600)
        win.refresh()
        row, = self.rows()
        narrow = row.content.height()
        self.assertEqual(row.content.document.toPlainText(), title + "\n" + notes)
        self.assertGreater(narrow, 100)
        win.resize(1100, 600)
        self.app.processEvents()
        self.assertLess(row.content.height(), narrow)
        win.resize(600, 600)
        win.tabs.button(1).click()
        self.rows()[0].toggle.click()
        win.tabs.button(2).click()
        row, = self.rows()
        self.assertEqual(row.content.height(), narrow)
        self.assertGreaterEqual(row.content.height(), row.content.document.size().height())
        self.assertLessEqual(row.content.document.size().width(), row.content.width())
        self.assertEqual(win.scroll.horizontalScrollBar().maximum(), 0)

    def test_dialogs_show_long_text_without_truncation(self):
        title = "x" * 300 + "\n最后一行"
        for dialog in (TaskDialog(self.window, self.window.day, title, title, True),
                       DeleteDialog(self.window, title)):
            dialog.show()
            self.app.processEvents()
            fields = [dialog.preview] if isinstance(dialog, DeleteDialog) else [dialog.title, dialog.notes]
            for field in fields:
                self.assertEqual(field.toPlainText(), title)
                self.assertGreater(field.document().lineCount(), 2)
                self.assertEqual(field.horizontalScrollBar().maximum(), 0)
            dialog.close()

    def test_weekly_art_rotation_across_new_year(self):
        monday = date(2026, 12, 28)
        themes = []
        for i in range(len(WEEKLY_THEMES)):
            start = monday + timedelta(weeks=i)
            theme = weekly_theme(start)
            themes.append(theme)
            for day in range(1, 7):
                self.assertEqual(weekly_theme(start + timedelta(days=day)), theme)
            self.window.set_illustrations(theme)
            for widget, size in [(self.window.calendar.landscape, QSize(300, 210)),
                                 (self.window.illustration, QSize(210, 156))]:
                self.assertTrue(widget.renderer().isValid(), theme)
                self.assertEqual(widget.renderer().defaultSize(), size, theme)
        self.assertCountEqual(themes, WEEKLY_THEMES)
        self.assertEqual(len(themes), len(set(themes)))
        self.assertEqual(weekly_theme(monday + timedelta(weeks=len(themes))), themes[0])

    def test_weekly_art_uses_local_clock_and_preserves_draft(self):
        class LocalDate(date):
            today_value = date(2027, 1, 3)  # Sunday at the end of ISO week 53.

            @classmethod
            def today(cls):
                return cls.today_value

        win = self.window
        with patch("todo.date", LocalDate):
            win.check_today()
            with patch.object(win, "set_illustrations", wraps=win.set_illustrations) as update:
                chosen = date(2027, 2, 20)
                win.select_day(chosen)
                win.input.setText("未保存")
                win.clock.timeout.emit()
                update.assert_not_called()
                LocalDate.today_value = date(2027, 1, 4)
                win.clock.timeout.emit()
                LocalDate.today_value += timedelta(days=1)
                win.clock.timeout.emit()
                update.assert_called_once_with(weekly_theme(date(2027, 1, 4)))
                self.assertEqual(win.day, chosen)
                self.assertEqual(win.input.text(), "未保存")

    def test_pin_window_keeps_draft_and_selected_day(self):
        self.window.next_day.click()
        selected = self.window.day
        self.window.input.setText("尚未保存的草稿")
        pin = self.window.pin
        handle = self.window.windowHandle()
        self.assertTrue(handle.flags() & Qt.WindowStaysOnTopHint)
        self.assertTrue(pin.isChecked())
        self.assertTrue(pin.isVisible())
        for enabled, text in [(False, "置顶"), (True, "已置顶")]:
            QTest.mouseClick(pin, Qt.LeftButton)
            self.app.processEvents()
            self.assertEqual(bool(handle.flags() & Qt.WindowStaysOnTopHint), enabled)
            self.assertEqual(pin.isChecked(), enabled)
            self.assertEqual(pin.text(), text)
            self.assertTrue(self.window.isVisible())
            self.assertEqual(self.window.input.text(), "尚未保存的草稿")
            self.assertEqual(self.window.day, selected)
            self.assertEqual(self.store.for_day(selected), [])

    def test_calendar_slide_and_reverse_keep_task_context(self):
        win = self.window
        toggle = win.calendar_toggle
        self.assertFalse(win.calendar.isVisible())
        self.assertEqual(win.drawer.width(), 0)
        initial_size = win.size()
        win.next_day.click()
        selected = win.day
        win.input.setText("输入中")
        win.tabs.button(1).click()
        toggle.click()
        win.slide.setCurrentTime(win.slide.duration() // 2)
        snapshot = win.drawer.snapshot
        self.assertFalse(snapshot.isNull())
        self.assertGreater(win.drawer.width(), 0)
        self.assertLess(win.drawer.width(), win.calendar.width())
        self.assertLess(win.calendar.x(), 0)
        toggle.click()
        self.assertIs(win.drawer.snapshot, snapshot)
        win.slide.setCurrentTime(0)
        self.assertIsNone(win.drawer.snapshot)
        self.assertFalse(win.calendar.isVisible())
        self.assertEqual(win.size(), initial_size)
        self.app.setActiveWindow(win)
        QTest.keyClick(win.input, Qt.Key_B, Qt.ControlModifier)
        self.assertTrue(toggle.isChecked())
        win.slide.setCurrentTime(win.slide.duration())
        self.assertTrue(win.calendar.isVisible())
        self.assertEqual(win.drawer.width(), win.calendar.width())
        self.assertEqual(win.calendar.x(), 0)
        self.assertTrue(win.pin.isVisible())
        toggle.click()
        win.slide.setCurrentTime(win.slide.duration() // 2)
        self.assertTrue(0 < win.drawer.width() < win.calendar.width())
        win.slide.setCurrentTime(0)
        self.assertFalse(win.calendar.isVisible())
        self.assertEqual(win.size(), initial_size)
        self.assertEqual(win.input.text(), "输入中")
        self.assertEqual(win.day, selected)
        self.assertEqual(win.tabs.checkedId(), 1)
        self.assertTrue(win.pin.isChecked())

    def test_click_feedback_does_not_delay_or_repeat_changes(self):
        win = self.window
        win.input.setText("按下立即添加")
        QTest.mouseClick(win.add, Qt.LeftButton)
        self.assertEqual(win.add.ripple.state(), QAbstractAnimation.Running)
        self.assertEqual(len(self.store.for_day(win.day)), 1)
        win.add.ripple.setCurrentTime(80)
        pressed = win.add.grab().toImage()
        win.add.ripple.setCurrentTime(win.add.ripple.duration())
        self.assertNotEqual(pressed, win.add.grab().toImage())
        self.assertEqual(len(self.store.for_day(win.day)), 1)
        self.rows()[0].toggle.click()
        self.assertTrue(self.store.for_day(win.day)[0].done)
        self.rows()[0].toggle.click()
        self.assertFalse(self.store.for_day(win.day)[0].done)

    def test_rapid_filter_changes_redirect_underline(self):
        win = self.window
        bar = win.tabs.parent()
        self.add_task("筛选测试")
        win.tabs.button(2).click()
        self.assertFalse(win.scroll.isVisible())
        bar.motion.setCurrentTime(50)
        middle = bar.line.geometry()
        self.assertGreater(middle.x(), win.tabs.button(0).x())
        self.assertLess(middle.x(), win.tabs.button(2).x())
        win.tabs.button(1).click()
        self.assertTrue(win.scroll.isVisible())
        self.assertEqual(bar.motion.startValue(), middle)
        bar.motion.setCurrentTime(bar.motion.duration())
        self.assertEqual(bar.line.geometry(), bar.line_rect(win.tabs.button(1)))

    def test_calendar_repeated_clicks_end_at_the_original_size(self):
        win = self.window
        size = win.size()
        for _ in range(2):
            win.calendar_toggle.click()
            win.calendar_toggle.click()
            win.slide.setCurrentTime(0)
            self.assertFalse(win.calendar_toggle.isChecked())
            self.assertFalse(win.drawer.isVisible())
            self.assertIsNone(win.drawer.snapshot)
            self.assertEqual(win.size(), size)

    def test_quick_add_and_browse_days(self):
        today = date.today()
        self.assertEqual(self.window.day, today)
        self.add_task("整理笔记")
        self.assertEqual([r.task.title for r in self.rows()], ["整理笔记"])

        tomorrow = today + timedelta(days=1)
        QTest.mouseClick(self.window.next_day, Qt.LeftButton)
        self.assertEqual(self.window.day, tomorrow)
        self.assertEqual(self.rows(), [])
        self.add_task("准备资料")
        self.assertEqual([r.task.title for r in self.rows()], ["准备资料"])

        other = tomorrow.replace(day=8 if tomorrow.day <= 2 else 1)
        self.window.calendar_toggle.click()
        self.window.slide.setCurrentTime(self.window.slide.duration())
        button = next(b for b in self.window.calendar.days if b.day == other)
        QTest.mouseClick(button, Qt.LeftButton)
        self.assertEqual(self.window.day, other)
        self.assertEqual(self.rows(), [])
        QTest.mouseClick(self.window.today, Qt.LeftButton)
        self.assertEqual(self.window.day, today)
        self.assertEqual([r.task.title for r in self.rows()], ["整理笔记"])

    def test_month_boundary_and_leap_day(self):
        self.window.calendar_toggle.click()
        self.window.slide.setCurrentTime(self.window.slide.duration())
        self.window.select_day(date(2027, 12, 31))
        self.window.calendar.next.click()
        self.assertEqual(self.window.day, date(2028, 1, 31))
        self.window.calendar.next.click()
        self.assertEqual(self.window.day, date(2028, 2, 29))
        self.add_task("闰日")
        self.window.next_day.click()
        self.assertEqual(self.rows(), [])
        self.window.prev_day.click()
        self.assertEqual(self.rows()[0].task.title, "闰日")

    def test_new_task_visible_after_scrolling(self):
        for i in range(15):
            self.store.create(f"任务 {i}", self.window.day)
        self.add_task("最后一项")
        self.app.processEvents()
        last = self.rows()[-1]
        self.assertEqual(last.task.title, "最后一项")
        self.assertFalse(last.visibleRegion().isEmpty())

    def test_filters_and_confirm_delete(self):
        self.add_task("完成这项")
        self.add_task("保留这项")
        self.rows()[0].toggle.click()
        self.window.tabs.button(1).click()
        self.assertEqual([row.task.title for row in self.rows()], ["保留这项"])
        self.window.tabs.button(2).click()
        self.assertEqual([row.task.title for row in self.rows()], ["完成这项"])

        def answer(confirm):
            dialog = self.app.activeModalWidget()
            if isinstance(dialog, DeleteDialog):
                (dialog.confirm if confirm else dialog.cancel).click()
            elif dialog:
                dialog.reject()

        row, = self.rows()
        QTimer.singleShot(0, lambda: answer(False))
        row.delete.click()
        self.assertEqual(len(self.store.for_day(self.window.day)), 2)
        row, = self.rows()
        QTimer.singleShot(0, lambda: answer(True))
        row.delete.click()
        self.assertEqual(self.rows(), [])
        self.assertEqual(len(self.store.for_day(self.window.day)), 1)

    def test_complete_and_reschedule(self):
        original = self.window.day
        target = original + timedelta(days=35)
        self.add_task("周会")
        row, = self.rows()
        task_id = row.task.id
        QTest.mouseClick(row.toggle, Qt.LeftButton)
        row, = self.rows()
        self.assertTrue(row.task.done)

        # Exceptions escaping a Qt timer callback can abort the test process.
        errors = []

        def edit_dialog():
            dialog = self.app.activeModalWidget()
            try:
                self.assertIsInstance(dialog, TaskDialog)
                self.assertEqual(dialog.title.text(), "周会")
                dialog.title.setText("项目复盘")
                dialog.notes.setPlainText("整理会议记录")
                dialog.date_edit.setDate(QDate(target.year, target.month, target.day))
                QTest.mouseClick(dialog.save, Qt.LeftButton)
            except Exception as error:
                errors.append(error)
            finally:
                if dialog is not None and self.app.activeModalWidget() is dialog:
                    dialog.close()

        QTimer.singleShot(0, edit_dialog)
        QTest.mouseClick(row.edit, Qt.LeftButton)
        if errors:
            raise errors[0]
        expected = Task(task_id, "项目复盘", target, "整理会议记录", True)
        self.assertEqual(self.window.day, target)
        self.assertEqual(self.store.for_day(original), [])
        self.assertEqual(self.store.for_day(target), [expected])
        self.assertEqual([r.task for r in self.rows()], [expected])
