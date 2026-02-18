"""Tests for Phase 6: Routines."""

from __future__ import annotations

from datetime import timedelta

import pytest
from unittest.mock import patch, MagicMock, AsyncMock

from arara.routines.scheduler import _parse_cron, _parse_duration


# ---------------------------------------------------------------------------
# Scheduler helpers
# ---------------------------------------------------------------------------


class TestParseCron:
    def test_valid_cron(self):
        tab = _parse_cron("0 8 * * *")
        assert tab.minute == {0}
        assert tab.hour == {8}

    def test_complex_cron(self):
        tab = _parse_cron("30 9 * * 1")  # 9:30 on Mondays
        assert tab.minute == {30}
        assert tab.hour == {9}

    def test_invalid_cron_fields(self):
        with pytest.raises(ValueError, match="5 fields"):
            _parse_cron("0 8 *")


class TestParseDuration:
    def test_minutes(self):
        assert _parse_duration("30m") == timedelta(minutes=30)

    def test_hours(self):
        assert _parse_duration("2h") == timedelta(hours=2)

    def test_days(self):
        assert _parse_duration("1d") == timedelta(days=1)

    def test_invalid(self):
        with pytest.raises(ValueError):
            _parse_duration("5x")


# ---------------------------------------------------------------------------
# Manager (requires DB)
# ---------------------------------------------------------------------------


class TestRoutineManager:
    @pytest.fixture(autouse=True)
    async def setup_db(self):
        from arara.db.config import init_db, close_db

        await init_db("sqlite://:memory:")
        yield
        await close_db()

    @pytest.mark.asyncio
    async def test_create_routine(self):
        from arara.routines.manager import create_routine
        from arara.db.models import User

        user = await User.create(telegram_id=111)

        with patch("arara.routines.scheduler.add_schedule"):
            routine = await create_routine(
                user_id=user.id,
                name="Daily backup check",
                prompt="Check if backups ran.",
                schedule_type="cron",
                schedule_value="0 8 * * *",
            )
        assert routine.id is not None
        assert routine.name == "Daily backup check"
        assert routine.enabled is True

    @pytest.mark.asyncio
    async def test_list_routines(self):
        from arara.routines.manager import create_routine, list_routines
        from arara.db.models import User

        user = await User.create(telegram_id=222)

        with patch("arara.routines.scheduler.add_schedule"):
            await create_routine(user.id, "R1", "prompt1", "cron", "0 8 * * *")
            await create_routine(user.id, "R2", "prompt2", "once", "2026-03-15T14:00:00Z")

        routines = await list_routines(user.id)
        assert len(routines) == 2

    @pytest.mark.asyncio
    async def test_get_routine(self):
        from arara.routines.manager import create_routine, get_routine
        from arara.db.models import User

        user = await User.create(telegram_id=333)

        with patch("arara.routines.scheduler.add_schedule"):
            created = await create_routine(user.id, "Test", "prompt", "cron", "0 9 * * *")

        routine = await get_routine(created.id)
        assert routine is not None
        assert routine.name == "Test"

    @pytest.mark.asyncio
    async def test_get_routine_not_found(self):
        from arara.routines.manager import get_routine

        assert await get_routine(9999) is None

    @pytest.mark.asyncio
    async def test_update_routine(self):
        from arara.routines.manager import create_routine, update_routine
        from arara.db.models import User

        user = await User.create(telegram_id=444)

        with patch("arara.routines.scheduler.add_schedule"):
            created = await create_routine(user.id, "Old Name", "old prompt", "cron", "0 8 * * *")

        with patch("arara.routines.scheduler.remove_schedule"), \
             patch("arara.routines.scheduler.add_schedule"):
            updated = await update_routine(created.id, name="New Name", enabled=False)

        assert updated.name == "New Name"
        assert updated.enabled is False

    @pytest.mark.asyncio
    async def test_update_routine_not_found(self):
        from arara.routines.manager import update_routine

        with patch("arara.routines.scheduler.remove_schedule"), \
             patch("arara.routines.scheduler.add_schedule"):
            assert await update_routine(9999, name="x") is None

    @pytest.mark.asyncio
    async def test_delete_routine(self):
        from arara.routines.manager import create_routine, delete_routine, get_routine
        from arara.db.models import User

        user = await User.create(telegram_id=555)

        with patch("arara.routines.scheduler.add_schedule"):
            created = await create_routine(user.id, "Gone", "prompt", "cron", "0 8 * * *")

        with patch("arara.routines.scheduler.remove_schedule"):
            assert await delete_routine(created.id) is True

        assert await get_routine(created.id) is None

    @pytest.mark.asyncio
    async def test_delete_routine_not_found(self):
        from arara.routines.manager import delete_routine

        with patch("arara.routines.scheduler.remove_schedule"):
            assert await delete_routine(9999) is False


