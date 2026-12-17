"""Small, reusable controls for the desktop task list."""

from calendar import monthrange
from datetime import date
from functools import lru_cache
from math import ceil
from pathlib import Path

from PyQt5.QtCore import (
    QAbstractAnimation, QDate, QEasingCurve, QRect, QRectF, QSize,
    Qt, QPropertyAnimation, QVariantAnimation, pyqtSignal,
)
from PyQt5.QtGui import (
    QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QTextCharFormat,
    QTextCursor, QTextDocument, QTextOption,
)
from PyQt5.QtSvg import QSvgRenderer, QSvgWidget
from PyQt5.QtWidgets import (
    QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

from task_store import Task

ASSETS = Path(__file__).resolve().parent / "assets"
BLUE = "#406ded"
GREEN = "#24aa8b"
INK = "#1c2b46"
MUTED = "#74839e"
WEEK = "一二三四五六日"
WEEKLY_THEMES = ("lake", "camp", "garden", "orbit", "coast", "balloon", "snow", "city")


def weekly_theme(today: date) -> str:
    """Use a continuous Monday-based week number, even across New Year."""
    # Python's ordinal 1 is a Monday.
    week = (today.toordinal() - 1) // 7
    return WEEKLY_THEMES[week % len(WEEKLY_THEMES)]


# Stroke icons share a 24-unit grid.
SHAPES = {
    "back": "M15 6l-6 6 6 6",
    "next": "M9 6l6 6-6 6",
    "plus": "M12 5v14M5 12h14",
    "close": "M6 6l12 12M6 18L18 6",
    "expand": "M14 4h6v6m0-6-7 7M4 14v6h6m-6 0 7-7",
    "pin": "M14 3l7 7-2 2-2-1-4 5v3l-1 1-8-8 1-1h3l5-4-1-2Z M8 16l-5 5",
    "calendar": "M7 3v4m10-4v4M4 10h16M6 5h12q3 0 3 3v10q0 3-3 3H6q-3 0-3-3V8q0-3 3-3Z",
    "edit": "M14 5l5 5M4 20l5-1L20 8q2-2 0-4t-4 0L5 15Z",
    "delete": "M3 6h18M9 6V3h6v3M5 6l1 13q0 2 2 2h8q2 0 2-2l1-13M10 10v7m4-7v7",
    "open": "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0",
    "done": "M7.5 12l3.1 3.1 6.3-6.4",
}


@lru_cache(maxsize=48)
def icon(name, color=MUTED, size=20):
    circle = f'<circle cx="12" cy="12" r="11" fill="{BLUE}"/>' if name == "done" else ""
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
        {circle}<path d="{SHAPES[name]}" fill="none" stroke="{color}" stroke-width="2"
        stroke-linecap="round" stroke-linejoin="round"/></svg>'''
    pixmap = QPixmap(size * 2, size * 2)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    pixmap.setDevicePixelRatio(2)
    return QIcon(pixmap)


def font(size=14, weight=QFont.Normal, family="Noto Sans CJK SC"):
    result = QFont(family)
    result.setPixelSize(size)
    result.setWeight(weight)
    return result


def label(text, size=14, color=INK, weight=QFont.Normal):
    result = QLabel()
    result.setTextFormat(Qt.PlainText)
    result.setText(text)
    result.setFont(font(size, weight))
    result.setStyleSheet(f"color: {color};")
    return result


def art(name, w, h):
    result = QSvgWidget(str(ASSETS / f"{name}.svg"))
    result.setFixedSize(w, h)
    return result


class FeedbackButton(QPushButton):
    """Paint a short highlight inside the button, without moving its hit area."""

    def __init__(self, text=""):
        super().__init__(text)
        self.ripple = None
        self._press_point = None
        self.pressed.connect(self.pulse)

    def mousePressEvent(self, event):
        self._press_point = event.localPos()
        super().mousePressEvent(event)
        self._press_point = None

    def pulse(self):
        if self.ripple is None:
            self.ripple = QVariantAnimation(self)
            self.ripple.setDuration(280)
            self.ripple.setStartValue(0.0)
            self.ripple.setEndValue(1.0)
            self.ripple.valueChanged.connect(self.update)
        self._origin = self._press_point or QRectF(self.rect()).center()
        self.ripple.stop()
        self.ripple.start()

    def paint_pulse(self, painter, *, circle=False, light=False):
        if self.ripple is None or self.ripple.state() != QAbstractAnimation.Running:
            return
        progress = self.ripple.currentValue()
        radius = (1 - (1 - progress) ** 3) * max(self.width(), self.height())
        shape = QPainterPath()
        if circle:
            shape.addEllipse(QRectF(1.5, 2.5, 33, 33))
        else:
            shape.addRoundedRect(QRectF(self.rect()), 7, 7)
        painter.setClipPath(shape)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("white" if light else BLUE))
        painter.setOpacity((0.33 if light else 0.18) * (1 - progress))
        painter.drawEllipse(self._origin, radius, radius)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.ripple is not None and self.ripple.state() == QAbstractAnimation.Running:
            light = self.objectName() == "primary" or (self.objectName() == "pin" and self.isChecked())
            self.paint_pulse(QPainter(self), light=light)


def button(text="", kind="plain", tip=""):
    result = FeedbackButton(text)
    result.setObjectName(kind)
    result.setFont(font(14, QFont.Medium))
    result.setCursor(Qt.PointingHandCursor)
    result.setAutoDefault(False)
    if tip:
        result.setToolTip(tip)
        result.setAccessibleName(tip)
    return result


def tool(name, tip, size=18, color=MUTED, kind="tool"):
    result = button(kind=kind, tip=tip)
    result.setIcon(icon(name, color, size))
    result.setIconSize(QSize(size, size))
    result.setFixedSize(32, 32)
    return result


class FilterBar(QFrame):
    """Slide the underline to the new tab without delaying list filtering."""

    def __init__(self):
        super().__init__()
        self.setObjectName("filters")
        self.tabs = QButtonGroup(self)
        self.line = QWidget(self)
        self.line.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.line.setStyleSheet(f"background: {BLUE};")
        self.motion = QPropertyAnimation(self.line, b"geometry", self)
        self.motion.setDuration(175)
        self.motion.setEasingCurve(QEasingCurve.OutCubic)
        self.tabs.buttonToggled.connect(self.select_tab)

    def line_rect(self, tab):
        return QRect(tab.x(), self.height() - 2, tab.width(), 2)

    def select_tab(self, tab, checked):
        if not checked or not self.isVisible():
            return
        self.motion.stop()
        self.motion.setStartValue(self.line.geometry())
        self.motion.setEndValue(self.line_rect(tab))
        self.motion.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.motion.stop()
        self.line.setGeometry(self.line_rect(self.tabs.checkedButton()))
        self.line.raise_()


class DayButton(FeedbackButton):
    """A selectable day with a dot for the tasks scheduled on it."""

    def __init__(self):
        super().__init__()
        self.day = None
        self.setFixedSize(36, 38)
        self.setCursor(Qt.PointingHandCursor)

    def show_day(self, day, selected, stats):
        self.day = day
        self.setEnabled(day is not None)
        if not day:
            self.setToolTip("")
            return
        self.selected = day == selected
        self.current = day == date.today()
        self.adjacent = day.month != selected.month
        total, completed = stats
        self.dot = (GREEN if completed == total else BLUE) if total else None
        description = f"{day.month}月{day.day}日"
        if total:
            description += f"，{total - completed} 项待办，{completed} 项已完成"
        self.setAccessibleName(description)
        self.setToolTip(description)
        self.update()

    def paintEvent(self, event):
        if not self.day:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        if self.selected:
            painter.setBrush(QColor(BLUE))
        elif self.underMouse() or self.hasFocus():
            painter.setBrush(QColor("#dfebff"))
        if self.current and not self.selected:
            painter.setPen(QPen(QColor(BLUE), 1.3))
        painter.drawEllipse(QRectF(1.5, 2.5, 33, 33))
        color = "#afbbcf" if self.adjacent else INK
        painter.setPen(QColor("white" if self.selected else BLUE if self.current else color))
        painter.setFont(font(15, QFont.Bold if self.selected else QFont.Medium, "Lato"))
        painter.drawText(self.rect(), Qt.AlignCenter, str(self.day.day))
        if self.dot:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("white" if self.selected else self.dot))
            painter.drawEllipse(QRectF(16, 29, 4, 4))
        self.paint_pulse(painter, circle=True, light=self.selected)


class Sidebar(QFrame):
    picked = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.setObjectName("sidebar")
        self.setFixedWidth(300)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        brand = QHBoxLayout()
        brand.setContentsMargins(26, 28, 21, 0)
        brand.setSpacing(10)
        brand.addWidget(art("rijian", 36, 36))
        brand.addWidget(label("日笺清单", 20, INK, QFont.Bold))
        brand.addStretch()
        layout.addLayout(brand)
        header = QHBoxLayout()
        header.setContentsMargins(29, 32, 21, 10)
        self.month = label("", 16, INK, QFont.Bold)
        header.addWidget(self.month)
        header.addStretch()
        self.previous = tool("back", "上个月", color=INK)
        self.next = tool("next", "下个月", color=INK)
        self.previous.clicked.connect(lambda: self.shift_month(-1))
        self.next.clicked.connect(lambda: self.shift_month(1))
        header.addWidget(self.previous)
        header.addWidget(self.next)
        layout.addLayout(header)

        grid = QGridLayout()
        grid.setContentsMargins(17, 0, 17, 0)
        grid.setSpacing(0)
        for column, name in enumerate(WEEK):
            day_label = label(name, 13, MUTED)
            day_label.setFixedHeight(34)
            grid.addWidget(day_label, 0, column, Qt.AlignCenter)
        self.days = []
        for i in range(42):
            day = DayButton()
            day.clicked.connect(lambda checked, b=day: self.picked.emit(b.day))
            grid.addWidget(day, i // 7 + 1, i % 7, Qt.AlignCenter)
            self.days.append(day)
        layout.addLayout(grid)
        key = QHBoxLayout()
        key.setContentsMargins(0, 14, 0, 0)
        key.setSpacing(7)
        key.addStretch()
        for color, title in [(BLUE, "有待办"), (GREEN, "全部完成")]:
            dot = QWidget()
            dot.setFixedSize(7, 7)
            dot.setStyleSheet(f"background: {color}; border-radius: 3px;")
            key.addWidget(dot)
            key.addWidget(label(title, 12, "#677995"))
            if color == BLUE:
                key.addSpacing(14)
        key.addStretch()
        layout.addLayout(key)
        layout.addSpacing(12)
        layout.addStretch()
        self.landscape = QSvgWidget()
        self.landscape.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        layout.addWidget(self.landscape)

    def shift_month(self, delta):
        self.picked.emit(QDate(self.selected).addMonths(delta).toPyDate())

    def refresh(self, selected, store):
        weekday, length = monthrange(selected.year, selected.month)
        start = selected.replace(day=1).toordinal() - weekday
        visible = 42 if weekday + length > 35 else 35
        end = min(start + visible - 1, date.max.toordinal())
        counts = store.counts(date.fromordinal(start), date.fromordinal(end))
        self.selected = selected
        self.month.setText(f"{selected.year}年{selected.month}月")
        self.previous.setEnabled((selected.year, selected.month) > (1, 1))
        self.next.setEnabled((selected.year, selected.month) < (9999, 12))
        for i, button_day in enumerate(self.days):
            day = date.fromordinal(start + i) if start + i <= end else None
            button_day.setVisible(i < visible)
            button_day.show_day(day, selected, counts.get(day, (0, 0)))


class CalendarDrawer(QWidget):
    """Clip a sliding calendar without squeezing the date grid during the animation."""

    def __init__(self):
        super().__init__()
        self.panel = Sidebar()
        self.panel.setParent(self)
        self.snapshot = None
        self.setFixedWidth(0)
        self.hide()

    def begin_slide(self, height):
        # A single full-width paint replaces the day grid and SVG paints per frame.
        self.panel.resize(self.panel.width(), height)
        self.snapshot = self.panel.grab()
        self.panel.hide()

    def end_slide(self):
        self.snapshot = None
        self.panel.show()
        self.update()

    def paintEvent(self, event):
        if self.snapshot is not None:
            painter = QPainter(self)
            painter.drawPixmap(self.width() - self.panel.width(), 0, self.snapshot)

    def resizeEvent(self, event):
        self.panel.setGeometry(self.width() - self.panel.width(), 0,
                               self.panel.width(), self.height())
        super().resizeEvent(event)


class TaskText(FeedbackButton):
    """Use the same plain text layout for measuring and painting the entire task."""

    def __init__(self, task):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("编辑任务 " + task.title)
        self.setAccessibleDescription(task.notes)
        self.document = QTextDocument(self)
        self.document.setDocumentMargin(0)
        self.document.setUndoRedoEnabled(False)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.document.setDefaultTextOption(option)
        cursor = QTextCursor(self.document)
        title_font = font(15, QFont.Medium)
        title_font.setStrikeOut(task.done)
        style = QTextCharFormat()
        style.setFont(title_font)
        style.setForeground(QColor("#8796ae" if task.done else INK))
        cursor.insertText(task.title, style)
        if task.notes:
            style.setFont(font(13))
            style.setForeground(QColor(MUTED))
            cursor.insertText("\n" + task.notes, style)
        self.setFixedHeight(38)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.document.setTextWidth(max(1, self.width() - 2))
            self.setFixedHeight(max(38, ceil(self.document.size().height()) + 8))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.save()
        painter.translate(1, (self.height() - self.document.size().height()) / 2)
        self.document.drawContents(painter)
        painter.restore()
        if self.hasFocus():
            painter.setPen(QColor(BLUE))
            painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        self.paint_pulse(painter)


class TaskRow(QFrame):
    def __init__(self, task: Task, attachments=None):
        super().__init__()
        self.task = task
        self.setObjectName("taskRow")
        layout = QHBoxLayout(self)
        layout.setSpacing(5)
        layout.setContentsMargins(0, 11, 4, 11)
        if task.done:
            self.toggle = tool("done", "标为待办", 22, "white")
        else:
            self.toggle = tool("open", "标为已完成", 22, "#a6b5cf")
        layout.addWidget(self.toggle, 0, Qt.AlignTop)
        details = QVBoxLayout()
        details.setSpacing(0)
        self.content = TaskText(task)
        details.addWidget(self.content)
        self.attachments = attachments
        if attachments is not None:
            details.addWidget(attachments)
        layout.addLayout(details, 1)
        self.edit = tool("edit", "编辑任务", 17)
        self.delete = tool("delete", "删除任务", 17, kind="delete")
        layout.addWidget(self.edit, 0, Qt.AlignTop)
        layout.addWidget(self.delete, 0, Qt.AlignTop)
        self.content.clicked.connect(self.edit.click)

    def animate_toggle(self):
        # The old row is replaced when completion reorders the list.
        motion = QPropertyAnimation(self.toggle, b"iconSize", self.toggle)
        motion.setDuration(210)
        motion.setStartValue(QSize(12, 12))
        motion.setKeyValueAt(0.55, QSize(25, 25))
        motion.setEndValue(QSize(22, 22))
        motion.setEasingCurve(QEasingCurve.OutQuad)
        motion.start(QAbstractAnimation.DeleteWhenStopped)
