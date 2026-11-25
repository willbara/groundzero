#!/usr/bin/env bash
# The live inbox: the app and the embed server as systemd --user transient units, collecting the feeds into
# data/inbox.db, with the chat model and notifications off. Open http://127.0.0.1:8000.
#
#   scripts/inbox.sh start | stop | status | logs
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

health() { curl -s -o /dev/null -w '%{http_code}' --max-time 3 "$1" || true; }
wait_for() { for _ in $(seq 1 90); do [[ "$(health "$1")" == 200 ]] && return 0; sleep 1; done; echo "not healthy: $1"; return 1; }
unit() { local name=$1; shift; systemctl --user is-active --quiet "$name" && { echo "$name already running"; return; }
         systemd-run --user --quiet --unit="$name" --collect -p Restart=on-failure -p RestartSec=10 -p MemoryMax=1G \
           -p WorkingDirectory="$ROOT" "$@"; echo "started $name"; }

# A new database: the demo's 25 feeds. Grouping threshold 0.88 (the product default 0.78 is wrong for the
# current embed model: notes.md). No ntfy topic: the default posts to a public ntfy.sh topic after each run.
init_db() {
  [[ -f "$DB" ]] && return 0
  [[ -f demo/data.js ]] || { echo "demo/data.js is needed for the feed list"; exit 1; }
  .venv/bin/python - "$DB" <<'PY'
import json, sys
sys.path.insert(0, ".")
from gz import fixture, repo
from gz.db import Database
db, fx = Database(sys.argv[1]), fixture.load()
with db.tx() as c:
    for f in fx.folders:
        repo.upsert_folder(c, f)
    for f in fx.feeds:
        repo.upsert_feed(c, f)
    repo.meta_set(c, "paywall_hint", json.dumps(sorted(fixture.PAYWALL_HINT)))
    repo.settings_put(c, {"provider": "off", "ntfy": "", "sim": 0.88, "schedule": "Hourly"})
print(f"created {sys.argv[1]} with {len(fx.feeds)} feeds")
PY
}

case "${1:-status}" in
  start)
    init_db
    if [[ "$(health http://127.0.0.1:8082/health)" != 200 ]]; then unit gz-inbox-embed "$ROOT/scripts/llama.sh" run embed; fi
    wait_for http://127.0.0.1:8082/health
    # the chat URL points at a port nothing uses, so a chat server started for experiments is never picked up
    unit gz-inbox -E GZ_SERVER__DB_PATH="$DB" -E GZ_CHAT__URL=http://127.0.0.1:8099 \
      -E GZ_INGEST__USER_AGENT="Groundzero/0.1 (+personal news digest)" \
      "$ROOT/.venv/bin/python" -m gz --host 127.0.0.1 --port "$PORT"
    wait_for "http://127.0.0.1:$PORT/api/healthz"
    echo "live: http://127.0.0.1:$PORT" ;;
  stop)
    for u in gz-inbox gz-inbox-embed; do systemctl --user stop "$u" 2>/dev/null && echo "stopped $u" || echo "$u not running"; done ;;
  status)
    for u in gz-inbox gz-inbox-embed; do echo "$u: $(systemctl --user is-active "$u" || true)"; done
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
  logs) journalctl --user -u gz-inbox -u gz-inbox-embed -n "${2:-40}" --no-pager ;;
  *) echo "usage: $0 start|stop|status|logs"; exit 2 ;;
esac
