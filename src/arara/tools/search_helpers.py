"""Search helper tools for the knowledge base search subagent."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from pydantic import BaseModel

from agent_loop import Tool
from arara.knowledge.notes import _is_ignored, _load_ignore_patterns

logger = logging.getLogger(__name__)


class GrepFilesInput(BaseModel):
    pattern: str
    path: str | None = None


class GlobFilesInput(BaseModel):
    pattern: str = "**/*.md"
    path: str | None = None


class GrepFilesTool(Tool):
    name = "grep_files"
    description = (
        "Search file contents in the knowledge base using a regex pattern. "
        "Returns matching lines with file paths."
    )
    input_model = GrepFilesInput

    def __init__(self, kb_path: str) -> None:
        self.kb_path = kb_path

    async def execute(self, pattern: str, path: str | None = None) -> str:
        search_path = Path(path) if path else Path(self.kb_path)
        if not search_path.exists():
            return f"Error: Path not found: {search_path}"

        try:
            compiled = re.compile(pattern, re.IGNORECASE)
        except re.error as e:
            return f"Error: Invalid regex: {e}"

        kb_root = Path(self.kb_path)
        ignore_patterns = _load_ignore_patterns(kb_root)

        matches = []
        files_searched = 0
        for md_path in sorted(search_path.glob("**/*.md")):
            if md_path.name.startswith("_"):
                continue
            if _is_ignored(md_path, kb_root, ignore_patterns):
                continue
            files_searched += 1
            try:
                for i, line in enumerate(md_path.read_text().splitlines(), 1):
                    if compiled.search(line):
                        rel = md_path.relative_to(search_path)
                        matches.append(f"{rel}:{i}: {line.strip()}")
            except Exception:
                continue

        logger.debug(
            "grep_files: pattern=%r, searched %d files, found %d matches",
            pattern, files_searched, len(matches),
        )

        if not matches:
            return "No matches found."
        # Limit output
        if len(matches) > 50:
            matches = matches[:50]
            matches.append(f"... ({len(matches)} total matches, showing first 50)")
        return "\n".join(matches)


class GlobFilesTool(Tool):
    name = "glob_files"
    description = (
        "Find files in the knowledge base matching a glob pattern. "
        "Returns file paths."
    )
    input_model = GlobFilesInput

    def __init__(self, kb_path: str) -> None:
        self.kb_path = kb_path

    async def execute(self, pattern: str = "**/*.md", path: str | None = None) -> str:
        search_path = Path(path) if path else Path(self.kb_path)
        if not search_path.exists():
            return f"Error: Path not found: {search_path}"

        kb_root = Path(self.kb_path)
        ignore_patterns = _load_ignore_patterns(kb_root)

        files = sorted(search_path.glob(pattern))
        files = [
            f for f in files
            if not f.name.startswith("_") and not _is_ignored(f, kb_root, ignore_patterns)
        ]

        logger.debug("glob_files: pattern=%r, found %d files", pattern, len(files))

        if not files:
            return "No files found."
        lines = [str(f) for f in files[:100]]
        if len(files) > 100:
            lines.append(f"... ({len(files)} total files, showing first 100)")
        return "\n".join(lines)
