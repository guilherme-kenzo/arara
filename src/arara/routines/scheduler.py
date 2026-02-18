"""Celery Beat schedule management via RedBeat.

Handles adding/removing periodic tasks for routines. RedBeat stores
schedules in Redis, so changes take effect without restarting beat.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from celery.schedules import crontab
from redbeat import RedBeatSchedulerEntry

from arara.worker import app

logger = logging.getLogger(__name__)

TASK_NAME = "arara.routines.execute_routine"
KEY_PREFIX = "arara-routine-"


def _entry_key(routine_id: int) -> str:
    return f"{KEY_PREFIX}{routine_id}"


def _parse_cron(cron_expr: str) -> crontab:
    """Parse a cron expression (5-field) into a Celery crontab.

    Format: minute hour day_of_month month_of_year day_of_week
    """
    parts = cron_expr.strip().split()
    if len(parts) != 5:
        raise ValueError(f"Invalid cron expression (need 5 fields): {cron_expr}")

    return crontab(
        minute=parts[0],
        hour=parts[1],
        day_of_month=parts[2],
        month_of_year=parts[3],
        day_of_week=parts[4],
    )


def add_schedule(routine) -> None:
    """Add a routine's schedule to RedBeat.

    Supports schedule_type: 'cron' (recurring), 'once' (one-shot), 'relative'.
    """
    schedule_type = routine.schedule_type
    schedule_value = routine.schedule_value

    if schedule_type == "cron":
        schedule = _parse_cron(schedule_value)
        entry = RedBeatSchedulerEntry(
            name=_entry_key(routine.id),
            task=TASK_NAME,
            schedule=schedule,
            args=(routine.id,),
            app=app,
        )
        entry.save()
        logger.info("Scheduled recurring routine %d: %s", routine.id, schedule_value)

    elif schedule_type == "once":
        # schedule_value is an ISO datetime string
        run_at = datetime.fromisoformat(schedule_value)
        if run_at.tzinfo is None:
            run_at = run_at.replace(tzinfo=timezone.utc)

        # Use a one-shot approach: schedule a cron that we'll remove after execution.
        # RedBeat doesn't natively support eta-only tasks, so we use celery's apply_async.
        app.send_task(
            TASK_NAME,
            args=(routine.id,),
            eta=run_at,
        )
        logger.info("Scheduled one-shot routine %d at %s", routine.id, run_at.isoformat())

    elif schedule_type == "relative":
        # schedule_value is a duration like "30m", "2h", "1d"
        # reference_event is optional context (not resolved here — caller should
        # resolve to absolute time before storing, or we offset from now)
        delta = _parse_duration(schedule_value)
        run_at = datetime.now(timezone.utc) + delta

        app.send_task(
            TASK_NAME,
            args=(routine.id,),
            eta=run_at,
        )
        logger.info(
            "Scheduled relative routine %d: %s from now (at %s)",
            routine.id,
            schedule_value,
            run_at.isoformat(),
        )

    else:
        raise ValueError(f"Unknown schedule_type: {schedule_type}")


def remove_schedule(routine_id: int) -> None:
    """Remove a routine's schedule from RedBeat."""
    try:
        entry = RedBeatSchedulerEntry.from_key(
            f"redbeat:{_entry_key(routine_id)}", app=app
        )
        entry.delete()
        logger.info("Removed schedule for routine %d", routine_id)
    except KeyError:
        # Entry doesn't exist (one-shot already fired, or never scheduled)
        pass
    except Exception as e:
        logger.warning("Failed to remove schedule for routine %d: %s", routine_id, e)


def clear_all_schedules() -> None:
    """Remove all arara routine schedules from RedBeat."""
    try:
        import redis

        redis_url = app.conf.get("redbeat_redis_url", "redis://localhost:6379/0")
        r = redis.from_url(redis_url)
        keys = r.keys(f"redbeat:{KEY_PREFIX}*")
        for key in keys:
            r.delete(key)
        # Also clean the redbeat schedule set
        r.zremrangebyscore("redbeat::schedule", "-inf", "+inf")
        logger.info("Cleared all routine schedules")
    except Exception as e:
        logger.warning("Failed to clear schedules: %s", e)


def _parse_duration(value: str) -> timedelta:
    """Parse a simple duration string like '30m', '2h', '1d'."""
    value = value.strip().lower()
    if value.endswith("m"):
        return timedelta(minutes=int(value[:-1]))
    elif value.endswith("h"):
        return timedelta(hours=int(value[:-1]))
    elif value.endswith("d"):
        return timedelta(days=int(value[:-1]))
    else:
        raise ValueError(f"Cannot parse duration: {value}. Use format like '30m', '2h', '1d'.")
