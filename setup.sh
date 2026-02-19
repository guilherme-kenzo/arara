#!/usr/bin/env bash
set -euo pipefail

# ─── Colors and symbols ───────────────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m' # No Color

ok()   { echo -e "  ${GREEN}✔${NC} $1"; }
fail() { echo -e "  ${RED}✘${NC} $1"; }
warn() { echo -e "  ${YELLOW}!${NC} $1"; }
info() { echo -e "  ${CYAN}→${NC} $1"; }

# ─── Banner ───────────────────────────────────────────────────────────────────
echo ""
echo -e "${CYAN}${BOLD}"
echo "    ╔═══════════════════════════════════╗"
echo "    ║         🦜  Arara Setup           ║"
echo "    ║   Personal AI Assistant for       ║"
echo "    ║   Power Users & Homelab Fans      ║"
echo "    ╚═══════════════════════════════════╝"
echo -e "${NC}"
echo "  This wizard will configure Arara and start it with Docker Compose."
echo ""

# ─── Prerequisite checks ─────────────────────────────────────────────────────
echo -e "${BOLD}Checking prerequisites...${NC}"

missing=0

if command -v docker &>/dev/null; then
    ok "Docker: $(docker --version | head -1)"
else
    fail "Docker is not installed."
    info "Install it from https://docs.docker.com/get-docker/"
    missing=1
fi

if docker compose version &>/dev/null; then
    ok "Docker Compose: $(docker compose version --short)"
else
    fail "Docker Compose v2 is not installed."
    info "It ships with Docker Desktop, or install the plugin:"
    info "https://docs.docker.com/compose/install/"
    missing=1
fi

if command -v git &>/dev/null; then
    ok "git: $(git --version)"
else
    fail "git is not installed."
    missing=1
fi

if [ "$missing" -ne 0 ]; then
    echo ""
    fail "Missing prerequisites. Please install them and re-run this script."
    exit 1
fi

echo ""

# ─── Helper: prompt for input ────────────────────────────────────────────────
# ask VAR "prompt" [default]
ask() {
    local var="$1" prompt="$2" default="${3:-}"
    if [ -n "$default" ]; then
        prompt="$prompt [${default}]"
    fi
    read -r -p "  $prompt: " value
    value="${value:-$default}"
    eval "$var=\"\$value\""
}

# ask_secret VAR "prompt"
ask_secret() {
    local var="$1" prompt="$2"
    read -r -s -p "  $prompt: " value
    echo ""
    eval "$var=\"\$value\""
}

# ask_yn "prompt" [default y/n] → returns 0 for yes, 1 for no
ask_yn() {
    local prompt="$1" default="${2:-y}"
    local suffix
    if [ "$default" = "y" ]; then suffix="[Y/n]"; else suffix="[y/N]"; fi
    read -r -p "  $prompt $suffix: " answer
    answer="${answer:-$default}"
    case "$answer" in
        [Yy]*) return 0 ;;
        *) return 1 ;;
    esac
}

# require_nonempty VAR "field name"
require_nonempty() {
    if [ -z "${!1}" ]; then
        fail "$2 cannot be empty."
        exit 1
    fi
}

# ─── Telegram bot token ──────────────────────────────────────────────────────
echo -e "${BOLD}Telegram Configuration${NC}"
echo "  Get a bot token from @BotFather on Telegram."
ask_secret TELEGRAM_BOT_TOKEN "Bot token"
require_nonempty TELEGRAM_BOT_TOKEN "Telegram bot token"
ok "Telegram bot token set."
echo ""

# ─── Allowed user IDs ────────────────────────────────────────────────────────
echo -e "${BOLD}Telegram Security${NC}"
echo "  Restrict the bot to specific Telegram user IDs."
echo "  Leave empty to allow everyone (not recommended for public bots)."
ask ALLOWED_IDS "Comma-separated user IDs (or empty for all)" ""
echo ""

# ─── LLM provider ────────────────────────────────────────────────────────────
echo -e "${BOLD}LLM Provider${NC}"
echo "  Choose which LLM provider to use:"
echo ""
echo "    1) Anthropic  (Claude — recommended)"
echo "    2) OpenAI     (GPT-5-mini)"
echo "    3) Gemini     (Google)"
echo "    4) Ollama     (local, no API key needed)"
echo ""
ask LLM_CHOICE "Select provider [1-4]" "1"

ANTHROPIC_API_KEY=""
OPENAI_API_KEY=""
GEMINI_API_KEY=""
OLLAMA_HOST=""
MODEL_NAME=""
MODEL_PROVIDER=""
MODEL_ID=""
MODEL_API_KEY_REF=""
MODEL_HOST_LINE=""

