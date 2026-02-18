from __future__ import annotations

import asyncio
import logging
from typing import AsyncIterator

from agent_loop import MCPConnection, Tool
from mcp.client.stdio import StdioServerParameters

from arara.config import MCPServerConfig

logger = logging.getLogger(__name__)


def _build_server_params(server: MCPServerConfig) -> StdioServerParameters:
    """Convert an MCPServerConfig to StdioServerParameters."""
    return StdioServerParameters(
        command=server.command,
        args=server.args,
        env=server.env if server.env else None,
    )


async def connect_mcp_servers(
    mcp_servers: list[MCPServerConfig],
) -> tuple[list[Tool], list[MCPConnection]]:
    """Connect to MCP servers and return their tools + connections.

    Returns (tools, connections). Caller should pass connections to
    disconnect_mcp_servers() when done.
    """
    if not mcp_servers:
        return [], []

    connections: list[MCPConnection] = []
    all_tools: list[Tool] = []

    for server in mcp_servers:
        params = _build_server_params(server)
        conn = MCPConnection(params, timeout=server.timeout)
        try:
            tools = await conn.connect()
            connections.append(conn)
            all_tools.extend(tools)
            logger.info(
                "MCP server '%s' connected — %d tool(s): %s",
                server.name,
                len(tools),
                [t.name for t in tools],
            )
        except Exception:
            logger.exception("Failed to connect to MCP server '%s'", server.name)

    return all_tools, connections


def disconnect_mcp_servers_background(connections: list[MCPConnection]) -> None:
    """Schedule MCP disconnections as fire-and-forget background tasks.

    MCP/anyio disconnect can raise BaseExceptionGroup when cancel scopes
    conflict with telegram's event loop. Running in background tasks
    isolates these errors from the handler's async flow.
    """
    for conn in connections:

        async def _disconnect(c: MCPConnection = conn) -> None:
            try:
                await c.disconnect()
            except BaseException:
                logger.debug("MCP server disconnect error (ignored)")

        asyncio.create_task(_disconnect())
