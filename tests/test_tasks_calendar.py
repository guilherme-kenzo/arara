"""Tests for Phase 5: Task management and calendar integration."""

from __future__ import annotations

import pytest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from arara.knowledge.notes import create_note, edit_note, list_notes, read_note


@pytest.fixture
def kb_path(tmp_path):
    kb = tmp_path / "knowledge"
    kb.mkdir()
    return str(kb)


# ---------------------------------------------------------------------------
# Task management via notes
# ---------------------------------------------------------------------------


class TestTaskNotes:
    def test_create_task(self, kb_path):
        path = create_note(
            kb_path,
            "Migrate Docker containers",
            "Move containers to new server.",
            ["homelab", "docker"],
            type="task",
            status="backlog",
            priority="high",
            due="2026-03-01",
        )
        note = read_note(kb_path, Path(path).stem)
        assert note["type"] == "task"
        assert note["status"] == "backlog"
        assert note["priority"] == "high"
        assert note["due"] == "2026-03-01"

    def test_list_tasks_by_type(self, kb_path):
        create_note(kb_path, "Task 1", "Body", ["t"], type="task", status="in_progress")
        create_note(kb_path, "Task 2", "Body", ["t"], type="task", status="done")
        create_note(kb_path, "Regular Note", "Body", ["t"])

        tasks = list_notes(kb_path, note_type="task")
        assert len(tasks) == 2

        active = list_notes(kb_path, note_type="task", status="in_progress")
        assert len(active) == 1
        assert active[0]["title"] == "Task 1"

    def test_update_task_status(self, kb_path):
        create_note(kb_path, "Finish Report", "Write it up", ["work"], type="task", status="in_progress")
        edit_note(kb_path, "finish-report", status="done")
        note = read_note(kb_path, "finish-report")
        assert note["status"] == "done"

    def test_list_notes_type_field_in_results(self, kb_path):
        create_note(kb_path, "A Task", "Body", ["t"], type="task", status="todo")
        notes = list_notes(kb_path, note_type="task")
        assert notes[0]["type"] == "task"

    def test_list_no_type_filter_returns_all(self, kb_path):
        create_note(kb_path, "Task", "Body", ["t"], type="task", status="backlog")
        create_note(kb_path, "Note", "Body", ["t"])
        create_note(kb_path, "Event", "Body", ["t"], type="event")
        all_notes = list_notes(kb_path)
        assert len(all_notes) == 3


# ---------------------------------------------------------------------------
# Calendar event notes
# ---------------------------------------------------------------------------


class TestEventNotes:
    def test_create_event(self, kb_path):
        path = create_note(
            kb_path,
            "Dentist appointment",
            "Downtown Dental Clinic",
            ["personal", "health"],
            type="event",
            start="2026-03-15T14:00:00Z",
            end="2026-03-15T15:00:00Z",
            location="Downtown Dental Clinic",
        )
        note = read_note(kb_path, Path(path).stem)
        assert note["type"] == "event"
        assert note["start"] == "2026-03-15T14:00:00Z"
        assert note["end"] == "2026-03-15T15:00:00Z"
        assert note["location"] == "Downtown Dental Clinic"

    def test_list_events_by_type(self, kb_path):
        create_note(kb_path, "Meeting", "Body", ["t"], type="event")
        create_note(kb_path, "Task", "Body", ["t"], type="task")
        create_note(kb_path, "Note", "Body", ["t"])

        events = list_notes(kb_path, note_type="event")
        assert len(events) == 1
        assert events[0]["title"] == "Meeting"


# ---------------------------------------------------------------------------
# Google Calendar Tool
# ---------------------------------------------------------------------------


class TestGoogleCalendarTool:
    @pytest.mark.asyncio
    async def test_list_events(self):
        from arara.tools.calendar import GoogleCalendarTool

        tool = GoogleCalendarTool()
        with patch.object(tool, "_run_gog", new_callable=AsyncMock) as mock_gog:
            mock_gog.return_value = "Event 1\nEvent 2"
            result = await tool.execute(
                action="list", from_time="today", to_time="tomorrow"
            )
            assert "Event 1" in result
            mock_gog.assert_called_once()
            args = mock_gog.call_args[0][0]
            assert "calendar" in args
            assert "events" in args
            assert "--from" in args
            assert "today" in args

    @pytest.mark.asyncio
    async def test_create_event(self):
        from arara.tools.calendar import GoogleCalendarTool

        tool = GoogleCalendarTool()
        with patch.object(tool, "_run_gog", new_callable=AsyncMock) as mock_gog:
            mock_gog.return_value = "Event created"
            result = await tool.execute(
                action="create",
                summary="Team meeting",
                from_time="2026-03-15T14:00:00Z",
                to_time="2026-03-15T15:00:00Z",
                location="Room 42",
            )
            assert "Event created" in result
            args = mock_gog.call_args[0][0]
            assert "--summary" in args
            assert "Team meeting" in args
            assert "--location" in args

    @pytest.mark.asyncio
    async def test_create_event_missing_fields(self):
        from arara.tools.calendar import GoogleCalendarTool

        tool = GoogleCalendarTool()
        result = await tool.execute(action="create")
        assert "Error" in result

    @pytest.mark.asyncio
    async def test_get_event(self):
        from arara.tools.calendar import GoogleCalendarTool

        tool = GoogleCalendarTool()
        with patch.object(tool, "_run_gog", new_callable=AsyncMock) as mock_gog:
            mock_gog.return_value = "Event details"
            result = await tool.execute(action="get", event_id="abc123")
            assert "Event details" in result

    @pytest.mark.asyncio
    async def test_get_event_missing_id(self):
        from arara.tools.calendar import GoogleCalendarTool

        tool = GoogleCalendarTool()
        result = await tool.execute(action="get")
        assert "Error" in result

    @pytest.mark.asyncio
    async def test_search_events(self):
        from arara.tools.calendar import GoogleCalendarTool

        tool = GoogleCalendarTool()
        with patch.object(tool, "_run_gog", new_callable=AsyncMock) as mock_gog:
            mock_gog.return_value = "Found event"
            result = await tool.execute(action="search", query="dentist")
            assert "Found event" in result

    @pytest.mark.asyncio
    async def test_unknown_action(self):
        from arara.tools.calendar import GoogleCalendarTool

        tool = GoogleCalendarTool()
        result = await tool.execute(action="delete")
        assert "Unknown action" in result


# ---------------------------------------------------------------------------
# System prompt includes task/event docs
# ---------------------------------------------------------------------------


class TestSystemPrompt:
    def test_prompt_includes_task_docs(self, tmp_path):
        from arara.agent.system_prompt import build_system_prompt
        from arara.config.user_config import ensure_user_dirs

        config = tmp_path / "config"
        data = tmp_path / "data"
        ensure_user_dirs(str(data), str(config), 1, knowledge_paths={1: str(tmp_path / "kb")})

        prompt = build_system_prompt(1, str(config))
        assert "type: task" in prompt
        assert "backlog" in prompt
        assert "type: event" in prompt
        assert "google_calendar" in prompt
