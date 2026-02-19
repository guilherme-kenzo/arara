"""Tests for the knowledge module: notes, edges, FTS5 index, grep search, and tools."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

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
from arara.knowledge.index import (
    _db_path,
    ensure_index,
    grep_search,
    index_note,
    rebuild_index,
    remove_from_index,
    search,
)
from arara.knowledge.notes import (
    _slugify,
    create_note,
    delete_note,
    edit_note,
    list_notes,
    read_note,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def kb_path(tmp_path):
    """Empty temporary knowledge base directory."""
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


# Notes with enough vocabulary variety to exercise search tests.
_SAMPLE_NOTES = [
    {
        "title": "Running Technique",
        "content": (
            "Focus on cadence and foot strike when running long distances. "
            "Mid-foot strike reduces impact on joints."
        ),
        "tags": ["fitness", "running"],
    },
    {
        "title": "Morning Routine",
        "content": (
            "Wake at 6am. Drink water immediately. "
            "Stretch for ten minutes before exercise."
        ),
        "tags": ["habits", "health"],
    },
    {
        "title": "Python Decorators",
        "content": (
            "Decorators wrap functions using the @syntax. "
            "Commonly used for logging, caching, and access control."
        ),
        "tags": ["programming", "python"],
    },
    {
        "title": "SQLite Performance",
        "content": (
            "Use WAL mode for concurrent writes. "
            "FTS5 enables full-text search with trigram tokenization."
        ),
        "tags": ["database", "sqlite"],
    },
    {
        "title": "Exercise Benefits",
        "content": (
            "Regular physical activity improves cardiovascular health. "
            "Even thirty minutes of walking is beneficial."
        ),
        "tags": ["fitness", "health"],
    },
]


@pytest.fixture
def kb_with_notes(kb_path):
    """KB with several pre-created notes, indexed via the normal create_note path."""
    for note_data in _SAMPLE_NOTES:
        create_note(kb_path, note_data["title"], note_data["content"], note_data["tags"])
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
# Notes CRUD — file layer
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

    def test_indexes_content(self, kb_path):
        """create_note automatically adds the note to the FTS5 index."""
        create_note(kb_path, "Indexed Note", "xylophone_unique_term", ["t"])
        results = search(kb_path, "xylophone_unique_term")
        assert any(r["name"] == "indexed-note" for r in results)

    def test_indexes_title(self, kb_path):
        """The note title is indexed and searchable."""
        create_note(kb_path, "Zeppelin Architecture", "Some body content", ["t"])
        results = search(kb_path, "Zeppelin")
        assert any(r["name"] == "zeppelin-architecture" for r in results)

    def test_avoids_overwrite_both_indexed(self, kb_path):
        """Both notes from a collision are independently searchable."""
        create_note(kb_path, "Dup", "first_version_term", ["x"])
        create_note(kb_path, "Dup", "second_version_term", ["y"])
        assert search(kb_path, "first_version_term")
        assert search(kb_path, "second_version_term")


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

    def test_updates_index(self, kb_path):
        """edit_note replaces the old index entry with the new content."""
        create_note(kb_path, "Mutable", "original_quark_term", ["t"])
        assert search(kb_path, "original_quark_term")

        edit_note(kb_path, "mutable", content="replacement_neutrino_term")

        assert not search(kb_path, "original_quark_term")
        assert search(kb_path, "replacement_neutrino_term")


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

    def test_removes_from_index(self, kb_path):
        """delete_note removes the note from the FTS5 index."""
        create_note(kb_path, "Ephemeral", "ephemeral_boson_term", ["t"])
        assert search(kb_path, "ephemeral_boson_term")

        delete_note(kb_path, "ephemeral")

        assert not search(kb_path, "ephemeral_boson_term")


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
# FTS5 index — direct function tests
# ---------------------------------------------------------------------------


class TestFTS5Index:
    def test_ensure_index_creates_db(self, kb_path):
        ensure_index(kb_path)
        assert _db_path(kb_path).exists()

    def test_ensure_index_creates_table(self, kb_path):
        ensure_index(kb_path)
        conn = sqlite3.connect(str(_db_path(kb_path)))
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='notes_fts'"
        ).fetchall()
        conn.close()
        assert rows

    def test_index_note_stored(self, kb_path):
        index_note(kb_path, "my-note", "My Note Title", "Body with unique_quux content")
        results = search(kb_path, "unique_quux")
        assert len(results) == 1
        assert results[0]["name"] == "my-note"
        assert results[0]["title"] == "My Note Title"

    def test_index_note_upsert(self, kb_path):
        """Re-indexing a note replaces the old entry."""
        index_note(kb_path, "note", "Title", "old_frambozenbier_term")
        index_note(kb_path, "note", "Title", "new_zwiebelkuchen_term")
        assert not search(kb_path, "old_frambozenbier_term")
        assert search(kb_path, "new_zwiebelkuchen_term")

    def test_remove_from_index(self, kb_path):
        index_note(kb_path, "deletable", "Title", "content_to_remove_xyz")
        assert search(kb_path, "content_to_remove_xyz")
        remove_from_index(kb_path, "deletable")
        assert not search(kb_path, "content_to_remove_xyz")

    def test_remove_nonexistent_is_noop(self, kb_path):
        """Removing a note that was never indexed does not raise."""
        remove_from_index(kb_path, "never-existed")

    def test_search_no_index_returns_empty(self, kb_path):
        """If _search.db does not exist, search returns an empty list."""
        results = search(kb_path, "anything")
        assert results == []

    def test_search_basic(self, kb_with_notes):
        """A term that appears in one note's content returns that note."""
        results = search(kb_with_notes, "cadence")
        names = [r["name"] for r in results]
        assert "running-technique" in names

    def test_search_returns_multiple(self, kb_with_notes):
        """A term matching multiple notes returns all of them."""
        # "exercise" appears in Morning Routine's body and Exercise Benefits' title
        results = search(kb_with_notes, "exercise")
        assert len(results) >= 2

    def test_search_no_match_returns_empty(self, kb_with_notes):
        results = search(kb_with_notes, "xkcd_nonexistent_zzzz")
        assert results == []

    def test_search_and_fallback_to_or(self, kb_path):
        """AND query yields nothing → falls back to OR and returns partial matches."""
        index_note(kb_path, "note-a", "Python Stuff", "decorators and closures")
        index_note(kb_path, "note-b", "SQLite Stuff", "WAL mode and triggers")
        # "python" is only in note-a, "sqlite" only in note-b; AND returns nothing
        results = search(kb_path, "python sqlite")
        names = [r["name"] for r in results]
        assert "note-a" in names
        assert "note-b" in names

    def test_search_short_query_returns_empty(self, kb_path):
        """Tokens shorter than 3 characters are dropped; all-short query → empty."""
        index_note(kb_path, "note", "AB CD", "ef gh ij")
        results = search(kb_path, "ab cd")
        assert results == []

    def test_search_title_weighted_higher(self, kb_path):
        """A title match (weight 5.0) ranks above a body-only match."""
        # note-a: query term only in title
        index_note(kb_path, "note-a", "Electromagnetic Induction", "Physics principles.")
        # note-b: query term only in body
        index_note(
            kb_path, "note-b", "Physics Notes",
            "Electromagnetic induction powers electric motors and generators."
        )
        results = search(kb_path, "electromagnetic")
        names = [r["name"] for r in results]
        assert names.index("note-a") < names.index("note-b")

    def test_search_result_has_excerpt(self, kb_path):
        """Results include a non-empty snippet excerpt."""
        index_note(kb_path, "note", "Title", "The quick brown fox jumps over the lazy dog")
        results = search(kb_path, "quick brown fox")
        assert results[0]["excerpt"]

    def test_search_respects_limit(self, kb_path):
        for i in range(10):
            index_note(kb_path, f"note-{i}", f"Title {i}", "common_term_shared")
        results = search(kb_path, "common_term_shared", limit=3)
        assert len(results) <= 3

    def test_search_is_case_insensitive(self, kb_path):
        index_note(kb_path, "note", "Title", "PostgreSQL performance tuning")
        assert search(kb_path, "postgresql")
        assert search(kb_path, "POSTGRESQL")
        assert search(kb_path, "PostgreSQL")


