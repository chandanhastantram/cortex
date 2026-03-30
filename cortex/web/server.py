"""
Cortex Web Server
---
FastAPI-based HTTP + WebSocket server serving the dashboard and API.
"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from cortex.config import CortexConfig
from cortex.agent.runtime import AgentRuntime
from cortex.tools.tasks import TaskManager
from cortex.utils.logger import log

STATIC_DIR = Path(__file__).parent / "static"


def create_app(config: CortexConfig, agent: AgentRuntime,
               task_manager: TaskManager | None = None) -> FastAPI:
    """Create the FastAPI application."""

    app = FastAPI(
        title="Cortex",
        description="Personal AI Assistant Gateway",
        version="0.1.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.gateway.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── State ────────────────────────────────────────────────────
    connected_clients: set[WebSocket] = set()

    # ── Static files ─────────────────────────────────────────────
    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    # ── Dashboard ────────────────────────────────────────────────
    @app.get("/", response_class=HTMLResponse)
    async def dashboard():
        index_path = STATIC_DIR / "index.html"
        if index_path.exists():
            return index_path.read_text(encoding="utf-8")
        return "<h1>Cortex Dashboard</h1><p>Static files not found.</p>"

    # ── Health ───────────────────────────────────────────────────
    @app.get("/api/health")
    async def health():
        mem_stats = await agent.memory.stats() if agent.memory else {}
        task_stats = await task_manager.stats() if task_manager else {}
        return {
            "status": "ok",
            "version": "0.1.0",
            "uptime_seconds": round(time.time() - app.state.start_time, 1),
            "model": f"{config.model.provider}/{config.model.model}",
            "memory": mem_stats,
            "tasks": task_stats,
            "usage": agent.model.usage.summary(),
        }

    # ── Chat API ─────────────────────────────────────────────────
    class ChatRequest(BaseModel):
        message: str
        conversation_id: str | None = None

    @app.post("/api/chat")
    async def chat(req: ChatRequest):
        result = await agent.chat(req.message, req.conversation_id)
        return result

    # ── WebSocket Chat (streaming) ───────────────────────────────
    @app.websocket("/ws/chat")
    async def ws_chat(websocket: WebSocket):
        await websocket.accept()
        connected_clients.add(websocket)
        log.info(f"[cyan]WebSocket client connected[/] ({len(connected_clients)} total)")

        try:
            while True:
                data = await websocket.receive_text()
                payload = json.loads(data)
                action = payload.get("action", "chat")

                if action == "chat":
                    message = payload.get("message", "")
                    conv_id = payload.get("conversation_id")

                    async for chunk in agent.chat_stream(message, conv_id):
                        await websocket.send_text(json.dumps(chunk))

                elif action == "list_conversations":
                    if agent.memory:
                        convs = await agent.memory.list_conversations()
                        await websocket.send_text(json.dumps({
                            "type": "conversations", "data": convs
                        }))

                elif action == "get_messages":
                    conv_id = payload.get("conversation_id", "")
                    if agent.memory and conv_id:
                        msgs = await agent.memory.get_messages(conv_id, limit=200)
                        await websocket.send_text(json.dumps({
                            "type": "messages", "data": msgs,
                            "conversation_id": conv_id,
                        }))

                elif action == "new_conversation":
                    if agent.memory:
                        conv_id = await agent.memory.create_conversation()
                        await websocket.send_text(json.dumps({
                            "type": "new_conversation", "conversation_id": conv_id,
                        }))

                elif action == "delete_conversation":
                    conv_id = payload.get("conversation_id", "")
                    if agent.memory and conv_id:
                        await agent.memory.delete_conversation(conv_id)
                        await websocket.send_text(json.dumps({
                            "type": "conversation_deleted", "conversation_id": conv_id,
                        }))

                elif action == "search_memory":
                    query = payload.get("query", "")
                    if agent.memory and query:
                        results = await agent.memory.search(query)
                        await websocket.send_text(json.dumps({
                            "type": "search_results", "data": results,
                        }))

                elif action == "health":
                    mem_stats = await agent.memory.stats() if agent.memory else {}
                    task_stats = await task_manager.stats() if task_manager else {}
                    await websocket.send_text(json.dumps({
                        "type": "health",
                        "data": {
                            "model": f"{config.model.provider}/{config.model.model}",
                            "memory": mem_stats,
                            "tasks": task_stats,
                            "usage": agent.model.usage.summary(),
                        }
                    }))

        except WebSocketDisconnect:
            connected_clients.discard(websocket)
            log.info(f"[yellow]WebSocket client disconnected[/] ({len(connected_clients)} remaining)")
        except Exception as e:
            connected_clients.discard(websocket)
            log.error(f"[red]WebSocket error: {e}[/]")

    # ── Conversations API ────────────────────────────────────────
    @app.get("/api/conversations")
    async def list_conversations():
        if not agent.memory:
            return []
        return await agent.memory.list_conversations()

    @app.get("/api/conversations/{conv_id}/messages")
    async def get_messages(conv_id: str):
        if not agent.memory:
            return []
        return await agent.memory.get_messages(conv_id, limit=200)

    @app.delete("/api/conversations/{conv_id}")
    async def delete_conversation(conv_id: str):
        if agent.memory:
            await agent.memory.delete_conversation(conv_id)
        return {"status": "deleted"}

    # ── Tasks API ────────────────────────────────────────────────
    class TaskCreate(BaseModel):
        title: str
        description: str = ""
        priority: str = "medium"
        tags: list[str] = []

    class TaskUpdate(BaseModel):
        title: str | None = None
        description: str | None = None
        status: str | None = None
        priority: str | None = None
        tags: list[str] | None = None

    @app.get("/api/tasks")
    async def list_tasks(status: str | None = None):
        if not task_manager:
            return []
        return await task_manager.list_tasks(status=status)

    @app.post("/api/tasks")
    async def create_task(req: TaskCreate):
        if not task_manager:
            raise HTTPException(400, "Task manager not enabled")
        return await task_manager.add(
            title=req.title, description=req.description,
            priority=req.priority, tags=req.tags,
        )

    @app.patch("/api/tasks/{task_id}")
    async def update_task(task_id: str, req: TaskUpdate):
        if not task_manager:
            raise HTTPException(400, "Task manager not enabled")
        result = await task_manager.update(task_id, **req.model_dump(exclude_none=True))
        if not result:
            raise HTTPException(404, "Task not found")
        return result

    @app.delete("/api/tasks/{task_id}")
    async def delete_task(task_id: str):
        if not task_manager:
            raise HTTPException(400, "Task manager not enabled")
        deleted = await task_manager.delete(task_id)
        if not deleted:
            raise HTTPException(404, "Task not found")
        return {"status": "deleted"}

    # ── Memory Search API ────────────────────────────────────────
    @app.get("/api/memory/search")
    async def search_memory(q: str):
        if not agent.memory:
            return []
        return await agent.memory.search(q)

    @app.get("/api/memory/stats")
    async def memory_stats():
        if not agent.memory:
            return {}
        return await agent.memory.stats()

    # ── Usage Stats API ──────────────────────────────────────────
    @app.get("/api/usage")
    async def usage_stats():
        return agent.model.usage.summary()

    # ── Lifecycle ────────────────────────────────────────────────
    @app.on_event("startup")
    async def startup():
        app.state.start_time = time.time()

    return app
