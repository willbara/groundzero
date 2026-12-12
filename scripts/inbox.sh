#!/usr/bin/env bash
# The live inbox: the app and the embed server as systemd --user transient units, collecting the feeds into
# data/gz.db. Open http://127.0.0.1:8000. The chat model is off, except during a trial (docs/research/TRIAL.md):
# then `start` also runs a chat server on :8084 (GPU build; GZ_INBOX_CHAT=cpu for the CPU one, not pinned to cores) and a sampler.
#
#   scripts/inbox.sh start | stop | status | logs
#   scripts/inbox.sh serve chat|embed    # one model server; Settings → Model's Start button runs this
#
# Nothing is installed: the units outlive the shell that starts them, but not a reboot (or a logout, unless
# lingering is on). Run `start` again then; the database is kept. It fetches while this computer is awake.
# For a permanent install use scripts/install_units.sh instead.
#
# Don't `pkill -x llama-server` while it runs: that also kills its embed server. Never point it at
# data/corpus.db, the frozen snapshot.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PORT="${GZ_INBOX_PORT:-8000}"
DB="data/gz.db"
CHAT_PORT=8084   # not 8081: the tests need that one free, and benchmarks use it

health() { curl -s -o /dev/null -w '%{http_code}' --max-time 3 "$1" || true; }
wait_for() { for _ in $(seq 1 90); do [[ "$(health "$1")" == 200 ]] && return 0; sleep 1; done; echo "not healthy: $1"; return 1; }
unit() { local name=$1 mem=$2; shift 2; systemctl --user is-active --quiet "$name" && { echo "$name already running"; return; }
         systemd-run --user --quiet --unit="$name" --collect -p Restart=on-failure -p RestartSec=10 -p MemoryMax="$mem" \
           -p WorkingDirectory="$ROOT" "$@" || return; echo "started $name"; }

# Whether the database limits runs to new articles. Without that limit the app is never given a chat server.
trial_on() { .venv/bin/python - "$DB" <<'PY'
import sqlite3, sys
c = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
sys.exit(0 if c.execute("select 1 from meta where key='extract_since' and value != ''").fetchone() else 1)
PY
}

# A new database starts empty. Once the app is up, `start` loads the example feeds (config/feeds-example.tsv).
init_db() {
  [[ -f "$DB" ]] && return 0
  NEW_DB=1
}

case "${1:-status}" in
  start)
    init_db
    if [[ "$(health http://127.0.0.1:8082/health)" != 200 ]]; then
      if scripts/llama.sh available embed; then
        unit gz-inbox-embed 1G "$ROOT/scripts/llama.sh" run embed || echo "Could not start embeddings. Starting the inbox anyway."
      else
        echo "Embedding files are unavailable. Starting the inbox without grouping."
      fi
    fi
    # outside a trial the chat URL points at a port nothing uses, so a chat server started for experiments is never
    # picked up
    chat_url=http://127.0.0.1:8099
    if [[ -f "$DB" ]] && trial_on; then
      chat_url="http://127.0.0.1:$CHAT_PORT"
      unit gz-inbox-chat 10G -E GZ_PROFILE="${GZ_INBOX_CHAT:-gpu}" -E GZ_CHAT_URL="$chat_url" \
        "$ROOT/scripts/llama.sh" run chat
      wait_for "$chat_url/health"
      unit gz-inbox-trial 256M "$ROOT/.venv/bin/python" "$ROOT/scripts/trial.py" sample
    fi
    # with about 100 feeds the app has peaked at 1.5 GiB, and its memory climbed over the first hours of a trial
    # (why is not yet known), so it gets room for a run of several days
    unit gz-inbox 4G -E GZ_SERVER__DB_PATH="$DB" -E GZ_CHAT__URL="$chat_url" \
      -E GZ_SERVER__UNITS='{"app": "gz-inbox", "chat": "gz-inbox-chat", "embed": "gz-inbox-embed"}' \
      -E GZ_SERVER__START_SCRIPT=scripts/inbox.sh \
      -E GZ_INGEST__USER_AGENT="Groundzero/0.1 (+personal news digest)" \
      "$ROOT/.venv/bin/python" -m gz --host 127.0.0.1 --port "$PORT"
    wait_for "http://127.0.0.1:$PORT/api/healthz"
    if [[ "${NEW_DB:-}" == 1 ]]; then   # the first start of a new inbox: its feeds, and the model off until a trial
      .venv/bin/python scripts/add_feeds.py --base "http://127.0.0.1:$PORT"
      curl -s -o /dev/null -X PUT -H 'Content-Type: application/json' -d '{"provider":"off","schedule":"Hourly"}' \
        "http://127.0.0.1:$PORT/api/settings"
    fi
    echo "live: http://127.0.0.1:$PORT" ;;
  serve)
    # Started from the page (gz/servers.py), which passes the address the app reads it at; the chat server is
    # started without the trial sampler. Whether the model then works is the Model setting's (On/Off) and the
    # trial limit's business, as before.
    case "${2:-}" in
      chat) url="${GZ_SERVE_URL:-http://127.0.0.1:$CHAT_PORT}"
            profile="${GZ_INBOX_CHAT:-gpu}"
            GZ_PROFILE="$profile" scripts/llama.sh available chat || { echo "Chat model or llama-server build is missing."; exit 1; }
            unit gz-inbox-chat 10G -E GZ_PROFILE="$profile" -E GZ_CHAT_URL="$url" \
              "$ROOT/scripts/llama.sh" run chat
            wait_for "$url/health" ;;
      embed) url="${GZ_SERVE_URL:-http://127.0.0.1:8082}"
             scripts/llama.sh available embed || { echo "Embedding model or llama-server build is missing."; exit 1; }
             unit gz-inbox-embed 1G -E GZ_EMBED_URL="$url" "$ROOT/scripts/llama.sh" run embed
             wait_for "$url/health" ;;
      *) echo "usage: $0 serve chat|embed"; exit 2 ;;
    esac ;;
  stop)
    for u in gz-inbox gz-inbox-embed gz-inbox-chat gz-inbox-trial; do systemctl --user stop "$u" 2>/dev/null && echo "stopped $u" || echo "$u not running"; done ;;
  status)
    units="gz-inbox gz-inbox-embed"; [[ -f "$DB" ]] && trial_on && units="$units gz-inbox-chat gz-inbox-trial"
    for u in $units; do echo "$u: $(systemctl --user is-active "$u" || true)"; done
    [[ -f "$DB" ]] && .venv/bin/python - "$DB" <<'PY'
import sqlite3, sys
from datetime import UTC, datetime, timedelta
c = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
q = lambda sql, *a: c.execute(sql, a).fetchone()[0]
day_ago = (datetime.now(UTC) - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
print(f"articles {q('select count(*) from articles')} "
      f"({q('select count(*) from articles where first_seen_at >= ?', day_ago)} first seen in the last 24 h) · "
      f"full text tried on {q('select count(*) from articles where fulltext_at is not null')} · "
      f"stories {q('select count(*) from stories')}")
PY
    ;;
  logs) journalctl --user -u gz-inbox -u gz-inbox-embed -u gz-inbox-chat -u gz-inbox-trial -n "${2:-40}" --no-pager ;;
  *) echo "usage: $0 start|stop|status|logs|serve"; exit 2 ;;
esac