# ---------------------------------------------------------------------------
# Rebuild index
# ---------------------------------------------------------------------------


class TestRebuildIndex:
    def test_indexes_all_notes(self, kb_path):
        create_note(kb_path, "Alpha", "alpha_unique_rebuild_term", ["t"])
        create_note(kb_path, "Beta", "beta_unique_rebuild_term", ["t"])
        # Wipe the index to simulate a stale state
        conn = sqlite3.connect(str(_db_path(kb_path)))
        conn.execute("DELETE FROM notes_fts")
        conn.commit()
        conn.close()

        rebuild_index(kb_path)

        assert search(kb_path, "alpha_unique_rebuild_term")
        assert search(kb_path, "beta_unique_rebuild_term")

    def test_returns_count(self, kb_path):
        create_note(kb_path, "One", "body", ["t"])
        create_note(kb_path, "Two", "body", ["t"])
        count = rebuild_index(kb_path)
        assert count == 2

    def test_clears_stale_entries(self, kb_path):
        """Notes deleted from disk are removed from the index after a rebuild."""
        create_note(kb_path, "Stale", "stale_unique_ferromagnetic_term", ["t"])
        # Delete the .md file directly (bypassing delete_note to leave a stale entry)
        (Path(kb_path) / "stale.md").unlink()

        rebuild_index(kb_path)

        assert not search(kb_path, "stale_unique_ferromagnetic_term")

    def test_skips_underscore_files(self, kb_path):
        """_prefixed .md files are not indexed during rebuild."""
        create_note(kb_path, "Normal", "normal_content_here", ["t"])
        (Path(kb_path) / "_internal.md").write_text(
            "---\ntitle: Internal\ntags: []\n---\ninternal_secret_content"
        )

        rebuild_index(kb_path)

        assert search(kb_path, "normal_content_here")
        assert not search(kb_path, "internal_secret_content")


