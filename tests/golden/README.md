# Golden test data

Frozen inputs, labels and reference outputs that tests and scripts read, and the review sheets written from them.
Changing a file here changes a baseline, so note the reason in the commit message.

## Real articles are not in the repo

The grouping, coverage and link scores in this project were measured on real articles from real feeds. Those
articles belong to their outlets, so this repository does not carry them. The tracked label files hold article ids,
outlets, our own wording of what each article must contain, and **fingerprints** of the headlines
(`scripts/golden_text.py`), never an outlet's words. The articles live in local databases under `data/`
(`corpus.db`, `cluster-*.db`, `cmp-fresh.db`), which are untracked.

So, without those databases:

- The unit tests still run. They check that the labels are well formed; the checks that need the real text skip.
- The scores in the docs (grouping precision and recall, coverage, link tests, model benchmarks) can be read but not
  reproduced from this repo. To measure the same things, build your own corpus and labels (below).
- `scripts/build_synthetic.py` builds a small set of **invented** articles that anyone can run the scripts on.

### Making your own corpus and labels

1. **Collect a snapshot.** `uv run python scripts/build_corpus.py` ingests your feeds into a fresh `data/corpus.db`
   and stops (it needs the embed server and network access). Freeze the file once you start labelling: labels point at
   its article ids, so never rebuild it over the labels.
2. **Label grouping.** Write a `gold-<name>.json` like `synthetic/gold-cluster.json`: `db`, `stories`, `umbrellas`,
   `roundups`, `unsure`, and `title_hashes` (`golden_text.fingerprint(title)` for each listed article, so a script can
   tell it is reading the right database). Score it with `scripts/cluster_gold.py <file>`. For a collection too big to
   label in full, draw a blind sample with `scripts/cluster_sample.py`.
3. **Label extraction and links.** `coverage/gold.json` (must-haves per article) and `diff/gold.json` (facts two
   outlets state) show the formats. Quotes are stored as `golden_text.span_ref` (offset, length and a fingerprint in the
   folded article text), not as words. Run models against your corpus with `scripts/bench.py --corpus data/corpus.db`,
   and score with `scripts/coverage.py` and `scripts/diff_eval.py`.
4. **Compare on your own data.** Your numbers will not equal ours: use them to compare a change against your own
   baseline, with the same seeds and prompts.

### Local-only files

These stay on the machine that made them (they quote articles). Scripts write them; none is tracked:
`diff/rows-*.json` (saved model output), `cluster/refused-joins-text.json` (the headlines and leads behind
`cluster/refused-joins.json`), `reviews/diff-FRESH-REVIEW.md` and every other `*-REVIEW.md`, and `bench/`.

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
| `coverage/gold.json` | 32-article must-have labels (121 items after the 2026-12-10 audit) | `scripts/coverage.py` |
| `diff/gold.json` | Hand labels for 10 stories (link status and scoring) | `scripts/diff_eval.py`, `scripts/coverage.py` |
| `diff/stories*.json` | Stories for the link tests: `stories.json` (10, the rules' development set), `stories-unseen.json` (10), `stories-fresh.json` (61), `stories-holdout.json` (78). Article ids, outlets and headline fingerprints only | `scripts/diff_probe.py`, `scripts/diff_eval.py` |
| `cluster/refused-joins.json` | 100 joins refused for the time gap, with our labels (same, different, unsure) and reasons; headline fingerprints, with the text in a local file | `scripts/refused_joins.py` |
| `synthetic/` | Invented articles (`corpus.json`) and their grouping labels (`gold-cluster.json`), true by construction. Safe to publish; `scripts/build_synthetic.py` builds `data/synthetic.db` from it | `scripts/cluster_gold.py`, `tests/unit/test_synthetic.py` |

## Review sheets (`reviews/`)

Written by scripts or by hand, for a person to read. The `*-REVIEW.md` sheets are generated: regenerate, don't edit. The `*-METHOD.md` and `*-CHECK.md` files are written by hand.

| Sheet | Written by | Shows |
|---|---|---|
| `reviews/diff-FRESH-REVIEW.md` | the fresh-article test (`diff-FRESH-METHOD.md`) | 61 stories, 693 links judged blind. Quotes articles, so it is kept locally (untracked) |
| `reviews/coverage-REVIEW.md` | `scripts/coverage.py --review` | Labelled set with how often runs covered each item. Gitignored (depends on local runs) |

| Method and hand check | What it is |
|---|---|
| `reviews/diff-FRESH-METHOD.md` | How the fresh-article link test was run and judged |
| `reviews/diff-HOLDOUT-METHOD.md` | How the holdout test was run and judged (the three removal rules) |

## Local only (gitignored, not in git)

- `bench/`: benchmark run summaries. Regenerate with `scripts/bench.py`.
- `screens_current/`: screenshots from the latest test run, for inspection.
- `reviews/coverage-REVIEW.md`, `reviews/diff-FRESH-REVIEW.md`, the rest of the `*-REVIEW.md` sheets, `diff/rows-*.json`
  and `cluster/refused-joins-text.json`: see "Real articles are not in the repo".

## Removed

Record-only files that no script or test reads, dropped 2026-12-06. Their history is in git:
`status/labels.json` (the failed v10 status labels), `reviews/diff-LINKS-REVIEW.md`, `reviews/diff-ONE-OUTLET-REVIEW.md`
and `reviews/cluster-refused-joins-REVIEW.md`.

Dropped 2026-12-06 to cut the repo's size, as the sheets are regenerable or kept elsewhere: the `cluster-gold-*-REVIEW.md`
sheets (regenerate with `scripts/cluster_gold.py`), `reviews/diff-REVIEW.md` (`scripts/diff_eval.py --review`),
`reviews/diff-HOLDOUT-REVIEW.md` and `reviews/diff-CLAIMS-CHECK.md`, which held article excerpts and reader comments.
The `*-METHOD.md` files stay. `reviews/diff-FRESH-REVIEW.md` and `diff/rows-v4-s*.json` were untracked on 2026-12-11 (they quote
articles) and are kept locally. The history was rewritten the same day to strip headlines, leads and quotes from every
commit of these files and to drop the older review sheets and fixtures that held article text.

The `diff/rows-9b-*.json` files moved to the archive drive (`golden-rows-9b/`, with checksums). The six screenshots
that `docs/img/` held were identical to `screens_live/`, so the README now points there.

