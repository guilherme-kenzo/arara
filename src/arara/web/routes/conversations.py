"""Conversation management routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from arara.db.repository import (
    create_conversation,
    list_conversations_by_user,
)
from arara.web import templates
from arara.web.deps import get_current_user

router = APIRouter(prefix="/conversations")


@router.post("/new")
async def new_conversation(user_id: int = Depends(get_current_user)):
    conv = await create_conversation(user_id)
    return RedirectResponse(url=f"/?conv={conv.id}", status_code=303)


@router.get("/list", response_class=HTMLResponse)
async def list_conversations(request: Request, user_id: int = Depends(get_current_user)):
    """Return conversation list as HTML partial (for htmx)."""
    conversations = await list_conversations_by_user(user_id)
    current_conv_id = int(request.query_params.get("current", 0))
    return templates.TemplateResponse("partials/conversation_item.html", {
        "request": request,
        "conversations": conversations,
        "current_conv_id": current_conv_id,
    })
