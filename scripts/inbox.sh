#!/usr/bin/env bash
# The live inbox: the app and the embed server as systemd --user transient units, collecting the feeds into
# data/inbox.db. Open http://127.0.0.1:8000. The chat model is off, except during a trial (docs/research/TRIAL.md):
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
DB="data/inbox.db"
CHAT_PORT=8084   # not 8081: the tests need that one free, and benchmarks use it

health() { curl -s -o /dev/null -w '%{http_code}' --max-time 3 "$1" || true; }
wait_for() { for _ in $(seq 1 90); do [[ "$(health "$1")" == 200 ]] && return 0; sleep 1; done; echo "not healthy: $1"; return 1; }
unit() { local name=$1 mem=$2; shift 2; systemctl --user is-active --quiet "$name" && { echo "$name already running"; return; }
         systemd-run --user --quiet --unit="$name" --collect -p Restart=on-failure -p RestartSec=10 -p MemoryMax="$mem" \
           -p WorkingDirectory="$ROOT" "$@"; echo "started $name"; }

# Whether the database limits runs to new articles. Without that limit the app is never given a chat server.
trial_on() { .venv/bin/python - "$DB" <<'PY'
import sqlite3, sys
c = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
sys.exit(0 if c.execute("select 1 from meta where key='extract_since' and value != ''").fetchone() else 1)
PY
}

# A new database: the demo's 25 feeds.
init_db() {
  [[ -f "$DB" ]] && return 0
  [[ -f demo/data.js ]] || { echo "demo/data.js is needed for the feed list"; exit 1; }
  .venv/bin/python - "$DB" <<'PY'
import sys
sys.path.insert(0, ".")
from gz import fixture, repo
from gz.db import Database
db, fx = Database(sys.argv[1]), fixture.load()
with db.tx() as c:
    for f in fx.folders:
        repo.upsert_folder(c, f)
    for f in fx.feeds:
        repo.upsert_feed(c, f)
    repo.settings_put(c, {"provider": "off", "schedule": "Hourly"})
print(f"created {sys.argv[1]} with {len(fx.feeds)} feeds")
PY
}

case "${1:-status}" in
  start)
    init_db
    if [[ "$(health http://127.0.0.1:8082/health)" != 200 ]]; then unit gz-inbox-embed 1G "$ROOT/scripts/llama.sh" run embed; fi
    wait_for http://127.0.0.1:8082/health
    # outside a trial the chat URL points at a port nothing uses, so a chat server started for experiments is never
    # picked up
    chat_url=http://127.0.0.1:8099
    if trial_on; then
      chat_url="http://127.0.0.1:$CHAT_PORT"
      unit gz-inbox-chat 10G -E GZ_PROFILE="${GZ_INBOX_CHAT:-gpu}" -E GZ_CHAT_URL="$chat_url" \
        -E GZ_CHAT_MODEL="$(readlink -f models/chat.gguf)" "$ROOT/scripts/llama.sh" run chat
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
    echo "live: http://127.0.0.1:$PORT" ;;
  serve)
    # Started from the page (gz/servers.py), which passes the address the app reads it at; the chat server is
    # started without the trial sampler. Whether the model then works is the Model setting's (On/Off) and the
    # trial limit's business, as before.
    case "${2:-}" in
      chat) url="${GZ_SERVE_URL:-http://127.0.0.1:$CHAT_PORT}"
            unit gz-inbox-chat 10G -E GZ_PROFILE="${GZ_INBOX_CHAT:-gpu}" -E GZ_CHAT_URL="$url" \
              -E GZ_CHAT_MODEL="$(readlink -f models/chat.gguf)" "$ROOT/scripts/llama.sh" run chat
            wait_for "$url/health" ;;
      embed) unit gz-inbox-embed 1G "$ROOT/scripts/llama.sh" run embed
             wait_for http://127.0.0.1:8082/health ;;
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
