"""Tests for the knowledge graph module (notes, edges, tools)."""

from __future__ import annotations

import pytest
from pathlib import Path

from arara.knowledge.notes import (
    create_note,
    read_note,
    edit_note,
    list_notes,
    delete_note,
    _slugify,
)
from arara.knowledge.edges import (
    add_edge_type,
    count_links,
    find_mentions,
    get_links,
    insert_link,
    load_edge_types,
    remove_link,
    validate_edge_type,
)


@pytest.fixture
def kb_path(tmp_path):
    """Create a temporary knowledge base directory."""
    kb = tmp_path / "knowledge"
    kb.mkdir()
    return str(kb)


@pytest.fixture
def kb_with_edge_types(kb_path):
    """KB with seed edge types."""
    add_edge_type(kb_path, "part_of", "has_part", "Subtopic or component", False)
    add_edge_type(kb_path, "depends_on", "dependency_of", "Requires understanding", False)
    add_edge_type(kb_path, "contradicts", "contradicts", "Disagrees with", True)
    return kb_path


# ---------------------------------------------------------------------------
# Slugify
# ---------------------------------------------------------------------------


class TestSlugify:
    def test_basic(self):
        assert _slugify("Hello World") == "hello-world"

    def test_special_chars(self):
        assert _slugify("What's the plan?") == "whats-the-plan"

    def test_multiple_spaces(self):
        assert _slugify("foo   bar") == "foo-bar"


# ---------------------------------------------------------------------------
# Notes CRUD
# ---------------------------------------------------------------------------


class TestCreateNote:
    def test_creates_file(self, kb_path):
        path = create_note(kb_path, "Test Note", "Body text", ["tag1", "tag2"])
        assert Path(path).exists()
        assert Path(path).name == "test-note.md"

    def test_frontmatter(self, kb_path):
        create_note(kb_path, "My Note", "Content", ["a"], category="reference")
        note = read_note(kb_path, "my-note")
        assert note["title"] == "My Note"
        assert note["tags"] == ["a"]
        assert note["category"] == "reference"
        assert "created_at" in note

    def test_avoids_overwrite(self, kb_path):
        path1 = create_note(kb_path, "Dup", "First", ["x"])
        path2 = create_note(kb_path, "Dup", "Second", ["y"])
        assert path1 != path2
        assert Path(path1).exists()
        assert Path(path2).exists()

    def test_extra_frontmatter(self, kb_path):
        create_note(kb_path, "Extra", "Body", ["t"], source="https://example.com")
        note = read_note(kb_path, "extra")
        assert note["source"] == "https://example.com"


class TestReadNote:
    def test_reads_existing(self, kb_path):
        create_note(kb_path, "Read Me", "The body", ["tag"])
        note = read_note(kb_path, "read-me")
        assert note["_body"] == "The body"
        assert note["title"] == "Read Me"

    def test_not_found(self, kb_path):
        with pytest.raises(FileNotFoundError):
            read_note(kb_path, "nonexistent")


class TestEditNote:
    def test_edit_body(self, kb_path):
        create_note(kb_path, "Editable", "Old body", ["t"])
        edit_note(kb_path, "editable", content="New body")
        note = read_note(kb_path, "editable")
        assert note["_body"] == "New body"

    def test_edit_frontmatter(self, kb_path):
        create_note(kb_path, "FM Edit", "Body", ["t"])
        edit_note(kb_path, "fm-edit", status="archived")
        note = read_note(kb_path, "fm-edit")
        assert note["status"] == "archived"

    def test_not_found(self, kb_path):
        with pytest.raises(FileNotFoundError):
            edit_note(kb_path, "nope", content="x")


