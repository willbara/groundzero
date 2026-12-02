"""Show how the app's memory grows with the threads that have built page data.

    cp data/inbox.db /tmp/x.db   # a copy: Database() migrates what it opens
    uv run python scripts/thread_memory.py /tmp/x.db --threads 1 8 32
    MALLOC_ARENA_MAX=2 uv run python scripts/thread_memory.py /tmp/x.db --threads 32

Each of N long-lived threads builds the page data once per round through its own thread-local connection, one at a
time, as the server's thread pool does. Prints the process's own memory (RssAnon) after each round. On the dev
machine (2026-12-01, 2,371 stories): 1 thread 100 MB, 8 threads 287 MB, 32 threads 929 MB; with MALLOC_ARENA_MAX=2,
32 threads 152 MB. A smaller SQLite page cache changed nothing: the growth is glibc's per-thread arenas keeping
memory the builds freed.
"""
from __future__ import annotations

import argparse
import gc
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gz.api import state  # noqa: E402
from gz.config import Config  # noqa: E402
from gz.db import Database  # noqa: E402


def anon_mb() -> int:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("RssAnon"):
            return int(line.split()[1]) // 1024
    return 0


def run(path: str, n: int, rounds: int, arenas: int) -> None:
    if arenas:
        from gz import memory
        memory.limit_arenas(arenas)
    db, cfg = Database(path), Config()
    go = [threading.Event() for _ in range(n)]
    done = threading.Semaphore(0)

    def worker(i: int) -> None:
        while True:
            go[i].wait()
            go[i].clear()
            state.full_state(db.conn, cfg, defer_previews=True)
            done.release()

    for i in range(n):
        threading.Thread(target=worker, args=(i,), daemon=True).start()
    print(f"{n} threads · start {anon_mb()} MB")
    for r in range(rounds):
        for i in range(n):
            go[i].set()
            done.acquire()
        gc.collect()
        print(f"  round {r + 1}: {anon_mb()} MB")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("db", help="a copy of the inbox")
    ap.add_argument("--threads", type=int, nargs="+", default=[1, 8, 32])
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--arenas", type=int, default=0, help="cap malloc arenas from inside, as the app does (0: leave)")
    a = ap.parse_args()
    if len(a.threads) > 1:  # one process per count, so each starts clean
        import subprocess
        for n in a.threads:
            subprocess.run([sys.executable, __file__, a.db, "--threads", str(n), "--rounds", str(a.rounds), "--arenas", str(a.arenas)], check=True)
        return
    run(a.db, a.threads[0], a.rounds, a.arenas)


if __name__ == "__main__":
    main()
