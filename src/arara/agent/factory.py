from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import TYPE_CHECKING

from agent_loop import Agent, Tool
from agent_loop.execution import Message

import arara.config as config_module
from arara.config import ModelConfig, get_model_for_role
from arara.config.user_config import ensure_user_dirs, get_user_kb_path
from arara.agent.system_prompt import build_system_prompt
from arara.agent.hooks import ApprovalCallback, PermissionHook
from arara.tools.mcp import connect_mcp_servers, disconnect_mcp_servers_background

if TYPE_CHECKING:
    from agent_loop.adaptors.base import ModelAdaptor

logger = logging.getLogger(__name__)

# Built-in tools registered by other modules (bash, file_ops, web_search, etc.)
_builtin_tools: list[Tool] = []


def register_builtin_tool(tool: Tool) -> None:
    """Register a tool to be included in all main agent instances."""
    _builtin_tools.append(tool)


def create_model_adaptor(model_config: ModelConfig) -> ModelAdaptor:
    """Create the appropriate agent-loop model adaptor from a ModelConfig."""
    provider = model_config.provider.lower()

    if provider == "anthropic":
        from agent_loop.adaptors.anthropic import AnthropicAdaptor

        return AnthropicAdaptor(
            api_key=model_config.api_key,
            model=model_config.model,
        )
    elif provider == "openai":
        from agent_loop.adaptors.openai import OpenAIAdaptor

        return OpenAIAdaptor(
            api_key=model_config.api_key,
            model=model_config.model,
            base_url=model_config.host,
        )
    elif provider == "ollama":
        from agent_loop.adaptors.ollama import OllamaAdaptor

        return OllamaAdaptor(
            model=model_config.model,
            host=model_config.host,
        )
    elif provider == "gemini":
        from agent_loop.adaptors.gemini import GeminiAdaptor

        return GeminiAdaptor(
            api_key=model_config.api_key,
            model=model_config.model,
        )
    else:
        raise ValueError(f"Unknown provider: {model_config.provider}")


def _create_user_tools(user_id: int, config) -> list[Tool]:
    """Instantiate per-user builtin tools based on app config."""
    from arara.tools.bash import BashTool
    from arara.tools.file_ops import ReadFileTool, WriteFileTool
    from arara.tools.knowledge import (
        CreateNoteTool,
        DeleteNoteTool,
        EditNoteTool,
        ExploreGraphTool,
        GrepKnowledgeTool,
        LinkNotesTool,
        ListNotesTool,
        ReadNoteTool,
        RebuildIndexTool,
        SearchKnowledgeTool,
        UnlinkNotesTool,
    )
    from arara.tools.routines import (
        CreateRoutineTool,
        DeleteRoutineTool,
        ListRoutinesTool,
        UpdateRoutineTool,
    )
    from arara.tools.calendar import GoogleCalendarTool
    from arara.tools.search_helpers import GlobFilesTool, GrepFilesTool
    from arara.tools.skills import UseSkillTool

    kb_path = get_user_kb_path(config.knowledge_paths, user_id)
    workspace_path = str(Path(config.paths.data_base) / str(user_id) / "workspace")
    allowed_dirs = [kb_path, workspace_path]

    tools: list[Tool] = [
        BashTool(),
        ReadFileTool(allowed_dirs=allowed_dirs),
        WriteFileTool(allowed_dirs=allowed_dirs),
        CreateNoteTool(kb_path=kb_path, user_id=user_id),
        ReadNoteTool(kb_path=kb_path),
        EditNoteTool(kb_path=kb_path),
        ListNotesTool(kb_path=kb_path),
        DeleteNoteTool(kb_path=kb_path),
        LinkNotesTool(kb_path=kb_path, user_id=user_id),
        UnlinkNotesTool(kb_path=kb_path),
        ExploreGraphTool(kb_path=kb_path),
        SearchKnowledgeTool(kb_path=kb_path),
        GrepKnowledgeTool(kb_path=kb_path),
        RebuildIndexTool(kb_path=kb_path),
        GrepFilesTool(kb_path=kb_path),
        GlobFilesTool(kb_path=kb_path),
        UseSkillTool(kb_path=kb_path),
        CreateRoutineTool(user_id=user_id),
        ListRoutinesTool(user_id=user_id),
        UpdateRoutineTool(user_id=user_id),
        DeleteRoutineTool(user_id=user_id),
        GoogleCalendarTool(),
    ]

    # Optional: web search (only if BRAVE_API_KEY is set)
    brave_key = os.environ.get("BRAVE_API_KEY", "")
    if brave_key:
        from arara.tools.web_search import WebSearchTool
        tools.append(WebSearchTool(api_key=brave_key))

    return tools


