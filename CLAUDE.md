# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Build & Run Commands

```bash
# Development (Docker, hot reload via watchmedo)
just dev          # foreground
just devd         # detached
just dev-down     # stop

# Production (Docker)
just up           # start
just down         # stop

# Local (no Docker, needs Redis running separately)
uv sync
uv run python -m arara.main

# Web interface (FastAPI)
uv run uvicorn arara.web:create_app --factory --reload --port 8000
```

## Tests

**Always run tests through Docker**, not locally:

```bash
just test                           # all tests in dev container
just test tests/test_knowledge.py   # single file
just test tests/test_db.py -v -k "test_create_user"  # single test
```

Tests use `asyncio_mode = "auto"` (pytest-asyncio). All tests mock LLM responses — no API keys needed.

## Database Migrations

```bash
just migrate upgrade       # apply pending migrations
just migrate downgrade     # rollback
just exec aerich migrate   # generate new migration after model changes
```

## Architecture

Arara is a personal AI assistant accessible via **Telegram** and a **FastAPI web UI**. It uses **agent-loop** (custom LLM orchestration library) to run multi-step tool-using agents.

### Key data flow

```
User message → Bot/Web handler
  → load conversation history from DB
  → create_agent() builds Agent with model adaptor + tools + system prompt
  → agent.run_async(input=text, messages=history)
    → LLM calls tools iteratively until done
    → PermissionHook intercepts bash commands for approval
  → save user + assistant messages to DB
  → return response
```

### Module map

- **`agent/`** — Agent creation (`factory.py`), permission hooks, system prompt assembly, subagents (search, linker)
- **`config/`** — Pydantic config models, YAML loading with `${ENV_VAR}` resolution, per-user config (persona, instructions, allowlist, skills)
- **`db/`** — Tortoise ORM models, repository (CRUD functions), SQLite with WAL mode
- **`knowledge/`** — Markdown notes with YAML frontmatter, typed edges between notes, edge budget enforcement
- **`routines/`** — Celery tasks for scheduled prompt execution via RedBeat
- **`telegram/`** — Bot handlers, MarkdownV2 formatting, inline keyboard approval flow, media processing
- **`web/`** — FastAPI app with Jinja2 templates, SSE streaming for chat, bcrypt auth with itsdangerous session tokens
- **`tools/`** — All agent tools (bash, file_ops, knowledge, web_search, calendar, routines, MCP)

### agent-loop integration

agent-loop does **not** support native system prompts. Workaround: the system prompt is injected as the first user message with a `[System]` prefix. See `create_agent()` in `agent/factory.py`.

`create_agent()` returns `(Agent, initial_messages)` — callers must prepend `initial_messages` to conversation history before calling `agent.run_async()`.

Hooks are registered via `agent.hooks.register_handler(event_name, handler)`. Events: `before_model_call`, `after_model_call`, `before_tool_call`, `after_tool_call`.

### Tool-as-subagent pattern

Some tools internally spawn a secondary agent: `search_knowledge` runs a search subagent with grep/glob tools, `create_note` orchestrates creation → search → linking, `link_notes` uses a linker subagent to validate edge types. These are in `tools/knowledge.py` and `agent/subagents/`.

### Approval flow

Bash commands not on the user's allowlist (`config/{user_id}/allowlist.txt`) require explicit approval. In Telegram, this uses inline keyboard buttons. In the web UI, it uses an `asyncio.Future` stored in `web/approval.py` — the SSE stream sends an approval event, the client POSTs to `/chat/approve/{request_id}`, which resolves the future.

### Config resolution

`config/config.yaml` and `config/models.yaml` support `${ENV_VAR}` placeholders resolved at load time. `_resolve_env_vars()` returns `None` for unset vars, which means Pydantic fields must either be `Optional` or the env var must exist. The web app lifespan loads `.env` via a simple parser for local dev.

### Multi-model roles

`config.yaml` maps roles (`main`, `evaluator`, `search`, `linker`) to model names defined in `models.yaml`. `get_model_for_role(role)` resolves the chain. Supported providers: anthropic, openai, gemini, ollama.

## Conventions

- Package manager: **uv** (not pip)
- `agent-loop` dependency comes from GitHub: `guilherme-kenzo/agent-loop`
- DB queries go through `db/repository.py` — never call Tortoise models directly from handlers
- Per-user directories are auto-created by `ensure_user_dirs()` on first agent creation
- Knowledge notes use `[[wiki-link]]` syntax with typed edges defined in `config/{user_id}/_edge_types.yaml`
- Edge budget: max 4 outgoing links per note (override with `disable_edge_budget: true` in frontmatter)
