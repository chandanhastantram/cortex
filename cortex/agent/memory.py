"""
Cortex Memory System
---
SQLite-backed conversation history with simple TF-IDF RAG for recall.
"""
from __future__ import annotations

import json
import math
import re
import time
import uuid
from collections import Counter
from pathlib import Path

import aiosqlite

from cortex.utils.logger import log


class Memory:
    """Persistent conversation memory with RAG-lite search."""

    def __init__(self, db_path: str, max_context: int = 50, rag_top_k: int = 5):
        self.db_path = db_path
        self.max_context = max_context
        self.rag_top_k = rag_top_k
        self._db: aiosqlite.Connection | None = None

    async def init(self):
        """Initialize database schema."""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.db_path)
        await self._db.executescript("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT DEFAULT '',
                created_at REAL,
                updated_at REAL,
                metadata TEXT DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                timestamp REAL NOT NULL,
                tokens INTEGER DEFAULT 0,
                metadata TEXT DEFAULT '{}',
                FOREIGN KEY (conversation_id) REFERENCES conversations(id)
            );

            CREATE TABLE IF NOT EXISTS summaries (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                summary TEXT NOT NULL,
                message_range TEXT NOT NULL,
                created_at REAL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id)
            );

            CREATE INDEX IF NOT EXISTS idx_messages_conv
                ON messages(conversation_id, timestamp);
            CREATE INDEX IF NOT EXISTS idx_messages_content
                ON messages(content);
        """)
        await self._db.commit()
        log.info("[green]Memory initialized[/] 📚")

    async def close(self):
        if self._db:
            await self._db.close()

    # ── Conversations ────────────────────────────────────────────
    async def create_conversation(self, title: str = "") -> str:
        now = time.time()
        conv_id = str(uuid.uuid4())[:8]
        await self._db.execute(
            "INSERT INTO conversations (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (conv_id, title, now, now),
        )
        await self._db.commit()
        return conv_id

    async def list_conversations(self, limit: int = 50) -> list[dict]:
        cursor = await self._db.execute(
            "SELECT id, title, created_at, updated_at FROM conversations ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
        results = []
        for r in rows:
            # Get last message preview
            msg_cursor = await self._db.execute(
                "SELECT content FROM messages WHERE conversation_id = ? ORDER BY timestamp DESC LIMIT 1",
                (r[0],),
            )
            msg = await msg_cursor.fetchone()
            results.append({
                "id": r[0],
                "title": r[1] or "New Chat",
                "created_at": r[2],
                "updated_at": r[3],
                "preview": (msg[0][:80] + "...") if msg and len(msg[0]) > 80 else (msg[0] if msg else ""),
            })
        return results

    async def get_conversation_title(self, conv_id: str) -> str:
        cursor = await self._db.execute(
            "SELECT title FROM conversations WHERE id = ?", (conv_id,)
        )
        row = await cursor.fetchone()
        return row[0] if row else "New Chat"

    async def update_conversation_title(self, conv_id: str, title: str):
        await self._db.execute(
            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
            (title, time.time(), conv_id),
        )
        await self._db.commit()

    async def delete_conversation(self, conv_id: str):
        await self._db.execute("DELETE FROM messages WHERE conversation_id = ?", (conv_id,))
        await self._db.execute("DELETE FROM summaries WHERE conversation_id = ?", (conv_id,))
        await self._db.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
        await self._db.commit()

    # ── Messages ─────────────────────────────────────────────────
    async def add_message(self, conv_id: str, role: str, content: str,
                          tokens: int = 0, metadata: dict | None = None) -> str:
        msg_id = str(uuid.uuid4())[:12]
        now = time.time()
        await self._db.execute(
            "INSERT INTO messages (id, conversation_id, role, content, timestamp, tokens, metadata) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (msg_id, conv_id, role, content, now, tokens, json.dumps(metadata or {})),
        )
        await self._db.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conv_id)
        )
        await self._db.commit()
        return msg_id

    async def get_messages(self, conv_id: str, limit: int | None = None) -> list[dict]:
        lim = limit or self.max_context
        cursor = await self._db.execute(
            "SELECT id, role, content, timestamp, tokens FROM messages "
            "WHERE conversation_id = ? ORDER BY timestamp DESC LIMIT ?",
            (conv_id, lim),
        )
        rows = await cursor.fetchall()
        return [
            {"id": r[0], "role": r[1], "content": r[2], "timestamp": r[3], "tokens": r[4]}
            for r in reversed(rows)
        ]

    async def get_context_messages(self, conv_id: str) -> list[dict]:
        """Get messages formatted for the AI model context."""
        messages = await self.get_messages(conv_id)
        return [{"role": m["role"], "content": m["content"]} for m in messages]

    # ── RAG Search ───────────────────────────────────────────────
    async def search(self, query: str, limit: int | None = None) -> list[dict]:
        """Simple TF-IDF-like search across all messages."""
        top_k = limit or self.rag_top_k
        query_tokens = _tokenize(query)
        if not query_tokens:
            return []

        # Fetch all messages (for a personal assistant, corpus is small enough)
        cursor = await self._db.execute(
            "SELECT id, conversation_id, role, content, timestamp FROM messages "
            "WHERE role IN ('user', 'assistant') ORDER BY timestamp DESC LIMIT 1000"
        )
        rows = await cursor.fetchall()
        if not rows:
            return []

        # Compute IDF
        doc_count = len(rows)
        doc_freq: Counter = Counter()
        doc_tokens_list = []
        for r in rows:
            tokens = set(_tokenize(r[3]))
            doc_tokens_list.append(tokens)
            for t in tokens:
                doc_freq[t] += 1

        # Score each document
        scored = []
        for i, r in enumerate(rows):
            tokens = doc_tokens_list[i]
            score = 0.0
            for qt in query_tokens:
                if qt in tokens:
                    idf = math.log((doc_count + 1) / (doc_freq.get(qt, 0) + 1))
                    score += idf
            if score > 0:
                scored.append((score, {
                    "id": r[0],
                    "conversation_id": r[1],
                    "role": r[2],
                    "content": r[3],
                    "timestamp": r[4],
                    "score": round(score, 3),
                }))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [s[1] for s in scored[:top_k]]

    # ── Stats ────────────────────────────────────────────────────
    async def stats(self) -> dict:
        conv_cursor = await self._db.execute("SELECT COUNT(*) FROM conversations")
        msg_cursor = await self._db.execute("SELECT COUNT(*) FROM messages")
        token_cursor = await self._db.execute("SELECT COALESCE(SUM(tokens), 0) FROM messages")
        conv_count = (await conv_cursor.fetchone())[0]
        msg_count = (await msg_cursor.fetchone())[0]
        token_count = (await token_cursor.fetchone())[0]
        return {
            "conversations": conv_count,
            "messages": msg_count,
            "total_tokens": token_count,
        }


def _tokenize(text: str) -> list[str]:
    """Simple word tokenizer."""
    text = text.lower()
    text = re.sub(r'[^\w\s]', ' ', text)
    return [w for w in text.split() if len(w) > 2]
