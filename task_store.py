"""Local SQLite storage for dated tasks."""

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path


@dataclass(frozen=True)
class Task:
    id: int
    title: str
    day: date
    notes: str
    done: bool


@dataclass(frozen=True)
class TaskImage:
    data: bytes
    thumbnail: bytes


def _task(row: tuple) -> Task:
    task_id, title, day, notes, done = row
    return Task(task_id, title, date.fromisoformat(day), notes, bool(done))


def _title(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("任务标题不能为空")
    return value


class TaskStore:
    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path)
        try:
            self._db.execute("PRAGMA foreign_keys = ON")
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    day TEXT NOT NULL,
                    notes TEXT NOT NULL,
                    done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1))
                )
            """)
            self._db.execute(
                "CREATE INDEX IF NOT EXISTS tasks_by_day ON tasks(day, done)"
            )
            self._db.execute("""
                CREATE TABLE IF NOT EXISTS task_images (
                    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                    position INTEGER NOT NULL,
                    thumbnail BLOB NOT NULL CHECK (length(thumbnail) > 0),
                    data BLOB NOT NULL CHECK (length(data) > 0),
                    PRIMARY KEY (task_id, position)
                )
            """)
        except sqlite3.Error:
            self.close()
            raise

    def close(self) -> None:
        self._db.close()

    def _insert_images(self, task_id: int, images: Iterable[TaskImage]) -> None:
        self._db.executemany(
            """INSERT INTO task_images (task_id, position, thumbnail, data)
               VALUES (?, ?, ?, ?)""",
            ((task_id, i, image.thumbnail, image.data) for i, image in enumerate(images)),
        )

    def create(
        self, title: str, day: date, notes: str = "", images: Iterable[TaskImage] = (),
    ) -> Task:
        with self._db:
            row = self._db.execute(
                """INSERT INTO tasks (title, day, notes) VALUES (?, ?, ?)
                   RETURNING id, title, day, notes, done""",
                (_title(title), day.isoformat(), notes),
            ).fetchone()
            task = _task(row)
            self._insert_images(task.id, images)
            return task

    def _change(self, sql: str, task_id: int, *values) -> Task:
        row = self._db.execute(
            sql + " WHERE id = ? RETURNING id, title, day, notes, done",
            (*values, task_id),
        ).fetchone()
        if row is None:
            raise KeyError(task_id)
        return _task(row)

    def update(
        self, task_id: int, title: str, day: date, notes: str = "",
        images: Iterable[TaskImage] | None = None,
    ) -> Task:
        """Keep existing images when omitted, or replace them in the same transaction."""
        with self._db:
            task = self._change(
                "UPDATE tasks SET title = ?, day = ?, notes = ?",
                task_id, _title(title), day.isoformat(), notes,
            )
            if images is not None:
                self._db.execute("DELETE FROM task_images WHERE task_id = ?", (task_id,))
                self._insert_images(task_id, images)
            return task

    def set_done(self, task_id: int, done: bool) -> Task:
        with self._db:
            return self._change("UPDATE tasks SET done = ?", task_id, done)

    def delete(self, task_id: int) -> None:
        with self._db:
            self._change("DELETE FROM tasks", task_id)

    def images(self, task_id: int) -> list[TaskImage]:
        rows = self._db.execute(
            "SELECT data, thumbnail FROM task_images WHERE task_id = ? ORDER BY position",
            (task_id,),
        )
        return [TaskImage(*row) for row in rows]

    def image(self, task_id: int, index: int) -> bytes:
        row = self._db.execute(
            "SELECT data FROM task_images WHERE task_id = ? AND position = ?",
            (task_id, index),
        ).fetchone()
        if row is None:
            raise KeyError((task_id, index))
        return row[0]

    def thumbnails_for_day(self, day: date) -> dict[int, list[bytes]]:
        rows = self._db.execute(
            """SELECT task_id, thumbnail FROM tasks JOIN task_images ON tasks.id = task_id
               WHERE day = ? ORDER BY task_id, position""",
            (day.isoformat(),),
        )
        result = {}
        for task_id, thumbnail in rows:
            result.setdefault(task_id, []).append(thumbnail)
        return result

    def for_day(self, day: date) -> list[Task]:
        rows = self._db.execute(
            """SELECT id, title, day, notes, done FROM tasks
               WHERE day = ? ORDER BY done, id""",
            (day.isoformat(),),
        )
        return [_task(row) for row in rows]

    def counts(self, start: date, end: date) -> dict[date, tuple[int, int]]:
        """Return (total, completed) for each occupied date in the inclusive range."""
        rows = self._db.execute(
            """SELECT day, COUNT(*), SUM(done) FROM tasks
               WHERE day BETWEEN ? AND ? GROUP BY day""",
            (start.isoformat(), end.isoformat()),
        )
        return {date.fromisoformat(day): (total, done) for day, total, done in rows}
