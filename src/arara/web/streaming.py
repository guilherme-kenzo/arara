"""SSE streaming — wraps agent execution, pushes events via asyncio.Queue."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid

from agent_loop.execution import Message as AgentMessage

from arara.agent.factory import create_agent
from arara.web.approval import create_approval

logger = logging.getLogger(__name__)


async def run_agent_streaming(
    user_id: int,
    conversation_id: int,
    input_text: str,
    history: list[AgentMessage],
    queue: asyncio.Queue,
) -> str:
    """Run the agent and push SSE events to the queue.

    Returns the final response text.
    """

    async def approval_callback(chat_id: int, command: str) -> bool:
        """Web-based approval: create a future, send SSE event, await result."""
        request_id = str(uuid.uuid4())
        future = create_approval(request_id)

        await queue.put({
            "event": "approval",
            "data": json.dumps({
                "request_id": request_id,
                "command": command,
            }),
        })

        return await future

    agent, initial_messages = create_agent(
        user_id=user_id,
        approval_callback=approval_callback,
        chat_id=0,  # Not used for web
    )

    # Register streaming hooks
    async def on_model_response(event):
        resp = event.model_response
        if resp.type == "tool_call" and resp.tool_call:
            await queue.put({
                "event": "tool_call",
                "data": json.dumps({
                    "tool_name": resp.tool_call.tool_name,
                    "arguments": resp.tool_call.arguments,
                }),
            })
        elif resp.content:
            await queue.put({
                "event": "assistant",
                "data": json.dumps({"content": resp.content}),
            })

    async def on_tool_result(event):
        await queue.put({
            "event": "tool_result",
            "data": json.dumps({
                "tool_name": event.tool_name,
                "result": event.result[:2000] if event.result else "",
            }),
        })

    agent.hooks.register_handler("after_model_call", on_model_response)
    agent.hooks.register_handler("after_tool_call", on_tool_result)

    all_messages = initial_messages + history

    try:
        execution = await asyncio.wait_for(
            agent.run_async(input=input_text, messages=all_messages),
            timeout=300,
        )
        response = execution.response or "Sorry, I wasn't able to generate a response."
    except asyncio.TimeoutError:
        response = "Sorry, the request timed out."
    except Exception as e:
        logger.exception("Agent execution error")
        response = f"Error: {e}"

    await queue.put({
        "event": "done",
        "data": json.dumps({"content": response}),
    })

    return response
