"""
Cortex Channel Base
---
Abstract plugin interface for messaging channels.
"""
from __future__ import annotations

import abc
from dataclasses import dataclass


@dataclass
class InboundMessage:
    """Normalized inbound message from any channel."""
    channel: str
    sender_id: str
    sender_name: str
    content: str
    conversation_id: str = ""
    is_group: bool = False
    group_id: str = ""
    media_url: str = ""
    reply_to: str = ""
    raw: dict | None = None


@dataclass
class OutboundMessage:
    """Normalized outbound message to any channel."""
    channel: str
    recipient_id: str
    content: str
    conversation_id: str = ""
    reply_to: str = ""
    media_url: str = ""


class ChannelPlugin(abc.ABC):
    """Abstract base for channel plugins."""

    name: str = "base"

    @abc.abstractmethod
    async def start(self):
        """Start the channel listener."""
        ...

    @abc.abstractmethod
    async def stop(self):
        """Stop the channel listener."""
        ...

    @abc.abstractmethod
    async def send(self, message: OutboundMessage):
        """Send a message through this channel."""
        ...

    def on_message(self, callback):
        """Register a callback for inbound messages."""
        self._message_callback = callback

    async def _dispatch(self, message: InboundMessage):
        """Dispatch an inbound message to the registered callback."""
        if hasattr(self, '_message_callback') and self._message_callback:
            await self._message_callback(message)
