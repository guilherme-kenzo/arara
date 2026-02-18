"""Tests for .ignore file support in the knowledge base."""

from __future__ import annotations

from pathlib import Path

import pytest

from arara.knowledge.edges import find_mentions, insert_link, add_edge_type
from arara.knowledge.notes import (
    _is_ignored,
    _load_ignore_patterns,
    create_note,
    list_notes,
)
from arara.tools.search_helpers import GlobFilesTool, GrepFilesTool


@pytest.fixture
def kb_path(tmp_path):
    """Create a temporary knowledge base directory."""
    kb = tmp_path / "knowledge"
    kb.mkdir()
    return str(kb)


# ---------------------------------------------------------------------------
# Helper unit tests
# ---------------------------------------------------------------------------


class TestLoadIgnorePatterns:
    def test_missing_file(self, kb_path):
        patterns = _load_ignore_patterns(kb_path)
        assert patterns == []

    def test_empty_file(self, kb_path):
        (Path(kb_path) / ".ignore").write_text("")
        assert _load_ignore_patterns(kb_path) == []

    def test_skips_comments_and_blanks(self, kb_path):
        (Path(kb_path) / ".ignore").write_text(
            "# comment\n\ndrafts/*\n   \n# another comment\nprivate-*\n"
        )
        patterns = _load_ignore_patterns(kb_path)
        assert patterns == ["drafts/*", "private-*"]


class TestIsIgnored:
    def test_matches_glob(self, tmp_path):
        f = tmp_path / "drafts" / "note.md"
        f.parent.mkdir()
        f.touch()
        assert _is_ignored(f, tmp_path, ["drafts/*"]) is True

    def test_no_match(self, tmp_path):
        f = tmp_path / "note.md"
        f.touch()
        assert _is_ignored(f, tmp_path, ["drafts/*"]) is False

    def test_prefix_pattern(self, tmp_path):
        f = tmp_path / "private-journal.md"
        f.touch()
        assert _is_ignored(f, tmp_path, ["private-*"]) is True

    def test_empty_patterns(self, tmp_path):
        f = tmp_path / "note.md"
        f.touch()
        assert _is_ignored(f, tmp_path, []) is False


# ---------------------------------------------------------------------------
# Integration: list_notes
# ---------------------------------------------------------------------------


class TestListNotesIgnore:
    def test_ignored_notes_excluded(self, kb_path):
        create_note(kb_path, "Keep Me", "visible", ["t"])
        create_note(kb_path, "Private Journal", "hidden", ["t"])
        (Path(kb_path) / ".ignore").write_text("private-*\n")

        notes = list_notes(kb_path)
        names = [n["name"] for n in notes]
        assert "keep-me" in names
        assert "private-journal" not in names

    def test_no_ignore_file(self, kb_path):
        create_note(kb_path, "A", "a", ["t"])
        create_note(kb_path, "B", "b", ["t"])
        notes = list_notes(kb_path)
        assert len(notes) == 2

    def test_subdirectory_pattern(self, kb_path):
        drafts = Path(kb_path) / "drafts"
        drafts.mkdir()
        (drafts / "wip.md").write_text("---\ntitle: WIP\ntags: [t]\n---\nwip")
        create_note(kb_path, "Published", "done", ["t"])
        (Path(kb_path) / ".ignore").write_text("drafts/*\n")

        notes = list_notes(kb_path)
        names = [n["name"] for n in notes]
        assert "published" in names
        assert "drafts/wip" not in names


# ---------------------------------------------------------------------------
# Integration: grep / glob tools
# ---------------------------------------------------------------------------


class TestGrepIgnore:
    @pytest.mark.asyncio
    async def test_ignored_notes_excluded(self, kb_path):
        create_note(kb_path, "Visible", "the quick brown fox", ["t"])
        create_note(kb_path, "Private Secret", "the quick brown fox", ["t"])
        (Path(kb_path) / ".ignore").write_text("private-*\n")

        tool = GrepFilesTool(kb_path)
        result = await tool.execute(pattern="quick")
        assert "visible.md" in result
        assert "private-secret" not in result


class TestGlobIgnore:
    @pytest.mark.asyncio
    async def test_ignored_notes_excluded(self, kb_path):
        create_note(kb_path, "Visible", "body", ["t"])
        create_note(kb_path, "Private Note", "body", ["t"])
        (Path(kb_path) / ".ignore").write_text("private-*\n")

        tool = GlobFilesTool(kb_path)
        result = await tool.execute(pattern="*.md")
        assert "visible.md" in result
        assert "private-note" not in result


# ---------------------------------------------------------------------------
# Integration: find_mentions
# ---------------------------------------------------------------------------


class TestFindMentionsIgnore:
    def test_ignored_mentioner_excluded(self, kb_path):
        add_edge_type(kb_path, "part_of", "has_part", "Subtopic", False)
        create_note(kb_path, "Target", "body", ["t"])
        create_note(kb_path, "Good Link", "see [[target]]", ["t"])
        create_note(kb_path, "Private Link", "see [[target]]", ["t"])
        (Path(kb_path) / ".ignore").write_text("private-*\n")

        mentions = find_mentions(kb_path, "target")
        assert "good-link" in mentions
        assert "private-link" not in mentions
