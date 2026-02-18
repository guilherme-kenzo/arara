# Arara

Personal AI assistant powered by LLMs, accessible via Telegram. Features a knowledge graph, scheduled routines, Google Calendar integration, web search, and extensible tool system.

## Architecture

```
Telegram ─→ Bot (python-telegram-bot)
              │
              ├─→ Agent (agent-loop) ─→ Tools
              │     ├── bash (with approval flow)
              │     ├── read_file / write_file
              │     ├── web_search (Brave API)
              │     ├── knowledge graph (notes, links, search)
              │     ├── google_calendar (via gog CLI)
              │     ├── routines (create/list/update/delete)
              │     └── MCP servers (Playwright, MarkitDown)
              │
              ├─→ DB (Tortoise ORM + SQLite)
              │     ├── users, conversations, messages
              │     ├── routines
              │     └── command audit log
              │
              └─→ Celery + Redis
                    ├── worker (routine execution)
                    └── beat (RedBeat scheduler)
```

## Quick Start

### Prerequisites

- Docker and Docker Compose
- API keys (see [Environment Variables](#environment-variables))

### Setup

1. Clone the repository:
   ```bash
   git clone https://github.com/guilherme-kenzo/arara.git
   cd arara
   ```

2. Copy the env template and fill in your API keys:
   ```bash
   cp .env.example .env
   # Edit .env with your keys
   ```

3. Start all services:
   ```bash
   just up
   ```

The bot will start polling Telegram for messages.

### Development

Requires [just](https://github.com/casey/just) and Docker.

```bash
# Build and start the dev environment (hot reload via watchmedo)
just dev

# Or run detached
just devd

# Stop the dev environment
just dev-down
```

Source code is mounted into the containers — edits to `src/` automatically restart the bot and celery worker.

### Just Commands

| Command | Description |
|---|---|
| `just build` | Build the production container |
| `just build-dev` | Build the dev container |
| `just dev` / `just devd` | Start dev environment (foreground / detached) |
| `just dev-down` | Stop dev environment |
| `just up` / `just down` | Start / stop production environment |
| `just logs [service]` | Tail dev logs |
| `just prod-logs [service]` | Tail production logs |
| `just shell` | Open a bash shell in the dev container |
| `just exec <cmd>` | Run a command in the dev container |
| `just test [args]` | Run pytest |
| `just migrate [cmd]` | Run aerich migrations (default: upgrade) |
| `just relink [kb] [args]` | Batch auto-link notes |
| `just run-script <script>` | Run a Python script in the dev container |

### Local Development (without Docker)

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
# Install dependencies
uv sync

# Run tests
uv run pytest tests/

# Start the bot locally (requires Redis running)
uv run python -m arara.main
```

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | Yes | Telegram Bot API token from @BotFather |
| `BRAVE_API_KEY` | Yes | Brave Search API key for web search |
| `ANTHROPIC_API_KEY` | Depends | Required if using Anthropic models |
| `OPENAI_API_KEY` | Depends | Required if using OpenAI models or Whisper transcription |
| `REDIS_URL` | No | Redis connection URL (default: `redis://redis:6379/0`) |

Supported LLM providers: **Anthropic**, **OpenAI**, **Gemini**, and **Ollama** (local). Configure models in `config/models.yaml` — set the provider, model name, and API key (or host for Ollama) per model entry.

## Configuration

Configuration lives in `config/`:

- **`config.yaml`** — Main config: model role assignments, Telegram allowed users, paths, MCP servers
- **`models.yaml`** — Model definitions with provider, model name, and API key references

### Model Roles

| Role | Purpose | Default |
|---|---|---|
| `main` | Primary agent | claude-sonnet |
| `evaluator` | Search result evaluation | claude-haiku |
| `search` | Knowledge base search | claude-sonnet |
| `linker` | Edge type validation | claude-haiku |

### Per-User Config

Each user gets a directory under `config/<user_id>/` with:
- `PERSONA.md` — Agent personality
- `INSTRUCTIONS.md` — Custom instructions
- `allowlist.txt` — Pre-approved bash commands
- `skills/` — Skill directories (each with a `SKILL.md`)

## Docker Services

| Service | Description |
|---|---|
| `arara` | Main Telegram bot |
| `redis` | Message broker and scheduler backend |
| `celery-worker` | Executes scheduled routines |
| `celery-beat` | Triggers routines on schedule (RedBeat) |

## Tools

| Tool | Description |
|---|---|
| `bash` | Shell command execution (with inline keyboard approval for non-allowlisted commands) |
| `read_file` / `write_file` | File I/O within allowed directories |
| `web_search` | Web search via Brave Search API |
| `create_note` / `read_note` / `edit_note` / `list_notes` / `delete_note` | Knowledge graph note CRUD |
| `link_notes` / `unlink_notes` | Typed edges between notes with budget enforcement |
| `search_knowledge` | Iterative search pipeline with subagent + evaluator |
| `google_calendar` | List, create, get, search calendar events via gog CLI |
| `create_routine` / `list_routines` / `update_routine` / `delete_routine` | Scheduled prompt execution |

## Knowledge Graph

Notes are markdown files with YAML frontmatter stored in `data/<user_id>/knowledge/`. Links between notes use `[[wiki-link]]` syntax with typed edges (e.g., `depends_on`, `part_of`). Each note has an edge budget of 4 outgoing links to enforce selectivity.

Special note types:
- **Tasks** — `type: task` with statuses: `backlog` → `todo` → `in_progress` → `blocked` → `done` / `cancelled`
- **Events** — `type: event` with `start`, `end`, `location` fields

## Routines

Scheduled prompts that run on a schedule and send results via Telegram:
- **cron** — Recurring (e.g., `0 8 * * *` for daily at 8am)
- **once** — One-shot at a specific datetime
- **relative** — Offset from now (e.g., `30m`, `2h`, `1d`)

## Testing

```bash
# Via just (runs inside dev container)
just test

# Or locally
uv run pytest tests/ -v
```

The test suite covers all modules: config, DB, agent factory, tools, knowledge graph, Telegram bot, routines, skills, and end-to-end integration.

## License

MIT