case "$LLM_CHOICE" in
    1)
        MODEL_PROVIDER="anthropic"
        MODEL_ID="claude-sonnet-4-5-20250929"
        MODEL_NAME="claude-sonnet"
        echo ""
        ask_secret ANTHROPIC_API_KEY "Anthropic API key"
        require_nonempty ANTHROPIC_API_KEY "Anthropic API key"
        MODEL_API_KEY_REF='${ANTHROPIC_API_KEY}'
        ok "Anthropic selected (model: $MODEL_ID)"
        ;;
    2)
        MODEL_PROVIDER="openai"
        MODEL_ID="gpt-5-mini"
        MODEL_NAME="gpt-5-mini"
        echo ""
        ask_secret OPENAI_API_KEY "OpenAI API key"
        require_nonempty OPENAI_API_KEY "OpenAI API key"
        MODEL_API_KEY_REF='${OPENAI_API_KEY}'
        ok "OpenAI selected (model: $MODEL_ID)"
        ;;
    3)
        MODEL_PROVIDER="gemini"
        MODEL_ID="gemini-2.5-flash"
        MODEL_NAME="gemini-flash"
        echo ""
        ask_secret GEMINI_API_KEY "Gemini API key"
        require_nonempty GEMINI_API_KEY "Gemini API key"
        MODEL_API_KEY_REF='${GEMINI_API_KEY}'
        ok "Gemini selected (model: $MODEL_ID)"
        ;;
    4)
        MODEL_PROVIDER="ollama"
        MODEL_NAME="local-llama"
        echo ""
        ask OLLAMA_HOST "Ollama host URL" "http://host.docker.internal:11434"
        ask MODEL_ID "Model name" "llama3"
        MODEL_HOST_LINE="    host: $OLLAMA_HOST"
        warn "Make sure Ollama is running and the model is pulled."
        warn "If using Docker Desktop, host.docker.internal works automatically."
        warn "On Linux, you may need to add 'extra_hosts' to docker-compose.yaml:"
        info "  extra_hosts: [\"host.docker.internal:host-gateway\"]"
        ok "Ollama selected (model: $MODEL_ID)"
        ;;
    *)
        fail "Invalid choice."
        exit 1
        ;;
esac

echo ""

# ─── Web UI password ─────────────────────────────────────────────────────────
echo -e "${BOLD}Web UI${NC}"
echo "  Set a password for the web interface."
echo ""

WEB_PASSWORD=""
WEB_PASSWORD_HASH=""
WEB_SECRET_KEY=""

while true; do
    ask_secret WEB_PASSWORD "Web UI password"
    require_nonempty WEB_PASSWORD "Web UI password"
    ask_secret WEB_PASSWORD_CONFIRM "Confirm password"
    if [ "$WEB_PASSWORD" = "$WEB_PASSWORD_CONFIRM" ]; then
        break
    fi
    fail "Passwords do not match. Try again."
done

# Generate bcrypt hash — try python3 first, fall back to docker
_hash_password() {
    local pw="$1"
    # Try host python3 with bcrypt
    if python3 -c "import bcrypt" &>/dev/null; then
        python3 -c "import bcrypt,sys; print(bcrypt.hashpw(sys.argv[1].encode(), bcrypt.gensalt()).decode())" "$pw"
        return
    fi
    # Fall back to docker
    docker run --rm python:3-slim sh -c \
        "pip install -q bcrypt && python3 -c \"import bcrypt,sys; print(bcrypt.hashpw(sys.argv[1].encode(), bcrypt.gensalt()).decode())\" \"\$1\"" \
        -- "$pw"
}

WEB_PASSWORD_HASH="$(_hash_password "$WEB_PASSWORD")"
WEB_SECRET_KEY="$(openssl rand -base64 32)"
ok "Web UI password set."
echo ""

# ─── Optional integrations ───────────────────────────────────────────────────
echo -e "${BOLD}Optional Integrations${NC}"

BRAVE_API_KEY=""
WHISPER_MODE="disabled"
GOOGLE_CALENDAR="no"
GOG_CREDENTIALS_PATH=""
GOG_ACCOUNT=""
GOG_KEYRING_PASSWORD=""

# Brave Search
if ask_yn "Enable web search? (requires Brave Search API key)" "n"; then
    ask_secret BRAVE_API_KEY "Brave API key"
    require_nonempty BRAVE_API_KEY "Brave API key"
    ok "Brave Search enabled."
else
    info "Web search skipped."
fi
echo ""

# OpenAI Whisper
if [ "$MODEL_PROVIDER" = "openai" ] && [ -n "$OPENAI_API_KEY" ]; then
    if ask_yn "Enable voice transcription via OpenAI Whisper? (uses your OpenAI key)" "y"; then
        WHISPER_MODE="api"
        ok "Whisper transcription enabled (using existing OpenAI key)."
    else
        info "Voice transcription skipped."
    fi