# ---------------------------------------------------------------------------
# Grep search
# ---------------------------------------------------------------------------


class TestGrepSearch:
    @pytest.mark.asyncio
    async def test_basic_match(self, kb_path):
        create_note(kb_path, "Target", "xylitol_grep_unique_term in body", ["t"])
        create_note(kb_path, "Other", "nothing relevant here", ["t"])
        results = await grep_search(kb_path, "xylitol_grep_unique_term")
        names = [r["name"] for r in results]
        assert "target" in names
        assert "other" not in names

    @pytest.mark.asyncio
    async def test_ranks_by_term_count(self, kb_path):
        """Files matching more query terms score higher."""
        create_note(kb_path, "Both Terms", "alpha_grepterm beta_grepterm here", ["t"])
        create_note(kb_path, "One Term", "only alpha_grepterm present", ["t"])
        results = await grep_search(kb_path, "alpha_grepterm beta_grepterm")
        assert results[0]["name"] == "both-terms"

    @pytest.mark.asyncio
    async def test_no_match_returns_empty(self, kb_path):
        create_note(kb_path, "Note", "some content", ["t"])
        results = await grep_search(kb_path, "zzz_nonexistent_term_xyz")
        assert results == []

    @pytest.mark.asyncio
    async def test_empty_query_returns_empty(self, kb_path):
        results = await grep_search(kb_path, "")
        assert results == []

    @pytest.mark.asyncio
    async def test_single_char_terms_ignored(self, kb_path):
        """Terms shorter than 2 characters are filtered out → empty."""
        results = await grep_search(kb_path, "a b")
        assert results == []

    @pytest.mark.asyncio
    async def test_skips_underscore_files(self, kb_path):
        create_note(kb_path, "Visible", "content_grepskip_here", ["t"])
        (Path(kb_path) / "_hidden.md").write_text("content_grepskip_here")
        results = await grep_search(kb_path, "content_grepskip_here")
        names = [r["name"] for r in results]
        assert "visible" in names
        assert "_hidden" not in names

    @pytest.mark.asyncio
    async def test_result_has_excerpt(self, kb_path):
        create_note(kb_path, "Note", "The quick brown fox jumps", ["t"])
        results = await grep_search(kb_path, "quick")
        assert results[0]["excerpt"]

    @pytest.mark.asyncio
    async def test_respects_limit(self, kb_path):
        for i in range(8):
            create_note(kb_path, f"Note {i}", "common_grep_term_shared", ["t"])
        results = await grep_search(kb_path, "common_grep_term_shared", limit=3)
        assert len(results) <= 3


