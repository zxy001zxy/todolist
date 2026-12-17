import sqlite3
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from task_store import Task, TaskImage, TaskStore


TODAY = date(2026, 12, 17)
TOMORROW = date(2026, 12, 18)
FIRST = TaskImage(b"image\x00\xff", b"thumb\x00\xff")
SECOND = TaskImage(b"second image", b"second thumb")


class TaskImageTests(unittest.TestCase):
    def test_existing_database_and_reopen(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "tasks.sqlite3"
            with closing(sqlite3.connect(path)) as db:
                db.executescript("""
                    CREATE TABLE tasks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        title TEXT NOT NULL, day TEXT NOT NULL, notes TEXT NOT NULL,
                        done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1))
                    );
                    INSERT INTO tasks VALUES (7, '旧任务', '2026-12-17', '备注', 1);
                """)
            original = Task(7, "旧任务", TODAY, "备注", True)
            with closing(TaskStore(path)) as store:
                self.assertEqual(store.for_day(TODAY), [original])
                self.assertEqual(store.images(7), [])
                store.update(7, "旧任务", TODAY, "备注", [FIRST, SECOND])
            with closing(TaskStore(path)) as store:
                self.assertEqual(store.for_day(TODAY), [original])
                self.assertEqual(store.images(7), [FIRST, SECOND])
                self.assertEqual(store.image(7, 1), SECOND.data)
                with self.assertRaises(KeyError):
                    store.image(7, 2)

    def test_order_move_replace_clear_and_cascade(self):
        with closing(TaskStore(":memory:")) as store:
            a = store.create("截图", TODAY, images=[SECOND, FIRST])
            b = store.create("另一张", TODAY, images=[FIRST])
            store.create("文字", TODAY)
            self.assertEqual(store.thumbnails_for_day(TODAY), {
                a.id: [SECOND.thumbnail, FIRST.thumbnail],
                b.id: [FIRST.thumbnail],
            })
            store.set_done(a.id, True)
            store.update(a.id, "改天", TOMORROW)
            self.assertEqual(store.images(a.id), [SECOND, FIRST])
            self.assertEqual(store.thumbnails_for_day(TODAY), {b.id: [FIRST.thumbnail]})
            self.assertEqual(store.thumbnails_for_day(TOMORROW), {
                a.id: [SECOND.thumbnail, FIRST.thumbnail],
            })
            store.update(a.id, "保留一张", TOMORROW, images=[FIRST])
            self.assertEqual(store.images(a.id), [FIRST])
            store.update(a.id, "清空", TOMORROW, images=[])
            self.assertEqual(store.images(a.id), [])
            store.delete(b.id)
            self.assertEqual(store.images(b.id), [])
            with self.assertRaises(KeyError):
                store.image(b.id, 0)

    def test_invalid_image_rolls_back_entire_save(self):
        with closing(TaskStore(":memory:")) as store:
            invalid = [SECOND, TaskImage(b"", b"thumbnail")]
            with self.assertRaises(sqlite3.IntegrityError):
                store.create("新增失败", TODAY, images=invalid)
            self.assertEqual(store.for_day(TODAY), [])
            task = store.create("保留原任务", TODAY, images=[FIRST])
            with self.assertRaises(sqlite3.IntegrityError):
                store.update(task.id, "更新失败", TOMORROW, images=invalid)
            self.assertEqual(store.for_day(TODAY), [task])
            self.assertEqual(store.images(task.id), [FIRST])
