# Live extraction trial

**Stopped 2026-11-27, 8:51 PM CST** (I said: "stop any running trials"). The model is Off and the inbox keeps collecting.
The trial was on from 2026-11-26 1:22 PM, its fourth start (earlier starts: 2:30 AM, 2:46 AM and 11:23 AM), reading new
articles only.

The chat model ran on the **dev machine's GPU**, so its speed and memory say nothing about the i5-8500T.

Gaps in the record: servers stopped 2:29 to 2:55 AM Nov 27 (my request). Results from before and after an app
restart can read articles chosen differently; don't pool them.

Raw records are local, in `data/inbox-trial/` (gitignored: article text). `extractions.jsonl` holds every saved result
with the text sent and the model's output; `samples.jsonl` holds memory and GPU use each minute; `events.jsonl` holds
start and stop. `uv run python scripts/trial.py report` reads them.

## What the trial did

- Runs send the model only articles first seen after the trial started. A story qualifies once its new articles alone
  come from the extraction cutoff of 5 independent sources. At most 6 articles per story.
- Automatic reading ignores articles first seen from midnight CST as Dec 1 ends (kept for the final test, ).
  **Extract facts** on a story reads all of it, old articles included, and is not limited.
- Grouping and embedding still work on every article.
- Pass marks for the routine (set first): no call on an article outside the window; no run ends in error; at most 1% of
  model calls fail. These say nothing about whether facts or matches are right (rule 11).

## Results, by question

I set the pass marks before each test, unless noted. My verdicts are not spot-checked, unless noted.

**1. Fixes from the first review (Nov 26, 2:46 AM run; 9 stories).** Digit-led names ("1Password") are not numbers; a
figure of 1 quoted as "a" is checked as the model's sentence; an unchanged request reuses its saved answer; "Morning
Rundown" stands alone; photo credits run into text are cut; a scheduled run waits when feeds were just fetched; app
memory limit 4 GiB. **Met, built.** Replaying 14 saved results: the 16 wrong drops came back, nothing that passed was
dropped. The 1Password page went from 3 matches to 5.

**2. Shown quotes must be close for a match.** **Failed, not built.** The royal-estate wrong match only goes at a 0.90
threshold, which also loses 14 good rows and 5 main points.

**3. A day clash blocks a match.** A fact whose model sentence names only weekdays that its quote contradicts is not
matched. **Met, built.** Of 216 matchable facts, 43 name a weekday and 1 clashes (the royal-estate row). One case, so
the rule rarely fires; it is not evidence of how often it is right.

**4. Three drop fixes** (a quote with "..." searched from every place its opening words appear; "not a close one" is not
a number; a "1 clock" is carried by a quote saying "a clock"). **Mostly met, built.** 3 of 4 wrong drops came back. The
fourth stays dropped because each part of a "..." quote must be 8 characters or more, a guard nobody had considered
when the marks were set. Wrong drops 4 → 1; matched rows that are not one point 2 of 46 → 1
of 45 ("five tons"); main points matched unchanged at 21 of 43.

**5. Equal numbers join only if the two sentences reach 0.88.** **Failed, not built.** The "five tons" pair scores
0.886. Every other equal-number group scored 0.91 or more. A 0.90 bar would be read off that one case.

**6. Matching by shared quotation** (two outlets quoting the same words). **Measured, not built.** It adds 20 line pairs in
8 stories, all the same quotation, and would match 6 of the 22 unmatched main points. I accepted the missed
matches as a known limit.

**7. The chat model does the matching** (one call per story returns groups of line numbers). **Failed both forms, not
built.** Its groups matched 31 of 43 main points, but about half its rows were not one point. Counting only correct
rows, it matched 20, not 31. One prompt, one model, one request shape; this does not show that no model can match.

**8. Readable, accurate lines.** Speaker names are shown only when the sentence names the speaker outright, and no name
is put over two speakers; quotations are shown whole (one paragraph, up to 600 characters); "(Reg." no longer ends a
sentence; "AFP via Getty Images" credits are cut. **Met, built.** Named "Attributed" lines: 58 → 65 of 125 (trial
stories), 76 → 79 of 230 (held-out 78 stories). Unmatched quotation marks: 8 → 1 and 27 → 3. No line lost words. Saved
results keep their old lines; only names change.
- **Not changed:** "Attributed" on plain statements. A hand check of 53 unnamed claims found 10 attributed after all, 18
  the writer's own view, 21 plain statements and 4 not article text (`tests/golden/diff/CLAIMS-CHECK.md`). Dropping the
  label by word list would also hide real attributions, so no rule was built.

**9. Which articles are read.**
- *Roundups are not read* (a headline rule). The first, broader form failed: it caught 3 headlines covering one story
  each. The narrower form that was built passed: 29 headlines left out, at most 1 about one story.
- *Closest-first article choice*, within the 24 hours in which most outlets published (this replaced newest-first).
  **Met, built.** Core share of picks on 17 check stories: 57.8% → 70.6%
  (needed +10). Roundup or other-story picks 1 → 0. No check story lost 2 or more core picks.
  - Limits: later developments can be missed; a story with many side pieces still reads several.
  - Articles are cut at 1,000 tokens: 23 of 125 were read in part during the trial. Not changed.

