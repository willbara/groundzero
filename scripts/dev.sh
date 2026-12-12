#!/usr/bin/env bash
# Run the Groundzero app on 127.0.0.1:8000 with auto-reload.
#   scripts/dev.sh              # data/gz.db (created empty on first start)
#   scripts/dev.sh --with-llm   # also start the model servers as user services (scripts/inbox.sh serve)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
UV="${UV:-$(command -v uv || echo "$HOME/.local/bin/uv")}"
mkdir -p data/logs
export GZ_INBOX_CHAT="${GZ_INBOX_CHAT:-${GZ_PROFILE:-cpu}}"
for arg in "$@"; do
  case "$arg" in
    --with-llm)
      urls=$("$UV" run python -c 'from gz.config import get_config; c = get_config(); print(c.chat.url, c.embed.url)')
      read -r chat_url embed_url <<< "$urls"
      GZ_SERVE_URL="$chat_url" scripts/inbox.sh serve chat
      GZ_SERVE_URL="$embed_url" scripts/inbox.sh serve embed
      ;;
    *) echo "unknown option $arg"; exit 2 ;;
  esac
done
# The model servers' Start, Stop and Restart on the Model page run as transient units through scripts/inbox.sh serve:
# nothing is installed. The homelab's installed units (scripts/install_units.sh) stay the config default.
export GZ_SERVER__UNITS='{"app": "gz-dev", "chat": "gz-inbox-chat", "embed": "gz-inbox-embed"}'
export GZ_SERVER__START_SCRIPT=scripts/inbox.sh
# the app's own log file, which Settings → Model → Log reads (`python -m gz` writes the same file itself)
export GZ_LOG_FILE=data/logs/gz.log
exec "$UV" run uvicorn gz.server:app --host 127.0.0.1 --port "${GZ_SERVER__PORT:-8000}" --reload --reload-dir gz --timeout-graceful-shutdown 3 --no-access-log
