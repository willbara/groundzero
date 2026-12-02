"""Keep the app's memory from growing with its threads ( T, "app memory climbs").

glibc gives each thread that allocates its own memory pool ("arena") and keeps memory freed there for reuse. The app
answers requests on a pool of up to 40 threads and runs pipeline steps on more, so every thread that once built the
page data or read article pages went on holding about 25 MB: measured, 1 / 8 / 32 threads held 100 / 287 / 929 MB,
flat after that (`scripts/thread_memory.py`). Two arenas held 152 MB at 32 threads, with page builds no slower.

`limit_arenas` caps the arenas from inside the process (`mallopt(M_ARENA_MAX)`), so every way of starting the app
gets it: the systemd unit, `scripts/inbox.sh`, `scripts/dev.sh`, tests. It must run before the threads start; arenas
made earlier stay. A `MALLOC_ARENA_MAX` already in the environment wins (glibc read it at start). `trim` hands memory
freed at the top of the heap back to the system (about 2 ms); it runs after each pipeline run and each page-data
response, the two big peaks. Elsewhere than glibc (musl, macOS) both do nothing.
"""
from __future__ import annotations

import ctypes
import ctypes.util
import logging
import os
import platform

log = logging.getLogger(__name__)

ARENAS = 2
_M_ARENA_MAX = -8  # glibc's malloc.h


def _glibc() -> ctypes.CDLL | None:
    if platform.libc_ver()[0] != "glibc":
        return None
    try:
        return ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6")
    except OSError:
        return None


_LIBC = _glibc()
_limited = False


def limit_arenas(n: int = ARENAS) -> bool:
    """Cap glibc's malloc arenas at `n`. True if the cap is in force (set here or by MALLOC_ARENA_MAX)."""
    global _limited
    if os.environ.get("MALLOC_ARENA_MAX"):
        return True
    if _LIBC is None:
        return False
    if not _limited:
        _limited = bool(_LIBC.mallopt(_M_ARENA_MAX, n))
        if not _limited:
            log.warning("could not cap malloc arenas; memory will grow with the number of threads")
    return _limited


def trim() -> None:
    """Return freed heap memory to the system (glibc's malloc_trim). Cheap; safe to call at any time."""
    if _LIBC is not None:
        _LIBC.malloc_trim(0)
