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

## Generated review sheets (`*-REVIEW.md`)

These are written by scripts for a person to read. Regenerate, don't edit.

| Sheet | Written by | Shows |
|---|---|---|
| `cluster/gold-{orig-revised,corpus,added,fresh,test}-REVIEW.md` | `scripts/cluster_gold.py` | Each labelled story with its headline, for checking by eye |
| `diff/REVIEW.md` | `scripts/diff_eval.py --review` | Link review of the saved results |
| `diff/FRESH-REVIEW.md` | the fresh-article test (`FRESH-METHOD.md`) | 61 stories, 693 links judged blind. Cited by `gz/pipeline/related.py` |
| `diff/HOLDOUT-REVIEW.md` | the holdout test (`HOLDOUT-METHOD.md`) | 78 unseen stories |
| `diff/ONE-OUTLET-REVIEW.md`, `diff/LINKS-REVIEW.md` | No script names them now; written by an earlier run | One-outlet rows; link rows. Kept as the record |
| `coverage/REVIEW.md` | `scripts/coverage.py --review` | Labelled set with how often runs covered each item. Gitignored |

## Method and hand checks (written by hand)

| File | What it is |
|---|---|
| `diff/FRESH-METHOD.md` | How the fresh-article link test was run and judged |
| `diff/HOLDOUT-METHOD.md` | How the holdout test was run and judged (the three removal rules) |
| `diff/CLAIMS-CHECK.md` | Hand check of "Attributed" rows with no obvious attribution (53 of 154 claims) |

## Local only (gitignored, not in git)

- `bench/`: benchmark run summaries. Regenerate with `scripts/bench.py`.
- `screens_current/`: screenshots from the latest test run, for inspection.
- `coverage/REVIEW.md`: see above.

## Possibly unused

- `screens/`: the phase-0 screenshots of the demo, written by `scripts/golden_dump.py`, except for `settings.png`, which shows the current Appearance tab. No test compares against them now
  (`tests/integration/test_ui_screens.py` uses `screens_live/`). Keep as the record, or remove after checking.
- `status/labels.json`: see above.
