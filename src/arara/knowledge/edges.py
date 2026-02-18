"""Edge operations for the knowledge graph.

Manages the edge type dictionary and link insertion/removal in notes.
Links are stored as ``- [[target]] (edge_type)`` lines in a Links section.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

DEFAULT_MAX_EDGES = 4

# Pattern matching a wiki-link line: - [[note-name]] (edge_type)
_LINK_PATTERN = re.compile(r"^- \[\[(.+?)\]\](?:\s+\((.+?)\))?\s*$")


# ---------------------------------------------------------------------------
# Edge type dictionary
# ---------------------------------------------------------------------------


def load_edge_types(kb_path: str) -> dict[str, Any]:
    """Read _edge_types.yaml from the knowledge base directory."""
    path = Path(kb_path) / "_edge_types.yaml"
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text()) or {}
    return data.get("edge_types", {})


def validate_edge_type(edge_types: dict[str, Any], type_name: str) -> bool:
    """Check if a type exists in the edge type dictionary."""
    return type_name in edge_types


def add_edge_type(
    kb_path: str,
    name: str,
    inverse: str,
    description: str,
    symmetric: bool = False,
) -> None:
    """Append a new edge type to _edge_types.yaml."""
    path = Path(kb_path) / "_edge_types.yaml"

    if path.exists():
        data = yaml.safe_load(path.read_text()) or {}
    else:
        data = {}

    edge_types = data.setdefault("edge_types", {})
    edge_types[name] = {
        "inverse": inverse,
        "description": description,
        "symmetric": symmetric,
    }

    path.write_text(yaml.dump(data, default_flow_style=False, allow_unicode=True))


# ---------------------------------------------------------------------------
# Link operations
# ---------------------------------------------------------------------------


def _find_links_section(lines: list[str]) -> tuple[int, int]:
    """Find the start and end line indices of the ## Links section.

    Returns (start, end) where start is the index of the '## Links' header
    and end is the index of the next section header or end of file.
    If no Links section exists, returns (-1, -1).
    """
    start = -1
    for i, line in enumerate(lines):
        if line.strip().lower() == "## links":
            start = i
            break

    if start == -1:
        return (-1, -1)

    end = len(lines)
    for i in range(start + 1, len(lines)):
        if lines[i].startswith("## "):
            end = i
            break

    return (start, end)


def get_links(kb_path: str, note_name: str) -> list[dict[str, str]]:
    """Return all outgoing links from a note with their edge types."""
    path = Path(kb_path) / f"{note_name}.md"
    if not path.exists():
        raise FileNotFoundError(f"Note not found: {note_name}")

    lines = path.read_text().splitlines()
    start, end = _find_links_section(lines)
    if start == -1:
        return []

    links = []
    for line in lines[start + 1 : end]:
        match = _LINK_PATTERN.match(line.strip())
        if match:
            links.append({
                "target": match.group(1),
                "edge_type": match.group(2) or "",
            })
    return links


def count_links(kb_path: str, note_name: str) -> int:
    """Count the number of outgoing links in a note."""
    return len(get_links(kb_path, note_name))


def insert_link(
    kb_path: str,
    source_note: str,
    target_note: str,
    edge_type: str,
    max_edges: int = DEFAULT_MAX_EDGES,
) -> str:
    """Add a link to the source note's Links section.

    Returns a status message. Enforces the edge budget unless the note's
    frontmatter has ``disable_edge_budget: true``.
    """
    path = Path(kb_path) / f"{source_note}.md"
    if not path.exists():
        raise FileNotFoundError(f"Note not found: {source_note}")

    target_path = Path(kb_path) / f"{target_note}.md"
    if not target_path.exists():
        raise FileNotFoundError(f"Target note not found: {target_note}")

    text = path.read_text()
    lines = text.splitlines()

    # Check edge budget via frontmatter
    from arara.knowledge.notes import _parse_note

    note_data = _parse_note(path)
    budget_disabled = note_data.get("disable_edge_budget", False)

    if not budget_disabled:
        current_count = count_links(kb_path, source_note)
        if current_count >= max_edges:
            return (
                f"Edge budget exceeded: {source_note} already has {current_count} links "
                f"(max {max_edges}). Set 'disable_edge_budget: true' in frontmatter to override."
            )

    # Check for duplicate
    existing = get_links(kb_path, source_note)
    for link in existing:
        if link["target"] == target_note:
            return f"Link already exists: {source_note} -> {target_note}"

    link_line = f"- [[{target_note}]] ({edge_type})"

    start, end = _find_links_section(lines)
    if start == -1:
        # Create Links section at the end
        lines.append("")
        lines.append("## Links")
        lines.append(link_line)
    else:
        # Insert before the end of the Links section
        lines.insert(end, link_line)

    path.write_text("\n".join(lines))
    return f"Link created: {source_note} -> {target_note} ({edge_type})"


def remove_link(kb_path: str, source_note: str, target_note: str) -> str:
    """Remove a link from the source note. Returns a status message."""
    path = Path(kb_path) / f"{source_note}.md"
    if not path.exists():
        raise FileNotFoundError(f"Note not found: {source_note}")

    lines = path.read_text().splitlines()
    start, end = _find_links_section(lines)

    if start == -1:
        return f"No links section found in {source_note}"

    new_lines = []
    removed = False
    for i, line in enumerate(lines):
        if start < i < end:
            match = _LINK_PATTERN.match(line.strip())
            if match and match.group(1) == target_note:
                removed = True
                continue
        new_lines.append(line)

    if not removed:
        return f"Link not found: {source_note} -> {target_note}"

    path.write_text("\n".join(new_lines))
    return f"Link removed: {source_note} -> {target_note}"


def find_mentions(kb_path: str, note_name: str) -> list[str]:
    """Find all notes that reference the given note via [[wiki-links]].

    Returns a list of note filenames (without .md) that contain [[note_name]].
    """
    from arara.knowledge.notes import _is_ignored, _load_ignore_patterns

    kb = Path(kb_path)
    pattern = f"[[{note_name}]]"
    ignore_patterns = _load_ignore_patterns(kb)
    mentions = []

    for path in sorted(kb.glob("*.md")):
        if path.stem == note_name or path.name.startswith("_"):
            continue
        if _is_ignored(path, kb, ignore_patterns):
            continue
        if pattern in path.read_text():
            mentions.append(path.stem)

    return mentions
