#!/usr/bin/env bash
# Start the Groundzero app as configured (host, port, auth, logging), without auto-reload, with both model servers.
# The app runs as the systemd --user unit gz-serve, so Settings → Model can restart it, and the model servers
# start as scripts/inbox.sh serve starts them. The units outlive this script (until a reboot, or a logout unless
# lingering is on). For development with auto-reload use scripts/dev.sh.
#
#   scripts/serve.sh          # start the app and both model servers
#   scripts/serve.sh stop     # stop the app and both model servers
#   scripts/serve.sh logs     # the app's journal
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
UV="${UV:-$(command -v uv || echo "$HOME/.local/bin/uv")}"
APP=gz-serve
PORT="${GZ_SERVER__PORT:-8000}"
export GZ_INBOX_CHAT="${GZ_INBOX_CHAT:-${GZ_PROFILE:-cpu}}"
UNITS='{"app": "gz-serve", "chat": "gz-inbox-chat", "embed": "gz-inbox-embed"}'

case "${1:-start}" in
  start)
    if systemctl --user is-active --quiet "$APP"; then
      echo "$APP already running: http://127.0.0.1:$PORT (restart it from Settings → Model, or scripts/serve.sh stop first)"
      exit 0
    fi
    mkdir -p data/logs
    urls=$("$UV" run python -c 'from gz.config import get_config; c = get_config(); print(c.chat.url, c.embed.url)')
    read -r chat_url embed_url <<< "$urls"
    GZ_SERVE_URL="$embed_url" scripts/inbox.sh serve embed || echo "Embedding server did not start: the app runs without grouping. Start it from Settings → Model."
    GZ_SERVE_URL="$chat_url" scripts/inbox.sh serve chat || echo "Chat server did not start: the app runs without extraction. Start it from Settings → Model."
    systemd-run --user --quiet --unit="$APP" --collect -p Restart=on-failure -p RestartSec=10 \
      -p WorkingDirectory="$ROOT" \
      -E GZ_SERVER__UNITS="$UNITS" -E GZ_SERVER__START_SCRIPT=scripts/inbox.sh \
      "$UV" run python -m gz
    for _ in $(seq 1 90); do
      [[ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "http://127.0.0.1:$PORT/api/healthz" || true)" == 200 ]] && break
      sleep 1
    done
    [[ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "http://127.0.0.1:$PORT/api/healthz" || true)" == 200 ]] \
      || { echo "The app did not answer on :$PORT. See: scripts/serve.sh logs"; exit 1; }
    echo "live: http://127.0.0.1:$PORT" ;;
  stop)
    for u in "$APP" gz-inbox-chat gz-inbox-embed; do
      systemctl --user stop "$u" 2>/dev/null && echo "stopped $u" || echo "$u not running"
    done ;;
  logs) journalctl --user -u "$APP" -n "${2:-40}" --no-pager ;;
  *) echo "usage: $0 [start|stop|logs]"; exit 2 ;;
esac
