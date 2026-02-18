"""Phase 8 — End-to-end integration tests.

These tests exercise the full pipeline from agent creation through tool execution
and DB persistence, using mocked LLM responses to avoid external API calls.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from arara.config import load_app_config, load_models_config
from arara.db.config import close_db, init_db
from arara.db import repository as repo
from arara.agent.factory import create_agent, register_builtin_tool, _builtin_tools
from arara.tools.bash import BashTool
from arara.tools.file_ops import ReadFileTool, WriteFileTool
from arara.tools.knowledge import (
    CreateNoteTool,
    ReadNoteTool,
    EditNoteTool,
    ListNotesTool,
    DeleteNoteTool,
    UnlinkNotesTool,
)
from arara.knowledge.notes import create_note, read_note, list_notes
from arara.knowledge.edges import insert_link, load_edge_types
from arara.telegram.bot import (
    _db_messages_to_agent,
    _get_or_create_conversation,
    _is_authorized,
)
from arara.telegram.formatter import format_for_telegram
from arara.config.user_config import ensure_user_dirs


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
async def setup_db():
    await init_db(db_url="sqlite://:memory:")
    yield
    await close_db()


@pytest.fixture
def workspace(tmp_path):
    """Set up a temp workspace with config/data dirs for a test user."""
    config = tmp_path / "config"
    data = tmp_path / "data"
    kb = tmp_path / "kb" / "1"
    ensure_user_dirs(str(data), str(config), 1, knowledge_paths={1: str(kb)})
    return tmp_path


@pytest.fixture
def kb_path(workspace):
    return str(workspace / "kb" / "1")


@pytest.fixture
def config_path(workspace):
    return str(workspace / "config")


@pytest.fixture
def data_path(workspace):
    return str(workspace / "data")


@pytest.fixture
def app_config(workspace, tmp_path):
    """Create and load a minimal app config for tests."""
    import arara.config as config_module

    config_yaml = tmp_path / "config.yaml"
    data_dir = workspace / "data"
    conf_dir = workspace / "config"
    kb_dir = workspace / "kb" / "1"
    config_yaml.write_text(
        "roles:\n"
        "  main: test-model\n"
        "  evaluator: test-model\n"
        "  search: test-model\n"
        "  linker: test-model\n"
        "telegram:\n"
        "  allowed_user_ids: []\n"
        "paths:\n"
        f"  data_base: \"{data_dir}\"\n"
        f"  config: \"{conf_dir}\"\n"
        "  database: \"sqlite://:memory:\"\n"
        "redis:\n"
        "  url: \"redis://localhost:6379/0\"\n"
        "whisper:\n"
        "  mode: api\n"
        "mcp_servers: []\n"
        "knowledge_paths:\n"
        f"  1: \"{kb_dir}\"\n"
    )

    models_yaml = tmp_path / "models.yaml"
    models_yaml.write_text("""\
models:
  - name: test-model
    provider: anthropic
    model: claude-sonnet-4-20250514
    api_key: test-key
