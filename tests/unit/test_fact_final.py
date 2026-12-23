"""Which stories the final fact-group test counts as already used."""
from __future__ import annotations

import importlib.util
import sqlite3
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location("fact_final", Path(__file__).resolve().parents[2] / "scripts" / "fact_final.py")
fact_final = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fact_final)


def _db(path: Path, url: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE articles(url TEXT)")
    c.execute("INSERT INTO articles VALUES(?)", (url,))
    c.commit()
    c.close()


@pytest.fixture
def root(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / "data").mkdir(parents=True)
    monkeypatch.setattr(fact_final, "ROOT", repo)
    return repo


def test_archived_files_count_as_used_and_whole_inboxes_do_not(root, tmp_path):
    archive = tmp_path / "Backups" / "old-data"
    _db(root / "data" / "corpus.db", "https://x.test/corpus")
    _db(archive / "eval" / "window.db", "https://x.test/archived")
    for whole in (root / "data" / "gz.db", root / "data" / "backups" / "copy.db", archive / "inbox-copy.db",
                  archive / "backups" / "old.db"):
        _db(whole, "https://x.test/only-collected")
    (root / "data" / "notes.md").write_text("judged s11")
    (archive / "verdicts.json").write_text('{"s22:abc": "right"}')
    (root / "data" / "used-archives.txt").write_text(f"# moved out\n\n{archive}\n")
    ids, urls = fact_final.used_in_development()
    assert ids == {"s11", "s22"}
    assert urls == {"https://x.test/corpus", "https://x.test/archived"}


def test_an_inbox_copy_under_another_name_is_left_out_when_listed(root, tmp_path):
    _db(root / "data" / "trial" / "corpus.db", "https://x.test/only-collected")
    _db(root / "data" / "corpus.db", "https://x.test/corpus")
    (root / "data" / "used-archives.txt").write_text("not-used: data/trial/corpus.db\n")
    assert fact_final.used_in_development() == (set(), {"https://x.test/corpus"})
    (root / "data" / "used-archives.txt").write_text("not-used: data/gone.db\n")
    with pytest.raises(SystemExit, match="gone.db"):
        fact_final.used_in_development()


def test_an_article_named_in_a_text_file_is_used_and_a_story_waiting_in_a_pool_is_not(root):
    (root / "data" / "used-archives.txt").write_text("")
    (root / "data" / "train.jsonl").write_text('{"url": "https://x.test/trained", "text": "…"}\n')
    (root / "data" / "pool.json").write_text('{"final": ["s77"]}')
    assert fact_final.used_in_development() == (set(), {"https://x.test/trained"})


def test_the_first_stories_drawn_are_not_all_the_smallest(root, monkeypatch):
    monkeypatch.setattr(fact_final, "used_in_development", lambda: (set(), set()))
    outlets = {f"s{i}": 3 + i % 4 for i in range(80)}
    monkeypatch.setattr(fact_final, "eligible", lambda *_: list(outlets.items()))
    (db := root / "data" / "copy.db").write_bytes(b"x")
    pool = fact_final.make_pool(None, db)
    assert sorted(pool["dev"] + pool["final"]) == sorted(outlets)
    for half in ("dev", "final"):
        assert {outlets[s] for s in pool[half][:20]} == {3, 4, 5, 6}


def test_it_stops_when_an_archive_or_the_list_is_missing(root, tmp_path):
    with pytest.raises(SystemExit, match="used-archives.txt is missing"):
        fact_final.used_in_development()
    (root / "data" / "used-archives.txt").write_text(f"{tmp_path / 'not-mounted'}\n")
    with pytest.raises(SystemExit, match="not-mounted"):
        fact_final.used_in_development()
    (root / "data" / "used-archives.txt").write_text("")  # nothing archived
    assert fact_final.used_in_development() == (set(), set())
