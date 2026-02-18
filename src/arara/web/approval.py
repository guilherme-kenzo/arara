"""Pending approval futures for bash command approval flow.

Works because single-process uvicorn shares the event loop — the agent
task and the HTTP endpoint resolving the future run in the same process.
"""

from __future__ import annotations

import asyncio

# request_id -> Future[bool]
_pending_approvals: dict[str, asyncio.Future[bool]] = {}


def create_approval(request_id: str) -> asyncio.Future[bool]:
    """Create a pending approval future."""
    loop = asyncio.get_event_loop()
    future: asyncio.Future[bool] = loop.create_future()
    _pending_approvals[request_id] = future
    return future


def resolve_approval(request_id: str, approved: bool) -> bool:
    """Resolve a pending approval. Returns True if the request_id existed."""
    future = _pending_approvals.pop(request_id, None)
    if future is not None and not future.done():
        future.set_result(approved)
        return True
    return False
