"""Chat routes — main chat page, send message, SSE streaming."""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from sse_starlette.sse import EventSourceResponse

from agent_loop.execution import Message as AgentMessage

from arara.db.repository import (
    create_conversation,
    create_message,
    list_conversations_by_user,
    list_messages_by_conversation,
)
from arara.web import templates
from arara.web.approval import resolve_approval
from arara.web.deps import get_current_user
from arara.web.streaming import run_agent_streaming

logger = logging.getLogger(__name__)

router = APIRouter()

# Active SSE queues: conversation_id -> Queue
_active_queues: dict[int, asyncio.Queue] = {}


@router.get("/", response_class=HTMLResponse)
async def chat_page(request: Request, user_id: int = Depends(get_current_user)):
    conversations = await list_conversations_by_user(user_id)

    # Get or create a conversation
    if not conversations:
        conv = await create_conversation(user_id)
        conversations = [conv]

    conv_id = int(request.query_params.get("conv", conversations[0].id))
    messages = await list_messages_by_conversation(conv_id, limit=100)

    return templates.TemplateResponse("chat.html", {
        "request": request,
        "conversations": conversations,
        "current_conv_id": conv_id,
        "messages": messages,
        "page": "chat",
    })


@router.post("/chat/send")
async def chat_send(
    request: Request,
    message: str = Form(...),
    conversation_id: int = Form(...),
    user_id: int = Depends(get_current_user),
):
    """Save user message and start agent execution in background."""
    await create_message(conversation_id, role="user", content=message)

    # Load history for agent
    db_msgs = await list_messages_by_conversation(conversation_id, limit=100)
    # Exclude the message we just saved (agent gets it as input)
    history = [
        AgentMessage(role=m.role, content=m.content)
        for m in db_msgs[:-1]
    ]

    # Create queue for SSE events
    queue: asyncio.Queue = asyncio.Queue()
    _active_queues[conversation_id] = queue

    # Run agent in background task
    async def _run():
        try:
            response = await run_agent_streaming(
                user_id=user_id,
                conversation_id=conversation_id,
                input_text=message,
                history=history,
                queue=queue,
            )
            await create_message(conversation_id, role="assistant", content=response)
        except Exception:
            logger.exception("Agent task failed")
            await queue.put({"event": "error", "data": json.dumps({"error": "Agent execution failed"})})
        finally:
            _active_queues.pop(conversation_id, None)

    asyncio.create_task(_run())

    # Return the user message HTML partial for htmx to swap in
    return templates.TemplateResponse("partials/message.html", {
        "request": request,
        "message": type("M", (), {"role": "user", "content": message})(),
    })


@router.get("/chat/stream/{conversation_id}")
async def chat_stream(conversation_id: int, user_id: int = Depends(get_current_user)):
    """SSE endpoint — streams agent events for a conversation."""
    queue = _active_queues.get(conversation_id)
    if queue is None:
        # No active generation — return empty
        async def empty():
            yield {"event": "done", "data": json.dumps({"content": ""})}
        return EventSourceResponse(empty())

    async def event_generator():
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=310)
                yield event
                if event.get("event") == "done":
                    break
            except asyncio.TimeoutError:
                yield {"event": "done", "data": json.dumps({"content": "Stream timed out"})}
                break

    return EventSourceResponse(event_generator())


@router.post("/chat/approve/{request_id}")
async def chat_approve(request_id: str, approved: bool = Form(...)):
    """Resolve a pending bash command approval."""
    resolved = resolve_approval(request_id, approved)
    if not resolved:
        return {"status": "not_found"}
    return {"status": "ok", "approved": approved}
