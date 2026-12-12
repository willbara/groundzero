"""The grouping scorer counts what it says it counts, and the labels are well formed."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("cluster_gold", ROOT / "scripts" / "cluster_gold.py")
cg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cg)

LABELS = {"unsure": [9], "stories": {"iowa": [1, 2, 3], "war_a": [4], "war_b": [5]}, "umbrellas": {"war": ["war_a", "war_b"]}}
IDS = list(range(1, 10))


def score(**clusters):
    predicted = {i: name for name, members in clusters.items() for i in members}
    predicted.update({i: f"solo{i}" for i in IDS if i not in predicted})
    return cg.score(cg.Gold(LABELS, IDS), predicted)


def test_perfect_grouping_scores_one_and_singletons_are_not_rewarded():
    s = score(x=[1, 2, 3])
    assert (s["precision"], s["recall"], s["grab_bags"]) == (1.0, 1.0, [])
    s = score()  # nothing grouped: nothing to be precise about; each article of the one true story has a third of it
    assert s["precision"] == 0.0 and s["recall"] == pytest.approx(1 / 3)  # one-article stories don't count


def test_a_stray_costs_precision_and_a_split_costs_recall():
    s = score(x=[1, 2, 6])
    assert s["precision"] == pytest.approx((2 / 3 + 2 / 3 + 1 / 3) / 3)
    assert s["recall"] == pytest.approx((2 / 3 + 2 / 3 + 1 / 3) / 3)


def test_umbrella_pairs_count_neither_way_and_unsure_articles_are_ignored():
    s = score(x=[4, 5, 9])
    assert s["precision"] == 1.0 and s["pair_precision"] == 1.0
    s = score(x=[1, 2, 6, 7, 8])
    assert s["grab_bags"] == [[1, 2, 6, 7, 8]]


@pytest.mark.parametrize("name", ["gold-corpus", "gold-test"])
def test_grouping_labels_are_well_formed(name):
    g = json.loads((ROOT / "tests" / "golden" / "cluster" / f"{name}.json").read_text())
    listed = [i for v in g["stories"].values() for i in v] + g["roundups"] + g["unsure"]
    assert len(listed) == len(set(listed)), "an article is labelled twice"
    assert {int(i) for i in g["title_hashes"]} == set(listed)
    assert {k for ks in g["umbrellas"].values() for k in ks} <= set(g["stories"])
    if "articles" in g:
        assert set(listed) <= set(g["articles"])


def test_each_folders_part_of_a_story_can_count_as_its_own_story():
    folders = {i: "tech" if i == 3 else "news" for i in IDS}  # "iowa" has two news articles and one tech
    gold = cg.Gold(LABELS, IDS, folders)
    apart = {i: "x" if i in (1, 2) else f"solo{i}" for i in IDS}
    s = cg.score(gold, apart)
    assert (s["precision"], s["recall"]) == (1.0, 1.0)  # the lone tech part is not a story to be found
    s = cg.score(gold, {**apart, 3: "x"})
    assert s["precision"] == pytest.approx((2 / 3 + 2 / 3 + 1 / 3) / 3)  # joining across folders is now wrong
    assert cg.score(cg.Gold(LABELS, IDS), apart)["recall"] == pytest.approx((2 / 3 + 2 / 3 + 1 / 3) / 3)
    # an umbrella stays an umbrella within a folder, not across folders
    assert cg.Gold(LABELS, IDS, {i: "news" for i in IDS}).relation(4, 5) is None
    assert cg.Gold(LABELS, IDS, {i: "tech" if i == 5 else "news" for i in IDS}).relation(4, 5) == 0


@pytest.mark.parametrize("name", ["gold-added", "gold-added-lenient", "gold-fresh"])
def test_sampled_labels_are_not_scored_for_recall(name, monkeypatch):
    path = ROOT / "tests" / "golden" / "cluster" / f"{name}.json"
    monkeypatch.setattr("sys.argv", ["cluster_gold.py", str(path), "--old"])
    with pytest.raises(SystemExit, match="cluster_sample.py score"):
        cg.main()
