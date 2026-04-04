"""
Cortex Gateway — Main entry point that wires everything together.
"""
from __future__ import annotations

import asyncio

import uvicorn

from cortex.config import CortexConfig, load_config
from cortex.agent.runtime import AgentRuntime
from cortex.agent.tools import Tool
from cortex.tools.tasks import TaskManager
from cortex.tools.system import get_system_tools
from cortex.channels.base import InboundMessage, OutboundMessage
from cortex.web.server import create_app
from cortex.utils.logger import log
import sys


class Gateway:
    """The Cortex Gateway — orchestrates agent, channels, and web server."""

    def __init__(self, config: CortexConfig):
        self.config = config
        self.agent = AgentRuntime(config)
        self.task_manager = TaskManager(config.tasks.db_path) if config.tasks.enabled else None
        self.channels: list = []
        self.app = None
        self._inbound_queue: asyncio.Queue[InboundMessage] = asyncio.Queue()
        self._bg_tasks: set[asyncio.Task] = set()

    async def _init_channels(self):
        """Initialize enabled channel plugins."""
        for name, chan_config in self.config.channels.items():
            if not chan_config.enabled:
                continue

            try:
                if name == "telegram":
                    from cortex.channels.telegram import TelegramChannel
                    channel = TelegramChannel(
                        token=chan_config.token,
                        allow_from=chan_config.allow_from,
                    )
                elif name == "discord":
                    from cortex.channels.discord import DiscordChannel
                    channel = DiscordChannel(
                        token=chan_config.token,
                        allow_from=chan_config.allow_from,
                    )
                else:
                    log.warning(f"[yellow]Unknown channel: {name}, skipping[/]")
                    continue

                channel.on_message(self._handle_channel_message)
                await channel.start()
                self.channels.append(channel)
            except Exception as e:
                log.error(f"[red]Failed to start channel {name}: {e}[/]")

    async def _handle_channel_message(self, msg: InboundMessage):
        """Enqueue an inbound message from any channel."""
        await self._inbound_queue.put(msg)

    async def _process_message_queue(self):
        """Worker loop to process messages consistently under load."""
        log.info("[dim]Message router queue started[/]")
        while True:
            msg = await self._inbound_queue.get()
            try:
                # Add a bit of sleep to simulate async worker isolation if needed
                log.info(f"[cyan]Processing message from {msg.channel}:{msg.sender_id}[/]")
                result = await self.agent.chat(msg.content, msg.conversation_id or None)
                
                # Reply back through the channel
                for channel in self.channels:
                    if channel.name == msg.channel:
                        await channel.send(OutboundMessage(
                            channel=msg.channel,
                            recipient_id=msg.sender_id if not msg.is_group else msg.group_id,
                            content=result["response"],
                            conversation_id=result.get("conversation_id", ""),
                        ))
                        break
            except asyncio.CancelledError:
                break
            except Exception as e:
                log.error(f"[red]Error handling channel message: {e}[/]")
            finally:
                self._inbound_queue.task_done()

    async def start(self):
        """Start the gateway."""
        log.info("[bold white on blue]  CORTEX  [/] Starting gateway...")

        # Initialize agent
        await self.agent.start()

        # Initialize task manager and register tools
        if self.task_manager:
            await self.task_manager.init()
            self.agent.register_tool(Tool(
                name="add_task",
                description="Add a new task to the user's todo list. You must extract a concise title.",
                parameters={
                    "type": "object",
                    "properties": {
                        "title": {"type": "string", "description": "Short, clear title for the task"},
                        "description": {"type": "string", "description": "Optional details"},
                        "priority": {"type": "string", "enum": ["low", "medium", "high"]}
                    },
                    "required": ["title"]
                },
                func=self.task_manager.add
            ))

        # Register all system tools (pip_install, shell_exec, pip_list)
        for tool in get_system_tools():
            self.agent.register_tool(tool)
            log.info(f"[dim]Registered system tool: {tool.name}[/]")

        # Start the message router
        router_task = asyncio.create_task(self._process_message_queue())
        self._bg_tasks.add(router_task)

        # Initialize channels
        await self._init_channels()

        # Create web app
        self.app = create_app(self.config, self.agent, self.task_manager)

        host = self.config.gateway.host
        port = self.config.gateway.port

        log.info(f"[bold green]Gateway ready[/] at [bold]http://{host}:{port}[/] 🚀")
        log.info(f"[dim]Model: {self.config.model.provider}/{self.config.model.model}[/]")
        log.info(f"[dim]Memory: {'enabled' if self.config.memory.enabled else 'disabled'}[/]")
        log.info(f"[dim]Tasks: {'enabled' if self.config.tasks.enabled else 'disabled'}[/]")

        channels_active = [c.name for c in self.channels]
        if channels_active:
            log.info(f"[dim]Channels: {', '.join(channels_active)}[/]")

        config = uvicorn.Config(
            self.app,
            host=host,
            port=port,
            log_level="warning",
            access_log=False,
        )
        server = uvicorn.Server(config)
        await server.serve()

    async def stop(self):
        """Stop the gateway."""
        for t in self._bg_tasks:
            t.cancel()
            
        for channel in self.channels:
            try:
                await channel.stop()
            except Exception:
                pass
        await self.agent.stop()
        if self.task_manager:
            await self.task_manager.close()
        log.info("[yellow]Gateway stopped[/]")
