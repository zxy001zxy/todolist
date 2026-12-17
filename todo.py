#!/usr/bin/python3 -B
"""日笺清单 — a local, date-based task manager."""

import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

from PyQt5.QtCore import (
    QAbstractAnimation, QDate, QEasingCurve, QEvent, QLibraryInfo, QLocale, QSize,
    QStandardPaths, Qt, QTimer, QTranslator, QVariantAnimation, pyqtSlot,
)
from PyQt5.QtDBus import QDBusConnection, QDBusMessage
from PyQt5.QtGui import QColor, QFont, QIcon, QKeySequence, QPalette, QTextCursor, QTextOption
from PyQt5.QtSvg import QSvgWidget
from PyQt5.QtWidgets import (
    QApplication, QCalendarWidget, QDateEdit, QDialog, QFrame, QHBoxLayout,
    QLabel, QLayout, QMainWindow, QMessageBox, QProgressBar,
    QScrollArea, QShortcut, QVBoxLayout, QWidget,
)

from attachments import ImagePasteEdit, ImageStrip, preview_image
from task_store import Task, TaskStore
from title_edit import TitleEdit
from widgets import (
    ASSETS, BLUE, GREEN, INK, MUTED, WEEK, CalendarDrawer, FilterBar, TaskRow, button, font,
    icon, label, tool, weekly_theme,
)

NAME = "日笺清单"
SERVICE = "org.rijian.Todo"
QUICK_HINT = "添加任务或按 Ctrl+V 粘贴图片，回车保存"
TITLE_HINT = "要做什么？"
# The packaged /usr/bin/rijian-todo entry is a symlink to this script.
STYLE = Path(__file__).resolve().with_name("style.qss").read_text(encoding="utf-8").replace("@assets", str(ASSETS))


class TaskDialog(QDialog):
    def __init__(self, parent, day, title="", notes="", editing=False, images=()):
        super().__init__(parent)
        self.setWindowTitle("编辑任务" if editing else "添加任务")
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 24)
        layout.setSpacing(8)
        self.title = TitleEdit(title, placeholder=TITLE_HINT)
        self.date_edit = QDateEdit()
        self.date_edit.setDateRange(QDate(1, 1, 1), QDate(9999, 12, 31))
        self.date_edit.setDate(QDate(day))
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy年MM月dd日  dddd")
        self.date_edit.setFixedHeight(42)
        self.date_edit.setLocale(QLocale(QLocale.Chinese, QLocale.China))
        self.date_edit.calendarWidget().setFirstDayOfWeek(Qt.Monday)
        self.date_edit.calendarWidget().setVerticalHeaderFormat(QCalendarWidget.NoVerticalHeader)
        self.notes = ImagePasteEdit()
        self.notes.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.notes.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.notes.setPlaceholderText("补充详细信息，或按 Ctrl+V 粘贴图片")
        self.notes.setPlainText(notes)
        self.notes.setMinimumHeight(100)
        self.notes.setMaximumHeight(180)
        for i, (caption, field) in enumerate([
            ("任务名称", self.title), ("任务日期", self.date_edit), ("备注", self.notes)
        ]):
            if i:
                layout.addSpacing(8)
            field.setAccessibleName(caption)
            layout.addWidget(label(caption, 14, INK, QFont.Medium))
            layout.addWidget(field)
        self.attachments = ImageStrip(images)
        self.title.imagesPasted.connect(self.attachments.add_images)
        self.notes.imagesPasted.connect(self.attachments.add_images)
        layout.addWidget(self.attachments)
        actions = QHBoxLayout()
        actions.setContentsMargins(0, 14, 0, 0)
        actions.setSpacing(10)
        actions.addStretch()
        cancel = button("取消", "outline")
        cancel.clicked.connect(self.reject)
        self.save = button("保存" if editing else "添加", "primary")
        self.save.setDefault(True)
        self.title.textChanged.connect(self.update_save)
        self.attachments.changed.connect(self.update_save)
        self.update_save()
        self.title.returnPressed.connect(self.save.click)
        self.save.clicked.connect(self.accept)
        for btn in (cancel, self.save):
            btn.setFixedSize(84, 38)
            actions.addWidget(btn)
        layout.addLayout(actions)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.save.click)
        self.title.setFocus()

    def update_save(self):
        self.title.setPlaceholderText("留空将使用“图片任务”" if self.attachments.images else TITLE_HINT)
        self.save.setEnabled(bool(self.title.task_title(self.attachments.images)))


