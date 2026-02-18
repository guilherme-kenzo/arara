"""Notes page — list and detail views for knowledge base notes."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

import arara.config as config_module
from arara.knowledge.notes import edit_note, list_notes, read_note
from arara.knowledge.edges import get_links, find_mentions
from arara.web import templates
from arara.web.deps import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter()


class NoteUpdateRequest(BaseModel):
    body: str
    title: str | None = None
    tags: list[str] | None = None
    category: str | None = None


def _get_kb_path(user_id: int) -> str | None:
    """Resolve the knowledge base path for a user, or None if not configured."""
    cfg = config_module._app_config
    if cfg is None or not cfg.knowledge_paths:
        return None
    try:
        from arara.config.user_config import get_user_kb_path
        return get_user_kb_path(cfg.knowledge_paths, user_id)
    except KeyError:
        return None


@router.get("/notes", response_class=HTMLResponse)
async def notes_page(request: Request, user_id: int = Depends(get_current_user)):
    kb_path = _get_kb_path(user_id)
    notes = []
    if kb_path:
        try:
            notes = list_notes(kb_path)
        except Exception:
            logger.exception("Failed to list notes")

    return templates.TemplateResponse("notes.html", {
        "request": request,
        "page": "notes",
        "notes": notes,
    })


@router.get("/notes/{note_name:path}", response_class=HTMLResponse)
async def note_detail_page(
    request: Request,
    note_name: str,
    user_id: int = Depends(get_current_user),
):
    """Serve the SPA template — the Alpine.js init() reads the note name from the URL."""
    kb_path = _get_kb_path(user_id)
    notes = []
    if kb_path:
        try:
            notes = list_notes(kb_path)
        except Exception:
            logger.exception("Failed to list notes")

    return templates.TemplateResponse("notes.html", {
        "request": request,
        "page": "notes",
        "notes": notes,
    })


@router.get("/api/notes/{note_name:path}")
async def note_api(
    note_name: str,
    user_id: int = Depends(get_current_user),
):
    """JSON API for loading a single note (body + frontmatter + links + mentions)."""
    kb_path = _get_kb_path(user_id)
    if not kb_path:
        return JSONResponse({"error": "No knowledge base configured."}, status_code=400)

    try:
        note = read_note(kb_path, note_name)
    except FileNotFoundError:
        return JSONResponse({"error": "Note not found."}, status_code=404)

    try:
        links = get_links(kb_path, note_name)
    except FileNotFoundError:
        links = []

    try:
        mentions = find_mentions(kb_path, note_name)
    except Exception:
        mentions = []

    return JSONResponse({
        "name": note["_name"],
        "title": note.get("title", note["_name"]),
        "body": note["_body"],
        "tags": note.get("tags", []),
        "category": note.get("category"),
        "status": note.get("status"),
        "type": note.get("type"),
        "created_at": note.get("created_at"),
        "links": links,
        "mentions": mentions,
    })


@router.post("/notes/{note_name:path}")
async def save_note(
    note_name: str,
    payload: NoteUpdateRequest,
    user_id: int = Depends(get_current_user),
):
    kb_path = _get_kb_path(user_id)
    if not kb_path:
        return JSONResponse({"error": "No knowledge base configured."}, status_code=400)

    updates: dict = {}
    if payload.title is not None:
        updates["title"] = payload.title
    if payload.tags is not None:
        updates["tags"] = payload.tags
    if payload.category is not None:
        updates["category"] = payload.category

    try:
        edit_note(kb_path, note_name, content=payload.body, **updates)
    except FileNotFoundError:
        return JSONResponse({"error": "Note not found."}, status_code=404)

    return JSONResponse({"ok": True})
