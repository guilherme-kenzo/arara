from __future__ import annotations

import re
import logging
from typing import Callable, Awaitable, Optional

from agent_loop.hooks import HookResponse

from arara.config.user_config import get_allowlist

logger = logging.getLogger(__name__)

# Type for approval callback: takes (chat_id, command) -> bool (approved)
ApprovalCallback = Callable[[int, str], Awaitable[bool]]


class PermissionHook:
    """Before-tool-call hook that checks bash commands against the user's allowlist.

    Commands matching an allowlist pattern execute immediately.
    Commands not on the allowlist are delegated to the approval_callback.
    If denied, the tool call is skipped with an error message.
    """

    def __init__(
        self,
        user_id: int,
        chat_id: int,
        config_path: str,
        approval_callback: Optional[ApprovalCallback] = None,
    ):
        self.user_id = user_id
        self.chat_id = chat_id
        self.config_path = config_path
        self.approval_callback = approval_callback
        self._allowlist: list[str] | None = None

    def _get_allowlist(self) -> list[str]:
        if self._allowlist is None:
            self._allowlist = get_allowlist(self.config_path, self.user_id)
        return self._allowlist

    def _is_allowed(self, command: str) -> bool:
        for pattern in self._get_allowlist():
            if re.match(pattern, command):
                return True
        return False

    async def __call__(self, event) -> Optional[dict]:
        """Hook handler for before_tool_call events."""
        if event.tool_name != "bash":
            return None

        command = event.arguments.get("command", "")

        if self._is_allowed(command):
            logger.debug("Command allowed by allowlist: %s", command)
            return None

        # Not on allowlist — delegate to approval callback
        if self.approval_callback is None:
            logger.warning("Command denied (no approval callback): %s", command)
            return {"action": "skip", "cached_result": "Command denied by user. Try a different approach."}

        approved = await self.approval_callback(self.chat_id, command)
        if approved:
            logger.info("Command approved by user: %s", command)
            return None
        else:
            logger.info("Command denied by user: %s", command)
            return {"action": "skip", "cached_result": "Command denied by user. Try a different approach."}