class DeleteDialog(QDialog):
    def __init__(self, parent, title, has_images=False):
        super().__init__(parent)
        self.setWindowTitle("删除任务")
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 22)
        layout.setSpacing(12)
        layout.addWidget(label("确定删除这项任务吗？", 16, INK, QFont.Medium))
        self.preview = TitleEdit(title)
        self.preview.setReadOnly(True)
        self.preview.moveCursor(QTextCursor.Start)
        layout.addWidget(self.preview)
        notice = "任务中的图片也会一并删除，无法恢复。" if has_images else "删除后无法恢复。"
        layout.addWidget(label(notice, 13, MUTED))
        actions = QHBoxLayout()
        actions.addStretch()
        self.cancel = button("取消", "outline")
        self.cancel.clicked.connect(self.reject)
        self.cancel.setDefault(True)
        self.confirm = button("删除", "danger")
        self.confirm.clicked.connect(self.accept)
        for action in (self.cancel, self.confirm):
            action.setFixedSize(78, 36)
            actions.addWidget(action)
        layout.addLayout(actions)
        self.cancel.setFocus()


class MainWindow(QMainWindow):
    COMPACT_MIN = 600

    def __init__(self, store: TaskStore):
        super().__init__()
        self.store = store
        self.day = self.last_today = date.today()
        self.setWindowTitle(NAME)
        self.setWindowIcon(QIcon(str(ASSETS / "rijian.svg")))
        self.setMinimumSize(self.COMPACT_MIN, 500)
        self.resize(650, 590)
        self.setFont(font())
        self.setStyleSheet(STYLE)
        page = QWidget()
        page.setObjectName("page")
        self.setCentralWidget(page)
        body = QHBoxLayout(page)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.drawer = CalendarDrawer()
        self.calendar = self.drawer.panel
        self.calendar.picked.connect(self.select_day)
        body.addWidget(self.drawer)
        self.slide = QVariantAnimation(self)
        self.slide.setStartValue(0)
        self.slide.setEndValue(self.calendar.width())
        self.slide.setDuration(320)
        self.slide.setEasingCurve(QEasingCurve.InOutSine)
        self.slide.valueChanged.connect(self.slide_calendar)
        self.slide.finished.connect(self.finish_slide)
        right = QVBoxLayout()
        right.setSpacing(0)
        right.setContentsMargins(26, 22, 26, 20)
        body.addLayout(right, 1)
        right.addLayout(self.build_header())
        right.addSpacing(26)
        right.addWidget(self.build_quick_add())
        right.addSpacing(21)
        right.addWidget(self.build_filters())
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.listing = QWidget()
        self.listing.setObjectName("tasks")
        self.rows = QVBoxLayout(self.listing)
        self.rows.setSizeConstraint(QLayout.SetMinAndMaxSize)
        self.rows.setAlignment(Qt.AlignTop)
        self.rows.setContentsMargins(0, 6, 0, 0)
        self.rows.setSpacing(0)
        self.scroll.setWidget(self.listing)
        right.addWidget(self.scroll, 1)
        right.addWidget(self.build_empty(), 1)
        self.set_illustrations(weekly_theme(self.last_today))

        for key, action in [
            ("Ctrl+N", self.input.setFocus), ("Ctrl+Return", self.open_editor),
            ("Alt+Left", self.prev_day.click), ("Alt+Right", self.next_day.click),
            ("Ctrl+T", self.today.click),
            ("Ctrl+B", self.calendar_toggle.click),
        ]:
            QShortcut(QKeySequence(key), self, activated=action)
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.check_today)
        self.clock.start(30000)
        self.refresh()
        self.input.setFocus()

    @pyqtSlot()
    def present(self):
        if self.isMinimized():
            self.showNormal()
        target = QApplication.activeModalWidget() or self
        target.raise_()
        target.activateWindow()

    def set_on_top(self, enabled):
        if self.windowHandle() is None:
            self.setWindowFlag(Qt.WindowStaysOnTopHint, enabled)
        else:
            self.windowHandle().setFlag(Qt.WindowStaysOnTopHint, enabled)
        pin = self.pin
        pin.setIcon(icon("pin", "white" if enabled else "#586d91", 17))
        pin.setText("已置顶" if enabled else "置顶")
        pin.setToolTip("取消窗口置顶" if enabled else "将窗口置顶")
        pin.setAccessibleName(pin.toolTip())

    def toggle_calendar(self, opened):
        btn = self.calendar_toggle
        btn.setToolTip(("收起" if opened else "展开") + "日历  Ctrl+B")
        btn.setAccessibleName(btn.toolTip())
        self.fit_header()
        # Reverse in place, including when a second click arrives before frame one.
        self.slide.setDirection(QAbstractAnimation.Forward if opened else QAbstractAnimation.Backward)
        if self.slide.state() == QAbstractAnimation.Running:
            return
        self.drawer.begin_slide(self.centralWidget().height())
        self.setMinimumWidth(self.COMPACT_MIN)
        # Grow to the left when possible, keeping the task list in place.
        self._base = self.geometry()
        if opened:
            area = self.screen().availableGeometry()
            frame = self.frameGeometry()
            free = max(0, area.width() - frame.width())
            self._growth = min(self.calendar.width(), free)
            self._left = min(self._growth, max(0, frame.left() - area.left()))
        else:
            self._growth = min(self._growth, self.width() - self.COMPACT_MIN)
            self._left = min(self._left, self._growth)
            self._base.adjust(self._left, 0, self._left - self._growth, 0)
        self.drawer.show()
        self.slide.start()

    def slide_calendar(self, width):
        self.drawer.setFixedWidth(width)
        if self._growth and not self.isMaximized() and not self.isFullScreen():
            fraction = width / self.calendar.width()
            left = round(self._left * fraction)
            gain = round(self._growth * fraction)
            self.setGeometry(self._base.adjusted(-left, 0, gain - left, 0))
        else:
            self.fit_header()

    def finish_slide(self):
        self.setMinimumWidth(min(self.width(), self.COMPACT_MIN + self.drawer.width()))
        self.drawer.setVisible(self.calendar_toggle.isChecked())
        self.drawer.end_slide()
        self.fit_header()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_header()

    def fit_header(self):
        available = self.width() - self.drawer.width()
        mode = (available >= 580, available < 535, self.calendar_toggle.isChecked())
        if getattr(self, "_header_mode", None) == mode:
            return
        self._header_mode = mode
        weekday, compact, opened = mode
        self.weekday.setVisible(weekday)
        title = "收起" if opened else "日历"
        self.calendar_toggle.setText("" if compact else title)
        self.calendar_toggle.setFixedWidth(34 if compact else 72)

    def build_header(self):
        header = QHBoxLayout()
        header.setSpacing(8)
        self.calendar_toggle = button("日历", "calendarToggle", "展开日历  Ctrl+B")
        self.calendar_toggle.setIcon(icon("calendar", BLUE, 18))
        self.calendar_toggle.setIconSize(QSize(18, 18))
        self.calendar_toggle.setCheckable(True)
        self.calendar_toggle.setFocusPolicy(Qt.TabFocus)
        self.calendar_toggle.setFixedSize(72, 34)
        self.calendar_toggle.toggled.connect(self.toggle_calendar)
        header.addWidget(self.calendar_toggle)
        header.addSpacing(5)
        self.heading = label("", 28, INK, QFont.Bold)
        self.heading.setFixedHeight(42)
        self.weekday = label("", 15, "#60728f", QFont.Medium)
        self.badge = label("今天", 12, BLUE, QFont.Medium)
        self.badge.setStyleSheet("background: #eaf1ff; color: #3864df; border-radius: 6px;")
        self.badge.setFixedSize(44, 24)
        self.badge.setAlignment(Qt.AlignCenter)
        header.addWidget(self.heading)
        header.addWidget(self.weekday)
        header.addWidget(self.badge)
        header.addStretch()
        self.today = button("今天", "outline", "回到今天  Ctrl+T")
        self.today.setFixedSize(58, 34)
        self.today.clicked.connect(lambda: self.select_day(date.today()))
        self.prev_day = tool("back", "前一天  Alt+←", 19, INK, "outline")
        self.next_day = tool("next", "后一天  Alt+→", 19, INK, "outline")
        self.prev_day.clicked.connect(lambda: self.select_day(self.day - timedelta(days=1)))
        self.next_day.clicked.connect(lambda: self.select_day(self.day + timedelta(days=1)))
        header.addWidget(self.today)
        header.addWidget(self.prev_day)
        header.addWidget(self.next_day)
        self.pin = button(kind="pin")
        self.pin.setCheckable(True)
        self.pin.setFocusPolicy(Qt.TabFocus)
        self.pin.setIconSize(QSize(17, 17))
        self.pin.setFixedSize(82, 34)
        self.pin.toggled.connect(self.set_on_top)
        self.pin.setChecked(True)
        header.addWidget(self.pin)
        return header

    def build_quick_add(self):
        self.quick = QFrame()
        self.quick.setObjectName("quick")
        box = QVBoxLayout(self.quick)
        box.setSpacing(4)
        box.setContentsMargins(15, 8, 8, 8)
        row = QHBoxLayout()
        row.setSpacing(10)
        box.addLayout(row)
        plus = QLabel()
        plus.setPixmap(icon("plus", BLUE, 20).pixmap(20, 20))
        row.addWidget(plus)
        self.input = TitleEdit(quick=True, placeholder=QUICK_HINT)
        self.input.setAccessibleName("新任务名称")
        self.input.returnPressed.connect(self.quick_add)
        self.input.installEventFilter(self)
        row.addWidget(self.input, 1)
        self.expand = tool("expand", "填写备注或选择日期  Ctrl+Enter")
        self.expand.clicked.connect(lambda: self.open_editor())
        row.addWidget(self.expand)
        self.add = button("添加", "primary")
        self.add.setFixedSize(76, 38)
        self.add.clicked.connect(lambda: self.quick_add(expand_if_empty=True))
        row.addWidget(self.add)
        self.attachments = ImageStrip()
        self.input.imagesPasted.connect(self.attachments.add_images)
        self.attachments.changed.connect(self.update_image_draft)
        box.addWidget(self.attachments)
        return self.quick

    def update_image_draft(self):
        attached = bool(self.attachments.images)
        self.illustration.setVisible(not attached)
        self.input.setPlaceholderText("标题可选，直接回车保存为“图片任务”" if attached else QUICK_HINT)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.FocusIn, QEvent.FocusOut) and watched is self.input:
            self.quick.setProperty("active", event.type() == QEvent.FocusIn)
            self.quick.style().unpolish(self.quick)
            self.quick.style().polish(self.quick)
            self.quick.update()
        return super().eventFilter(watched, event)

    def build_filters(self):
        frame = FilterBar()
        row = QHBoxLayout(frame)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(22)
        self.tabs = frame.tabs
        for i, title in enumerate(["全部", "待办", "已完成"]):
            tab = button(title, "filter")
            tab.setCheckable(True)
            tab.setFixedHeight(44)
            tab.setChecked(i == 0)
            self.tabs.addButton(tab, i)
            row.addWidget(tab)
        self.tabs.buttonClicked.connect(lambda: self.refresh())
        row.addStretch()
        self.progress = QProgressBar()
        self.progress.setFixedSize(74, 6)
        self.progress.setTextVisible(False)
        row.addWidget(self.progress)
        self.summary = label("", 13, MUTED)
        row.addWidget(self.summary)
        return frame

    def build_empty(self):
        self.empty = QWidget()
        box = QVBoxLayout(self.empty)
        box.setSpacing(4)
        box.setContentsMargins(0, 10, 0, 16)
        box.addStretch(4)
        self.illustration = QSvgWidget()
        self.illustration.setFixedSize(176, 131)
        self.empty_title = label("", 17, "#384c69", QFont.Medium)
        self.hint = label("", 13, MUTED)
        for item in (self.illustration, self.empty_title, self.hint):
            box.addWidget(item, 0, Qt.AlignHCenter)
        box.addStretch(6)
        return self.empty

    def set_illustrations(self, theme):
        self.calendar.landscape.load(str(ASSETS / f"{theme}.svg"))
        self.illustration.load(str(ASSETS / f"empty-{theme}.svg"))

    def check_today(self):
        today = date.today()
        if self.last_today == today or QApplication.activeModalWidget():
            return
        theme = weekly_theme(today)
        if theme != weekly_theme(self.last_today):
            self.set_illustrations(theme)
        if self.day == self.last_today and not self.input.text() and not self.attachments.images:
            self.day = today
        self.last_today = today
        self.refresh()

    def select_day(self, day):
        self.tabs.button(0).setChecked(True)
        self.scroll.verticalScrollBar().setValue(0)
        self.refresh(day)

    def refresh(self, day=None):
        day = day or self.day
        try:
            tasks = self.store.for_day(day)
            thumbnails = self.store.thumbnails_for_day(day)
            self.calendar.refresh(day, self.store)
        except sqlite3.Error as error:
            QMessageBox.critical(self, "无法读取任务", str(error))
            return
        self.day = day
        today = date.today()
        prefix = "" if day.year == today.year else f"{day.year}年"
        self.heading.setFont(font(20 if prefix else 27, QFont.Bold))
        self.heading.setText(f"{prefix}{day.month}月{day.day}日")
        self.weekday.setText("星期" + WEEK[day.weekday()])
        self.badge.setVisible(day == today)
        self.today.setVisible(day != today)
        self.prev_day.setEnabled(day > date.min)
        self.next_day.setEnabled(day < date.max)
        self.render_tasks(tasks, thumbnails)

    def render_tasks(self, tasks, thumbnails):
        count = len(tasks)
        done = sum(task.done for task in tasks)
        self.summary.setText(f"已完成 {done} / {count}" if count else "共 0 项")
        self.progress.setVisible(count > 0)
        self.progress.setRange(0, max(count, 1))
        self.progress.setValue(done)
        color = GREEN if done == count else BLUE
        self.progress.setStyleSheet(
            "QProgressBar {border: none; border-radius: 3px; background: #e9eef8;}"
            f"QProgressBar::chunk {{background: {color}; border-radius: 3px;}}"
        )
        while self.rows.count():
            row = self.rows.takeAt(0).widget()
            row.hide()
            row.deleteLater()
        selected_filter = self.tabs.checkedId()
        for task in tasks:
            if selected_filter and task.done != (selected_filter == 2):
                continue
            strip = None
            if task.id in thumbnails:
                strip = ImageStrip(thumbnails=thumbnails[task.id])
                strip.previewRequested.connect(lambda index, t=task: self.preview(t.id, index))
            row = TaskRow(task, strip)
            row.toggle.clicked.connect(lambda checked, t=task: self.toggle(t))
            row.edit.clicked.connect(lambda checked, t=task: self.open_editor(t))
            row.delete.clicked.connect(lambda checked, t=task, attached=strip is not None:
                                       self.remove(t, attached))
            self.rows.addWidget(row)
        occupied = bool(self.rows.count())
        self.empty.setVisible(not occupied)
        self.scroll.setVisible(occupied)
        if not occupied:
            if not count:
                title = "今天还没有任务" if self.day == date.today() else "这一天还没有任务"
                hint = "在上方输入任务，开始安排这一天吧"
            elif selected_filter == 1:
                title, hint = "全部完成了", "这一天的任务都已完成"
            else:
                title, hint = "还没有已完成的任务", "点击任务左侧的圆圈即可标记完成"
            self.empty_title.setText(title)
            self.hint.setText(hint)

    def write(self, operation, *args):
        try:
            return operation(*args)
        except KeyError:
            QMessageBox.warning(self, NAME, "这项任务已被删除，列表将刷新。")
            self.refresh()
        except (sqlite3.Error, ValueError) as error:
            QMessageBox.warning(self, "无法保存任务", str(error))
        return None

    def preview(self, task_id, index):
        try:
            data = self.store.image(task_id, index)
        except (sqlite3.Error, KeyError):
            QMessageBox.warning(self, NAME, "无法读取图片，请重新打开任务。")
            return
        preview_image(self, data)

    def quick_add(self, expand_if_empty=False):
        title = self.input.task_title(self.attachments.images)
        if title:
            task = self.write(self.store.create, title, self.day, "", self.attachments.images)
            if task:
                self.show_saved(task, new=True)
        elif expand_if_empty:
            self.open_editor()
        self.input.setFocus()

    def show_saved(self, task, new):
        if new:
            self.input.clear()
            self.attachments.clear()
        self.select_day(task.day)
        # The scroll bar range updates after Qt lays out the new list.
        QTimer.singleShot(0, lambda: self.reveal(task.id))

    def reveal(self, task_id):
        for i in range(self.rows.count()):
            row = self.rows.itemAt(i).widget()
            if row.task.id == task_id:
                if row.height() > self.scroll.viewport().height():
                    self.scroll.verticalScrollBar().setValue(row.y())
                else:
                    self.scroll.ensureWidgetVisible(row)
                break

    def open_editor(self, task: Task | None = None):
        if task:
            try:
                original = self.store.images(task.id)
            except sqlite3.Error as error:
                QMessageBox.warning(self, "无法读取任务图片", str(error))
                return
            dialog = TaskDialog(self, task.day, task.title, task.notes, editing=True, images=original)
        else:
            dialog = TaskDialog(self, self.day, self.input.text(), images=self.attachments.images)
        while dialog.exec_() == QDialog.Accepted:
            day = dialog.date_edit.date().toPyDate()
            images = dialog.attachments.images
            fields = (dialog.title.task_title(images), day, dialog.notes.toPlainText().strip())
            if task:
                saved = self.write(self.store.update, task.id, *fields, images if images != original else None)
            else:
                saved = self.write(self.store.create, *fields, images)
            if saved:
                self.show_saved(saved, new=task is None)
                break
        dialog.deleteLater()

    def toggle(self, task):
        if self.write(self.store.set_done, task.id, not task.done):
            self.refresh()
            for i in range(self.rows.count()):
                row = self.rows.itemAt(i).widget()
                if row.task.id == task.id:
                    row.animate_toggle()
                    break

    def remove(self, task, has_images=False):
        question = DeleteDialog(self, task.title, has_images)
        if question.exec_() == QDialog.Accepted:
            self.write(self.store.delete, task.id)
            self.refresh()
        question.deleteLater()


