"""Google Calendar tool wrapping the gog CLI."""

from __future__ import annotations

import asyncio
import logging
import shlex
from typing import Optional

from pydantic import BaseModel

from agent_loop import Tool

logger = logging.getLogger(__name__)


class GoogleCalendarInput(BaseModel):
    action: str  # "list", "create", "get", "search"
    # list
    from_time: Optional[str] = None
    to_time: Optional[str] = None
    max_results: Optional[int] = None
    # create
    summary: Optional[str] = None
    description: Optional[str] = None
    location: Optional[str] = None
    all_day: Optional[bool] = None
    # get
    event_id: Optional[str] = None
    # search
    query: Optional[str] = None
    # shared
    calendar_id: Optional[str] = None


class GoogleCalendarTool(Tool):
    name = "google_calendar"
    description = (
        "Interact with Google Calendar via the gog CLI. "
        "Actions: list (list events), create (create event), get (get event details), search (search events). "
        "Times should be RFC3339 or relative (today, tomorrow, monday)."
    )
    input_model = GoogleCalendarInput

    async def execute(
        self,
        action: str,
        from_time: str | None = None,
        to_time: str | None = None,
        max_results: int | None = None,
        summary: str | None = None,
        description: str | None = None,
        location: str | None = None,
        all_day: bool | None = None,
        event_id: str | None = None,
        query: str | None = None,
        calendar_id: str | None = None,
    ) -> str:
        cal_id = calendar_id or "primary"

        if action == "list":
            return await self._list_events(cal_id, from_time, to_time, max_results)
        elif action == "create":
            return await self._create_event(
                cal_id, summary, from_time, to_time, description, location, all_day
            )
        elif action == "get":
            return await self._get_event(cal_id, event_id)
        elif action == "search":
            return await self._search_events(query, from_time, to_time)
        else:
            return f"Unknown action: {action}. Use: list, create, get, search."

    async def _run_gog(self, args: list[str]) -> str:
        """Execute a gog command and return its output."""
        cmd = ["gog"] + args + ["--no-input", "--plain"]
        logger.debug("Running: %s", " ".join(cmd))

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)
        except asyncio.TimeoutError:
            return "Error: gog command timed out."
        except FileNotFoundError:
            return "Error: gog CLI not found. Is it installed?"

        output = stdout.decode().strip()
        if proc.returncode != 0:
            err = stderr.decode().strip()
            return f"Error (exit {proc.returncode}): {err or output}"
        return output or "(no output)"

    async def _list_events(
        self,
        calendar_id: str,
        from_time: str | None,
        to_time: str | None,
        max_results: int | None,
    ) -> str:
        args = ["calendar", "events", calendar_id]
        if from_time:
            args.extend(["--from", from_time])
        if to_time:
            args.extend(["--to", to_time])
        if max_results:
            args.extend(["--max", str(max_results)])
        return await self._run_gog(args)

    async def _create_event(
        self,
        calendar_id: str,
        summary: str | None,
        from_time: str | None,
        to_time: str | None,
        description: str | None,
        location: str | None,
        all_day: bool | None,
    ) -> str:
        if not summary:
            return "Error: summary is required for creating an event."
        if not from_time or not to_time:
            return "Error: from_time and to_time are required for creating an event."

        args = ["calendar", "create", calendar_id, "--summary", summary, "--from", from_time, "--to", to_time]
        if description:
            args.extend(["--description", description])
        if location:
            args.extend(["--location", location])
        if all_day:
            args.append("--all-day")
        return await self._run_gog(args)

    async def _get_event(self, calendar_id: str, event_id: str | None) -> str:
        if not event_id:
            return "Error: event_id is required."
        args = ["calendar", "event", calendar_id, event_id]
        return await self._run_gog(args)

    async def _search_events(
        self, query: str | None, from_time: str | None, to_time: str | None
    ) -> str:
        if not query:
            return "Error: query is required for search."
        args = ["calendar", "search", query]
        if from_time:
            args.extend(["--from", from_time])
        if to_time:
            args.extend(["--to", to_time])
        return await self._run_gog(args)
