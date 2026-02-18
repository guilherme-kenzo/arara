"""Auth routes — login/logout."""

from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

import arara.config as config_module
from arara.db.repository import get_or_create_user
from arara.web import templates
from arara.web.auth import verify_password, create_session_token

router = APIRouter()


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request, "error": None})


@router.post("/login")
async def login_submit(request: Request, password: str = Form(...)):
    if not verify_password(password):
        return templates.TemplateResponse(
            "login.html", {"request": request, "error": "Invalid password"}, status_code=401
        )

    # Map to the first allowed user
    cfg = config_module._app_config
    if cfg and cfg.telegram.allowed_user_ids:
        telegram_id = cfg.telegram.allowed_user_ids[0]
    else:
        telegram_id = 1

    user = await get_or_create_user(telegram_id)
    token = create_session_token(user.id)

    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        key="session",
        value=token,
        httponly=True,
        max_age=7 * 24 * 60 * 60,
        samesite="lax",
    )
    return response


@router.post("/logout")
async def logout():
    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie("session")
    return response
