"""Agent-loop tools for knowledge graph operations."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from pydantic import BaseModel

from agent_loop import Tool

logger = logging.getLogger(__name__)

from arara.knowledge.notes import (
    create_note,
    delete_note,
    edit_note,
    list_notes,
    read_note,
)
from arara.knowledge.edges import (
    insert_link,
    remove_link,
)


# ---------------------------------------------------------------------------
# Input models
# ---------------------------------------------------------------------------


class CreateNoteInput(BaseModel):
    title: str
    content: str
    tags: list[str]
    category: Optional[str] = None
    extra_frontmatter: Optional[dict] = None


class ReadNoteInput(BaseModel):
    note_name: str


class EditNoteInput(BaseModel):
    note_name: str
    content: Optional[str] = None
    frontmatter_updates: Optional[dict] = None


class ListNotesInput(BaseModel):
    tags: Optional[list[str]] = None
    category: Optional[str] = None
    status: Optional[str] = None
    note_type: Optional[str] = None


class DeleteNoteInput(BaseModel):
    note_name: str


class SearchKnowledgeInput(BaseModel):
    query: str


class LinkNotesInput(BaseModel):
    source: str
    target: str
    edge_type: str


class UnlinkNotesInput(BaseModel):
    source: str
    target: str


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


class CreateNoteTool(Tool):
    name = "create_note"
    description = (
        "Create a new knowledge base note with title, content, and tags. "
        "Use extra_frontmatter for additional fields like type, status, due, priority. "
        "After creation, automatically searches for and links related notes."
    )
    input_model = CreateNoteInput

    def __init__(self, kb_path: str, user_id: int) -> None:
        self.kb_path = kb_path
        self.user_id = user_id

    async def execute(
        self,
        title: str,
        content: str,
        tags: list[str],
        category: str | None = None,
        extra_frontmatter: dict | None = None,
    ) -> str:
        try:
            path = create_note(
                self.kb_path, title=title, content=content, tags=tags, category=category,
                **(extra_frontmatter or {}),
            )
        except Exception as e:
            return f"Error creating note: {e}"

        # Run search pipeline to find and link related notes
        note_name = Path(path).stem
        linked = []
        try:
            from arara.agent.subagents.search import run_search_pipeline

            results = await run_search_pipeline(
                user_id=self.user_id,
                kb_path=self.kb_path,
                query=f"{title}\n\n{content}",
                mode="link",
                source_note=note_name,
            )
            linked = [r["name"] for r in results]
        except Exception as e:
            logger.warning("Search pipeline failed after note creation: %s", e)

        msg = f"Note created: {path}"
        if linked:
            msg += f"\nAuto-linked to: {', '.join(linked)}"
        return msg


class ReadNoteTool(Tool):
    name = "read_note"
    description = (
        "Read a knowledge base note. The note_name is the relative path without the .md extension "
        "(e.g. from grep result 'Folder/my-note.md:10: ...' use note_name='Folder/my-note'). "
        "Returns frontmatter and body."
    )
    input_model = ReadNoteInput

    def __init__(self, kb_path: str) -> None:
        self.kb_path = kb_path

    async def execute(self, note_name: str) -> str:
        try:
            note = read_note(self.kb_path, note_name)
            body = note.pop("_body")
            path = note.pop("_path")
            name = note.pop("_name")
            # Format for the agent
            lines = [f"# {note.get('title', name)}", f"Path: {path}", ""]
            for k, v in note.items():
                lines.append(f"{k}: {v}")
            lines.append("")
            lines.append(body)
            return "\n".join(lines)
        except FileNotFoundError as e:
            return str(e)


class EditNoteTool(Tool):
    name = "edit_note"
    description = (
        "Edit a knowledge base note. Can update the body content, "
        "frontmatter fields, or both."
    )
    input_model = EditNoteInput

    def __init__(self, kb_path: str) -> None:
        self.kb_path = kb_path

    async def execute(
        self,
        note_name: str,
        content: str | None = None,
        frontmatter_updates: dict | None = None,
    ) -> str:
        try:
            path = edit_note(
                self.kb_path,
                note_name,
                content=content,
                **(frontmatter_updates or {}),
            )
            return f"Note updated: {path}"
        except FileNotFoundError as e:
            return str(e)


class ListNotesTool(Tool):
    name = "list_notes"
    description = (
        "List knowledge base notes, optionally filtered by tags, category, status, "
        "or type (e.g. type='task' for tasks, type='event' for calendar events)."
    )
    input_model = ListNotesInput

    def __init__(self, kb_path: str) -> None:
        self.kb_path = kb_path

    async def execute(
        self,
        tags: list[str] | None = None,
        category: str | None = None,
        status: str | None = None,
        note_type: str | None = None,
    ) -> str:
        notes = list_notes(
            self.kb_path, tags=tags, category=category, status=status, note_type=note_type
        )
        if not notes:
            return "No notes found."
        lines = []
        for n in notes:
            tag_str = ", ".join(n["tags"]) if n["tags"] else ""
            lines.append(f"- {n['title']} [{tag_str}] ({n['name']})")
        return "\n".join(lines)


class DeleteNoteTool(Tool):
    name = "delete_note"
    description = "Delete a knowledge base note by name."
    input_model = DeleteNoteInput

    def __init__(self, kb_path: str) -> None:
        self.kb_path = kb_path

    async def execute(self, note_name: str) -> str:
        try:
            delete_note(self.kb_path, note_name)
            return f"Note '{note_name}' deleted."
        except FileNotFoundError as e:
            return str(e)


class LinkNotesTool(Tool):
    name = "link_notes"
    description = (
        "Create a typed link between two knowledge base notes. "
        "A subagent validates the edge type against the dictionary "
        "and enforces the edge budget."
    )
    input_model = LinkNotesInput

    def __init__(self, kb_path: str, user_id: int) -> None:
        self.kb_path = kb_path
        self.user_id = user_id

    async def execute(self, source: str, target: str, edge_type: str) -> str:
        from arara.agent.subagents.linker import create_linker_subagent

        try:
            agent, messages = create_linker_subagent(self.user_id, self.kb_path)
            prompt = (
                f"Link note '{source}' to note '{target}' with edge type '{edge_type}'. "
                "Validate the edge type against the dictionary. If the type doesn't exist, "
                "either suggest an existing type that fits or propose a new type with its "
                "inverse and description."
            )
            execution = await agent.run_async(input=prompt, messages=messages)
            return execution.response
        except Exception as e:
            return f"Error linking notes: {e}"


class UnlinkNotesTool(Tool):
    name = "unlink_notes"
    description = "Remove a link between two knowledge base notes."
    input_model = UnlinkNotesInput

    def __init__(self, kb_path: str) -> None:
        self.kb_path = kb_path

    async def execute(self, source: str, target: str) -> str:
        try:
            return remove_link(self.kb_path, source, target)
        except FileNotFoundError as e:
            return str(e)


class SearchKnowledgeTool(Tool):
    name = "search_knowledge"
    description = (
        "Search the knowledge base for notes relevant to a query. "
        "Uses an iterative search subagent and evaluator to find and rank results."
    )
    input_model = SearchKnowledgeInput

    def __init__(self, kb_path: str, user_id: int) -> None:
        self.kb_path = kb_path
        self.user_id = user_id

    async def execute(self, query: str) -> str:
        from arara.agent.subagents.search import run_search_pipeline

        logger.info("search_knowledge called: query=%r", query[:200])

        try:
            results = await run_search_pipeline(
                user_id=self.user_id,
                kb_path=self.kb_path,
                query=query,
                mode="retrieve",
            )
        except Exception as e:
            logger.error("search_knowledge failed: %s", e)
            return f"Error searching knowledge base: {e}"

        logger.info("search_knowledge returned %d results", len(results))

        if not results:
            return "No relevant notes found."

        lines = []
        for r in results:
            name = r["name"]
            reason = r.get("reason", "")
            try:
                note = read_note(self.kb_path, name)
                title = note.get("title", name)
                body = note.get("_body", "")
            except FileNotFoundError:
                logger.warning("Note %r matched but no longer exists, skipping", name)
                continue

            lines.append(f"## {title} ({name})")
            lines.append(f"Relevance: {reason}")
            lines.append(body)
            lines.append("")
        return "\n".join(lines).strip() if lines else "No relevant notes found."
