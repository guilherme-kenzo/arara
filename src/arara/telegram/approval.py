"""Bash command approval flow via Telegram inline keyboard."""

from __future__ import annotations

import asyncio
import logging
import uuid

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, ContextTypes

logger = logging.getLogger(__name__)


class ApprovalManager:
    """Manages bash command approval requests via inline keyboard buttons."""

    def __init__(self, application: Application) -> None:
        self.application = application
        self.pending: dict[str, asyncio.Future[bool]] = {}

        # Register callback handler
        application.add_handler(
            CallbackQueryHandler(self.handle_callback, pattern=r"^approve:")
        )

    async def request_approval(self, chat_id: int, command: str) -> bool:
        """Send an approval request and wait for the user's response.

        Returns True if approved, False if denied.
        """
        callback_id = str(uuid.uuid4())

        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "Allow", callback_data=f"approve:{callback_id}:yes"
                    ),
                    InlineKeyboardButton(
                        "Deny", callback_data=f"approve:{callback_id}:no"
                    ),
                ]
            ]
        )

        # Escape the command for display
        display_cmd = command if len(command) <= 200 else command[:200] + "..."
        await self.application.bot.send_message(
            chat_id=chat_id,
            text=f"🔧 Bash command requires approval:\n\n<code>{display_cmd}</code>",
            reply_markup=keyboard,
            parse_mode="HTML",
        )

        future: asyncio.Future[bool] = asyncio.get_event_loop().create_future()
        self.pending[callback_id] = future

        try:
            return await future
        finally:
            self.pending.pop(callback_id, None)

    def resolve_approval(self, callback_id: str, approved: bool) -> None:
        """Resolve a pending approval future."""
        future = self.pending.get(callback_id)
        if future and not future.done():
            future.set_result(approved)

    async def handle_callback(
        self, update: Update, context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        """Handle inline keyboard button presses."""
        query = update.callback_query
        if query is None or query.data is None:
            return

        parts = query.data.split(":")
        if len(parts) != 3:
            return

        _, callback_id, decision = parts
        approved = decision == "yes"

        self.resolve_approval(callback_id, approved)

        status = "Allowed ✓" if approved else "Denied ✗"
        await query.edit_message_text(
            text=f"{query.message.text}\n\n<b>{status}</b>",
            parse_mode="HTML",
        )
        await query.answer()