# ---------------------------------------------------------------------------
# Routine tools
# ---------------------------------------------------------------------------


class TestRoutineTools:
    @pytest.fixture(autouse=True)
    async def setup_db(self):
        from arara.db.config import init_db, close_db

        await init_db("sqlite://:memory:")
        yield
        await close_db()

    @pytest.mark.asyncio
    async def test_create_routine_tool(self):
        from arara.tools.routines import CreateRoutineTool
        from arara.db.models import User

        user = await User.create(telegram_id=666)
        tool = CreateRoutineTool(user_id=user.id)

        with patch("arara.routines.scheduler.add_schedule"):
            result = await tool.execute(
                name="Backup check",
                prompt="Check backups.",
                schedule_type="cron",
                schedule_value="0 8 * * *",
            )
        assert "Routine created" in result
        assert "Backup check" in result

    @pytest.mark.asyncio
    async def test_list_routines_tool_empty(self):
        from arara.tools.routines import ListRoutinesTool
        from arara.db.models import User

        user = await User.create(telegram_id=777)
        tool = ListRoutinesTool(user_id=user.id)
        result = await tool.execute()
        assert "No routines" in result

    @pytest.mark.asyncio
    async def test_list_routines_tool_with_data(self):
        from arara.tools.routines import CreateRoutineTool, ListRoutinesTool
        from arara.db.models import User

        user = await User.create(telegram_id=888)

        create_tool = CreateRoutineTool(user_id=user.id)
        with patch("arara.routines.scheduler.add_schedule"):
            await create_tool.execute("R1", "p1", "cron", "0 8 * * *")

        list_tool = ListRoutinesTool(user_id=user.id)
        result = await list_tool.execute()
        assert "R1" in result
        assert "enabled" in result

    @pytest.mark.asyncio
    async def test_delete_routine_tool(self):
        from arara.tools.routines import CreateRoutineTool, DeleteRoutineTool
        from arara.db.models import User, Routine

        user = await User.create(telegram_id=999)

        create_tool = CreateRoutineTool(user_id=user.id)
        with patch("arara.routines.scheduler.add_schedule"):
            await create_tool.execute("Doomed", "p", "cron", "0 8 * * *")

        routine = await Routine.filter(user_id=user.id).first()
        delete_tool = DeleteRoutineTool(user_id=user.id)

        with patch("arara.routines.scheduler.remove_schedule"):
            result = await delete_tool.execute(routine_id=routine.id)
        assert "deleted" in result


# ---------------------------------------------------------------------------
# Telegram message sending
# ---------------------------------------------------------------------------


class TestSendTelegramMessage:
    @pytest.mark.asyncio
    async def test_send_message(self):
        from arara.routines.tasks import _send_telegram_message

        with patch.dict("os.environ", {"TELEGRAM_BOT_TOKEN": "test-token"}), \
             patch("httpx.AsyncClient.post", new_callable=AsyncMock) as mock_post:
            mock_post.return_value = MagicMock(status_code=200)
            await _send_telegram_message(12345, "Hello!")
            mock_post.assert_called_once()
            call_args = mock_post.call_args
            assert call_args[1]["json"]["chat_id"] == 12345
            assert call_args[1]["json"]["text"] == "Hello!"

    @pytest.mark.asyncio
    async def test_send_message_no_token(self):
        from arara.routines.tasks import _send_telegram_message

        with patch.dict("os.environ", {}, clear=True):
            # Should not raise, just log
            await _send_telegram_message(12345, "Hello!")


# ---------------------------------------------------------------------------
# System prompt includes routine docs
# ---------------------------------------------------------------------------


class TestSystemPrompt:
    def test_prompt_includes_routine_docs(self, tmp_path):
        from arara.agent.system_prompt import build_system_prompt
        from arara.config.user_config import ensure_user_dirs

        config = tmp_path / "config"
        data = tmp_path / "data"
        ensure_user_dirs(str(data), str(config), 1, knowledge_paths={1: str(tmp_path / "kb")})

        prompt = build_system_prompt(1, str(config))
        assert "Routines" in prompt
        assert "cron" in prompt
        assert "create_routine" in prompt
        assert "relative" in prompt