# ---------------------------------------------------------------------------
# Tool wrappers
# ---------------------------------------------------------------------------


class TestKnowledgeTools:
    @pytest.mark.asyncio
    async def test_create_note_tool(self, kb_path):
        from arara.tools.knowledge import CreateNoteTool
        from unittest.mock import AsyncMock, patch

        tool = CreateNoteTool(kb_path=kb_path, user_id=1)
        with patch(
            "arara.agent.subagents.search.run_search_pipeline",
            new_callable=AsyncMock,
            return_value=[],
        ):
            result = await tool.execute(
                title="Tool Test", content="Body content", tags=["test"]
            )
        assert "tool-test" in result or "Tool Test" in result
        assert Path(kb_path, "tool-test.md").exists()

    @pytest.mark.asyncio
    async def test_read_note_tool(self, kb_path):
        from arara.tools.knowledge import ReadNoteTool

        create_note(kb_path, "Readable", "Note body here", ["x"])
        tool = ReadNoteTool(kb_path)
        result = await tool.execute(note_name="readable")
        assert "Readable" in result
        assert "Note body here" in result

    @pytest.mark.asyncio
    async def test_edit_note_tool(self, kb_path):
        from arara.tools.knowledge import EditNoteTool

        create_note(kb_path, "Editable", "Old", ["x"])
        tool = EditNoteTool(kb_path)
        result = await tool.execute(note_name="editable", content="New")
        assert "updated" in result.lower()

    @pytest.mark.asyncio
    async def test_list_notes_tool(self, kb_path):
        from arara.tools.knowledge import ListNotesTool

        create_note(kb_path, "Item1", "Body", ["a"])
        create_note(kb_path, "Item2", "Body", ["b"])
        tool = ListNotesTool(kb_path)
        result = await tool.execute()
        assert "Item1" in result
        assert "Item2" in result

    @pytest.mark.asyncio
    async def test_delete_note_tool(self, kb_path):
        from arara.tools.knowledge import DeleteNoteTool

        create_note(kb_path, "Doomed", "Body", ["x"])
        tool = DeleteNoteTool(kb_path)
        result = await tool.execute(note_name="doomed")
        assert "deleted" in result.lower()

    @pytest.mark.asyncio
    async def test_unlink_notes_tool(self, kb_path):
        from arara.tools.knowledge import UnlinkNotesTool

        add_edge_type(kb_path, "part_of", "has_part", "Subtopic", False)
        create_note(kb_path, "From", "Body", ["t"])
        create_note(kb_path, "To", "Body", ["t"])
        insert_link(kb_path, "from", "to", "part_of")

        tool = UnlinkNotesTool(kb_path)
        result = await tool.execute(source="from", target="to")
        assert "removed" in result.lower()


