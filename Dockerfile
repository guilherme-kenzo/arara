FROM python:3.12-slim-bookworm

# System deps + Node.js (for npx / playwright-mcp)
RUN apt-get update && \
    apt-get install -y --no-install-recommends curl gnupg git && \
    curl -fsSL https://deb.nodesource.com/setup_22.x | bash - && \
    apt-get install -y --no-install-recommends nodejs && \
    rm -rf /var/lib/apt/lists/*

# Install MCP servers globally so they're available to all users
RUN npm install -g @playwright/mcp@latest && \
    npx playwright install --with-deps chromium chrome

RUN pip install --no-cache-dir markitdown-mcp

# Install gogcli (Google Calendar CLI)
RUN curl -fsSL https://github.com/steipete/gogcli/releases/download/v0.11.0/gogcli_0.11.0_linux_amd64.tar.gz \
    | tar -xz -C /usr/local/bin gog

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

RUN useradd --create-home --shell /bin/bash arara
WORKDIR /home/arara/app

COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --no-dev

COPY src/ src/
COPY config/ config/
COPY scripts/ scripts/
COPY migrations/ migrations/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

RUN chown -R arara:arara /home/arara
USER arara

CMD ["uv", "run", "python", "-m", "arara.main"]
