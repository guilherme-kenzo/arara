"""Note CRUD operations for the knowledge graph.

Notes are markdown files with YAML frontmatter, stored in the user's
knowledge base directory.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)


def _load_ignore_patterns(kb_path: str | Path) -> list[str]:
    """Read .ignore from the knowledge base root, returning a list of patterns.

    Blank lines and lines starting with ``#`` are skipped.
    """
    ignore_file = Path(kb_path) / ".ignore"
    if not ignore_file.exists():
        return []
    patterns: list[str] = []
    for line in ignore_file.read_text().splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            patterns.append(stripped)
    return patterns


def _is_ignored(path: Path, kb_root: Path, patterns: list[str]) -> bool:
    """Check whether *path* matches any ignore pattern.

    Patterns are matched against the path relative to *kb_root* using
    :func:`fnmatch.fnmatch`.
    """
    rel = str(path.relative_to(kb_root))
    return any(fnmatch(rel, pat) for pat in patterns)


def _normalize_note_name(note_name: str) -> str:
    """Strip .md extension if present so callers can pass either format."""
    if note_name.endswith(".md"):
        return note_name[:-3]
    return note_name


def _slugify(title: str) -> str:
    """Convert a title to a filesystem-safe slug."""
    slug = title.lower().strip()
    slug = re.sub(r"[^\w\s-]", "", slug)
    slug = re.sub(r"[\s_]+", "-", slug)
    slug = re.sub(r"-+", "-", slug).strip("-")
    return slug


def _parse_note(path: Path, kb_root: Path | None = None) -> dict[str, Any]:
    """Parse a markdown note into frontmatter dict + body string.

    If kb_root is provided, _name is the relative path without .md extension
    (e.g. "Folder/my-note"). Otherwise falls back to the filename stem.
    """
    text = path.read_text()

    if kb_root is not None:
        name = str(path.relative_to(kb_root).with_suffix(""))
    else:
        name = path.stem

    # Match YAML frontmatter delimited by ---
    match = re.match(r"^---\n(.*?)\n---\n?(.*)", text, re.DOTALL)
    if not match:
        return {"_frontmatter": {}, "_body": text, "_path": str(path), "_name": name}

    frontmatter = yaml.safe_load(match.group(1)) or {}
    body = match.group(2)
    return {"_body": body, "_path": str(path), "_name": name, **frontmatter}


def _serialize_note(frontmatter: dict[str, Any], body: str) -> str:
    """Serialize frontmatter + body into a markdown note string."""
    fm_str = yaml.dump(frontmatter, default_flow_style=False, allow_unicode=True).strip()
    return f"---\n{fm_str}\n---\n{body}"


def create_note(
    kb_path: str,
    title: str,
    content: str,
    tags: list[str],
    category: str | None = None,
    **extra_frontmatter: Any,
) -> str:
    """Create a new note with YAML frontmatter. Returns the file path."""
    kb = Path(kb_path)
    slug = _slugify(title)
    path = kb / f"{slug}.md"

    # Avoid overwriting
    if path.exists():
        counter = 1
        while (kb / f"{slug}-{counter}.md").exists():
            counter += 1
        path = kb / f"{slug}-{counter}.md"

    frontmatter: dict[str, Any] = {
        "title": title,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "tags": tags,
    }
    if category:
        frontmatter["category"] = category
    frontmatter.update(extra_frontmatter)

    path.write_text(_serialize_note(frontmatter, content))

    try:
        from arara.knowledge.index import index_note
        note_name = str(path.relative_to(kb).with_suffix(""))
        index_note(str(kb_path), note_name, title, content)
    except Exception as e:
        logger.warning("Failed to index note %s: %s", path, e)

    return str(path)


def read_note(kb_path: str, note_name: str) -> dict[str, Any]:
    """Read a note by name (relative path, with or without .md extension)."""
    note_name = _normalize_note_name(note_name)
    kb = Path(kb_path)
    path = kb / f"{note_name}.md"
    if not path.exists():
        raise FileNotFoundError(f"Note not found: {note_name}")
    return _parse_note(path, kb_root=kb)


def edit_note(
    kb_path: str,
    note_name: str,
    content: str | None = None,
    **frontmatter_updates: Any,
) -> str:
    """Update a note's body and/or frontmatter fields. Returns the file path."""
    note_name = _normalize_note_name(note_name)
    path = Path(kb_path) / f"{note_name}.md"
    if not path.exists():
        raise FileNotFoundError(f"Note not found: {note_name}")

    note = _parse_note(path)
    body = note.pop("_body")
    note.pop("_path")
    note.pop("_name")
    frontmatter = note

    if content is not None:
        body = content
    frontmatter.update(frontmatter_updates)

    path.write_text(_serialize_note(frontmatter, body))

    try:
        from arara.knowledge.index import index_note
        index_note(kb_path, note_name, frontmatter.get("title", note_name), body)
    except Exception as e:
        logger.warning("Failed to update index for note %s: %s", note_name, e)

    return str(path)


def list_notes(
    kb_path: str,
    tags: list[str] | None = None,
    category: str | None = None,
    status: str | None = None,
    note_type: str | None = None,
) -> list[dict[str, Any]]:
    """List notes, optionally filtered by frontmatter fields."""
    kb = Path(kb_path)
    results = []
    ignore_patterns = _load_ignore_patterns(kb)

    for path in sorted(kb.glob("**/*.md")):
        if path.name.startswith("_"):
            continue
        if _is_ignored(path, kb, ignore_patterns):
            continue
        note = _parse_note(path, kb_root=kb)

        # Apply filters
        if tags:
            note_tags = note.get("tags", [])
            if not any(t in note_tags for t in tags):
                continue
        if category and note.get("category") != category:
            continue
        if status and note.get("status") != status:
            continue
        if note_type and note.get("type") != note_type:
            continue

        results.append({
            "title": note.get("title", note["_name"]),
            "tags": note.get("tags", []),
            "category": note.get("category"),
            "status": note.get("status"),
            "type": note.get("type"),
            "path": note["_path"],
            "name": note["_name"],
            "created_at": note.get("created_at"),
        })

    return results


def delete_note(kb_path: str, note_name: str) -> None:
    """Delete a note file."""
    note_name = _normalize_note_name(note_name)
    path = Path(kb_path) / f"{note_name}.md"
    if not path.exists():
        raise FileNotFoundError(f"Note not found: {note_name}")
    path.unlink()

    try:
        from arara.knowledge.index import remove_from_index
        remove_from_index(kb_path, note_name)
    except Exception as e:
        logger.warning("Failed to remove note %s from index: %s", note_name, e)