else
    if ask_yn "Enable voice transcription? (requires OpenAI API key for Whisper)" "n"; then
        if [ -z "$OPENAI_API_KEY" ]; then
            ask_secret OPENAI_API_KEY "OpenAI API key (for Whisper)"
            require_nonempty OPENAI_API_KEY "OpenAI API key"
        fi
        WHISPER_MODE="api"
        ok "Whisper transcription enabled."
    else
        info "Voice transcription skipped."
    fi
fi
echo ""

# Google Calendar
if ask_yn "Enable Google Calendar integration?" "n"; then
    GOOGLE_CALENDAR="yes"
    echo ""
    echo "  Google Calendar uses the 'gog' CLI with OAuth credentials."
    echo "  You need a credentials JSON file from the Google Cloud Console."
    info "See: https://developers.google.com/calendar/api/quickstart/go#set_up_your_environment"
    echo ""

    # Ask for credentials JSON path
    while true; do
        ask GOG_CREDENTIALS_PATH "Path to OAuth credentials JSON file"
        require_nonempty GOG_CREDENTIALS_PATH "Credentials path"
        if [ -f "$GOG_CREDENTIALS_PATH" ]; then
            break
        else
            fail "File not found: $GOG_CREDENTIALS_PATH"
        fi
    done

    # Copy to data/gogcli/
    mkdir -p data/gogcli
    cp "$GOG_CREDENTIALS_PATH" data/gogcli/client_secret.json
    ok "Copied credentials to data/gogcli/client_secret.json"

    # Ask for Google account email
    ask GOG_ACCOUNT "Google account email for calendar access"
    require_nonempty GOG_ACCOUNT "Google account email"

    # Generate random keyring password
    GOG_KEYRING_PASSWORD="$(openssl rand -base64 32)"
    ok "Generated GOG_KEYRING_PASSWORD for headless keyring."
    ok "Google Calendar configured (account: $GOG_ACCOUNT)"
fi
echo ""

# ─── Summary ─────────────────────────────────────────────────────────────────
echo -e "${BOLD}Configuration Summary${NC}"
echo "  ─────────────────────────────────────"
echo -e "  Telegram bot token:  ${GREEN}set${NC}"
if [ -n "$ALLOWED_IDS" ]; then
    echo -e "  Allowed user IDs:    ${GREEN}${ALLOWED_IDS}${NC}"
else
    echo -e "  Allowed user IDs:    ${YELLOW}all (unrestricted)${NC}"
fi
echo -e "  Web UI password:     ${GREEN}set${NC}"
echo -e "  LLM provider:        ${GREEN}${MODEL_PROVIDER}${NC} (${MODEL_ID})"
[ -n "$BRAVE_API_KEY" ]     && echo -e "  Brave Search:        ${GREEN}enabled${NC}" || echo "  Brave Search:        disabled"
[ "$WHISPER_MODE" = "api" ] && echo -e "  Whisper:             ${GREEN}enabled${NC}" || echo "  Whisper:             disabled"
[ "$GOOGLE_CALENDAR" = "yes" ] && echo -e "  Google Calendar:     ${GREEN}enabled${NC} (${GOG_ACCOUNT})" || echo "  Google Calendar:     disabled"
echo "  ─────────────────────────────────────"
echo ""
echo "  Files to generate:"
echo "    .env"
echo "    config/config.yaml"
echo "    config/models.yaml"
echo "    data/  (directory)"
echo ""

if ! ask_yn "Proceed with setup?" "y"; then
    info "Aborted."
    exit 0
fi

echo ""

# ─── Check for existing files ────────────────────────────────────────────────
check_overwrite() {
    local file="$1"
    if [ -f "$file" ]; then
        if ! ask_yn "$file already exists. Overwrite?" "n"; then
            info "Keeping existing $file"
            return 1
        fi
    fi
    return 0
}

# ─── Generate .env ───────────────────────────────────────────────────────────
if check_overwrite .env; then
    {
        echo "TELEGRAM_BOT_TOKEN=$TELEGRAM_BOT_TOKEN"
        [ -n "$ANTHROPIC_API_KEY" ] && echo "ANTHROPIC_API_KEY=$ANTHROPIC_API_KEY"
        [ -n "$OPENAI_API_KEY" ]    && echo "OPENAI_API_KEY=$OPENAI_API_KEY"
        [ -n "$GEMINI_API_KEY" ]    && echo "GEMINI_API_KEY=$GEMINI_API_KEY"
        [ -n "$BRAVE_API_KEY" ]     && echo "BRAVE_API_KEY=$BRAVE_API_KEY"
        [ -n "$GOG_ACCOUNT" ]       && echo "GOG_ACCOUNT=$GOG_ACCOUNT"
        [ -n "$GOG_KEYRING_PASSWORD" ] && echo "GOG_KEYRING_PASSWORD=$GOG_KEYRING_PASSWORD"
        echo "WEB_SECRET_KEY=$WEB_SECRET_KEY"
        echo "REDIS_URL=redis://redis:6379/0"
    } > .env
    ok "Generated .env"
