"""
Cortex Telegram Channel
---
Integration via python-telegram-bot.
"""
from __future__ import annotations

from cortex.channels.base import ChannelPlugin, InboundMessage, OutboundMessage
from cortex.utils.logger import log


class TelegramChannel(ChannelPlugin):
    """Telegram bot channel using python-telegram-bot."""

    name = "telegram"

    def __init__(self, token: str, allow_from: list[str] | None = None):
        self.token = token
        self.allow_from = set(allow_from or [])
        self._app = None

    async def start(self):
        try:
            from telegram import Update
            from telegram.ext import (
                ApplicationBuilder, MessageHandler, CommandHandler, filters, ContextTypes
            )
        except ImportError:
            log.error("[red]python-telegram-bot not installed. Run: pip install cortex-ai[telegram][/]")
            return

        self._app = ApplicationBuilder().token(self.token).build()

        async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
            if not update.message or not update.message.text:
                return

            user = update.effective_user
            sender_id = str(user.id) if user else "unknown"

            # Allowlist check
            if self.allow_from and sender_id not in self.allow_from and "*" not in self.allow_from:
                await update.message.reply_text("🔒 Not authorized. Contact the bot owner.")
                return

            msg = InboundMessage(
                channel="telegram",
                sender_id=sender_id,
                sender_name=user.full_name if user else "Unknown",
                content=update.message.text,
                is_group=update.message.chat.type in ("group", "supergroup"),
                group_id=str(update.message.chat.id) if update.message.chat.type != "private" else "",
            )
            await self._dispatch(msg)

        async def handle_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
            await update.message.reply_text(
                "🧠 *Cortex* is online!\n\nSend me a message to get started.",
                parse_mode="Markdown",
            )

        self._app.add_handler(CommandHandler("start", handle_start))
        self._app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

        await self._app.initialize()
        await self._app.start()
        if self._app.updater:
            await self._app.updater.start_polling()
        log.info("[bold cyan]Telegram channel started[/] 📬")

    async def stop(self):
        if self._app:
            if self._app.updater:
                await self._app.updater.stop()
            await self._app.stop()
            await self._app.shutdown()

    async def send(self, message: OutboundMessage):
        if self._app and self._app.bot:
            await self._app.bot.send_message(
                chat_id=int(message.recipient_id),
                text=message.content,
                parse_mode="Markdown",
            )
