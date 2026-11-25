"""The sampled precision check: large stories count exactly, sampled small ones stand for the rest."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from cluster_sample import draw, estimate  # noqa: E402


def test_sample_is_fixed_and_precision_is_weighted():
    predicted = {"big": [1, 2, 3, 4], "a": [5, 6], "b": [7, 8], "c": [9, 10], "one": [11]}
    s = draw(predicted, seed=1, n=2)
    assert list(s["big"]) == ["big"] and len(s["sample"]) == 2 and s == draw(predicted, seed=1, n=2)
    assert s["small_stories"] == 3 and s["small_articles"] == 6 and "one" not in s["sample"]
    # the large story is right; both sampled pairs are wrong (each article scores 0.5, counting itself)
    r = estimate(s, {"stories": {"x": [1, 2, 3, 4]}, "umbrellas": {}, "roundups": [], "unsure": []}, boots=50)
    assert r["big_precision"] == 1.0 and r["small_precision"] == 0.5 and r["grab_bags"] == []
    assert r["precision"] == (4 + 0.5 * 6) / 10  # the 6 small articles weigh more than the 4 judged
    # a large story with no majority is a grab-bag
    r = estimate(s, {"stories": {}, "umbrellas": {}, "roundups": [], "unsure": []}, boots=50)
    assert r["grab_bags"] == [[1, 2, 3, 4]]