class TestSearchKnowledgeTool:
    @pytest.mark.asyncio
    async def test_returns_title_and_body(self, kb_path):
        """Tool returns the full note body for FTS5 matches."""
        from arara.tools.knowledge import SearchKnowledgeTool

        create_note(kb_path, "Sunscreen Tip", "When running past 8am wear sunscreen", ["health"])
        tool = SearchKnowledgeTool(kb_path)
        result = await tool.execute(query="sunscreen")
        assert "Sunscreen Tip" in result
        assert "When running past 8am wear sunscreen" in result

    @pytest.mark.asyncio
    async def test_returns_no_results_message(self, kb_path):
        """Empty FTS5 results produce the expected message."""
        from arara.tools.knowledge import SearchKnowledgeTool

        tool = SearchKnowledgeTool(kb_path)
        result = await tool.execute(query="zzz_totally_absent_term")
        assert "No relevant notes found" in result

    @pytest.mark.asyncio
    async def test_handles_stale_index_entry(self, kb_path):
        """Notes present in the index but deleted from disk are silently skipped."""
        from arara.tools.knowledge import SearchKnowledgeTool

        create_note(kb_path, "Ghost", "ghost_stale_index_term", ["t"])
        # Delete the file without going through delete_note (leaves stale index entry)
        (Path(kb_path) / "ghost.md").unlink()

        tool = SearchKnowledgeTool(kb_path)
        result = await tool.execute(query="ghost_stale_index_term")
        assert "No relevant notes found" in result

    @pytest.mark.asyncio
    async def test_result_includes_match_excerpt(self, kb_path):
        """The 'Match:' excerpt line is included in the output."""
        from arara.tools.knowledge import SearchKnowledgeTool

        create_note(kb_path, "Excerpt Test", "The quick brown fox jumps over the dog", ["t"])
        tool = SearchKnowledgeTool(kb_path)
        result = await tool.execute(query="quick brown fox")
        assert "Match:" in result


class TestGrepKnowledgeTool:
    @pytest.mark.asyncio
    async def test_basic_results(self, kb_path):
        from arara.tools.knowledge import GrepKnowledgeTool

        create_note(kb_path, "Grep Note", "greptool_unique_content_abc", ["t"])
        tool = GrepKnowledgeTool(kb_path)
        result = await tool.execute(query="greptool_unique_content_abc")
        assert "Grep Note" in result

    @pytest.mark.asyncio
    async def test_no_matches_message(self, kb_path):
        from arara.tools.knowledge import GrepKnowledgeTool

        tool = GrepKnowledgeTool(kb_path)
        result = await tool.execute(query="zzz_nonexistent_term_xyz")
        assert "No matches found" in result


class TestRebuildIndexTool:
    @pytest.mark.asyncio
    async def test_reports_count(self, kb_path):
        from arara.tools.knowledge import RebuildIndexTool

        create_note(kb_path, "Note One", "body one", ["t"])
        create_note(kb_path, "Note Two", "body two", ["t"])
        tool = RebuildIndexTool(kb_path)
        result = await tool.execute()
        assert "2" in result
        assert "indexed" in result.lower()

    @pytest.mark.asyncio
    async def test_restores_missing_index(self, kb_path):
        """After wiping the index, rebuild restores searchability."""
        from arara.tools.knowledge import RebuildIndexTool

        create_note(kb_path, "Recoverable", "recovery_unique_lepton_term", ["t"])
        conn = sqlite3.connect(str(_db_path(kb_path)))
        conn.execute("DELETE FROM notes_fts")
        conn.commit()
        conn.close()

        tool = RebuildIndexTool(kb_path)
        await tool.execute()

        assert search(kb_path, "recovery_unique_lepton_term")


# ---------------------------------------------------------------------------
# Search helpers (GrepFilesTool, GlobFilesTool — unchanged)
# ---------------------------------------------------------------------------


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

        import yaml

        data = yaml.safe_load(edge_types_path.read_text())
        assert "edge_types" in data
        assert "part_of" in data["edge_types"]
