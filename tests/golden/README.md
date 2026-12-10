# Golden test data

Frozen inputs, labels and reference outputs that tests and scripts read, and the review sheets written from them.
Changing a file here changes a baseline, so note the reason in the commit message.

Paths are kept where they are: scripts write their sheets to these paths, and code comments cite them.

## Baselines and reference data (read by tests)

| File | What it is | Read by |
|---|---|---|
| `cluster_baseline.json` | Grouping scores the tests must keep | `scripts/eval_cluster.py`, `tests/integration/test_cluster_eval.py` |
| `embed_reference.json` | Token ids and vectors from the official e5 model, for checking the converted embed file (`scripts/convert_embed.py --reference`) | `scripts/convert_embed.py`, `tests/integration/test_llm_live.py` |
| `screens_live/*.png` | Screenshots of the current UI (9 screens), shown in the top-level README. Re-shoot them after a visual change; no test compares them | `README.md` |

## Labelled inputs (passed to scripts)

| File | What it is | Used by |
|---|---|---|
| `cluster/gold-*.json` | Hand or agent labels of which articles make one story, for each corpus: `corpus`, `orig`, `orig-revised` (the one to use), `test`, `added`, `fresh`, plus `orig-agent` and `added-lenient` variants | `scripts/cluster_gold.py <file>` |
| `cluster/sample-*.json` | Sampled article ids for grouping precision (`scripts/cluster_sample.py`) | `scripts/cluster_sample.py` |
| `coverage/gold.json` | 32-article must-have labels (117 items; 14 articles added 2026-12-01, unreviewed) | `scripts/coverage.py` |
| `diff/gold.json` | Hand labels for 10 stories (link status and scoring) | `scripts/diff_eval.py`, `scripts/coverage.py` |
| `diff/stories*.json` | Stories for the link tests: `stories.json` (10, the rules' development set), `stories-unseen.json` (10), `stories-fresh.json` (61), `stories-holdout.json` (78) | `scripts/diff_probe.py`, `scripts/diff_eval.py` |
| `diff/rows-v4-s*.json` | Saved link rows per seed, for `scripts/diff_probe.py --rows` | `scripts/diff_probe.py` |

## Review sheets (`reviews/`)

Written by scripts or by hand, for a person to read. The `*-REVIEW.md` sheets are generated: regenerate, don't edit. The `*-METHOD.md` and `*-CHECK.md` files are written by hand.

| Sheet | Written by | Shows |
|---|---|---|
| `reviews/diff-FRESH-REVIEW.md` | the fresh-article test (`diff-FRESH-METHOD.md`) | 61 stories, 693 links judged blind. Cited by `gz/pipeline/related.py` |
| `reviews/coverage-REVIEW.md` | `scripts/coverage.py --review` | Labelled set with how often runs covered each item. Gitignored (depends on local runs) |

| Method and hand check | What it is |
|---|---|
| `reviews/diff-FRESH-METHOD.md` | How the fresh-article link test was run and judged |
| `reviews/diff-HOLDOUT-METHOD.md` | How the holdout test was run and judged (the three removal rules) |

## Local only (gitignored, not in git)

- `bench/`: benchmark run summaries. Regenerate with `scripts/bench.py`.
- `screens_current/`: screenshots from the latest test run, for inspection.
- `reviews/coverage-REVIEW.md`: see above.

## Removed

Record-only files that no script or test reads, dropped 2026-12-06. Their history is in git:
`status/labels.json` (the failed v10 status labels), `reviews/diff-LINKS-REVIEW.md`, `reviews/diff-ONE-OUTLET-REVIEW.md`
and `reviews/cluster-refused-joins-REVIEW.md`.

Dropped 2026-12-06 to cut the repo's size, as the sheets are regenerable or kept elsewhere: the `cluster-gold-*-REVIEW.md`
sheets (regenerate with `scripts/cluster_gold.py`), `reviews/diff-REVIEW.md` (`scripts/diff_eval.py --review`),
`reviews/diff-HOLDOUT-REVIEW.md` and `reviews/diff-CLAIMS-CHECK.md`, which held article excerpts and reader comments.
The `*-METHOD.md` files and `reviews/diff-FRESH-REVIEW.md` (cited by `gz/pipeline/related.py`) stay.

The `diff/rows-9b-*.json` files moved to the archive drive (`golden-rows-9b/`, with checksums). The six screenshots
that `docs/img/` held were identical to `screens_live/`, so the README now points there.

