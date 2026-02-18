"""Models page routes — CRUD for models.yaml."""

from __future__ import annotations

from pathlib import Path

import yaml
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse

from arara.config import load_models_config
from arara.web import templates
from arara.web.deps import get_current_user

router = APIRouter(prefix="/models")

MODELS_PATH = Path("config/models.yaml")


def _read_models() -> list[dict]:
    with open(MODELS_PATH) as f:
        data = yaml.safe_load(f)
    return data.get("models", [])


def _write_models(models: list[dict]) -> None:
    with open(MODELS_PATH, "w") as f:
        yaml.dump({"models": models}, f, default_flow_style=False, sort_keys=False)


@router.get("", response_class=HTMLResponse)
async def models_page(request: Request, user_id: int = Depends(get_current_user)):
    models = _read_models()
    return templates.TemplateResponse("models.html", {
        "request": request,
        "models": models,
        "page": "models",
    })


@router.post("")
async def add_model(
    request: Request,
    name: str = Form(...),
    provider: str = Form(...),
    model: str = Form(...),
    api_key: str = Form(""),
    host: str = Form(""),
    user_id: int = Depends(get_current_user),
):
    models = _read_models()

    new_model = {"name": name, "provider": provider, "model": model}
    if api_key:
        new_model["api_key"] = api_key
    if host:
        new_model["host"] = host

    models.append(new_model)
    _write_models(models)
    load_models_config(MODELS_PATH)

    return templates.TemplateResponse("models.html", {
        "request": request,
        "models": models,
        "page": "models",
        "saved": True,
    })


@router.put("/{name}")
async def update_model(
    name: str,
    request: Request,
    user_id: int = Depends(get_current_user),
):
    form = await request.form()
    models = _read_models()

    for m in models:
        if m["name"] == name:
            m["provider"] = form.get("provider", m["provider"])
            m["model"] = form.get("model", m["model"])
            if form.get("api_key"):
                m["api_key"] = form["api_key"]
            if form.get("host"):
                m["host"] = form["host"]
            break

    _write_models(models)
    load_models_config(MODELS_PATH)

    return templates.TemplateResponse("models.html", {
        "request": request,
        "models": models,
        "page": "models",
        "saved": True,
    })


@router.delete("/{name}")
async def delete_model(
    name: str,
    request: Request,
    user_id: int = Depends(get_current_user),
):
    models = _read_models()
    models = [m for m in models if m["name"] != name]
    _write_models(models)
    load_models_config(MODELS_PATH)

    return templates.TemplateResponse("models.html", {
        "request": request,
        "models": models,
        "page": "models",
    })
