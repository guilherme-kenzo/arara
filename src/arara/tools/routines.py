"""Agent-loop tools for routine management."""

from __future__ import annotations

import logging
from typing import Optional

from pydantic import BaseModel

from agent_loop import Tool

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Input models
# ---------------------------------------------------------------------------


class CreateRoutineInput(BaseModel):
    name: str
    prompt: str
    schedule_type: str  # "cron", "once", "relative"
    schedule_value: str  # cron expr, ISO datetime, or duration


class ListRoutinesInput(BaseModel):
    pass


class UpdateRoutineInput(BaseModel):
    routine_id: int
    name: Optional[str] = None
    prompt: Optional[str] = None
    schedule_type: Optional[str] = None
    schedule_value: Optional[str] = None
    enabled: Optional[bool] = None


class DeleteRoutineInput(BaseModel):
    routine_id: int


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


class CreateRoutineTool(Tool):
    name = "create_routine"
    description = (
        "Create a scheduled routine. Schedule types: "
        "'cron' (recurring, 5-field cron like '0 8 * * *'), "
        "'once' (one-shot, ISO datetime like '2026-03-15T14:00:00Z'), "
        "'relative' (from now, like '30m', '2h', '1d')."
    )
    input_model = CreateRoutineInput

    def __init__(self, user_id: int) -> None:
        self.user_id = user_id

    async def execute(
        self,
        name: str,
        prompt: str,
        schedule_type: str,
        schedule_value: str,
    ) -> str:
        from arara.routines.manager import create_routine

        try:
            routine = await create_routine(
                user_id=self.user_id,
                name=name,
                prompt=prompt,
                schedule_type=schedule_type,
                schedule_value=schedule_value,
            )
            return (
                f"Routine created (id={routine.id}): '{routine.name}'\n"
                f"Schedule: {schedule_type} — {schedule_value}"
            )
        except Exception as e:
            return f"Error creating routine: {e}"


class ListRoutinesTool(Tool):
    name = "list_routines"
    description = "List all routines for the current user."
    input_model = ListRoutinesInput

    def __init__(self, user_id: int) -> None:
        self.user_id = user_id

    async def execute(self) -> str:
        from arara.routines.manager import list_routines

        routines = await list_routines(self.user_id)
        if not routines:
            return "No routines found."

        lines = []
        for r in routines:
            status = "enabled" if r.enabled else "disabled"
            last = r.last_run_at.isoformat() if r.last_run_at else "never"
            lines.append(
                f"- [{r.id}] {r.name} ({status}) — {r.schedule_type}: {r.schedule_value} — last run: {last}"
            )
        return "\n".join(lines)


class UpdateRoutineTool(Tool):
    name = "update_routine"
    description = "Update a routine's name, prompt, schedule, or enabled status."
    input_model = UpdateRoutineInput

    def __init__(self, user_id: int) -> None:
        self.user_id = user_id

    async def execute(
        self,
        routine_id: int,
        name: str | None = None,
        prompt: str | None = None,
        schedule_type: str | None = None,
        schedule_value: str | None = None,
        enabled: bool | None = None,
    ) -> str:
        from arara.routines.manager import update_routine

        updates = {}
        if name is not None:
            updates["name"] = name
        if prompt is not None:
            updates["prompt"] = prompt
        if schedule_type is not None:
            updates["schedule_type"] = schedule_type
        if schedule_value is not None:
            updates["schedule_value"] = schedule_value
        if enabled is not None:
            updates["enabled"] = enabled

        if not updates:
            return "No updates provided."

        routine = await update_routine(routine_id, **updates)
        if routine is None:
            return f"Routine {routine_id} not found."
        return f"Routine {routine_id} updated."


class DeleteRoutineTool(Tool):
    name = "delete_routine"
    description = "Delete a routine by ID."
    input_model = DeleteRoutineInput

    def __init__(self, user_id: int) -> None:
        self.user_id = user_id

    async def execute(self, routine_id: int) -> str:
        from arara.routines.manager import delete_routine

        deleted = await delete_routine(routine_id)
        if not deleted:
            return f"Routine {routine_id} not found."
        return f"Routine {routine_id} deleted."