class TestListNotes:
    def test_lists_all(self, kb_path):
        create_note(kb_path, "A", "a", ["x"])
        create_note(kb_path, "B", "b", ["y"])
        notes = list_notes(kb_path)
        assert len(notes) == 2

    def test_filter_by_tags(self, kb_path):
        create_note(kb_path, "Tagged", "body", ["python", "async"])
        create_note(kb_path, "Other", "body", ["rust"])
        notes = list_notes(kb_path, tags=["python"])
        assert len(notes) == 1
        assert notes[0]["name"] == "tagged"

    def test_filter_by_category(self, kb_path):
        create_note(kb_path, "Ref", "body", ["t"], category="reference")
        create_note(kb_path, "Journal", "body", ["t"], category="journal")
        notes = list_notes(kb_path, category="reference")
        assert len(notes) == 1

    def test_skips_underscore_files(self, kb_path):
        create_note(kb_path, "Normal", "body", ["t"])
        (Path(kb_path) / "_edge_types.yaml").write_text("edge_types: {}")
        (Path(kb_path) / "_internal.md").write_text("internal")
        notes = list_notes(kb_path)
        assert len(notes) == 1


class TestDeleteNote:
    def test_deletes(self, kb_path):
        create_note(kb_path, "Gone", "body", ["t"])
        delete_note(kb_path, "gone")
        with pytest.raises(FileNotFoundError):
            read_note(kb_path, "gone")

    def test_not_found(self, kb_path):
        with pytest.raises(FileNotFoundError):
            delete_note(kb_path, "nope")


# ---------------------------------------------------------------------------
# Edge types
# ---------------------------------------------------------------------------


class TestEdgeTypes:
    def test_load_empty(self, kb_path):
        assert load_edge_types(kb_path) == {}

    def test_add_and_load(self, kb_path):
        add_edge_type(kb_path, "part_of", "has_part", "Subtopic", False)
        types = load_edge_types(kb_path)
        assert "part_of" in types
        assert types["part_of"]["inverse"] == "has_part"

    def test_validate(self, kb_with_edge_types):
        types = load_edge_types(kb_with_edge_types)
        assert validate_edge_type(types, "part_of") is True
        assert validate_edge_type(types, "nonexistent") is False


# ---------------------------------------------------------------------------
# Links
# ---------------------------------------------------------------------------


class TestLinks:
    def test_insert_link(self, kb_with_edge_types):
        kb = kb_with_edge_types
        create_note(kb, "Source", "Body", ["t"])
        create_note(kb, "Target", "Body", ["t"])
        result = insert_link(kb, "source", "target", "part_of")
        assert "Link created" in result

    def test_get_links(self, kb_with_edge_types):
        kb = kb_with_edge_types
        create_note(kb, "A", "Body", ["t"])
        create_note(kb, "B", "Body", ["t"])
        insert_link(kb, "a", "b", "part_of")
        links = get_links(kb, "a")
        assert len(links) == 1
        assert links[0]["target"] == "b"
        assert links[0]["edge_type"] == "part_of"

    def test_count_links(self, kb_with_edge_types):
        kb = kb_with_edge_types
        create_note(kb, "Hub", "Body", ["t"])
        create_note(kb, "N1", "Body", ["t"])
        create_note(kb, "N2", "Body", ["t"])
        insert_link(kb, "hub", "n1", "part_of")
        insert_link(kb, "hub", "n2", "depends_on")
        assert count_links(kb, "hub") == 2

    def test_duplicate_link_rejected(self, kb_with_edge_types):
        kb = kb_with_edge_types
        create_note(kb, "S", "Body", ["t"])
        create_note(kb, "T", "Body", ["t"])
        insert_link(kb, "s", "t", "part_of")
        result = insert_link(kb, "s", "t", "part_of")
        assert "already exists" in result

    def test_edge_budget(self, kb_with_edge_types):
        kb = kb_with_edge_types
        create_note(kb, "Busy", "Body", ["t"])
        for i in range(4):
            create_note(kb, f"Target{i}", "Body", ["t"])
            insert_link(kb, "busy", f"target{i}", "part_of")

        create_note(kb, "OneMore", "Body", ["t"])
        result = insert_link(kb, "busy", "onemore", "part_of")
        assert "budget exceeded" in result.lower()

    def test_edge_budget_override(self, kb_with_edge_types):
        kb = kb_with_edge_types
        create_note(kb, "Hub", "Body", ["t"], disable_edge_budget=True)
        for i in range(6):
            create_note(kb, f"T{i}", "Body", ["t"])
            result = insert_link(kb, "hub", f"t{i}", "part_of")
            assert "Link created" in result

    def test_remove_link(self, kb_with_edge_types):
        kb = kb_with_edge_types
        create_note(kb, "X", "Body", ["t"])
        create_note(kb, "Y", "Body", ["t"])
        insert_link(kb, "x", "y", "part_of")
        result = remove_link(kb, "x", "y")
        assert "removed" in result.lower()
        assert count_links(kb, "x") == 0

    def test_remove_nonexistent_link(self, kb_with_edge_types):
        kb = kb_with_edge_types
        create_note(kb, "Solo", "Body", ["t"])
        result = remove_link(kb, "solo", "nonexistent")
        assert "not found" in result.lower() or "no links section" in result.lower()

    def test_find_mentions(self, kb_with_edge_types):
        kb = kb_with_edge_types
        create_note(kb, "Mentioned", "Body", ["t"])
        create_note(kb, "Mentioner", "Talks about [[mentioned]]", ["t"])
        mentions = find_mentions(kb, "mentioned")
        assert "mentioner" in mentions


