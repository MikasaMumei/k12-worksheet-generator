from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .schemas import Lesson, lesson_from_dict


class LessonStore:
    def __init__(self, database_path: Path) -> None:
        database_path.parent.mkdir(parents=True, exist_ok=True)
        self.database_path = database_path
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS lessons (
                    id TEXT NOT NULL,
                    revision INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    difficulty TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    PRIMARY KEY (id, revision)
                )
                """
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.database_path)

    def save(self, lesson: Lesson) -> None:
        payload = json.dumps(lesson.to_dict(), ensure_ascii=False)
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO lessons VALUES (?, ?, ?, ?, ?)",
                (lesson.id, lesson.revision, lesson.created_at, lesson.request.difficulty, payload),
            )

    def get(self, lesson_id: str, revision: int | None = None) -> Lesson | None:
        query = "SELECT payload FROM lessons WHERE id = ?"
        parameters: tuple[object, ...] = (lesson_id,)
        if revision is not None:
            query += " AND revision = ?"
            parameters += (revision,)
        else:
            query += " ORDER BY revision DESC LIMIT 1"
        with self._connect() as connection:
            row = connection.execute(query, parameters).fetchone()
        return lesson_from_dict(json.loads(row[0])) if row else None

    def list_recent(self, limit: int = 20) -> list[dict[str, object]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT l.id, l.revision, l.created_at, l.difficulty, l.payload
                FROM lessons l
                JOIN (
                    SELECT id, MAX(revision) AS revision FROM lessons GROUP BY id
                ) latest ON latest.id = l.id AND latest.revision = l.revision
                ORDER BY l.created_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        result = []
        for lesson_id, revision, created_at, difficulty, payload in rows:
            title = json.loads(payload).get("title", "未命名讲义")
            result.append(
                {
                    "id": lesson_id,
                    "revision": revision,
                    "created_at": created_at,
                    "difficulty": difficulty,
                    "title": title,
                }
            )
        return result

    def revisions(self, lesson_id: str) -> list[dict]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT revision, created_at, payload FROM lessons WHERE id = ? ORDER BY revision DESC",
                (lesson_id,),
            ).fetchall()
        return [{"revision": r, "created_at": date,
                 "feedback": json.loads(payload).get("generation_metadata", {}).get("feedback", "")}
                for r, date, payload in rows]
