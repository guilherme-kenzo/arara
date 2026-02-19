"""Entry point for the Arara Telegram bot."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import arara.config as config_module
from arara.config import load_app_config, load_models_config
from arara.db.config import close_db, init_db
from arara.telegram.bot import create_bot_application
from arara.tools.mcp import connect_mcp_servers

logger = logging.getLogger(__name__)

CONFIG_DIR = Path("./config")
MODELS_CONFIG = CONFIG_DIR / "models.yaml"
APP_CONFIG = CONFIG_DIR / "config.yaml"


def main() -> None:
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    # Load configurations
    load_models_config(MODELS_CONFIG)
    load_app_config(APP_CONFIG)

    # Build bot application
    app = create_bot_application()

    # Register startup/shutdown hooks for the DB
    app.post_init = _on_startup
    app.post_shutdown = _on_shutdown

    logger.info("Starting Arara bot...")
    app.run_polling()


async def _on_startup(application) -> None:
    await init_db()
    logger.info("Database initialized")

    # Connect MCP servers once and keep them alive for the bot's lifetime
    mcp_servers = []
    if config_module._app_config and config_module._app_config.mcp_servers:
        mcp_servers = config_module._app_config.mcp_servers
    mcp_tools, mcp_connections = await connect_mcp_servers(mcp_servers)
    application.bot_data["mcp_tools"] = mcp_tools
    application.bot_data["mcp_connections"] = mcp_connections
    logger.info("MCP servers connected: %d tool(s)", len(mcp_tools))


async def _on_shutdown(application) -> None:
    await close_db()
    logger.info("Database closed")


if __name__ == "__main__":
    main()
