"""
Cortex Task Manager
---
Built-in personal task tracking with AI-powered reminders.
"""
from __future__ import annotations

import time
import uuid

import aiosqlite
from pathlib import Path

from cortex.utils.logger import log


class TaskManager:
    """SQLite-backed task manager."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._db: aiosqlite.Connection | None = None

    async def init(self):
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.db_path)
        await self._db.executescript("""
            CREATE TABLE IF NOT EXISTS tasks (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                status TEXT DEFAULT 'todo',
                priority TEXT DEFAULT 'medium',
                due_date REAL,
                created_at REAL,
                updated_at REAL,
                tags TEXT DEFAULT '[]',
                metadata TEXT DEFAULT '{}'
            );
            CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
        """)
        await self._db.commit()
        log.info("[green]Task manager initialized[/] ✅")

    async def close(self):
        if self._db:
            await self._db.close()

    async def add(self, title: str, description: str = "",
                  priority: str = "medium", due_date: float | None = None,
                  tags: list[str] | None = None) -> dict:
        import json
        task_id = str(uuid.uuid4())[:8]
        now = time.time()
        await self._db.execute(
            "INSERT INTO tasks (id, title, description, status, priority, due_date, "
            "created_at, updated_at, tags) VALUES (?, ?, ?, 'todo', ?, ?, ?, ?, ?)",
            (task_id, title, description, priority, due_date, now, now,
             json.dumps(tags or [])),
        )
        await self._db.commit()
        return await self.get(task_id)

    async def get(self, task_id: str) -> dict | None:
        import json
        cursor = await self._db.execute(
            "SELECT id, title, description, status, priority, due_date, created_at, updated_at, tags "
            "FROM tasks WHERE id = ?", (task_id,)
        )
        row = await cursor.fetchone()
        if not row:
            return None
        return {
            "id": row[0], "title": row[1], "description": row[2],
            "status": row[3], "priority": row[4], "due_date": row[5],
            "created_at": row[6], "updated_at": row[7],
            "tags": json.loads(row[8]) if row[8] else [],
        }

    async def list_tasks(self, status: str | None = None, limit: int = 100) -> list[dict]:
        import json
        if status:
            cursor = await self._db.execute(
                "SELECT id, title, description, status, priority, due_date, created_at, updated_at, tags "
                "FROM tasks WHERE status = ? ORDER BY priority DESC, created_at DESC LIMIT ?",
                (status, limit),
            )
        else:
            cursor = await self._db.execute(
                "SELECT id, title, description, status, priority, due_date, created_at, updated_at, tags "
                "FROM tasks ORDER BY CASE status WHEN 'todo' THEN 0 WHEN 'in_progress' THEN 1 "
                "WHEN 'done' THEN 2 END, priority DESC, created_at DESC LIMIT ?",
                (limit,),
            )
        rows = await cursor.fetchall()
        return [{
            "id": r[0], "title": r[1], "description": r[2],
            "status": r[3], "priority": r[4], "due_date": r[5],
            "created_at": r[6], "updated_at": r[7],
            "tags": json.loads(r[8]) if r[8] else [],
        } for r in rows]

    async def update(self, task_id: str, **kwargs) -> dict | None:
        import json
        allowed = {"title", "description", "status", "priority", "due_date", "tags"}
        updates = {k: v for k, v in kwargs.items() if k in allowed and v is not None}
        if not updates:
            return await self.get(task_id)

        if "tags" in updates:
            updates["tags"] = json.dumps(updates["tags"])

        updates["updated_at"] = time.time()
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [task_id]

        await self._db.execute(f"UPDATE tasks SET {set_clause} WHERE id = ?", values)
        await self._db.commit()
        return await self.get(task_id)

    async def delete(self, task_id: str) -> bool:
        cursor = await self._db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        await self._db.commit()
        return cursor.rowcount > 0

    async def stats(self) -> dict:
        cursor = await self._db.execute(
            "SELECT status, COUNT(*) FROM tasks GROUP BY status"
        )
        rows = await cursor.fetchall()
        result = {"todo": 0, "in_progress": 0, "done": 0, "total": 0}
        for status, count in rows:
            result[status] = count
            result["total"] += count
        return result
