# Grouping research

Status: **parked** (2026-12-03). Code: `gz/pipeline/cluster.py`. Open items: [notes.md](../notes.md) §5 B and N.
Earlier runs and full tables are in git history (`git log -- docs/GROUPING.md`).

## Where it stands

Added-feed precision is 0.906, against a mark of 0.950. Every attempt to raise it has missed its mark:

| Attempt | Date | Result |
|---|---|---|
| Single-feed join margin 0.025 | 2026-12-03 | Added precision 0.906 → 0.926 (still below 0.950). Corpus and orig-revised precision rose, but their recall fell 0.8 and 1.7 points, and labelled recall on fresh fell 3.8 points. Split correct stories. **Removed.** |
| Single-feed join margin 0.050 | 2026-12-03 | Estimated added precision 0.931–0.945; orig-revised recall fell 2.9 points. Not advanced. |
| Logged merge / reconcile pass (`scripts/merge_stories.py`) | 2026-12-01 | Held-out recall 0.660 → 0.680 (needed +8 points). Nothing applied. |
| Calibrated join score, logistic regression (`scripts/cluster_join_eval.py`) | 2026-12-02 | Held-out gold-test precision rose to 1.000, but fresh fell 0.944 → 0.659 and added-feeds 0.910 → 0.652. Not adopted. |

Nothing from these attempts is in the code. The one-feed margin rule was built, tested and removed.

## What the errors look like

- **By outlet count** (split on 2026-12-03, after the results were known): on added feeds, stories from one outlet score
  0.69 precision (only 17 judged stories); stories from two or more outlets score 0.945. One-outlet stories carry over
  40% of the errors in the sample. They get no compared facts or summary, though they still show in the list.
- **Still wrong after the experiments:** the five-article Gemini mix, 432/1986/2094/2095, the Nest pair with 1683, and
  the Chicago/Miami join (706/6074). Live-blog digests and related pieces joined to big stories are also open.

## Where to pick it up

1. **Decide first** whether the 0.95 mark covers every story or only those with two or more outlets.
2. **Use new articles.** The labelled sets have been looked at repeatedly; any new attempt needs articles no earlier
   test used. Keep the inbox collecting, and respect the first-seen lock in [notes.md](../notes.md) §3.
3. **Freeze the marks before measuring.** The 2026-12-03 marks were: precision ≥ 0.950 on added-apart, no more than
   3 grab-bags; precision at least the replayed control and recall loss ≤ 0.020 on corpus and orig-revised; zero
   cross-folder stories; at most 10% higher median time per article.

## Measurement notes

- **Controls.** Replayed disposable database copies in publication order, using the per-folder gold scorer on the full
  corpus (676 articles), orig-revised (434) and test (349). Replaying all 3,301 articles in the added snapshot reproduces
  the saved sample; stored vectors alone miss 46 articles, so missing vectors were filled first.
- **Precision is not population recall.** The fresh labels sample predicted stories, so they can check retention of
  known members but cannot establish recall. Full fresh precision, population recall and hidden grab-bags remain
  unknown.
- **Cost.** Grouping time on 16,687 articles rose 2–4% per article (median, 100 / 1,000 / 5,000 inputs) with the margin
  rule, within the 10% limit. Peak grouping RSS was 410 MiB. Target i5 timing is not measured.
- **Tests.** Full suite after the rule was removed: 875 passed, 11 deselected, plus one known screenshot failure (4.49% of
  pixels). Ruff passed.

## Data

The replay outputs, review sheets and experiment databases were pruned from the repo on 2026-12-06. They are in the
Seagate archive at `archive/data-2026-12-06/`, with the manifest. The gold files the tests use are still in
`tests/golden/cluster/`.