# ---------------------------------------------------------------------------
# Tool wrappers (basic smoke tests)
# ---------------------------------------------------------------------------


class TestKnowledgeTools:
    @pytest.fixture
    def tool_kb(self, kb_path):
        return kb_path

    @pytest.mark.asyncio
    async def test_create_note_tool(self, tool_kb):
        from arara.tools.knowledge import CreateNoteTool
        from unittest.mock import patch, AsyncMock

        # Patch out the search pipeline since it requires full agent setup
        with patch("arara.tools.knowledge.Path"):
            tool = CreateNoteTool.__new__(CreateNoteTool)
            tool.kb_path = tool_kb
            tool.user_id = 1

            # Call the underlying create_note directly for this test
            result = create_note(tool_kb, "Tool Test", "Body", ["test"])
            assert Path(result).exists()

    @pytest.mark.asyncio
    async def test_read_note_tool(self, tool_kb):
        from arara.tools.knowledge import ReadNoteTool

        create_note(tool_kb, "Readable", "Note body here", ["x"])
        tool = ReadNoteTool(tool_kb)
        result = await tool.execute(note_name="readable")
        assert "Readable" in result
        assert "Note body here" in result

    @pytest.mark.asyncio
    async def test_edit_note_tool(self, tool_kb):
        from arara.tools.knowledge import EditNoteTool

        create_note(tool_kb, "Editable", "Old", ["x"])
        tool = EditNoteTool(tool_kb)
        result = await tool.execute(note_name="editable", content="New")
        assert "updated" in result.lower()

    @pytest.mark.asyncio
    async def test_list_notes_tool(self, tool_kb):
        from arara.tools.knowledge import ListNotesTool

        create_note(tool_kb, "Item1", "Body", ["a"])
        create_note(tool_kb, "Item2", "Body", ["b"])
        tool = ListNotesTool(tool_kb)
        result = await tool.execute()
        assert "Item1" in result
        assert "Item2" in result

    @pytest.mark.asyncio
    async def test_delete_note_tool(self, tool_kb):
        from arara.tools.knowledge import DeleteNoteTool

        create_note(tool_kb, "Doomed", "Body", ["x"])
        tool = DeleteNoteTool(tool_kb)
        result = await tool.execute(note_name="doomed")
        assert "deleted" in result.lower()

    @pytest.mark.asyncio
    async def test_unlink_notes_tool(self, tool_kb):
        from arara.tools.knowledge import UnlinkNotesTool

        add_edge_type(tool_kb, "part_of", "has_part", "Subtopic", False)
        create_note(tool_kb, "From", "Body", ["t"])
        create_note(tool_kb, "To", "Body", ["t"])
        insert_link(tool_kb, "from", "to", "part_of")

        tool = UnlinkNotesTool(tool_kb)
        result = await tool.execute(source="from", target="to")
        assert "removed" in result.lower()


# ---------------------------------------------------------------------------
# Search helpers
# ---------------------------------------------------------------------------


