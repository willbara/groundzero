#!/usr/bin/env bash
# Run the Groundzero app on 127.0.0.1:8000 with auto-reload.
#   scripts/dev.sh              # data/gz.db (created empty on first start)
#   scripts/dev.sh --with-llm   # also start the llama-server processes (scripts/llama.sh)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
UV="${UV:-$(command -v uv || echo "$HOME/.local/bin/uv")}"
mkdir -p data/logs
for arg in "$@"; do
  case "$arg" in
    --with-llm) scripts/llama.sh start all ;;
    *) echo "unknown option $arg"; exit 2 ;;
  esac
done
exec "$UV" run uvicorn gz.server:app --host 127.0.0.1 --port "${GZ_SERVER__PORT:-8000}" --reload --reload-dir gz --timeout-graceful-shutdown 3