fi

# ─── Generate config directory and files ─────────────────────────────────────
mkdir -p config data

# models.yaml
if check_overwrite config/models.yaml; then
    {
        echo "models:"
        echo "  - name: $MODEL_NAME"
        echo "    provider: $MODEL_PROVIDER"
        echo "    model: $MODEL_ID"
        if [ -n "$MODEL_API_KEY_REF" ]; then
            echo "    api_key: $MODEL_API_KEY_REF"
        fi
        if [ -n "$MODEL_HOST_LINE" ]; then
            echo "$MODEL_HOST_LINE"
        fi
    } > config/models.yaml
    ok "Generated config/models.yaml"
fi

# config.yaml
if check_overwrite config/config.yaml; then
    # Build allowed_user_ids list
    ALLOWED_IDS_YAML="[]"
    if [ -n "$ALLOWED_IDS" ]; then
        # Convert "123,456,789" → "[123, 456, 789]"
        ALLOWED_IDS_YAML="[$(echo "$ALLOWED_IDS" | sed 's/ //g; s/,/, /g')]"
    fi

    {
        echo "roles:"
        echo "  main: $MODEL_NAME"
        echo "  evaluator: $MODEL_NAME"
        echo "  search: $MODEL_NAME"
        echo "  linker: $MODEL_NAME"
        echo ""
        echo "telegram:"
        echo "  allowed_user_ids: $ALLOWED_IDS_YAML"
        echo ""
        echo "paths:"
        echo "  data_base: ./data"
        echo "  config: ./config"
        echo "  database: ./data/arara.db"
        echo ""
        echo "redis:"
        echo "  url: \${REDIS_URL}"
        echo ""
        echo "whisper:"
        echo "  mode: $WHISPER_MODE"
        echo ""
        echo "web:"
        echo "  password_hash: \"$WEB_PASSWORD_HASH\""
        echo "  secret_key: \${WEB_SECRET_KEY}"
        echo ""
        echo "mcp_servers:"
        echo "  - name: playwright"
        echo "    command: npx"
        echo "    args: [\"@playwright/mcp@latest\"]"
        echo "  - name: markitdown"
        echo "    command: markitdown-mcp"
    } > config/config.yaml
    ok "Generated config/config.yaml"
fi

ok "Created data/ directory"
echo ""

# ─── Start Docker Compose ────────────────────────────────────────────────────
echo -e "${BOLD}Starting Arara...${NC}"
echo ""

if ! docker compose up -d --build; then
    fail "docker compose up failed. Check the output above for errors."
    exit 1
fi

echo ""
ok "Arara is starting up!"
echo ""

# ─── Status / next steps ─────────────────────────────────────────────────────
echo -e "${BOLD}Next Steps${NC}"
echo "  ─────────────────────────────────────"
echo "  Check service status:    docker compose ps"
echo "  View logs:               docker compose logs -f arara"
echo "  Stop services:           docker compose down"
echo ""
echo "  Open Telegram and message your bot to get started."
echo ""
if [ "$MODEL_PROVIDER" = "ollama" ]; then
    warn "Reminder: Make sure Ollama is running with '$MODEL_ID' pulled."
fi
if [ "$GOOGLE_CALENDAR" = "yes" ]; then
    echo ""
    echo -e "${BOLD}Google Calendar OAuth Setup${NC}"
    info "Configuring gog CLI inside the container..."
    echo ""

    # Switch to file-based keyring (no system keyring in Docker)
    docker compose exec arara gog auth keyring file
    ok "Switched to file-based keyring."

    # Register the OAuth client credentials
    docker compose exec arara gog auth credentials /home/arara/.config/gogcli/client_secret.json
    ok "Registered OAuth credentials."

    # Start the OAuth flow — prints a URL for the user to visit
    echo ""
    info "Starting OAuth flow for ${GOG_ACCOUNT}."
    info "A URL will appear below — open it in your browser, authorize access,"
    info "then paste the authorization code back here."
    echo ""
    docker compose exec arara gog auth add "$GOG_ACCOUNT" --manual --services calendar

    echo ""
    ok "Google Calendar authentication complete!"
    echo ""
fi
echo "  Config files are in ./config/ — edit them to customize behavior."
echo "  Models can be changed in config/models.yaml."
echo ""
