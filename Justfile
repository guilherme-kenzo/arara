# Default: show available commands
default:
    @just --list

# --- Build ---

# Build the production container
build:
    docker compose build

# Build the dev container
build-dev:
    docker compose -f docker-compose.dev.yaml build

# --- Dev environment ---

# Start dev environment (with hot reload)
dev:
    docker compose -f docker-compose.dev.yaml up

# Start dev environment in background
devd:
    docker compose -f docker-compose.dev.yaml up -d

# Stop dev environment
dev-down:
    docker compose -f docker-compose.dev.yaml down

# Open an interactive bash terminal inside the arara dev container
dev-bash:
    docker compose -f docker-compose.dev.yaml exec -it arara bash

# Restart a specific dev service (default: arara)
restart service="arara":
    docker compose -f docker-compose.dev.yaml restart {{ service }}

# View dev logs (optionally for a specific service)
logs service="" args="-f --tail=100":
    docker compose -f docker-compose.dev.yaml logs {{ args }} {{ service }}

# --- Production ---

# Start production environment
up:
    docker compose up -d

# Stop production environment
down:
    docker compose down

# View production logs
prod-logs service="" args="-f --tail=100":
    docker compose logs {{ args }} {{ service }}

# --- Shell & exec ---

# Open a shell in the dev arara container
shell:
    docker compose -f docker-compose.dev.yaml exec arara bash

# Run a command inside the dev arara container
exec +cmd:
    docker compose -f docker-compose.dev.yaml exec arara {{ cmd }}

# Run a Python script inside the dev arara container
run-script script +args="":
    docker compose -f docker-compose.dev.yaml exec arara uv run python {{ script }} {{ args }}

# --- Scripts ---

# Batch auto-link notes (use kb=path, dry-run with `just relink --dry-run`)
relink kb="data/1/knowledge" +args="":
    docker compose -f docker-compose.dev.yaml exec arara uv run python scripts/relink_notes.py --kb-path {{ kb }} {{ args }}

# Build (or rebuild) the FTS5 search index for a knowledge base (kb= must match knowledge_paths in config.yaml)
index-kb kb="/mnt/Notes" +args="":
    docker compose -f docker-compose.dev.yaml exec arara uv run python scripts/index_kb.py --kb-path {{ kb }} {{ args }}

# --- Database ---

# Run aerich migrations
migrate +cmd="upgrade":
    docker compose -f docker-compose.dev.yaml exec arara uv run aerich {{ cmd }}

# --- Tests ---

# Run tests
test +args="":
    docker compose -f docker-compose.dev.yaml exec arara uv run pytest {{ args }}
