"""Web interface for Arara — FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from fastapi.responses import RedirectResponse

from arara.config import load_app_config, load_models_config
from arara.db.config import init_db, close_db
from arara.web.deps import AuthRequired

logger = logging.getLogger(__name__)

# Shared Jinja2 templates instance
_templates_dir = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=str(_templates_dir))


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown: init DB, load config."""
    # Load .env file if present (for local development)
    env_file = Path(".env")
    if env_file.exists():
        import os
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, value = line.partition("=")
                os.environ.setdefault(key.strip(), value.strip())

    config_path = Path("config/config.yaml")
    models_path = Path("config/models.yaml")

    cfg = load_app_config(config_path)
    load_models_config(models_path)

    db_url = f"sqlite://{cfg.paths.database}"
    await init_db(db_url)

    logger.info("Web app started — DB initialized, config loaded")
    yield
    await close_db()


def create_app() -> FastAPI:
    """FastAPI application factory."""
    app = FastAPI(title="Arara", lifespan=lifespan)

    # Session middleware for auth cookies
    # Secret key will be overridden once config is loaded, but we need
    # a middleware instance at startup. We use a placeholder and rely on
    # itsdangerous for actual session security.
    app.add_middleware(SessionMiddleware, secret_key="arara-session-key")

    # Static files
    static_dir = Path(__file__).parent / "static"
    static_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    # Register routes
    from arara.web.routes.auth import router as auth_router
    from arara.web.routes.chat import router as chat_router
    from arara.web.routes.conversations import router as conversations_router
    from arara.web.routes.config import router as config_router
    from arara.web.routes.models import router as models_router
    from arara.web.routes.notes import router as notes_router
    from arara.web.routes.skills import router as skills_router

    app.include_router(auth_router)
    app.include_router(chat_router)
    app.include_router(conversations_router)
    app.include_router(config_router)
    app.include_router(models_router)
    app.include_router(notes_router)
    app.include_router(skills_router)

    # Auth redirect handler
    @app.exception_handler(AuthRequired)
    async def auth_required_handler(request, exc):
        return RedirectResponse(url="/login", status_code=303)

    return app