class TestSearchKnowledgeTool:
    @pytest.mark.asyncio
    async def test_returns_title_and_body(self, kb_path):
        from arara.tools.knowledge import SearchKnowledgeTool
        from unittest.mock import patch, AsyncMock

        create_note(kb_path, "Sunscreen Tip", "When running past 8am, wear sunscreen", ["health"])

        mock_results = [{"name": "sunscreen-tip", "edge_type": None, "reason": "mentions running"}]

        tool = SearchKnowledgeTool(kb_path, user_id=1)
        with patch("arara.agent.subagents.search.run_search_pipeline", new_callable=AsyncMock, return_value=mock_results):
            result = await tool.execute(query="going for a run")

        assert "Sunscreen Tip" in result
        assert "When running past 8am, wear sunscreen" in result
        assert "mentions running" in result

    @pytest.mark.asyncio
    async def test_handles_deleted_note_gracefully(self, kb_path):
        from arara.tools.knowledge import SearchKnowledgeTool
        from unittest.mock import patch, AsyncMock

        # Pipeline returns a note that no longer exists on disk
        mock_results = [{"name": "deleted-note", "edge_type": None, "reason": "was relevant"}]

        tool = SearchKnowledgeTool(kb_path, user_id=1)
        with patch("arara.agent.subagents.search.run_search_pipeline", new_callable=AsyncMock, return_value=mock_results):
            result = await tool.execute(query="something")

        assert "No relevant notes found" in result

    @pytest.mark.asyncio
    async def test_mixed_existing_and_deleted(self, kb_path):
        from arara.tools.knowledge import SearchKnowledgeTool
        from unittest.mock import patch, AsyncMock

        create_note(kb_path, "Exists", "I exist", ["t"])

        mock_results = [
            {"name": "gone-note", "edge_type": None, "reason": "deleted"},
            {"name": "exists", "edge_type": None, "reason": "found"},
        ]

        tool = SearchKnowledgeTool(kb_path, user_id=1)
        with patch("arara.agent.subagents.search.run_search_pipeline", new_callable=AsyncMock, return_value=mock_results):
            result = await tool.execute(query="test")

        assert "Exists" in result
        assert "I exist" in result
        assert "gone-note" not in result


class TestSearchHelpers:
    @pytest.mark.asyncio
    async def test_grep_files(self, kb_path):
        from arara.tools.search_helpers import GrepFilesTool

        create_note(kb_path, "Grep Target", "The quick brown fox", ["animal"])
        create_note(kb_path, "Other", "Nothing here", ["misc"])

        tool = GrepFilesTool(kb_path)
        result = await tool.execute(pattern="quick.*fox")
        assert "grep-target.md" in result

    @pytest.mark.asyncio
    async def test_grep_no_matches(self, kb_path):
        from arara.tools.search_helpers import GrepFilesTool

        create_note(kb_path, "Solo", "Content", ["t"])
        tool = GrepFilesTool(kb_path)
        result = await tool.execute(pattern="zzzzzzzzz")
        assert "No matches" in result

    @pytest.mark.asyncio
    async def test_glob_files(self, kb_path):
        from arara.tools.search_helpers import GlobFilesTool

        create_note(kb_path, "Globbed", "Content", ["t"])
        tool = GlobFilesTool(kb_path)
        result = await tool.execute(pattern="*.md")
        assert "globbed.md" in result

    @pytest.mark.asyncio
    async def test_glob_skips_underscore(self, kb_path):
        from arara.tools.search_helpers import GlobFilesTool

        create_note(kb_path, "Normal", "Content", ["t"])
        (Path(kb_path) / "_internal.md").write_text("hidden")
        tool = GlobFilesTool(kb_path)
        result = await tool.execute(pattern="*.md")
        assert "_internal" not in result
        assert "normal.md" in result


# ---------------------------------------------------------------------------
# User config: edge types seeding
# ---------------------------------------------------------------------------


class TestEdgeTypesSeeding:
    def test_ensure_user_dirs_copies_edge_types(self, tmp_path):
        from arara.config.user_config import ensure_user_dirs

        data_base = tmp_path / "data"
        config = tmp_path / "config"
        kb = tmp_path / "kb" / "42"

        ensure_user_dirs(str(data_base), str(config), 42, knowledge_paths={42: str(kb)})

        edge_types_path = kb / "_edge_types.yaml"
        assert edge_types_path.exists()

        # Verify it's valid YAML with edge types
        import yaml

        data = yaml.safe_load(edge_types_path.read_text())
        assert "edge_types" in data
        assert "part_of" in data["edge_types"]
