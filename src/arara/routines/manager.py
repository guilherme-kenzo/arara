"""Routine lifecycle management."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from arara.db.models import Routine

logger = logging.getLogger(__name__)


async def create_routine(
    user_id: int,
    name: str,
    prompt: str,
    schedule_type: str,
    schedule_value: str,
    reference_event: str | None = None,
) -> Routine:
    """Create a routine and sync its schedule to Celery Beat."""
    routine = await Routine.create(
        user_id=user_id,
        name=name,
        prompt=prompt,
        schedule_type=schedule_type,
        schedule_value=schedule_value,
        reference_event=reference_event,
    )
    from arara.routines.scheduler import add_schedule

    add_schedule(routine)
    logger.info("Routine created: id=%d name=%s", routine.id, routine.name)
    return routine


async def list_routines(user_id: int) -> list[Routine]:
    """List all routines for a user."""
    return await Routine.filter(user_id=user_id).order_by("-created_at").all()


async def get_routine(routine_id: int) -> Routine | None:
    """Get a routine by ID."""
    return await Routine.get_or_none(id=routine_id)


async def update_routine(routine_id: int, **updates) -> Routine | None:
    """Update routine fields and re-sync its schedule."""
    routine = await Routine.get_or_none(id=routine_id)
    if routine is None:
        return None

    for key, value in updates.items():
        if hasattr(routine, key):
            setattr(routine, key, value)
    await routine.save()

    # Re-sync schedule
    from arara.routines.scheduler import remove_schedule, add_schedule

    remove_schedule(routine.id)
    if routine.enabled:
        add_schedule(routine)

    logger.info("Routine updated: id=%d", routine.id)
    return routine


async def delete_routine(routine_id: int) -> bool:
    """Delete a routine and remove its schedule. Returns True if found."""
    routine = await Routine.get_or_none(id=routine_id)
    if routine is None:
        return False

    from arara.routines.scheduler import remove_schedule

    remove_schedule(routine.id)
    await routine.delete()
    logger.info("Routine deleted: id=%d", routine_id)
    return True


async def sync_schedules_to_celery_beat() -> int:
    """Sync all enabled routines to Celery Beat. Returns count synced.

    Call on startup and after bulk changes.
    """
    from arara.routines.scheduler import clear_all_schedules, add_schedule

    clear_all_schedules()
    routines = await Routine.filter(enabled=True).all()
    for routine in routines:
        try:
            add_schedule(routine)
        except Exception as e:
            logger.warning("Failed to schedule routine %d: %s", routine.id, e)

    logger.info("Synced %d routines to Celery Beat", len(routines))
    return len(routines)
