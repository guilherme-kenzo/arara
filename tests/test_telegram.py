"""Tests for the Telegram bot module."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from arara.telegram.formatter import (
    _escape_markdownv2,
    _format_text,
    _split_text,
    format_for_telegram,
)


# ---------------------------------------------------------------------------
# Formatter tests
# ---------------------------------------------------------------------------


class TestEscapeMarkdownV2:
    def test_escapes_special_chars(self):
        assert _escape_markdownv2("hello_world") == r"hello\_world"
        assert _escape_markdownv2("a*b") == r"a\*b"
        assert _escape_markdownv2("1+2=3") == r"1\+2\=3"

    def test_no_special_chars(self):
        assert _escape_markdownv2("hello world") == "hello world"

    def test_multiple_specials(self):
        result = _escape_markdownv2("[link](url)")
        assert result == r"\[link\]\(url\)"


class TestFormatText:
    def test_preserves_fenced_code_blocks(self):
        text = "hello ```code_block``` world"
        result = _format_text(text)
        assert "```code_block```" in result
        assert r"\_" not in result.split("```")[1]

    def test_preserves_inline_code(self):
        text = "use `my_func()` here"
        result = _format_text(text)
        assert "`my_func()`" in result

    def test_escapes_outside_code(self):
        text = "hello_world `keep_this` bye_bye"
        result = _format_text(text)
        assert r"hello\_world" in result
        assert "`keep_this`" in result
        assert r"bye\_bye" in result

    def test_plain_text_escaped(self):
        result = _format_text("a + b = c")
        assert result == r"a \+ b \= c"


class TestSplitText:
    def test_short_text_no_split(self):
        assert _split_text("hello", 100) == ["hello"]

    def test_splits_on_paragraph(self):
        text = "a" * 50 + "\n\n" + "b" * 50
        chunks = _split_text(text, 60)
        assert len(chunks) == 2
        assert chunks[0] == "a" * 50
        assert chunks[1] == "b" * 50

    def test_splits_on_newline(self):
        text = "a" * 50 + "\n" + "b" * 50
        chunks = _split_text(text, 60)
        assert len(chunks) == 2

    def test_hard_split(self):
        text = "a" * 200
        chunks = _split_text(text, 100)
        assert len(chunks) == 2
        assert chunks[0] == "a" * 100
        assert chunks[1] == "a" * 100

    def test_respects_4096_default(self):
        text = "x" * 5000
        chunks = _split_text(text)
        assert all(len(c) <= 4096 for c in chunks)
        assert "".join(chunks) == text


class TestFormatForTelegram:
    def test_combines_format_and_split(self):
        text = "hello_world"
        result = format_for_telegram(text)
        assert isinstance(result, list)
        assert len(result) >= 1
        assert r"\_" in result[0]

    def test_returns_list(self):
        assert isinstance(format_for_telegram("hi"), list)


# ---------------------------------------------------------------------------
# ApprovalManager tests
# ---------------------------------------------------------------------------


class TestApprovalManager:
    def test_resolve_approval_sets_future(self):
        from arara.telegram.approval import ApprovalManager

        app = MagicMock()
        app.add_handler = MagicMock()
        manager = ApprovalManager(app)

        loop = asyncio.new_event_loop()
        future = loop.create_future()
        callback_id = "test-id"
        manager.pending[callback_id] = future

        manager.resolve_approval(callback_id, True)
        assert future.done()
        assert future.result() is True
        loop.close()

    def test_resolve_approval_deny(self):
        from arara.telegram.approval import ApprovalManager

        app = MagicMock()
        app.add_handler = MagicMock()
        manager = ApprovalManager(app)

        loop = asyncio.new_event_loop()
        future = loop.create_future()
        callback_id = "test-id-2"
        manager.pending[callback_id] = future

        manager.resolve_approval(callback_id, False)
        assert future.result() is False
        loop.close()

    def test_resolve_nonexistent_id_is_noop(self):
        from arara.telegram.approval import ApprovalManager

        app = MagicMock()
        app.add_handler = MagicMock()
        manager = ApprovalManager(app)

        # Should not raise
        manager.resolve_approval("nonexistent", True)


# ---------------------------------------------------------------------------
# Authorization tests
# ---------------------------------------------------------------------------


class TestAuthorization:
    @patch("arara.telegram.bot.config_module")
    def test_unauthorized_user_ignored(self, mock_config):
        from arara.telegram.bot import _is_authorized

        mock_config._app_config = MagicMock()
        mock_config._app_config.telegram.allowed_user_ids = [111, 222]

        assert _is_authorized(111) is True
        assert _is_authorized(999) is False

    @patch("arara.telegram.bot.config_module")
    def test_empty_allowlist_allows_all(self, mock_config):
        from arara.telegram.bot import _is_authorized

        mock_config._app_config = MagicMock()
        mock_config._app_config.telegram.allowed_user_ids = []

        assert _is_authorized(999) is True

    @patch("arara.telegram.bot.config_module")
    def test_no_config_denies(self, mock_config):
        from arara.telegram.bot import _is_authorized

        mock_config._app_config = None
        assert _is_authorized(111) is False

    @patch("arara.telegram.bot.config_module")
    @pytest.mark.asyncio
    async def test_unauthorized_handler_ignores(self, mock_config):
        """Unauthorized users should be silently ignored."""
        from arara.telegram.bot import handle_text_message

        mock_config._app_config = MagicMock()
        mock_config._app_config.telegram.allowed_user_ids = [111]

        update = MagicMock()
        update.effective_user.id = 999
        update.message.text = "hello"
        context = MagicMock()

        # Should not raise or call any DB/agent functions
        with patch("arara.telegram.bot._run_and_respond") as mock_run:
            await handle_text_message(update, context)
            mock_run.assert_not_called()
