import pytest
from tortoise import Tortoise

from arara.db.config import init_db, close_db
from arara.db.models import (
    CommandAuditLog,
    Conversation,
    Message,
    Routine,
    User,
)
from arara.db import repository as repo


@pytest.fixture(autouse=True)
async def setup_db():
    await init_db(db_url="sqlite://:memory:")
    yield
    await close_db()


class TestUserCRUD:
    async def test_create_user(self):
        user = await repo.create_user(telegram_id=12345)
        assert user.id is not None
        assert user.telegram_id == 12345

    async def test_get_user_by_id(self):
        user = await repo.create_user(telegram_id=111)
        found = await repo.get_user_by_id(user.id)
        assert found is not None
        assert found.telegram_id == 111

    async def test_get_user_by_telegram_id(self):
        await repo.create_user(telegram_id=222)
        found = await repo.get_user_by_telegram_id(222)
        assert found is not None

    async def test_get_or_create_user(self):
        user1 = await repo.get_or_create_user(telegram_id=333)
        user2 = await repo.get_or_create_user(telegram_id=333)
        assert user1.id == user2.id

    async def test_telegram_id_unique(self):
        await repo.create_user(telegram_id=444)
        with pytest.raises(Exception):
            await repo.create_user(telegram_id=444)


class TestConversationCRUD:
    async def test_create_conversation(self):
        user = await repo.create_user(telegram_id=100)
        conv = await repo.create_conversation(user_id=user.id)
        assert conv.id is not None

    async def test_get_conversation_by_id(self):
        user = await repo.create_user(telegram_id=102)
        conv = await repo.create_conversation(user_id=user.id)
        found = await repo.get_conversation_by_id(conv.id)
        assert found is not None
        assert found.id == conv.id

    async def test_list_conversations_by_user(self):
        user = await repo.create_user(telegram_id=101)
        await repo.create_conversation(user_id=user.id)
        await repo.create_conversation(user_id=user.id)
        convs = await repo.list_conversations_by_user(user.id)
        assert len(convs) == 2


class TestMessageCRUD:
    async def test_create_and_list_messages(self):
        user = await repo.create_user(telegram_id=200)
        conv = await repo.create_conversation(user_id=user.id)
        await repo.create_message(conv.id, role="user", content="hello")
        await repo.create_message(conv.id, role="assistant", content="hi there")
        messages = await repo.list_messages_by_conversation(conv.id)
        assert len(messages) == 2
        assert messages[0].role == "user"
        assert messages[1].role == "assistant"

    async def test_list_messages_respects_limit(self):
        user = await repo.create_user(telegram_id=202)
        conv = await repo.create_conversation(user_id=user.id)
        for i in range(5):
            await repo.create_message(conv.id, role="user", content=f"msg {i}")
        messages = await repo.list_messages_by_conversation(conv.id, limit=3)
        assert len(messages) == 3

    async def test_list_messages_returns_last_n(self):
        user = await repo.create_user(telegram_id=203)
        conv = await repo.create_conversation(user_id=user.id)
        for i in range(10):
            await repo.create_message(conv.id, role="user", content=f"msg {i}")
        messages = await repo.list_messages_by_conversation(conv.id, limit=3)
        assert len(messages) == 3
        assert messages[0].content == "msg 7"
        assert messages[1].content == "msg 8"
        assert messages[2].content == "msg 9"

    async def test_count_messages_by_conversation(self):
        user = await repo.create_user(telegram_id=204)
        conv = await repo.create_conversation(user_id=user.id)
        assert await repo.count_messages_by_conversation(conv.id) == 0
        await repo.create_message(conv.id, role="user", content="hello")
        await repo.create_message(conv.id, role="assistant", content="hi")
        assert await repo.count_messages_by_conversation(conv.id) == 2

    async def test_message_metadata(self):
        user = await repo.create_user(telegram_id=201)
        conv = await repo.create_conversation(user_id=user.id)
        msg = await repo.create_message(
            conv.id, role="tool", content="result", metadata={"tool": "bash"}
        )
        assert msg.metadata == {"tool": "bash"}


class TestRoutineCRUD:
    async def test_create_routine(self):
        user = await repo.create_user(telegram_id=300)
        routine = await repo.create_routine(
            user_id=user.id,
            name="daily check",
            prompt="check the backups",
            schedule_type="recurring",
            schedule_value="0 8 * * *",
        )
        assert routine.id is not None
        assert routine.enabled is True

    async def test_get_routine_by_id(self):
        user = await repo.create_user(telegram_id=302)
        routine = await repo.create_routine(
            user_id=user.id,
            name="test",
            prompt="do something",
            schedule_type="one_shot",
            schedule_value="2026-03-01T08:00:00",
        )
        found = await repo.get_routine_by_id(routine.id)
        assert found is not None
        assert found.name == "test"

    async def test_list_routines_by_user(self):
        user = await repo.create_user(telegram_id=301)
        await repo.create_routine(
            user_id=user.id,
            name="r1",
            prompt="p1",
            schedule_type="one_shot",
            schedule_value="2026-03-01T08:00:00",
        )
        routines = await repo.list_routines_by_user(user.id)
        assert len(routines) == 1


class TestAuditLogCRUD:
    async def test_create_audit_log(self):
        user = await repo.create_user(telegram_id=400)
        log = await repo.create_audit_log(
            user_id=user.id,
            command="ls -la",
            approved=True,
            output="total 0\n",
        )
        assert log.id is not None
        assert log.approved is True

    async def test_list_audit_logs(self):
        user = await repo.create_user(telegram_id=401)
        await repo.create_audit_log(user_id=user.id, command="rm -rf /", approved=False)
        logs = await repo.list_audit_logs_by_user(user.id)
        assert len(logs) == 1
        assert logs[0].approved is False
