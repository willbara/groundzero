"""`python -m gz` — run the server as configured (host, port, auth, logging). For development use
scripts/dev.sh (auto-reload)."""
from __future__ import annotations

import argparse

import uvicorn

from .auth import check_bind
from .config import ROOT, get_config
from .logs import setup

# An open page holds its live-updates stream for good, and the server waits for open requests before stopping.
# After this long they are cut; the page reconnects by itself.
SHUTDOWN_WAIT_S = 3


def main() -> None:
    cfg = get_config()
    ap = argparse.ArgumentParser(prog="gz")
    ap.add_argument("--host", default=cfg.server.host)
    ap.add_argument("--port", type=int, default=cfg.server.port)
    args = ap.parse_args()
    token = cfg.server.auth_token.get_secret_value() if cfg.server.auth_token else None
    check_bind(args.host, token)
    setup(cfg.server.log_level, ROOT / "data" / "logs" / "gz.log" if cfg.server.log_json else None)
    uvicorn.run("gz.server:app", host=args.host, port=args.port, log_config=None, proxy_headers=False,
                timeout_graceful_shutdown=SHUTDOWN_WAIT_S, access_log=False)


if __name__ == "__main__":
    main()
