# Grouping research

Moved from notes.md on 2026-12-03. Current state and open items: [notes.md](../notes.md) §5 B.

## Parked note and the one-feed margin experiment (2026-12-03)

**Parked (my decision, 2026-12-03); we will return to this.** It may need **its own branch for real research**
rather than another single-rule pass. No grouping code changes for now. Added-feed precision stays at 0.906 against
0.95, and several attempts have missed their marks (§5 N items 1–5 and the experiment below).

Where to pick it up:
- **Errors by outlet count** (split on 2026-12-03, after the results were known, so it changes no verdict): on added
  feeds, stories from one outlet score 0.69 (95% interval 0.57–0.80; only 17 judged stories), stories from two or
  more 0.945 (0.92–0.96), all 0.906. One-outlet stories are about a tenth of the judged articles in the sample and
  carry over 40% of its errors. They get no compared facts or summary, though they still show in the list.
- **Decide first:** whether the 0.95 mark covers every story or only those with two or more outlets. Fix it before
  the next experiment.
- **Fresh data:** the labelled sets have been looked at repeatedly, so a new attempt needs new articles. Keep the
  inbox collecting, and mind the lock in §3.
- **Still wrong** after the experiment: the five-article Gemini mix, 432/1986/2094/2095, the Nest pair with 1683, and
  the Chicago/Miami join (706/6074). Live-blog digests and related pieces joined to big stories are also open below.
  The Razr trio is already grouped by itself.

**2026-12-03 precision experiment, marks fixed before measurement.** On gold-added-apart require precision ≥0.950
and at most 3 grab-bags. On gold-corpus and gold-orig-revised require precision at least the replayed control
and recall loss ≤0.020 (recorded P/R 0.953/0.619 and 0.960/0.808). On gold-test and gold-fresh require precision
at least control, recall loss ≤0.020 and no new grab-bags. Run one candidate comparison on these two at the end.
The fresh labels sample predicted stories, so they can check retention of known story members but cannot establish
population recall. Require zero cross-folder stories and at most 10% higher median time/article on the same input
to `scripts/cluster_time.py`; report peak process RSS. Tune only on added-apart, corpus and orig-revised.
If these checks pass, draw unused pre-cutoff articles with seed 20261203 and label before inspecting predictions.
Hypothesis from the tuning sample: articles from one feed can share a subject, template and writing style across
different events. Test a higher join score only while all previous members come from the incoming feed. Try margins
of 0.025 and 0.050. Prefer the smaller passing margin. If neither passes, report the higher-precision attempt that
preserves the tuning recall floors. This leaves the gap, merge pass and cross-outlet threshold alone.

**Result, 2026-12-03. Both margins failed.** The smaller margin raised added-feed precision by 2.0 points
and removed one grab-bag. It also split correct stories. Removed the experimental rule after the final comparison.
The rule checked the winning story after ranking, on both newly built and previously assigned stories.
A single-feed match needed 0.947 (or 0.972 in the stronger trial). A refusal started a new story.

| Measure | Replayed control | Margin 0.025 | Mark |
|---|---:|---:|---|
| Added-apart precision, 95% story-bootstrap interval | 0.906 (0.876–0.934) | 0.926 (0.895–0.954) | Failed 0.950 |
| Added-apart grab-bags | 3 | 2 | Passed |
| Corpus precision / recall | 0.953 / 0.619 | 0.964 / 0.611 | Passed |
| Orig-revised precision / recall | 0.960 / 0.808 | 0.972 / 0.791 | Passed |
| Test precision / recall / grab-bags | 0.969 / 0.660 / 0 | 0.969 / 0.660 / 0 | Passed |
| Fresh precision / recall within labels / visible grab-bags | 0.944 / 0.975 / 0 | 0.940 / 0.937 / 0 | Precision fell, labelled recall fell 3.8 points |
| Stories crossing folders, all five full replays | 0 | 0 | Passed |

- **Controls.** Grouped disposable database copies in publication order. Verified the first-seen lock before using
  article text. Used the per-folder gold scorer on the full corpus (676), the specified orig-revised articles (434)
  and the specified test articles (349), with cleaned text and regenerated CPU vectors. Replayed all 3,301 articles
  in the added snapshot, the population that reproduces the saved sample. Using stored vectors alone misses 46
  articles and two small stories. Filling the missing vectors reproduced every sampled membership and both stratum
  sizes. Regenerating every vector reproduced all 3,301 control assignments too.
- **Changed-grouping precision.** Scored every candidate story of 4+ (48) and every changed small story (4) directly.
  Of the 180 small stories with exactly the same members as before, 49 were in the original random sample. Estimated
  their contribution from those 49, weighting by the full stratum's article count and its sampled judged fraction.
  Combined the precision sums and judged counts across strata, respecting unsure and umbrella labels. This estimator
  gives exactly 0.906216 on the control. Resampled the surviving small sample by story 10,000 times with seed
  20261201 for the candidate interval. This interval describes sampling uncertainty in that stratum after tuning.
  Two previously unlabelled articles in a changed story needed review. Shuffled the relevant articles with 18 other
  same-folder articles (seed 64273), then labelled the pool before inspecting the prediction. 375 and 1907 cover the
  Bambu Lab P3C launch and review. Counting the two at either extreme gave 0.924–0.926 before review. Existing
  gold files were preserved. Scoring only the original labelled members would have given 0.910 → 0.932.
