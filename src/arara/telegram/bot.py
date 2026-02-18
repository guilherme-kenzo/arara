"""Telegram bot application setup and message handlers."""

from __future__ import annotations

import asyncio
import logging
import os
from functools import partial

from telegram import Update
from telegram.constants import ChatAction, ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from agent_loop.execution import Message as AgentMessage

import arara.config as config_module
from arara.db.repository import (
    count_messages_by_conversation,
    create_conversation,
    create_message,
    get_or_create_user,
    list_conversations_by_user,
    list_messages_by_conversation,
)
from arara.agent.factory import create_agent
from arara.telegram.approval import ApprovalManager
from arara.telegram.formatter import format_for_telegram
from arara.telegram.media import process_document, process_photo, process_voice

logger = logging.getLogger(__name__)

AGENT_TIMEOUT = 300  # seconds


def create_bot_application() -> Application:
    """Build and configure the python-telegram-bot Application."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN environment variable is not set")

    application = Application.builder().token(token).build()

    # Approval manager (registers its own callback handler)
    approval_manager = ApprovalManager(application)
    application.bot_data["approval_manager"] = approval_manager

    # Command handlers
    application.add_handler(CommandHandler("new", handle_new_command))

    # Message handlers
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text_message)
    )
    application.add_handler(
        MessageHandler(
            filters.VOICE | filters.AUDIO, handle_voice_message
        )
    )
    application.add_handler(
        MessageHandler(filters.PHOTO, handle_photo_message)
    )
    application.add_handler(
        MessageHandler(filters.Document.ALL, handle_document_message)
    )

    return application


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _is_authorized(user_id: int) -> bool:
    """Check if a Telegram user ID is in the allowed list."""
    if config_module._app_config is None:
        return False
    allowed = config_module._app_config.telegram.allowed_user_ids
    return not allowed or user_id in allowed


async def _get_or_create_conversation(user_id: int) -> int:
    """Get the most recent conversation or create one. Returns conversation id."""
    convos = await list_conversations_by_user(user_id)
    if convos:
        return convos[0].id
    conv = await create_conversation(user_id)
    return conv.id


def _db_messages_to_agent(db_messages: list) -> list[AgentMessage]:
    """Convert DB message rows to agent-loop Message objects."""
    return [
        AgentMessage(role=m.role, content=m.content)
        for m in db_messages
    ]


async def _send_response(update: Update, response_text: str) -> None:
    """Format and send the response to Telegram."""
    logger.info("Sending response to Telegram: length=%d", len(response_text))
    chunks = format_for_telegram(response_text)
    for chunk in chunks:
        try:
            await update.message.reply_text(
                chunk, parse_mode=ParseMode.MARKDOWN_V2
            )
        except Exception:
            logger.warning("MarkdownV2 send failed, falling back to plain text")
            try:
                await update.message.reply_text(response_text)
            except Exception:
                logger.exception("Plain text send also failed")
            break


async def _send_typing_periodically(chat_id: int, bot) -> None:
    """Send typing indicator every 4 seconds until cancelled."""
    try:
        while True:
            await bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)
            await asyncio.sleep(4)
    except asyncio.CancelledError:
        pass


async def _run_agent_with_typing(
    chat_id: int,
    bot,
    agent,
    messages: list[AgentMessage],
    input_text: str,
    timeout: int = AGENT_TIMEOUT,
) -> str:
    """Run the agent with a typing indicator and timeout.

    Returns the agent's response text.
    """
    typing_task = asyncio.create_task(_send_typing_periodically(chat_id, bot))
    try:
        execution = await asyncio.wait_for(
            agent.run_async(input=input_text, messages=messages),
            timeout=timeout,
        )
        logger.info(
            "Agent finished: state=%s, iterations=%d, response_length=%d",
            execution.state,
            execution.iterations,
            len(execution.response),
        )
        return execution.response
    except asyncio.TimeoutError:
        return "Sorry, the request timed out."
    finally:
        typing_task.cancel()
        try:
            await typing_task
        except asyncio.CancelledError:
            pass


async def _run_and_respond(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    input_text: str,
) -> None:
    """Core flow: run agent on input_text and send response back."""
    telegram_user = update.effective_user
    chat_id = update.effective_chat.id

    # Get/create DB user and conversation
    user = await get_or_create_user(telegram_user.id)
    conv_id = await _get_or_create_conversation(user.id)

    # Load conversation history
    db_msgs = await list_messages_by_conversation(conv_id, limit=100)
    history = _db_messages_to_agent(db_msgs)

    # Build approval callback bound to this chat
    approval_manager: ApprovalManager = context.application.bot_data["approval_manager"]
    approval_callback = partial(approval_manager.request_approval)

    try:
        agent, initial_messages = create_agent(
            user_id=user.id,
            approval_callback=approval_callback,
            chat_id=chat_id,
        )
        # Add pre-connected MCP tools
        mcp_tools = context.application.bot_data.get("mcp_tools", [])
        agent.tools.extend(mcp_tools)

        all_messages = initial_messages + history

        response_text = await _run_agent_with_typing(
            chat_id=chat_id,
            bot=context.bot,
            agent=agent,
            messages=all_messages,
            input_text=input_text,
        )

        if not response_text:
            logger.warning("Agent returned empty response (state may be max_iterations)")
            response_text = "Sorry, I wasn't able to generate a response."

        await create_message(conv_id, role="user", content=input_text)
        await create_message(conv_id, role="assistant", content=response_text)

        msg_count = await count_messages_by_conversation(conv_id)
        if msg_count in (100, 101, 102):
            await update.message.reply_text(
                "This session has reached 100 messages. "
                "Older messages will no longer be included as context. "
                "You can start a fresh session with /new."
            )

        await _send_response(update, response_text)
    except Exception as e:
        logger.error("Error during agent execution: %s: %s", type(e).__name__, e)
        try:
            await update.message.reply_text("Sorry, something went wrong.")
        except Exception:
            logger.exception("Failed to send error message")


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


async def handle_new_command(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle /new command — start a fresh session."""
    if not _is_authorized(update.effective_user.id):
        return
    user = await get_or_create_user(update.effective_user.id)
    await create_conversation(user.id)
    await update.message.reply_text("New session started.")


async def handle_text_message(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle incoming text messages."""
    if not _is_authorized(update.effective_user.id):
        logger.warning("Unauthorized user: %s", update.effective_user.id)
        return

    await _run_and_respond(update, context, update.message.text)


async def handle_voice_message(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle voice/audio messages."""
    if not _is_authorized(update.effective_user.id):
        return

    whisper_mode = "api"
    if config_module._app_config:
        whisper_mode = config_module._app_config.whisper.mode

    input_text = await process_voice(update, context, whisper_mode)
    if input_text:
        await _run_and_respond(update, context, input_text)


async def handle_photo_message(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle photo messages."""
    if not _is_authorized(update.effective_user.id):
        return

    input_text = await process_photo(update, context)
    if input_text:
        await _run_and_respond(update, context, input_text)


async def handle_document_message(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle document messages."""
    if not _is_authorized(update.effective_user.id):
        return

    input_text = await process_document(update, context)
    if input_text:
        await _run_and_respond(update, context, input_text)
