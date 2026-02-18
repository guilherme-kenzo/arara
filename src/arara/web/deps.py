"""FastAPI dependencies."""

from __future__ import annotations

from fastapi import Request
from fastapi.responses import RedirectResponse
from starlette.exceptions import HTTPException

from arara.web.auth import validate_session_token


class AuthRequired(Exception):
    """Raised when authentication is required."""
    pass


async def get_current_user(request: Request) -> int:
    """Extract and validate user_id from session cookie.

    Returns the user_id (int). Raises AuthRequired if not authenticated.
    """
    token = request.cookies.get("session")
    if not token:
        raise AuthRequired()
    user_id = validate_session_token(token)
    if user_id is None:
        raise AuthRequired()
    return user_id