def create_agent(
    user_id: int,
    role: str = "main",
    tools: list[Tool] | None = None,
    system_prompt: str | None = None,
    max_iterations: int = 20,
    approval_callback: ApprovalCallback | None = None,
    chat_id: int | None = None,
) -> tuple[Agent, list[Message]]:
    """Create an agent instance for the given user and role.

    Returns a tuple of (Agent, initial_messages) where initial_messages contains
    the system prompt as the first message. Pass these messages to agent.run_async().

    Note: agent-loop does not natively support system prompts, so we prepend it
    as a user message. See planning_docs/agent-loop-feedback.md.
    """
    if config_module._app_config is None:
        raise RuntimeError("App config not loaded. Call load_app_config() first.")

    # Ensure per-user directories exist
    ensure_user_dirs(
        config_module._app_config.paths.data_base,
        config_module._app_config.paths.config,
        user_id,
        knowledge_paths=config_module._app_config.knowledge_paths,
    )

    # Resolve model for this role
    model_config = get_model_for_role(role)
    adaptor = create_model_adaptor(model_config)

    # Build system prompt
    kb_path = get_user_kb_path(config_module._app_config.knowledge_paths, user_id)
    if system_prompt is None:
        system_prompt = build_system_prompt(
            user_id, config_module._app_config.paths.config, kb_path=kb_path
        )

    # Resolve tools — instantiate per-user builtin tools if none provided
    if tools is None:
        tools = list(_builtin_tools) + _create_user_tools(
            user_id=user_id,
            config=config_module._app_config,
        )

    agent = Agent(
        model=adaptor,
        tools=tools,
        max_iterations=max_iterations,
        name=f"arara-{role}",
    )

    # Register logging hooks
    async def _log_model_request(event):
        msgs = event.messages
        tool_names = [t.name for t in event.tools]
        logger.info("LLM request: %d messages, tools=%s", len(msgs), tool_names)
        for i, msg in enumerate(msgs):
            content_preview = (msg.content[:500] + "...") if len(msg.content) > 500 else msg.content
            tc_info = f", tool_calls={[tc.tool_name for tc in msg.tool_calls]}" if msg.tool_calls else ""
            logger.info("  msg[%d] role=%s%s: %s", i, msg.role, tc_info, content_preview)

    async def _log_model_response(event):
        resp = event.model_response
        if resp.type == "tool_call" and resp.tool_call:
            logger.info(
                "LLM response: type=%s, tool=%s, args=%s, time=%.0fms",
                resp.type, resp.tool_call.tool_name, resp.tool_call.arguments, event.response_time_ms,
            )
        else:
            logger.info(
                "LLM response: type=%s, length=%d, time=%.0fms",
                resp.type, len(resp.content), event.response_time_ms,
            )

    async def _log_tool_result(event):
        result = event.result or "(empty)"
        result_preview = result[:200] if len(result) > 200 else result
        logger.info(
            "Tool result: tool=%s, time=%.0fms, result=%s",
            event.tool_name, event.execution_time_ms, result_preview,
        )
        logger.debug(
            "Tool output [%s]: %s",
            event.tool_name, result,
        )

    agent.hooks.register_handler("before_model_call", _log_model_request)
    agent.hooks.register_handler("after_model_call", _log_model_response)
    agent.hooks.register_handler("after_tool_call", _log_tool_result)

    # Register permission hook if approval callback is provided
    if approval_callback is not None and chat_id is not None:
        hook = PermissionHook(
            user_id=user_id,
            chat_id=chat_id,
            config_path=config_module._app_config.paths.config,
            approval_callback=approval_callback,
        )
        agent.hooks.register_handler("before_tool_call", hook)

    # Workaround: inject system prompt as initial message
    initial_messages = [Message(role="user", content=f"[System]\n{system_prompt}")]

    return agent, initial_messages


async def create_agent_with_mcp(
    user_id: int,
    role: str = "main",
    extra_tools: list[Tool] | None = None,
    system_prompt: str | None = None,
    max_iterations: int = 20,
    approval_callback: ApprovalCallback | None = None,
    chat_id: int | None = None,
) -> tuple[Agent, list[Message], list]:
    """Create an agent with MCP tools connected.

    Returns (agent, initial_messages, mcp_connections). Caller must call
    disconnect_mcp_servers_background(mcp_connections) when done.

    Usage:
        agent, messages, conns = await create_agent_with_mcp(user_id=1)
        messages.append(Message(role="user", content="Hello"))
        execution = await agent.run_async(messages)
        disconnect_mcp_servers_background(conns)
    """
    if config_module._app_config is None:
        raise RuntimeError("App config not loaded. Call load_app_config() first.")

    mcp_servers = config_module._app_config.mcp_servers
    mcp_tools, mcp_connections = await connect_mcp_servers(mcp_servers)

    agent, initial_messages = create_agent(
        user_id=user_id,
        role=role,
        tools=None,
        system_prompt=system_prompt,
        max_iterations=max_iterations,
        approval_callback=approval_callback,
        chat_id=chat_id,
    )
    agent.tools.extend(mcp_tools + (extra_tools or []))

    return agent, initial_messages, mcp_connections
