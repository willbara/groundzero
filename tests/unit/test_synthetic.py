"""The invented labelled set (tests/golden/synthetic) is consistent, and builds into a database."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SYN = ROOT / "tests" / "golden" / "synthetic"
sys.path.insert(0, str(ROOT / "scripts"))
_spec = importlib.util.spec_from_file_location("build_synthetic", ROOT / "scripts" / "build_synthetic.py")
bs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bs)

from golden_text import fingerprint  # noqa: E402

corpus = json.loads((SYN / "corpus.json").read_text())
gold = json.loads((SYN / "gold-cluster.json").read_text())
titles = {a["id"]: a["title"] for a in corpus["articles"]}


def test_labels_cover_the_invented_articles_once():
    listed = [i for v in gold["stories"].values() for i in v] + gold["roundups"] + gold["unsure"]
    assert len(listed) == len(set(listed)), "an article is labelled twice"
    assert set(listed) <= set(titles) and set(gold["articles"]) == set(titles)
    assert {k for ks in gold["umbrellas"].values() for k in ks} <= set(gold["stories"])
    assert all(len(v) >= 2 for v in gold["stories"].values()), "a one-article story is just an unlisted article"


def test_title_fingerprints_match_the_corpus():
    assert {int(i): h for i, h in gold["title_hashes"].items()} == {i: fingerprint(titles[i]) for i in map(int, gold["title_hashes"])}
    listed = [i for v in gold["stories"].values() for i in v] + gold["roundups"] + gold["unsure"]
    assert {int(i) for i in gold["title_hashes"]} == set(listed)


def test_every_outlet_is_invented_and_in_a_folder():
    folders = {f["id"] for f in corpus["folders"]}
    feeds = {f["id"]: f for f in corpus["feeds"]}
    assert all(f["folder"] in folders for f in feeds.values())
    assert all(a["feed"] in feeds and ".example.test/" in a["url"] for a in corpus["articles"])
    assert len({a["url"] for a in corpus["articles"]}) == len(corpus["articles"])


def test_build_makes_a_database_of_the_articles(tmp_path):
    db = bs.build(tmp_path / "synthetic.db")
    assert db.conn.execute("SELECT count(*) FROM articles").fetchone()[0] == len(corpus["articles"])
    assert db.conn.execute("SELECT count(*) FROM feeds").fetchone()[0] == len(corpus["feeds"])
    assert db.conn.execute("SELECT count(*) FROM stories").fetchone()[0] == 0  # none grouped yet