def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    app = QApplication(sys.argv)
    app.setApplicationName(NAME)
    app.setDesktopFileName("rijian-todo")
    # Reuse the window on Ubuntu. Running without a session bus is also supported.
    bus = QDBusConnection.sessionBus()
    if bus.isConnected() and not bus.registerService(SERVICE):
        if bus.interface().isServiceRegistered(SERVICE).value():
            bus.send(QDBusMessage.createSignal("/", SERVICE, "Activate"))
            return 0
    app.setStyle("Fusion")
    app.setFont(font())
    app.setPalette(app.style().standardPalette())
    palette = app.palette()
    palette.setColor(QPalette.PlaceholderText, QColor("#8999b2"))
    palette.setColor(QPalette.Highlight, QColor(BLUE))
    app.setPalette(palette)
    QLocale.setDefault(QLocale(QLocale.Chinese, QLocale.China))
    translator = QTranslator(app)
    translator.load("qtbase_zh_CN", QLibraryInfo.location(QLibraryInfo.TranslationsPath))
    app.installTranslator(translator)
    path = Path(QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation))
    try:
        store = TaskStore(path / "rijian-todo" / "tasks.sqlite3")
    except (OSError, sqlite3.Error) as error:
        QMessageBox.critical(None, "无法打开本地任务库", str(error))
        return 1
    try:
        window = MainWindow(store)
        if bus.isConnected():
            bus.connect("", "/", SERVICE, "Activate", window.present)
        window.show()
        return app.exec_()
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main())
