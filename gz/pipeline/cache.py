"""A small least-recently-used cache for the page build, safe to share between request threads.

Bounded two ways: by entry count, and by a total `weight` (for example, characters of text held), so one large
article cannot fill it. A value heavier than the whole budget is not kept at all.
"""
from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Hashable
from typing import Any


class BoundedCache:
    def __init__(self, max_entries: int, max_weight: int | None = None) -> None:
        self._max_entries = max_entries
        self._max_weight = max_weight
        self._items: OrderedDict[Hashable, tuple[Any, int]] = OrderedDict()
        self._weight = 0
        self._lock = threading.Lock()

    def get(self, key: Hashable) -> Any | None:
        """The cached value, or None. Every caller stores non-None values."""
        with self._lock:
            hit = self._items.get(key)
            if hit is None:
                return None
            self._items.move_to_end(key)
            return hit[0]

    def put(self, key: Hashable, value: Any, weight: int = 1) -> None:
        if self._max_weight is not None and weight > self._max_weight:
            return
        with self._lock:
            old = self._items.pop(key, None)
            if old is not None:
                self._weight -= old[1]
            self._items[key] = (value, weight)
            self._weight += weight
            while self._items and (len(self._items) > self._max_entries
                                   or (self._max_weight is not None and self._weight > self._max_weight)):
                _, (_, w) = self._items.popitem(last=False)
                self._weight -= w

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)
