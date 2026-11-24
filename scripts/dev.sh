#!/usr/bin/env bash
# Run the Groundzero app on 127.0.0.1:8000 (reload on change). Seeds the fixture DB on first run.
#   scripts/dev.sh            # app only (start models separately with scripts/llama.sh start)
#   scripts/dev.sh --with-llm # also start llama-server processes
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
UV="${UV:-$(command -v uv || echo "$HOME/.local/bin/uv")}"
mkdir -p data/logs
if [[ "${1:-}" == --with-llm ]]; then scripts/llama.sh start all; fi
if [[ ! -f data/gz.db ]]; then "$UV" run python scripts/seed_fixture.py; fi
exec "$UV" run uvicorn gz.server:app --host 127.0.0.1 --port "${GZ_SERVER__PORT:-8000}" --reload --reload-dir gz