**10. Item limit 8 instead of 5.** Not adopted then; **adopted 2026-12-01 as prompt `v4l8`** after a re-test scored on the groups the page shows. The first test, on raw rows: On 17 check stories, GPU, three seeds: one-point
rows +25.5% (needed +25%, one verdict could change it); wrong share 22.3% → 19.9%; dropped share 9.7% → 8.1%. On the
CPU emulation: 28 → 37 s per article (×1.33). At limit 5, 97–99% of answers held 5 items; at 8, 37–46% held 8.
Wrong rows were about 1 in 5 at either limit, far above the 5% rule 11 allows.

**11. A second look at each matched pair** (the chat model answers only "same point: yes or no" on two shown lines,
both orders, with five invented examples). **Failed on fresh stories, not built.**
- Development half (141 pairs): 0.0% of let-through pairs wrong, 68% of right pairs kept. Held-back half: passed.
- Fresh stories (30, never judged): wrong rows 31.4% → 10.9%, against the 5% mark. Most of the 6 wrong pairs let through
  were close calls (one sentence's main point appearing as a detail in the other). The line is my call.
- The whole-group check (item 12) was tested next, and it is the one built.

**12. The whole-group check.** **Passed on 179 never-judged groups; built and live from 2:55 AM Nov 27.** The
model reads each whole group, asked twice in opposite line orders; a line stays only if both answers list it. Wrong
shown 3.0% (mark ≤5%); right groups still shown 83.0% (mark ≥75%); no group mixing stories. CPU time +21.0% (mark ≤30%).
Full method, limits and alternatives tested: **[GROUP_CHECK.md](GROUP_CHECK.md)**.

**13. A second model as checker, and a "3+ outlets only" rule.** Neither is built. Details in GROUP_CHECK.md. In short:
requiring both the 4B and Qwen3.5-9B to approve gives 0.4% wrong on practice groups, but on the CPU it adds +38% time
and reaches 9.5 GB at peak, so no pair meets the homelab's marks. Showing only matches of 3+ outlets gives 0 wrong of
78 shown, but keeps only 24% of right groups.

**14. Words missing from CBS article text.** Found and fixed 2026-11-27. CBS wraps in-text links in a `span` class that
the reader's precision mode dropped, with the words in it (27 of 73 CBS texts in the Nov 26 copy had visible gaps; one
could reverse a sentence's meaning). Fixed in `gz/ingest/fulltext.py` (with a test); live from 2:04 AM. **Articles saved
before keep the broken text.** Other outlets are not ruled out.

**15. The routine marks** (scored 2026-12-01, `trial.py report`, which now ends at the stop event). 31.5 h, 30 runs
(21 ok, 9 warn), 198 model calls. No call on an article outside the window (0); no run ended in error (0); failed calls
0 of 198 (mark ≤1%). **All three met.** Median call 2.4 s on the GPU; 804 tokens in, 329 out; 112 articles cut at the
token limit.

**16. Repeat extractions under the closest-first rule** (checked 2026-12-01). 45 repeats on 30 stories used 52 of the
198 calls (26%); unchanged articles reused their saved answer (204 of 402), and no call was spent on text already read
word for word. Most repeats swap one article: on a story still growing, a newer article is closer to the latest
development and pushes out the farthest one (1 added and 1 dropped in 18 repeats; 6 of 48 added articles had been read,
dropped and came back). Seven were an outlet rewriting its headline or summary. The Thanksgiving storm (s283) was read
15 times in 26 h, about once an hour, and a GTA 6 story 7 times. The one "same input" repeat was Extract facts, with
every answer reused (0 calls). **Working as built**; the cost is about one call per growing story per hour. A limit
(for example, re-read a story at most every few hours unless a new outlet joins) would change what the page shows:
**confirm** first.

**17. A day of model work on the emulated CPU** (measured 2026-12-01, `scripts/replay_day.py`). The trial's first 24 h
(Nov 26, 1:22 PM to Nov 27, 1:22 PM; 38 saved extractions on 17 stories) sent again to the CPU profile (cores 0–5,
10 GB cap, one request at a time), with today's group check on each story's latest facts: 110 extraction calls in
47.6 min (26.0 s each; median 27.2, 95th 34.4, max 40.2), 29 matches in 54 asks in 2.5 min (none failed): **50.1 min
of model time for the day**. The same day embedded 2,582 articles in 2.7 min (the inbox's embed server, not the
emulation). The live inbox ran beside it, so the CPU was not idle. Still an emulation: nothing measured on the i5-8500T.

## App restarts during the trial

Nov 26: 10:38 PM (dropped figures keep their label); 11:12 PM (article-choice rules); 2:31 PM (readable lines, figures
differ removed). Nov 27: 2:04 AM (CBS fix); 2:29 AM (all servers stopped); 2:55 AM (group check live); 3:04 AM (any
failure inside the group check hides that match instead of failing the run). The trial's start time was never changed.

## Known limits

- The page shows a run's facts only while its story is among the top 10 of those with facts. Some saved results are
  hidden later; the record keeps them.
- A story's facts come from its new articles only, so an outlet in "Individual voices" may share a point in an article
  the model never read.
- Edits to a page's body are never noticed; only feed headlines and summaries are compared.
- Results saved before 1:22 PM Nov 26 stay on the page with the old rules until their story is read again.

## Commands

```sh
uv run python scripts/trial.py report     # read-only
scripts/inbox.sh stop && uv run python scripts/trial.py stop && scripts/inbox.sh start    # end (done 2026-11-27)
```
To start again, see the top of `scripts/trial.py` (`start` takes an end time).
