"""The page-build caches: bounded by entries and by weight, and safe when request threads share them."""
import threading

from gz.pipeline.cache import BoundedCache


def test_entry_limit_evicts_least_recently_used():
    c = BoundedCache(max_entries=2)
    c.put("a", 1)
    c.put("b", 2)
    assert c.get("a") == 1  # "a" is now the most recent
    c.put("c", 3)
    assert c.get("b") is None
    assert c.get("a") == 1 and c.get("c") == 3
    assert len(c) == 2


def test_weight_limit_evicts_until_under_budget():
    c = BoundedCache(max_entries=100, max_weight=10)
    c.put("a", "x", weight=4)
    c.put("b", "y", weight=4)
    c.put("c", "z", weight=4)  # total 12: "a" goes
    assert c.get("a") is None
    assert c.get("b") == "y" and c.get("c") == "z"


def test_value_heavier_than_budget_is_not_kept():
    c = BoundedCache(max_entries=10, max_weight=10)
    c.put("big", "x", weight=11)
    assert c.get("big") is None
    assert len(c) == 0


def test_replacing_a_key_keeps_the_weight_right():
    c = BoundedCache(max_entries=10, max_weight=10)
    c.put("a", 1, weight=6)
    c.put("a", 2, weight=6)  # replaces, does not add: total stays 6
    c.put("b", 3, weight=4)  # 10 fits exactly
    assert c.get("a") == 2 and c.get("b") == 3


def test_concurrent_use_does_not_raise():
    c = BoundedCache(max_entries=50)
    errors: list[BaseException] = []

    def work(seed: int) -> None:
        try:
            for i in range(3000):
                k = (seed * 7 + i) % 200
                c.put(k, k)
                c.get((k + 1) % 200)
        except BaseException as e:  # noqa: BLE001 - report any failure from a worker thread
            errors.append(e)

    threads = [threading.Thread(target=work, args=(s,)) for s in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert len(c) <= 50
