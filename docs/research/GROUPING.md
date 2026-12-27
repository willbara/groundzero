# Grouping research

## How stories are grouped

Both methods keep stories within a folder and use the configured time window. Articles already assigned to a
story keep their assignment during a run.

- **Main embedding model** (`gz/pipeline/cluster.py`). This is the default. The similarity threshold and the
  optional name and time check govern joins.
- **Optional grouping model** (`gz/pipeline/pairs.py`). With [grouping configured](../CONFIG.md), the app
  selects up to 40 nearest articles from eligible stories. It compares up to six articles per story and averages
  the three best pair scores, or all scores if fewer are available. The model supplies its own cutoff. If loading
  the model or obtaining its embeddings fails, the run logs a warning and falls back to the main model.

With developer tools on, **Why is this grouped?** shows the method, score and cutoff recorded for each join.
The optional model's score and cutoff are both displayed on a 0–1 scale. Compare a score only with the cutoff
for that join. If a story merge moved the article, the inspector shows the score for the two stories.
Moving a feed to another folder can split a story without scoring it again. Older records lack this
information, so the page leaves their rule unknown.

Filtering by time before the 40-article limit fixed a case where expired stories hid an eligible match.
Replaying the same 1,459 labelled articles on either side of this change gave identical precision and recall
on each of the three sets below. The sets have been used during development. A fresh evaluation needs new
articles and a cutoff fixed before looking at the results.

## Earlier experiments with the main embedding model

The following results cover the work through 2026-12-14. Earlier runs and full tables are in Git history
(`git log -- docs/research/GROUPING.md`).

Added-feed precision was 0.906 against a target of 0.950. The following attempts missed their marks.

| Attempt | Date | Result |
|---|---|---|
| Single-feed join margin 0.025 | 2026-12-03 | Added precision 0.906 → 0.926 (still below 0.950). Corpus and orig-revised precision rose, but their recall fell 0.8 and 1.7 points, and labelled recall on fresh fell 3.8 points. Split correct stories. **Removed.** |
| Single-feed join margin 0.050 | 2026-12-03 | Estimated added precision 0.931–0.945; orig-revised recall fell 2.9 points. Not advanced. |
| Logged merge / reconcile pass (`scripts/merge_stories.py`) | 2026-12-01 | Held-out recall 0.660 → 0.680 (needed +8 points). Nothing applied. |
| Calibrated join score, logistic regression (`scripts/cluster_join_eval.py`) | 2026-12-02 | Held-out gold-test precision rose to 1.000, but fresh fell 0.944 → 0.659 and added-feeds 0.910 → 0.652. Not adopted. |
| Second chance for near misses: one article from another feed sharing distinctive words, or two other feeds sharing several names | 2026-12-14 | Held-out recall 0.660 → 0.708 (needed 0.740). Precision stayed at or above 0.956 on all three labelled sets, but on fresh articles 52 of 100 sampled new joins were wrong (mark: at most 10). One group grew from 2 articles to 45. Not adopted. |

Nothing from these attempts is in the code. The one-feed margin rule was built, tested and removed.

## What the errors look like

- **By outlet count** (split on 2026-12-03, after the results were known): on added feeds, stories from one outlet score
  0.69 precision (only 17 judged stories); stories from two or more outlets score 0.945. One-outlet stories carry over
  40% of the errors in the sample. They get no compared facts or summary, though they still show in the list.
- **Still wrong after the experiments:** the five-article Gemini mix, 432/1986/2094/2095, the Nest pair with 1683, and
  the Chicago/Miami join (706/6074). Live-blog digests and related pieces joined to big stories are also open.

## Why stories split (2026-12-14)

Recall points lost on the two development sets, by the first check that kept the pieces apart:

| Cause | corpus | orig-revised |
|---|---|---|
| Score below the threshold | 24.5 | 13.8 |
| Outside the 72-hour window | 5.4 | 1.0 |
| 36-hour gap | 4.0 | 0 |
| Order of arrival, or a better match elsewhere | 3.4 | 4.0 |
| No shared name in the headlines | 1.1 | 0.7 |
| Page that stands alone | 0.8 | 0.6 |
| **Total** | **39.1** | **20.2** |

With ideal choices among today's signals, recall at 0.950 precision could reach about 0.80 (corpus) and 0.92
(orig-revised). That estimate uses the labels to make the choices, so it is an upper guide, not a forecast.

**The labelled sets did not show the failure.** The rule passed every precision mark on them and was wrong about half
the time on 5,466 fresh articles: 157 extra joins put 4,264 new pairs of articles together, because one wrong join
brings in more. Any new joining rule needs a blind check of fresh joins as well as the labelled scores.

**Today's grouping on the same fresh articles:** 12 of 50 sampled pairs were wrong. The largest news groups looked
right. Two of the clearest bad groups were evergreen lists and shopping guides that the standalone rules miss.

## Keeping lists, shopping pages and digests apart (2026-12-14): not adopted

Pages about no single story sometimes group with each other. Two rounds of extra `stands_alone` rules missed the mark of
70% caught. Catches are pages that today's code groups and the rules leave alone.

| Round | Rules | Caught on held-out articles | New matches that were right |
|---|---|---|---|
| 1 (3,865 articles) | Titles only, all kinds together | 10 of 25 (40%) | 52 of 53 |
| 2 (5,296 articles) | Lists and viewing picks | 14 of 23 (61%) | 94 of 94 |
| 2 | Shopping guides and price posts, with the article's opening | 32 of 64 (50%) | 71 of 73 |
| 2 | Recurring digests | 5 of 23 (22%) | 5 of 5 |

- **A second reviewer's blind labels agree on round 2:** 15 of 25, 31 of 56 and 5 of 9. What counts as a digest is the main disagreement.
- **Side effects in round 2.** Reports left without their group: 1 for lists, 3 for shopping, 2 for digests (mark: at most 1).
  Removing pages can also cause a new join: one viewing roundup moved into a story about a show it named.
- **The gain is small.** Of 3,349 grouped pairs, the list rules removed 10, shopping 76 and digests 5.
- **Weak signals.** Affiliate notices, sale words in the URL and prices in the opening also appear on ordinary news.
- **The held-out articles share a holiday week with the development ones**, so they say little about the rest of the year.

**Fixed along the way** (`cba6b3c`): guide pages ("How to watch…") stood alone on arrival, but later runs could add articles to
them. Arrival, saved stories and merging now use the same check.

## Where to pick it up

1. **Decide first** whether the 0.95 mark covers every story or only those with two or more outlets.
2. **Use new articles.** The labelled sets have been looked at repeatedly; any new attempt needs articles no earlier
   test used. Keep the inbox collecting, and respect the first-seen lock.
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

The replay outputs, review sheets and experiment databases were pruned from the repo on 2026-12-06. The gold files the tests use are still in
`tests/golden/cluster/`.
