"""
Cortex Discord Channel
---
Integration via discord.py.
"""
from __future__ import annotations

from cortex.channels.base import ChannelPlugin, InboundMessage, OutboundMessage
from cortex.utils.logger import log


class DiscordChannel(ChannelPlugin):
    """Discord bot channel using discord.py."""

    name = "discord"

    def __init__(self, token: str, allow_from: list[str] | None = None):
        self.token = token
        self.allow_from = set(allow_from or [])
        self._client = None
        self._channels_cache: dict = {}

    async def start(self):
        try:
            import discord
        except ImportError:
            log.error("[red]discord.py not installed. Run: pip install cortex-ai[discord][/]")
            return

        intents = discord.Intents.default()
        intents.message_content = True
        self._client = discord.Client(intents=intents)

        @self._client.event
        async def on_ready():
            log.info(f"[bold magenta]Discord channel started[/] as {self._client.user} 🎮")

        @self._client.event
        async def on_message(message: discord.Message):
            if message.author == self._client.user:
                return
            if message.author.bot:
                return

            sender_id = str(message.author.id)
            is_dm = isinstance(message.channel, discord.DMChannel)
            is_mentioned = self._client.user in message.mentions if not is_dm else True

            if not is_dm and not is_mentioned:
                return

            content = message.content
            if self._client.user:
                content = content.replace(f"<@{self._client.user.id}>", "").strip()

            self._channels_cache[sender_id] = message.channel

            msg = InboundMessage(
                channel="discord",
                sender_id=sender_id,
                sender_name=str(message.author),
                content=content,
                is_group=not is_dm,
                group_id=str(message.guild.id) if message.guild else "",
            )
            await self._dispatch(msg)

        import asyncio
        asyncio.create_task(self._client.start(self.token))

    async def stop(self):
        if self._client:
            await self._client.close()

    async def send(self, message: OutboundMessage):
        channel = self._channels_cache.get(message.recipient_id)
        if channel:
            await channel.send(message.content)