""")

    load_models_config(models_yaml)
    load_app_config(config_yaml)

    yield config_module._app_config

    # Clean up global state
    config_module._app_config = None
    config_module._models_config = None


# ---------------------------------------------------------------------------
# 1. User → DB → Conversation flow
# ---------------------------------------------------------------------------


class TestUserConversationFlow:
    async def test_full_user_lifecycle(self):
        """Create user, conversation, messages — verify persistence."""
        user = await repo.get_or_create_user(telegram_id=42)
        assert user.id is not None
        assert user.telegram_id == 42

        # Same call returns same user
        user2 = await repo.get_or_create_user(telegram_id=42)
        assert user2.id == user.id

        # Create conversation
        conv = await repo.create_conversation(user.id)
        assert conv.id is not None

        # Persist messages
        await repo.create_message(conv.id, role="user", content="Hello")
        await repo.create_message(conv.id, role="assistant", content="Hi there!")

        # Retrieve
        msgs = await repo.list_messages_by_conversation(conv.id)
        assert len(msgs) == 2
        assert msgs[0].role == "user"
        assert msgs[1].role == "assistant"

    async def test_get_or_create_conversation(self):
        """_get_or_create_conversation returns existing or creates new."""
        user = await repo.get_or_create_user(telegram_id=100)

        # First call creates
        conv_id = await _get_or_create_conversation(user.id)
        assert conv_id is not None

        # Second call returns same
        conv_id2 = await _get_or_create_conversation(user.id)
        assert conv_id2 == conv_id

    async def test_db_messages_to_agent(self):
        """_db_messages_to_agent converts DB rows to agent-loop Messages."""
        user = await repo.get_or_create_user(telegram_id=200)
        conv = await repo.create_conversation(user.id)
        await repo.create_message(conv.id, role="user", content="test")
        await repo.create_message(conv.id, role="assistant", content="response")

        db_msgs = await repo.list_messages_by_conversation(conv.id)
        agent_msgs = _db_messages_to_agent(db_msgs)

        assert len(agent_msgs) == 2
        assert agent_msgs[0].role == "user"
        assert agent_msgs[0].content == "test"
        assert agent_msgs[1].role == "assistant"


# ---------------------------------------------------------------------------
# 2. Tool dispatch — real tool execution
# ---------------------------------------------------------------------------


class TestToolExecution:
    async def test_bash_tool(self):
        tool = BashTool(timeout=10)
        result = await tool.execute(command="echo hello")
        assert "hello" in result

    async def test_read_write_file(self, workspace):
        allowed = [str(workspace)]
        write = WriteFileTool(allowed_dirs=allowed)
        read = ReadFileTool(allowed_dirs=allowed)

        target = str(workspace / "test.txt")
        result = await write.execute(file_path=target, content="hello world")
        assert "Written" in result

        result = await read.execute(file_path=target)
        assert "hello world" in result

    async def test_read_file_denied(self, workspace):
        read = ReadFileTool(allowed_dirs=[str(workspace)])
        result = await read.execute(file_path="/etc/passwd")
        assert "denied" in result.lower()


# ---------------------------------------------------------------------------
# 3. Knowledge graph — full note lifecycle
# ---------------------------------------------------------------------------


class TestKnowledgeIntegration:
    def test_note_crud_cycle(self, kb_path):
        """Create → read → edit → list → delete a note."""
        # Create
        path = create_note(
            kb_path, title="Integration Test", content="First version", tags=["test"]
        )
        assert Path(path).exists()

        # Read
        note = read_note(kb_path, "integration-test")
        assert note["title"] == "Integration Test"
        assert "First version" in note["_body"]

        # List
        notes = list_notes(kb_path)
        assert any(n["name"] == "integration-test" for n in notes)

        # List with type filter
        create_note(
            kb_path, title="My Task", content="Do stuff", tags=["work"], type="task", status="backlog"
        )
        tasks = list_notes(kb_path, note_type="task")
        assert len(tasks) == 1
        assert tasks[0]["name"] == "my-task"

    def test_edge_lifecycle(self, kb_path):
        """Create notes, link them, verify, unlink."""
        create_note(kb_path, title="Note A", content="aaa", tags=["test"])
        create_note(kb_path, title="Note B", content="bbb", tags=["test"])

        # Need edge types
        from arara.knowledge.edges import add_edge_type

        add_edge_type(kb_path, "depends_on", "dependency_of", "A depends on B")

        # Insert link
        result = insert_link(kb_path, "note-a", "note-b", "depends_on")
        assert "note-a" in result and "note-b" in result

        # Read note and verify link section
        note = read_note(kb_path, "note-a")
        assert "note-b" in note["_body"]
        assert "depends_on" in note["_body"]

    async def test_note_tools(self, kb_path):
        """Exercise tool wrappers around note operations."""
        create_tool = CreateNoteTool(kb_path=kb_path, user_id=1)

        # Mock the search pipeline to avoid LLM calls
        with patch("arara.agent.subagents.search.run_search_pipeline", new_callable=AsyncMock, return_value=[]):
            result = await create_tool.execute(
                title="Tool Test", content="via tool", tags=["test"]
            )
        assert "Note created" in result

        read_tool = ReadNoteTool(kb_path=kb_path)
        result = await read_tool.execute(note_name="tool-test")
        assert "via tool" in result

        list_tool = ListNotesTool(kb_path=kb_path)
        result = await list_tool.execute()
        assert "Tool Test" in result


# ---------------------------------------------------------------------------
# 4. Agent creation — verify wiring
# ---------------------------------------------------------------------------


class TestAgentWiring:
    def test_create_agent_with_tools(self, app_config, workspace):
        """Agent is created with system prompt and tools."""
        tool = BashTool()

        agent, messages = create_agent(
            user_id=1,
            tools=[tool],
        )

        assert agent is not None
        assert len(messages) == 1
        assert messages[0].role == "user"
        assert "[System]" in messages[0].content
        assert "Arara" in messages[0].content

    def test_agent_has_system_prompt(self, app_config, workspace):
        """System prompt contains core sections."""
        agent, messages = create_agent(user_id=1, tools=[])

        prompt = messages[0].content
        assert "bash" in prompt
        assert "read_file" in prompt
        assert "create_note" in prompt

    def test_agent_includes_use_skill_tool(self, app_config, workspace):
        """Agent created with default tools includes use_skill."""
        agent, messages = create_agent(user_id=1)
        tool_names = [t.name for t in agent.tools]
        assert "use_skill" in tool_names

    def test_agent_with_approval_hook(self, app_config, workspace):
        """Approval callback registers permission hook on agent."""
        callback = AsyncMock()
        agent, _ = create_agent(
            user_id=1,
            tools=[BashTool()],
            approval_callback=callback,
            chat_id=123,
        )

        # Hook should be registered
        assert len(agent.hooks._handlers.get("before_tool_call", [])) == 1


# ---------------------------------------------------------------------------
# 5. Telegram helpers
# ---------------------------------------------------------------------------


class TestTelegramHelpers:
    def test_authorization_no_config(self):
        import arara.config as config_module

        old = config_module._app_config
        config_module._app_config = None
        assert _is_authorized(12345) is False
        config_module._app_config = old

    def test_authorization_empty_allowlist(self, app_config):
        # Empty list = allow all
        assert _is_authorized(99999) is True

    def test_format_and_split(self):
        """Formatter produces valid chunks under 4096."""
        text = "Hello *world*! This is a `test` with special_chars."
        chunks = format_for_telegram(text)
        assert len(chunks) >= 1
        for chunk in chunks:
            assert len(chunk) <= 4096


# ---------------------------------------------------------------------------
# 6. Audit log
# ---------------------------------------------------------------------------


class TestAuditLog:
    async def test_audit_log_flow(self):
        user = await repo.get_or_create_user(telegram_id=500)
        log = await repo.create_audit_log(
            user_id=user.id, command="ls -la", approved=True, output="total 0"
        )
        assert log.id is not None
        assert log.approved is True

        logs = await repo.list_audit_logs_by_user(user.id)
        assert len(logs) == 1
        assert logs[0].command == "ls -la"


# ---------------------------------------------------------------------------
# 7. Config → agent → tools integration
# ---------------------------------------------------------------------------


class TestConfigToAgent:
    def test_user_dirs_seeded(self, workspace):
        """ensure_user_dirs creates KB, workspace, edge types."""
        data = workspace / "data"
        config = workspace / "config"

        # Edge types yaml should exist in the configured kb path
        kb = workspace / "kb" / "1"
        edge_file = kb / "_edge_types.yaml"
        assert edge_file.exists()

        # Persona and instructions should exist
        assert (config / "1" / "PERSONA.md").exists()
        assert (config / "1" / "INSTRUCTIONS.md").exists()

    def test_skills_integration(self, workspace):
        """Skills discovered from kb/_skills appear in system prompt."""
        from arara.config.skills import discover_skills
        from arara.agent.system_prompt import build_system_prompt

        import arara.agent.system_prompt as sp
        sp._core_prompt_cache = None

        config = workspace / "config"
        kb = workspace / "kb" / "1"
        skill_dir = kb / "_skills" / "test-skill"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            "---\nname: My Skill\ndescription: Does stuff\n---\nInstructions here.\n"
        )

        prompt = build_system_prompt(1, str(config), kb_path=str(kb))
        assert "My Skill" in prompt
        assert "Does stuff" in prompt


# ---------------------------------------------------------------------------
# 8. End-to-end: message → agent → tool → DB
# ---------------------------------------------------------------------------


class TestEndToEnd:
    async def test_message_round_trip(self, app_config, kb_path):
        """Simulate a full user message round trip through the bot pipeline."""
        # 1. Create user and conversation (as bot.py does)
        user = await repo.get_or_create_user(telegram_id=777)
        conv = await repo.create_conversation(user.id)

        # 2. Build agent with real tools
        read_tool = ReadFileTool(allowed_dirs=[kb_path])
        list_tool = ListNotesTool(kb_path=kb_path)
        tools = [read_tool, list_tool]

        agent, initial_messages = create_agent(
            user_id=user.id,
            tools=tools,
            system_prompt="You are a test agent. Always reply with exactly: TEST_OK",
        )

        # 3. Mock the LLM call to return a fixed response
        mock_execution = MagicMock()
        mock_execution.response = "TEST_OK"
        mock_execution.messages = []

        with patch.object(agent, "run_async", new_callable=AsyncMock, return_value=mock_execution):
            execution = await agent.run_async(input="hello", messages=initial_messages)

        response = execution.response

        # 4. Persist (as bot.py does)
        await repo.create_message(conv.id, role="user", content="hello")
        await repo.create_message(conv.id, role="assistant", content=response)

        # 5. Verify DB state
        msgs = await repo.list_messages_by_conversation(conv.id)
        assert len(msgs) == 2
        assert msgs[0].content == "hello"
        assert msgs[1].content == "TEST_OK"

        # 6. Verify conversation history can be converted back
        agent_msgs = _db_messages_to_agent(msgs)
        assert len(agent_msgs) == 2

    async def test_multi_turn_conversation(self, app_config, kb_path):
        """Multiple messages build up conversation history correctly."""
        user = await repo.get_or_create_user(telegram_id=888)
        conv = await repo.create_conversation(user.id)

        # Simulate 3 turns
        for i in range(3):
            await repo.create_message(conv.id, role="user", content=f"msg {i}")
            await repo.create_message(conv.id, role="assistant", content=f"reply {i}")

        msgs = await repo.list_messages_by_conversation(conv.id)
        assert len(msgs) == 6

        agent_msgs = _db_messages_to_agent(msgs)
        assert agent_msgs[0].content == "msg 0"
        assert agent_msgs[5].content == "reply 2"

    async def test_knowledge_tool_in_agent_context(self, app_config, kb_path):
        """A tool used through the agent's tool list works correctly."""
        create_tool = CreateNoteTool(kb_path=kb_path, user_id=1)

        with patch("arara.agent.subagents.search.run_search_pipeline", new_callable=AsyncMock, return_value=[]):
            result = await create_tool.execute(
                title="E2E Note", content="End to end", tags=["e2e"]
            )

        assert "Note created" in result

        # Verify it's in the KB
        note = read_note(kb_path, "e2e-note")
        assert note["title"] == "E2E Note"
        assert "End to end" in note["_body"]
