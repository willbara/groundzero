# Golden test data

Frozen inputs, labels and reference outputs that tests and scripts read, and the review sheets written from them.
Changing a file here changes a baseline, so note the reason in the commit message.

Paths are kept where they are: scripts write their sheets to these paths, and code comments cite them.

## Baselines and reference data (read by tests)

| File | What it is | Read by |
|---|---|---|
| `cluster_baseline.json` | Grouping scores the tests must keep | `scripts/eval_cluster.py`, `tests/integration/test_cluster_eval.py` |
| `demo_all.json`, `demo_1715.json` | Demo page data (all, and the 17:15 fixture) | `scripts/golden_dump.py`, `tests/unit/test_golden_parity.py`, `tests/integration/test_api_state.py` |
| `embed_reference.json` | Token ids and vectors from the official e5 model, for checking the converted embed file (`scripts/convert_embed.py --reference`) | `scripts/convert_embed.py`, `tests/integration/test_llm_live.py` |
| `screens_live/*.png` | Reference screenshots of the current UI (9 screens) | `tests/integration/test_ui_screens.py` |

## Labelled inputs (passed to scripts)

| File | What it is | Used by |
|---|---|---|
| `cluster/gold-*.json` | Hand or agent labels of which articles make one story, for each corpus: `corpus`, `orig`, `orig-revised` (the one to use), `test`, `added`, `fresh`, plus `orig-agent` and `added-lenient` variants | `scripts/cluster_gold.py <file>` |
| `cluster/sample-*.json` | Sampled article ids for grouping precision (`scripts/cluster_sample.py`) | `scripts/cluster_sample.py` |
| `coverage/gold.json` | 32-article must-have labels (117 items; 14 articles added 2026-12-01, unreviewed) | `scripts/coverage.py` |
| `diff/gold.json` | Hand labels for 10 stories (link status and scoring) | `scripts/diff_eval.py`, `scripts/coverage.py` |
| `diff/stories*.json` | Stories for the link tests: `stories.json` (10, the rules' development set), `stories-unseen.json` (10), `stories-fresh.json` (61), `stories-holdout.json` (78) | `scripts/diff_probe.py`, `scripts/diff_eval.py` |
| `diff/rows-v4-s*.json` | Saved link rows per seed, for `scripts/diff_probe.py --rows` | `scripts/diff_probe.py` |
| `status/labels.json` | Labels for task 4 (v10 status and actor fields; failed, not adopted) | Not read by any script now; kept as the record |

## Review sheets (`reviews/`)

Written by scripts or by hand, for a person to read. The `*-REVIEW.md` sheets are generated: regenerate, don't edit. The `*-METHOD.md` and `*-CHECK.md` files are written by hand.

| Sheet | Written by | Shows |
|---|---|---|
| `reviews/cluster-gold-{orig-revised,corpus,added,fresh,test}-REVIEW.md` | `scripts/cluster_gold.py` | Each labelled story with its headline, for checking by eye |
| `reviews/cluster-refused-joins-REVIEW.md` | earlier run of the refused-joins sample | Blind sample of joins the grouping refused, with the pass mark |
| `reviews/diff-REVIEW.md` | `scripts/diff_eval.py --review` | Link review of the saved results |
| `reviews/diff-FRESH-REVIEW.md` | the fresh-article test (`diff-FRESH-METHOD.md`) | 61 stories, 693 links judged blind. Cited by `gz/pipeline/related.py` |
| `reviews/diff-HOLDOUT-REVIEW.md` | the holdout test (`diff-HOLDOUT-METHOD.md`) | 78 unseen stories |
| `reviews/diff-ONE-OUTLET-REVIEW.md`, `reviews/diff-LINKS-REVIEW.md` | No script names them now; written by an earlier run | One-outlet rows; link rows. Kept as the record |
| `reviews/coverage-REVIEW.md` | `scripts/coverage.py --review` | Labelled set with how often runs covered each item. Gitignored (depends on local runs) |

| Method and hand check | What it is |
|---|---|
| `reviews/diff-FRESH-METHOD.md` | How the fresh-article link test was run and judged |
| `reviews/diff-HOLDOUT-METHOD.md` | How the holdout test was run and judged (the three removal rules) |
| `reviews/diff-CLAIMS-CHECK.md` | Hand check of "Attributed" rows with no obvious attribution (53 of 154 claims) |

## Local only (gitignored, not in git)

- `bench/`: benchmark run summaries. Regenerate with `scripts/bench.py`.
- `screens_current/`: screenshots from the latest test run, for inspection.
- `reviews/coverage-REVIEW.md`: see above.

## Removed

- `screens/`: the phase-0 screenshots of the demo. Nothing compared against them after `screens_live/` replaced them. `scripts/golden_dump.py` regenerates them if you need them again.
