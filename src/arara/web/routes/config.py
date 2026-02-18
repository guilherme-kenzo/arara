"""Config page routes — read/write config.yaml."""

from __future__ import annotations

import re
from pathlib import Path

import yaml
from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse

import arara.config as config_module
from arara.web import templates
from arara.web.deps import get_current_user

router = APIRouter(prefix="/config")

CONFIG_PATH = Path("config/config.yaml")


def _read_raw_config() -> dict:
    """Read config.yaml without resolving env vars."""
    with open(CONFIG_PATH) as f:
        return yaml.safe_load(f)


def _write_config(data: dict) -> None:
    """Write config data back to config.yaml."""
    with open(CONFIG_PATH, "w") as f:
        yaml.dump(data, f, default_flow_style=False, sort_keys=False)


@router.get("", response_class=HTMLResponse)
async def config_page(request: Request, user_id: int = Depends(get_current_user)):
    raw = _read_raw_config()

    # Load model names for role dropdowns
    models_path = Path("config/models.yaml")
    with open(models_path) as f:
        models_data = yaml.safe_load(f)
    model_names = [m["name"] for m in models_data.get("models", [])]

    return templates.TemplateResponse("config.html", {
        "request": request,
        "config": raw,
        "model_names": model_names,
        "page": "config",
    })


@router.post("")
async def config_save(request: Request, user_id: int = Depends(get_current_user)):
    form = await request.form()

    raw = _read_raw_config()

    # Roles
    raw.setdefault("roles", {})
    for role in ("main", "evaluator", "search", "linker"):
        val = form.get(f"roles_{role}")
        if val:
            raw["roles"][role] = val

    # Telegram
    raw.setdefault("telegram", {})
    user_ids_str = form.get("telegram_allowed_user_ids", "")
    if user_ids_str:
        raw["telegram"]["allowed_user_ids"] = [
            int(uid.strip()) for uid in user_ids_str.split(",") if uid.strip()
        ]

    # Paths
    raw.setdefault("paths", {})
    for key in ("data_base", "config", "database"):
        val = form.get(f"paths_{key}")
        if val:
            raw["paths"][key] = val

    # Redis
    raw.setdefault("redis", {})
    redis_url = form.get("redis_url", "")
    if redis_url:
        # Preserve env var reference if it looks like one was used
        raw["redis"]["url"] = redis_url

    # Whisper
    raw.setdefault("whisper", {})
    whisper_mode = form.get("whisper_mode")
    if whisper_mode:
        raw["whisper"]["mode"] = whisper_mode

    # MCP Servers
    mcp_names = form.getlist("mcp_name")
    mcp_commands = form.getlist("mcp_command")
    mcp_args_list = form.getlist("mcp_args")
    if mcp_names:
        servers = []
        for name, cmd, args_str in zip(mcp_names, mcp_commands, mcp_args_list):
            if name and cmd:
                args = [a.strip() for a in args_str.split(",") if a.strip()] if args_str else []
                servers.append({"name": name, "command": cmd, "args": args})
        raw["mcp_servers"] = servers

    # Knowledge paths
    kp_keys = form.getlist("kp_key")
    kp_values = form.getlist("kp_value")
    if kp_keys:
        raw["knowledge_paths"] = {}
        for k, v in zip(kp_keys, kp_values):
            if k and v:
                raw["knowledge_paths"][int(k)] = v

    # Web config
    raw.setdefault("web", {})
    web_secret = form.get("web_secret_key")
    if web_secret:
        raw["web"]["secret_key"] = web_secret
    web_pw_hash = form.get("web_password_hash")
    if web_pw_hash:
        raw["web"]["password_hash"] = web_pw_hash

    _write_config(raw)

    # Reload config in-memory
    config_module.load_app_config(CONFIG_PATH)

    # Reload model names for re-render
    models_path = Path("config/models.yaml")
    with open(models_path) as f:
        models_data = yaml.safe_load(f)
    model_names = [m["name"] for m in models_data.get("models", [])]

    return templates.TemplateResponse("config.html", {
        "request": request,
        "config": raw,
        "model_names": model_names,
        "page": "config",
        "saved": True,
    })
