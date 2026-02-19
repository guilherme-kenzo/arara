"""Agent-loop tools for knowledge graph operations."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

import json

from pydantic import BaseModel, field_validator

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

    @field_validator("frontmatter_updates", mode="before")
    @classmethod
    def parse_frontmatter_updates(cls, v):
        if isinstance(v, str):
            return json.loads(v)
        return v


class ListNotesInput(BaseModel):
    tags: Optional[list[str]] = None
    category: Optional[str] = None
    status: Optional[str] = None
    note_type: Optional[str] = None


class DeleteNoteInput(BaseModel):
    note_name: str


class SearchKnowledgeInput(BaseModel):
    query: str


class GrepKnowledgeInput(BaseModel):
    query: str
    limit: int = 10


class RebuildIndexInput(BaseModel):
    pass


class LinkNotesInput(BaseModel):
    source: str
    target: str
    edge_type: str


class UnlinkNotesInput(BaseModel):
    source: str
    target: str


class ExploreGraphInput(BaseModel):
    note_name: str
    max_depth: int = 2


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


class ExploreGraphTool(Tool):
    name = "explore_graph"
    description = (
        "Explore the knowledge graph starting from a note, following outgoing links "
        "up to max_depth hops away. Returns each reachable note with its title, tags, "
        "and outgoing connections. Useful for understanding the neighbourhood of a note "
        "or tracing chains of relationships."
    )
    input_model = ExploreGraphInput

    def __init__(self, kb_path: str) -> None:
        self.kb_path = kb_path

    async def execute(self, note_name: str, max_depth: int = 2) -> str:
        from arara.knowledge.edges import get_links

        if max_depth < 0:
            return "max_depth must be >= 0."
        if max_depth > 5:
            max_depth = 5  # guard against runaway traversals

        # BFS
        visited: dict[str, int] = {}   # note_name -> depth first reached
        node_info: dict[str, dict] = {}
        node_edges: dict[str, list[dict]] = {}
        queue: list[tuple[str, int]] = [(note_name, 0)]

        while queue:
            current, depth = queue.pop(0)
            if current in visited:
                continue
            visited[current] = depth

            try:
                note = read_note(self.kb_path, current)
                node_info[current] = {
                    "title": note.get("title", current),
                    "tags": note.get("tags", []),
                }
            except FileNotFoundError:
                node_info[current] = {"title": f"(not found) {current}", "tags": []}

            try:
                links = get_links(self.kb_path, current)
            except FileNotFoundError:
                links = []
            node_edges[current] = links

            if depth < max_depth:
                for link in links:
                    if link["target"] not in visited:
                        queue.append((link["target"], depth + 1))

        if not visited:
            return f"Note not found: {note_name}"

        # Collect targets that were referenced but not explored (beyond max_depth)
        truncated: set[str] = set()
        for node, links in node_edges.items():
            for link in links:
                if link["target"] not in visited:
                    truncated.add(link["target"])

        lines = [f"Graph from: {note_name} (max_depth={max_depth})", ""]
        for node, depth in visited.items():
            info = node_info[node]
            tags = info["tags"]
            tag_str = f" [{', '.join(tags)}]" if tags else ""
            lines.append(f"[depth {depth}] {node} — \"{info['title']}\"{tag_str}")
            links = node_edges.get(node, [])
            if links:
                for link in links:
                    suffix = " [not explored]" if link["target"] not in visited else ""
                    lines.append(f"  → {link['target']} ({link['edge_type']}){suffix}")
            else:
                lines.append("  (no outgoing links)")
            lines.append("")

        lines.append(f"Total: {len(visited)} note(s) within {max_depth} hop(s).")
        if truncated:
            lines.append(
                f"Not explored (beyond max_depth): {', '.join(sorted(truncated))}"
            )
        return "\n".join(lines)


class SearchKnowledgeTool(Tool):
    name = "search_knowledge"
    description = (
        "Search the knowledge base for notes relevant to a query. "
        "Uses a full-text index (FTS5 trigram) with BM25 ranking."
    )
    input_model = SearchKnowledgeInput

    def __init__(self, kb_path: str) -> None:
        self.kb_path = kb_path

    async def execute(self, query: str) -> str:
        from arara.knowledge.index import search

        logger.info("search_knowledge called: query=%r", query[:200])

        results = search(self.kb_path, query)
        logger.info("search_knowledge returned %d results", len(results))

        if not results:
            return "No relevant notes found."

        lines = []
        for r in results:
            name = r["name"]
            excerpt = r.get("excerpt", "")
            try:
                note = read_note(self.kb_path, name)
                title = note.get("title", name)
                body = note.get("_body", "")
            except FileNotFoundError:
                logger.warning("Note %r in index but not on disk, skipping", name)
                continue

            lines.append(f"## {title} ({name})")
            if excerpt:
                lines.append(f"Match: {excerpt}")
            lines.append(body)
            lines.append("")
        return "\n".join(lines).strip() if lines else "No relevant notes found."


class GrepKnowledgeTool(Tool):
    name = "grep_knowledge"
    description = (
        "Fallback search: runs grep on raw .md files in the knowledge base. "
        "Use ONLY when search_knowledge returns no results. "
        "Scores results by how many query terms appear in each file. "
        "Do NOT use this as your primary search tool — prefer search_knowledge."
    )
    input_model = GrepKnowledgeInput

    def __init__(self, kb_path: str) -> None:
        self.kb_path = kb_path

    async def execute(self, query: str, limit: int = 10) -> str:
        from arara.knowledge.index import grep_search

        logger.info("grep_knowledge called: query=%r", query[:200])

        results = await grep_search(self.kb_path, query, limit=limit)
        logger.info("grep_knowledge returned %d results", len(results))

        if not results:
            return "No matches found."

        lines = []
        for r in results:
            name = r["name"]
            title = r.get("title", name)
            excerpt = r.get("excerpt", "")
            lines.append(f"## {title} ({name})")
            if excerpt:
                lines.append(excerpt)
            lines.append("")
        return "\n".join(lines).strip()


class RebuildIndexTool(Tool):
    name = "rebuild_search_index"
    description = (
        "Rebuild the full-text search index for the knowledge base by re-scanning "
        "all notes. Use this if search_knowledge appears to be missing notes that exist."
    )
    input_model = RebuildIndexInput

    def __init__(self, kb_path: str) -> None:
        self.kb_path = kb_path

    async def execute(self) -> str:
        from arara.knowledge.index import rebuild_index

        count = rebuild_index(self.kb_path)
        return f"Search index rebuilt: {count} notes indexed."
