"""Page-build caches must be keyed by content, never by Python's salted 64-bit hash().

A collision in `hash(a.text)` would hand one story's copy verdict or support-check verdict to
another story. These tests make reintroducing `hash()` in a key fail loudly.
"""
from __future__ import annotations

import builtins
import hashlib
from dataclasses import dataclass

import pytest

import gz.pipeline.digest as digest
import gz.pipeline.tally as tally
from gz.pipeline.cache import BoundedCache, content_key


@dataclass(frozen=True)
class A:
    id: int
    feed: str
    title: str
    text: str
    at: int


def _articles(text: str = "Body A") -> list[A]:
    return [A(1, "paper", "Title A", text, 1), A(2, "wire", "Title B", "Body B", 2)]


def _no_hash(_: object) -> int:
    raise AssertionError("salted hash() was used for a cache key")


@pytest.fixture(autouse=True)
def fresh_caches(monkeypatch):
    monkeypatch.setattr(tally, "_SOURCES", BoundedCache(max_entries=2048))
    monkeypatch.setattr(digest, "_FACTS_CACHE", BoundedCache(max_entries=512))


def test_content_key_is_stable_and_length_prefixed():
    # The same bytes in another process, with another hash seed, give the same key.
    assert content_key("hello", "world") == hashlib.sha256(b"5:hello5:world").hexdigest()
    assert content_key("é", "x") == hashlib.sha256("2:é1:x".encode()).hexdigest()
    # Different field boundaries must not be able to collide.
    assert content_key("ab", "c") != content_key("a", "bc")
    assert content_key("a", "") != content_key("", "a")


def test_sources_of_never_calls_salted_hash(monkeypatch):
    arts = _articles()
    calls: list[int] = []
    real = tally._sources_of

    def spy(order, feed_type):
        calls.append(1)
        return real(order, feed_type)

    monkeypatch.setattr(tally, "_sources_of", spy)
    with monkeypatch.context() as m:
        m.setattr(builtins, "hash", _no_hash)
        first = tally.sources_of(arts, {})
        second = tally.sources_of(arts, {})
    assert first == second
    assert len(calls) == 1  # the second load reused the cached verdict


def test_sources_of_misses_when_an_article_is_revised(monkeypatch):
    calls: list[int] = []
    real = tally._sources_of

    def spy(order, feed_type):
        calls.append(1)
        return real(order, feed_type)

    monkeypatch.setattr(tally, "_sources_of", spy)
    tally.sources_of(_articles(), {})
    tally.sources_of(_articles("Body A, revised"), {})
    tally.sources_of(_articles(), {})  # back to the original text: the old entry is still there
    assert len(calls) == 2


def test_checked_facts_never_calls_salted_hash(monkeypatch):
    facts = {"shared": [], "unique": [], "claims": []}
    calls: list[int] = []
    real = digest.support_check

    def spy(f, arts):
        calls.append(1)
        return real(f, arts)

    monkeypatch.setattr(digest, "support_check", spy)
    with monkeypatch.context() as m:
        m.setattr(builtins, "hash", _no_hash)
        first = digest._checked_facts(dict(facts), _articles(), "normalized", False)
        second = digest._checked_facts(dict(facts), _articles(), "normalized", False)
    assert first == second
    assert len(calls) == 1


def test_checked_facts_misses_on_text_gate_or_checked_change(monkeypatch):
    facts = {"shared": [], "unique": [], "claims": []}
    calls: list[int] = []
    real = digest.support_check

    def spy(f, arts):
        calls.append(1)
        return real(f, arts)

    monkeypatch.setattr(digest, "support_check", spy)
    digest._checked_facts(dict(facts), _articles(), "normalized", False)
    digest._checked_facts(dict(facts), _articles(), "normalized", False)  # hit
    digest._checked_facts(dict(facts), _articles("Body A, revised"), "normalized", False)
    digest._checked_facts(dict(facts), _articles(), "strict", False)
    digest._checked_facts(dict(facts), _articles(), "normalized", True)
    assert len(calls) == 4


def test_checked_facts_tracks_feed_and_preserves_field_order():
    facts = {"shared": [], "unique": [], "claims": [], "meta": {"first": 1, "second": 2}}
    arts = _articles()
    digest._checked_facts(facts, arts, "normalized", False)
    arts[0] = A(1, "different", "Title A", "Body A", 1)
    digest._checked_facts(facts, arts, "normalized", False)
    assert len(digest._FACTS_CACHE) == 2
    facts["meta"] = {"second": 2, "first": 1}
    result = digest._checked_facts(facts, arts, "normalized", False)
    assert list(result["meta"]) == ["second", "first"]
