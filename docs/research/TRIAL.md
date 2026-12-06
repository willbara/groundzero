# Live extraction trial

**Stopped 2026-11-27, 8:51 PM CST.** The model is off and the inbox keeps collecting. The trial ran from 2026-11-26
(fourth start) reading new articles only. The chat model ran on the **dev machine's GPU**, so its speed and memory say
nothing about the i5-8500T. Full question-by-question record: the earlier versions of this file in git history.

Raw records are local in `data/inbox-trial/` (gitignored: article text). `extractions.jsonl` holds every saved result
with the text sent and the output; `samples.jsonl` holds memory and GPU use each minute; `events.jsonl` holds start and
stop. `uv run python scripts/trial.py report` reads them. Results from before and after an app restart can read articles
chosen differently; don't pool them.

## What the trial ran

- Runs sent the model only articles first seen after the trial started. A story qualified once its new articles alone
  came from 5 independent sources; at most 6 articles per story.
- Automatic reading ignored articles first seen from midnight CST on 1 Dec (kept for the final test).
  **Extract facts** on a story reads all of it, including old articles.
- Pass marks for the routine: no call on an article outside the window; no run ends in error; at most 1% of model
  calls fail. These say nothing about whether facts or matches are right.

## Outcomes

| # | Question | Result |
|---|---|---|
| 1 | Fixes from the first review (digit-led names, quote checks, a memory limit, and others) | Built. The 16 wrong drops from 14 saved results came back; nothing that passed was dropped. |
| 2 | Shown quotes must be close for a match | Failed. The 0.90 bar that fixed the one wrong match also lost 14 good rows. Not built. |
| 3 | A weekday clash blocks a match | Built. One case in 216 matchable facts; rare, not evidence of accuracy. |
| 4 | Three quote-drop fixes | Built. Wrong drops 4 → 1; matched rows that are not one point 2 of 46 → 1 of 45. |
| 5 | Equal numbers join only at 0.88 | Failed. One case (0.886) would set the bar. Not built. |
| 6 | Match by shared quotation | Measured, not built. Would match 6 of 22 unmatched main points. |
| 7 | The chat model does the matching | Failed both forms. Not built. |
| 8 | Readable, accurate lines (speaker names, whole quotes, credit cuts) | Built. Unmatched quotation marks 27 → 3. "Attributed" on plain statements left as is. |
| 9 | Which articles are read: roundups skipped; closest-first choice | Built. Core share of picks 57.8% → 70.6%. Articles cut at 1,000 tokens (23 of 125 partly read). |
| 10 | Item limit 8 instead of 5 | Adopted as prompt `v4l8` on 2026-12-01. Later superseded by v14 (see [EXTRACTION.md](../EXTRACTION.md)). |
| 11 | Second look at each matched pair (model answers yes/no) | Failed on fresh stories: wrong 31.4% → 10.9%, against the 5% mark. Not built. |
| 12 | Whole-group check, asked twice | Passed on 179 never-judged groups; built and live from 2:55 AM 27 Nov. See [GROUP_CHECK.md](GROUP_CHECK.md). |
| 13 | A second checker model; a "3+ outlets only" rule | Neither built. See [GROUP_CHECK.md](GROUP_CHECK.md). |
| 14 | Words missing from CBS article text (a link wrapper dropped its words) | Built, with a test (`gz/ingest/fulltext.py`), live 2:04 AM 27 Nov. Articles saved before keep the broken text. |
| 15 | Routine marks, 31.5 h | All three met: 0 calls outside the window, 0 runs ended in error, 0 of 198 calls failed. Median call 2.4 s on GPU. |
| 16 | Repeat extractions under closest-first | Working as built. Repeats used 52 of 198 calls (26%). Cost: about one call per growing story per hour. A limit would change what the page shows; not changed. |
| 17 | A day of model work on the emulated CPU | 110 extraction calls in 47.6 min at 26 s each, 50.1 min of model time for the day. Still an emulation. |

## Known limits

- The page shows a run's facts only while its story is among the top 10 of those with facts. Some saved results are
  hidden later; the record keeps them.
- A story's facts come from its new articles only, so an outlet in "Individual voices" may share a point in an article
  the model never read.
- Edits to a page's body are never noticed; only feed headlines and summaries are compared.
- Results saved before 1:22 PM 26 Nov stay on the page with the old rules until their story is read again.

## Commands

```sh
uv run python scripts/trial.py report     # read-only
scripts/inbox.sh stop && uv run python scripts/trial.py stop && scripts/inbox.sh start    # end (done 2026-11-27)
```

To start again, see the top of `scripts/trial.py` (`start` takes an end time).
