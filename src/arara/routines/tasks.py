"""Celery tasks for routine execution."""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timezone

import httpx

from arara.worker import app

logger = logging.getLogger(__name__)


def _run_async(coro):
    """Run an async coroutine from a sync Celery task."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            # If there's already a running loop (unlikely in Celery worker),
            # create a new one in a thread
            import concurrent.futures

            with concurrent.futures.ThreadPoolExecutor() as pool:
                return pool.submit(lambda: asyncio.run(coro)).result()
        return loop.run_until_complete(coro)
    except RuntimeError:
        return asyncio.run(coro)


async def _execute_routine_async(routine_id: int) -> None:
    """Async implementation of execute_routine."""
    from arara.config import load_app_config, load_models_config, _app_config
    from arara.db.config import init_db, close_db
    from arara.db.models import Routine, User
    from arara.agent.factory import create_agent

    # Initialize DB if not already done (worker process may not have it)
    if _app_config is None:
        from pathlib import Path

        config_dir = Path(os.environ.get("ARARA_CONFIG_DIR", "./config"))
        load_models_config(config_dir / "models.yaml")
        load_app_config(config_dir / "config.yaml")

    await init_db()

    try:
        # Load routine
        routine = await Routine.get_or_none(id=routine_id).prefetch_related("user")
        if routine is None:
            logger.error("Routine %d not found", routine_id)
            return

        if not routine.enabled:
            logger.info("Routine %d is disabled, skipping", routine_id)
            return

        user = routine.user

        # Create agent and run prompt
        agent, initial_messages = create_agent(user_id=user.id)
        execution = await agent.run_async(
            input=routine.prompt, messages=initial_messages
        )
        response_text = execution.response

        # Send to user via Telegram
        await _send_telegram_message(user.telegram_id, response_text)

        # Update last_run_at
        routine.last_run_at = datetime.now(timezone.utc)
        await routine.save()

        # If one-shot, disable after execution
        if routine.schedule_type in ("once", "relative"):
            routine.enabled = False
            await routine.save()
            logger.info("One-shot routine %d completed and disabled", routine_id)

        logger.info("Routine %d executed successfully", routine_id)

    finally:
        await close_db()


async def _send_telegram_message(telegram_id: int, text: str) -> None:
    """Send a message via Telegram Bot API using direct HTTP."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        logger.error("TELEGRAM_BOT_TOKEN not set, cannot send routine result")
        return

    url = f"https://api.telegram.org/bot{token}/sendMessage"

    # Split long messages
    chunks = [text[i : i + 4096] for i in range(0, len(text), 4096)]

    async with httpx.AsyncClient() as client:
        for chunk in chunks:
            try:
                resp = await client.post(
                    url,
                    json={"chat_id": telegram_id, "text": chunk},
                    timeout=15.0,
                )
                if resp.status_code != 200:
                    logger.warning(
                        "Telegram API error: %d %s", resp.status_code, resp.text[:200]
                    )
            except Exception as e:
                logger.error("Failed to send Telegram message: %s", e)


@app.task(name="arara.routines.execute_routine")
def execute_routine(routine_id: int) -> None:
    """Execute a scheduled routine."""
    logger.info("Executing routine %d", routine_id)
    _run_async(_execute_routine_async(routine_id))


@app.task(name="arara.routines.send_telegram_message")
def send_telegram_message(user_id: int, message: str) -> None:
    """Send a message to a user via Telegram."""
    logger.info("Sending message to user %d", user_id)
    _run_async(_send_telegram_message(user_id, message))
