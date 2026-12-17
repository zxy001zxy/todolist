import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from task_store import Task, TaskStore


LEAP_DAY = date(2028, 2, 29)
MARCH = date(2028, 3, 1)


class TaskStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = TaskStore(":memory:")
        self.addCleanup(self.store.close)

    def test_date_filter_and_order(self):
        self.assertEqual(self.store.for_day(LEAP_DAY), [])
        a, b, c, d = [self.store.create("同名任务", LEAP_DAY) for _ in range(4)]
        other = self.store.create("明天", MARCH)
        c = self.store.set_done(c.id, True)
        a = self.store.set_done(a.id, True)
        self.assertEqual(self.store.for_day(LEAP_DAY), [b, d, a, c])
        self.assertEqual(self.store.for_day(MARCH), [other])
        a = self.store.set_done(a.id, False)
        self.assertEqual(self.store.for_day(LEAP_DAY), [a, b, d, c])

    def test_move_completed_task(self):
        task = self.store.create("  原题  ", LEAP_DAY)
        self.assertEqual(task, Task(task.id, "原题", LEAP_DAY, "", False))
        self.store.set_done(task.id, True)
        edited = self.store.update(task.id, "新标题", MARCH, "一\n二")
        self.assertEqual(edited, Task(task.id, "新标题", MARCH, "一\n二", True))
        self.assertEqual(self.store.for_day(LEAP_DAY), [])
        self.assertEqual(self.store.for_day(MARCH), [edited])
        self.assertEqual(self.store.counts(LEAP_DAY, MARCH), {MARCH: (1, 1)})

    def test_counts_include_both_endpoints_and_skip_empty_days(self):
        start, end = date(2026, 12, 31), date(2027, 1, 2)
        self.store.create("区间前", date(2026, 12, 30))
        self.store.create("区间后", date(2027, 1, 3))
        done = self.store.create("已完成", start)
        self.store.set_done(done.id, True)
        self.store.create("待办", start)
        self.store.create("下个月", end)
        self.assertEqual(self.store.counts(start, end), {start: (2, 1), end: (1, 0)})
        self.assertEqual(self.store.counts(end, end), {end: (1, 0)})
        self.assertEqual(self.store.counts(end, start), {})

    def test_blank_title_does_not_change_data(self):
        task = self.store.create("原任务", LEAP_DAY)
        for blank in ("", " \n\t", "　"):
            with self.assertRaises(ValueError):
                self.store.create(blank, LEAP_DAY)
            with self.assertRaises(ValueError):
                self.store.update(task.id, blank, MARCH)
        self.assertEqual(self.store.for_day(LEAP_DAY), [task])
        self.assertEqual(self.store.for_day(MARCH), [])

    def test_deleted_id_cannot_modify_another_task(self):
        task = self.store.create("旧任务", LEAP_DAY)
        self.store.delete(task.id)
        self.assertEqual(self.store.counts(LEAP_DAY, MARCH), {})
        new = self.store.create("新任务", LEAP_DAY)
        with self.assertRaises(KeyError):
            self.store.set_done(task.id, True)
        with self.assertRaises(KeyError):
            self.store.update(task.id, "覆盖", MARCH)
        with self.assertRaises(KeyError):
            self.store.delete(task.id)
        self.assertEqual(self.store.for_day(LEAP_DAY), [new])

    def test_persistent_database_in_new_directory(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "本地 数据" / "tasks.sqlite3"
            store = TaskStore(path)
            try:
                task = store.create("回复 O'Neil 👋", LEAP_DAY, "第一行\n" + "备注" * 2000)
                task = store.set_done(task.id, True)
            finally:
                store.close()
            reopened = TaskStore(str(path))
            try:
                self.assertEqual(reopened.for_day(LEAP_DAY), [task])
            finally:
                reopened.close()