- **Stronger trial.** Margin 0.050 gave estimated added precision 0.931–0.945 across unknown verdicts (10 articles
  in 5 stories), two confirmed grab-bags, corpus 0.971 / 0.603 and orig-revised 0.971 / 0.779. The 2.9-point
  orig-revised recall loss also failed. Only 0.025 advanced to the held-out comparison.
- **Examples at 0.025.** The 9to5Mac mix (16 members including one unsure) stopped qualifying as a grab-bag.
  Apple Mail 1452 separated from Messages 1469. Gemini custom voice 1709 separated from sticker packs 1710.
  The five-article Gemini mix and 432/1986/2094/2095 persisted. The Razr trio was already together by itself in
  this control. The Nest pair still included 1683. Among the original added labels, 94 wrong pairs separated,
  one wrong pair appeared (Walmart dropping Apple Pay 1455 with new Apple Pay features 1480), and 17 correct pairs
  separated, including state-election coverage 1398/1401/1405. Corpus lost the COP31 outcome and its analysis
  (53/60). Fresh lost the Beaver supermoon coverage (3359/3361). The stored Chicago/Miami join (706/6074) was
  between two feeds. Its historical 0.9285 score still clears this rule's 0.922 cross-feed bar.
- **Held-out scope.** The recorded fresh 0.944 is precision among labelled members after folder-separated replay on
  the 3,977 articles with stored vectors, restricting scores to the 109 drawn IDs (3 unsure). Scoring the saved
  combined-folder draw itself gives 0.927. Of the candidate groups touching a fresh label, 28 contained 235 extra
  unlabelled articles. Full fresh precision, population recall and hidden grab-bags remain unknown. The added sample
  measures precision only. None of these data establishes performance on unused articles. The failed marks ended
  the experiment before the conditional unused-article draw.
- **Cost.** Ran `scripts/cluster_time.py --n 100 1000 5000 --rounds 3` on a copy of the Dec 1 pre-summary backup
  (16,687 articles, latest first-seen 02:14 UTC Dec 2). Both processes used cores 12–17 on the development host and
  one BLAS thread. The newest 5,000 input IDs were identical. Median ms/article at 100, 1,000 and 5,000 respectively
  were 5.03 → 5.24 (+4.2%), 1.136 → 1.161 (+2.2%), and 2.178 → 2.245 (+3.1%). All within 10%.
  Peak grouping process RSS was 410 MiB for each. Target i5 timing remains unmeasured.
- **Final checks after removing the rule.** `uv run pytest -q -p no:cacheprovider` gave 875 passed,
  11 deselected and the expected Pipeline screenshot failure (4.49% of pixels). `uv run ruff check gz tests scripts`
  passed. The five grouping database hashes matched §3.

## Merge pass and calibrated join score

**Item 3.** **Logged merge/reconcile pass**: **built and tested 2026-12-01; failed its mark; nothing applied.** `cluster.merge_candidates/apply_merge/undo_merge`, `scripts/merge_stories.py` (report on a copy, apply ticked items, undo). Chosen on the tuning labels only (bar 0.95, 168 h, a name in at most 3 stories): gold-corpus recall 0.619 → 0.675, precision 0.953 → 0.950; gold-orig-revised recall 0.808 → 0.833, precision 0.960 → 0.961. **Held out (gold-test, once): recall 0.660 → 0.680 (+2.0; needed +8), precision 0.969 → 0.970**, no grab-bags, none across folders. Lower bars put tuning precision below 0.95; scoring merged pieces again (agglomeration) fell to 0.885. Most fragments score 0.90–0.93 to their main story, below even the join bar: low similarity, not the time gate. Live report (`data/review/merge-candidates-2026-12-01.md`): 293 proposals; a random 40 judged 25 right (62%). **Me**: tick items to apply, or drop it

**Item 5.** **Calibrated join score** (item 1: the score alone does not separate refused pairs; needs new features and more labels): centroid cosine, max member cosine, TF-IDF, entity and rare-entity overlap, gap, story size, headline cosine. Tiny logistic regression, CPU-only. The hard 36 h gate is the dominant refusal reason; entity overlap is only a gate today. Beat the current rule on `gold-test`/`gold-fresh` by F1, precision ≥0.95; cross-validate by story. **Tested 2026-12-02; failed; not adopted.** `scripts/cluster_join_eval.py` (stored vectors, frozen copies; the app's matcher is the control). Threshold −0.5 chosen by story-grouped cross-validation on `orig-revised` + `added` (tuning P 0.951, R 0.925). Held out, once: gold-test precision 0.981 → 1.000, recall 0.671 → 0.752; but on the sampled sets precision fell: **fresh 0.944 → 0.659**, added-feeds (folders apart) **0.910 → 0.652**, grab-bags +1 each.
