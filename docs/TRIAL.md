# Live extraction trial

Fourth start: 2026-11-26 at 1:22 PM (earlier: 2:30 AM, 2:46 AM and 11:23 AM), on the development machine (user: test and polish here, then optimise, then the homelab).
The chat model runs on the GPU, so **its speed and memory say nothing about the i5-8500T.**

## Fixes from the ten pooled stories (2026-11-26, afternoon)
Test set: `data/inbox-trial/testset/` (local; saved model output and every article of 19 stories). `replay.py` reruns
everything after the model; `score.py` counts against labels made **before** any fix (Claude's, not spot-checked).
Its baseline rebuilt the 10 pooled pages exactly.

**Pass mark for requiring the shown quotes to be close** (set before measuring; one form only: embed the two shown
quotes and, as the word rule does, take out the line with the most pairs under one threshold). Adopt it only if some
threshold removes the royal-estate wrong row **and** loses at most 2 of the 44 good rows **and** loses no main point
that is matched today. One known bad row is too few to prove a threshold, so a pass would also need new stories.

**Result: failed, not built.** The royal row goes only at 0.90, with 14 good rows and 5 main points lost.

**Pass mark for a day clash** (set before measuring, after seeing the royal row, so that row is not evidence by
itself): a fact whose model sentence names only weekdays that its quoted source sentence contradicts (the source names
weekdays, none the same) is never matched; it stays that outlet's own voice. Adopt only if, over **every** result
saved in the trial: each row held back really has a day its quote does not support; the royal wrong row goes; no good
row and no matched main point is lost.

**Result: passed.** Of 216 distinct matchable facts, 43 name a weekday and 1 clashes: the royal row. One real case
only, so it shows the rule rarely fires, not how often it is right.

**Pass mark for three drop fixes** (set before writing them): over every result saved in the trial, exactly the wrong
drops come back (the 4 labelled in the test set, plus any other each shown to be wrong), the 11 rightly dropped pooled
rows stay dropped, and nothing that passed before is dropped.
- A quote with "..." is looked for from **every** place its first words appear, keeping the tightest fit (before, only
  the first place, so an accurate quote failed when those words also came earlier).
- "one" ending a phrase like "not a close one" is not a number.
- A figure's "1 clock" is carried by a quote saying "a clock" when the figure is checked again as a sentence.

**Result: not met as written, 3 of 4 came back.** "FinCEN... said it took some systems offline" stays dropped: each
part of a "..." quote must be 8 characters or more, a guard missed when it was labelled, and left as it is. The rest
was met: the three restored rows are right, the other 11 stay dropped, nothing that passed is dropped. Fixes kept.

**Before and after, same saved model output** (19 stories):

| | Before | After |
|---|---|---|
| Matched rows that are not one point | 2 of 46 | 1 of 45 ("five tons") |
| Main points matched (10 pooled stories) | 21 of 43 | 21 of 43 |
| Wrong drops (10 pooled stories; 15 and 12 dropped rows) | 4 | 1 |

Better scores on the stories a fix came from **do not show it works on new ones.** Why 22 points are unmatched
(`why_missed.py`): 16 never had two outlets' versions saved as plain facts (12 because of attributed claims, which are
never matched; 4 because of numbers, matched only when equal, and a range never is); 4 scored 0.88 or more but ended
up apart; 2 scored under 0.88.

**Measured, not built** (`same_quote.py`; it would add matches): pairing two outlets' lines whose quoted words share
a run of 4 or more gives 20 new line pairs in 8 stories, each quoting the same words, and would match 6 of the 22.
Same result at 5 and 6 words. These stories only.

## Experiment: the chat model does the matching (not built; user asked for it 2026-11-26)
After extraction, one more call per story gets the numbered source lines (facts, claims and figures) with their
outlets and returns only groups of numbers that make the same point. Code checks the numbers and shows the source
lines unchanged. Offline, on the 19 saved stories; the product is not changed. Lets rules 2 and 7 and the
extraction limits be relaxed **for this measurement only**.

Scored twice: the model's groups as checked by code, and the same after today's word rule (`related.split`).

**Pass mark** (Claude's, set before the first call; the prompt that decides it is fixed before its first scored run;
every other prompt tried is reported). A form passes only if **each** of 3 seeds (42, 43, 44) meets all of:
1. At least **30 of 43** main points matched (today 21; pairing identical quotes would give 27).
2. At most **5%** of matched rows are not one point, and **none** joins a different story.
3. At most **2** of the 21 main points matched today are lost.
4. Every line shown is the source's own words under the right outlet (firm).
5. At most 1 of the 19 stories gets no usable answer.

Rows are judged by Claude, strictly (one point, planned and happened count). A pass here only earns a check on new
stories: these ones have been used for fixes.

**Result (Nov 26, about 1:40 PM): failed, both forms; not built.** Run by a Haiku 5.5 subagent with one prompt
(`testset/model_match/`); code, labels and baseline unchanged. Per seed, 42 / 43 / 44:

| | Model's groups | After the word rule |
|---|---|---|
| Main points matched, counting every row | 31 / 31 / 31 | 27 / 27 / 27 |
| Rows not one point (agent's judging) | 51% / 51% / 46% | 33% / 26% / 24% |
| Today's points lost, counting every row | 5 / 5 / 6 | 6 / 6 / 6 |

No line was reworded or misattributed; every story got an answer; no story was joined to another.
**Claude's own judging** of seed 42's 53 rows, made without the agent's verdicts (`claude_check.py`): 28 not one point;
agreement 50 of 53. **Counting only correct rows the model matched 20 points, not 31** (gained 7, lost 8 of today's).
Even correct model rows added to today's rows, as if a perfect checker removed the rest, give 28.
The model grouped by topic: one answer put 25 of 26 lines in a group. **Claude's fault in the brief:** the check kept
the first line per outlet, which turns an oversized group into unrelated lines. It is not the cause: of 27 rows used
as the model gave them, only 17 were one point; of 26 trimmed rows, 8. One prompt, one model, one request shape:
this does not show that no model can match. Cost per story on the GPU: about 0.5 s, 1,261 tokens in, 55 out (medians).

Equal ranges (no model): 3 cross-outlet pairs, all "20 to 30 feet" in one story, all one point, 1 missed point.
Too little to show it is safe.

## Readable, accurate lines (2026-11-26; done by Claude on a copy; the user chose no subagents)
**Pass marks** (Claude's, set before the work; a part with no safe fix changes nothing, which is acceptable):
- *"Attributed" labels and speaker names:* no wrong speaker name is shown (firm); no line its article attributes loses
  that attribution, every changed label or name being judged; fewer plain statements labelled "Attributed" or more
  right names, with counts before and after; no shown line's words and no matched row change.
- *Quotation marks and page text:* every line stays an exact slice of its outlet's stored headline or body (firm); no
  article words are cut, every removal being judged page furniture; fewer lines with unbalanced quotation marks, every
  changed line judged; nothing that passed the support check is dropped; no matched row is lost and no matched row
  that is not one point is added.

**Results.** Rules were written from the 19 trial stories and checked on the 78 older held-out stories (saved v4
answers, a copy of `cmp-fresh.db`; `testset/holdout.py`, `compare.py`, `names.py`, `changed.py`). Both marks **met**,
judged by Claude, who also wrote the rules; not spot-checked.

| | Trial stories, before / after | Held-out, before / after |
|---|---|---|
| Attributed lines with a speaker's name (of 125 / 230) | 58 / 65 | 76 / 79 |
| Lines with an unmatched quotation mark | 8 / 1 | 27 / 3 |
| Matched rows | 45 / 45 | 99 / 99 (one gained a third line, same point) |
| Dropped rows | 21 / 21 | 111 / 111 |

- Names: 18 added (10 trial, 8 held-out), none wrong. 8 removed: 4 put one name over two speakers (including the
  Moscow and EPA labels), **4 were right and are now "Attributed"** (the cost of requiring a single speaker; one is a
  trailing "according to the New York Post"). One held-out line merged with another on the same sentence. Unchanged
  held-out names were not judged again.
- 34 lines grew, 6 and 28: each a whole quotation from one paragraph, or a price line no longer cut at "(Reg.". No
  line lost words. **Saved results keep their old lines**; only their names change (checked on all 19 saved pages:
  same lines and matches). Longer lines apply to new extractions.
- Page text: "AFP via Getty Images" credits are now cut from new pages (2 distinct in stored articles, both credits).
  "AP Photo/NameThe..." is left: nothing shows where the name ends.
- **Not changed: "Attributed" on plain statements.** A claim's label comes from the model. The earlier hand check
  (`CLAIMS-CHECK.md`) found 10 of 53 lines with no obvious attribution were attributed after all, so dropping the
  label by word list would show some claims as plain fact, which the pass mark forbids.

## Changes before the 11:23 AM start
From the first review of the 2:46 AM run (9 stories; `data/inbox-trial/review-2026-11-26.md`):
- Digits that start a name ("1Password", "3DMark", "23andMe", "7-Eleven") are not numbers. Measurements ("16GB",
  "10Gbps", "5kWh", "65-Inch") still are, and so is "3M".
- A figure of 1 whose quote only says "a" is checked as the model's sentence.
- An article whose request is exactly one already answered is not sent again; the saved answer is used.
- A "Morning Rundown" headline stands alone. A photo credit run into text is cut from newly fetched pages.
- A scheduled run waits if most feeds were fetched less than an interval before. The page's **Run now** doesn't force
  a fetch; the earlier gap followed a forced run Claude started through the API.
- The app's memory limit is 4 GiB (it had reached 1.54 of 2).

Pass marks set before measuring, **all met**:
1. Replaying the 14 saved results (recorded model output): exactly the 16 wrong drops come back, the 9 right ones
   stay, nothing that passed is dropped. The restored facts take the 1Password page from 3 matches to 5, and from 11
   drops to none; Claude judged all 5 as the same point.
2. With the real model on a database copy, two stories: 6 and 5 calls on first read, none on two rereads, same facts.
3. Grouping scores unchanged (P 0.751, R 0.775); of 7,520 headlines only two NBC roundups are treated differently.
4. On stored text, all 29 pieces the credit rule removes (18 TIME articles) are photo credits.

Not changed: how matches are made or cut, matching of claims, "Attributed" and speaker names, which other events get
read, and the look of **Show in article**.

## Changes before the 2:46 AM start
From the user's two **Extract facts** results in the first run (Miami overrun, Iowa detonation):
- **Which articles are read:** all from the 24 hours in which the most outlets published, newest first. Before, the six
  oldest of each outlet's best were read: three of six in Iowa predated the blast, and two in Miami were about Chicago.
  Pass marks set before measuring on 81 other stories, all met: none spans over 24 h (was 27); articles picked fell at
  most 10% (449 to 426); no Chicago article in Miami. This measures the picking, **not whether matches got better**.
- A "figure" of none ("no reports of injuries") is checked as the model's sentence, not as the number 0.
- A hyphenated all-capital name ("MD-11") is not a number.
- A line all in capitals (a link to another article) is never shown.

Re-extracted on a copy with the real model: Miami went from 2 matches to 3 (all Miami; nothing dropped). **Iowa did not
improve:** one good match, and two made only by an equal number ("68 barrels", "five tons") that join different points.
The 24-hour picks also brought in side-angle follow-ups.

## The bulk review (Claude's choice, set before the 2:46 AM start; open to change)
Judge every matched row of each story's latest result, on a fixed random sample if there are over 150:
- **Same point:** the sentences state the same fact, action or statement (planned and happened count).
- **Shared detail only:** a number, name or event in common, but different points.
- **Overall story only**, or **a different story**.

Report each count separately for rows matched by meaning and by an equal number. Rule 11's guide counts "shared
detail only" as on topic; show the result both ways. Also check: copied words and outlet (firm), dropped rows right or
wrong, "Attributed" on plain statements, other events among the articles read, and core points reported by several
outlets that were not matched. These results shape changes; they are not the final test (task 6).

## What it reads
- Runs send the model only articles first seen after the trial started. A story qualifies once those new
  articles alone come from the extraction cutoff of independent sources (5). At most 6 articles per story.
- **Extract facts** on a story reads all of it, old articles included. Later runs leave that result alone.
- Automatic reading ignores articles first seen from midnight Central as Dec 1 ends: they are kept for the final
  test (`notes.md` section 3). Extract facts is not limited, so don't use it on them.
- Grouping and embedding still work on every article, as before.

## Commands
```sh
uv run python scripts/trial.py report    # any time; read-only
scripts/inbox.sh start                   # after a reboot or logout; the trial resumes
scripts/inbox.sh stop && uv run python scripts/trial.py stop && scripts/inbox.sh start   # end it
```

## Pass marks (Claude's choice, set before the first run; open to change)
1. No run call on an article outside the window. Firm.
2. No run ends in error.
3. At most 1% of model calls fail.

Everything else is measured with no mark: run and extract-step time, repeat extractions and their cause, calls on
text already read, edits, support-check results, comparison counts, time from arrival to first read, memory, gaps.
These marks are about the routine. **They say nothing about whether the facts or matches are right** (rule 11).

## What is recorded
`data/inbox-trial/` (local, holds article text): `extractions.jsonl` has every saved result, with the text sent,
the model's output and whether it was reused; `samples.jsonl` has memory and GPU use each minute; `events.jsonl` has start and stop.
Calls, runs, run logs and feed edits come from the database. Keep "Delete old articles" at Never during the trial.

## Known limits
- At 11:12 PM on Nov 26 the app was restarted again, between runs, onto the new article-choice rules (roundups not
  read; closest-first, below). The trial's start time is unchanged. Results from before and after this restart read
  articles chosen differently: don't pool them when judging the choice.
- At 2:31 PM on Nov 26 the app was restarted onto new code (readable lines, `bb424ae`; "Figures differ" removed), with
  the 1:22 PM start kept. No extraction had run since that start, so all its records come from the new code.
- At 10:38 PM on Nov 26 the app was restarted again, between runs, so dropped figures keep their label; the trial's
  start time is unchanged.
- Results saved before 1:22 PM stay on the page, made with the old rules (19 stories at the restart), until a story
  is read again; the royal-estate page still shows its wrong match. The report counts only results since the latest
  start. Earlier reports and code are in `data/inbox-trial/` (`report-second-run.txt`, `report-third-run.txt`,
  `code-run2/`, `code-run3/`).
- The page shows a run's facts only while the story is among the top 10 (the daily limit's number) of those with
  facts. Later in a trial some saved results are hidden. The record keeps them.
- A story's facts come from its new articles only, so an outlet in "Individual voices" may share a point in an
  article the model never read.
- Edits to a page's body are not noticed: only feed headlines and summaries are compared.

## Equal numbers joining different points (2026-11-26, night; user asked for a fix)
The wrong "five tons" match (s162) was made by the equal-number rule, which never reads the sentences.
**Candidate (one form only, threshold not tuned):** two figure rows join only if the model's two sentences also reach
`FACT_SIM` (0.88), the bar plain facts already meet. It can only remove links (rule 12).
**Pass mark, set before measuring**, over the saved model output of the 19 test-set stories and of every later saved
extraction:
1. Every "five tons" match that is not one point goes.
2. No main point matched today in the test set is lost (21 of 43).
3. At most 1 other removed match is one that shows one point.
One known kind of bad match can't show the rule works in general; a pass would still need new stories.

**Result: failed mark 1, not built.** Over 30 saved results (19 test set, 11 later), the two "five tons" sentences
score **0.886**, just over 0.88, so no shown link changed (45 test-set rows, 21 of 43 main points, as before). Every
other equal-number group scored at least 0.91. A bar of about 0.90 would remove it here, but that figure would be
read off the one case it has to catch, so it was not adopted.

**Also checked:** "stockpile of lead azide: 1" came from a result saved at 10:44 AM, before the current rule loaded;
today's code reads that item as an ordinary sentence. "7" was a real bug: a dropped figure showed only its value.
Fixed to "label: value" for results made from now on.

## Which articles are read, and how many items each gives (2026-11-26, night; user approved all three)
Why: on the user's Nvidia story (s848) the 6 articles read were mostly side pieces, one a morning briefing that put
unrelated news on the page, and 66 of 72 saved answers held exactly the 5-item limit. Measured on a copy of the inbox
(`data/choice-test/`, local). "Core": reports the story's main event or its newest development. "Side": opinion,
analysis, profile, explainer, reaction only or a related follow-up. "Roundup": covers several separate stories.
"Other": a different story. Claude labels; **not spot-checked.**

**Pass marks, all set before measuring.**

*1. Roundups are not read* (reading only; grouping is not changed). A headline rule.
- It catches the "First Thing" briefing on s848.
- Over every headline in the copy, each newly left-out one is judged: at most 1 in 10 is a piece about one story only.

*2. Article choice* (a rule, no model call). Form chosen on development stories only, then run once on the check
stories (every other story with more than 6 readable outlets). Today's picks and the new picks are pooled per story
and labelled with their origin hidden.
- The share of picks that are core rises by at least 10 points.
- Picks that are roundups or another story: no more than today's.
- At most 1 check story in 10 ends with 2 or more fewer core picks than today.
- The number of articles picked falls by at most 5%.
- Reported without a mark: how much older each story's newest pick is.

*3. A limit of 8 items instead of 5* (same v4 prompt, only the number changes; output token cap raised to match).
GPU, seeds 42, 43 and 44 for both limits, the same articles (chosen by the new rule) from check stories. A test only:
adopting it is the user's decision.
- Matched rows that are one point: the mean rises by at least 25%, and the two limits' seed ranges don't overlap.
- Matched rows that are not one point: the share is at most 2 points above limit 5's, and none joins another story.
- Dropped rows: the share is at most 2 points above limit 5's.
- Answers cut off by the token cap: at most 1%.
- Cost: output tokens per article at most 1.5 times limit 5's. If everything else passes, CPU time is then measured
  before any adoption.
- Must-have coverage on the 18 labelled articles (`scripts/coverage.py`): not lower than limit 5's beyond seed spread.

### Results for 1 and 2 (2026-11-26, about 11 PM; Claude's labels, not spot-checked)
**1. Roundups.** The first form added three headline formats to grouping's whole stand-alone rule. **It failed:** of 13
headlines matched by the new formats, at least 3 covered one story ("as it happened" pages on a chess game, the Iowa
blast and an EU summit), and the stand-alone rule's semicolon part caught a one-story obituary. The form built is
narrower, **chosen after seeing those misses**: grouping's roundup headlines plus "| First Thing" and "Daily on X:".
It **passed** on the same copy: 8,494 headlines, 29 left out, at most 1 about one story (a podcast page); only 4 sit in
a story of 5+ articles, all several stories. Not fresh evidence for the narrower form. **Live pages are still read**,
politics ones included.

**2. Article choice. Passed on the check stories** (17, labelled with each pick's origin hidden; form unchanged from
the development run, scored once). Claude wrote the rule and made the labels.

| | Development (24 stories) | Check (17 stories) |
|---|---|---|
| Core share of picks, newest-first → closest-first | 59.0% → 75.7% | 57.8% → 70.6% (**+12.7**; needed +10) |
| Roundup or other-story picks | 3 → 0 | 1 → 0 |
| Stories with 2+ fewer / 2+ more core picks | 0 / 7 | 0 / 4 |
| Picks kept | 100% | 100% |
| Newest pick older than before: median, mean; over 3 h | 1.1 h, 3.5 h; 9 stories | 0.5 h, 3.2 h; 6 stories |

- **Later developments can be missed.** On the Mississippi crash (development), three newer reports about the victims
  are no longer read; two more stories each drop one newer core report.
- **Side pieces still get in where a story has many.** The Nvidia story (s848, development) goes from 0 core reports
  to 2 of 6; the other four are opinion, analysis and an interview, which restate the story and so sit near its average.
- Measures which articles are picked, **not whether more facts match**.
- Also found: articles are cut at 1,000 tokens (23 of 125 read in the trial). On s848, CBS was shown 57%, so its
  Commerce Secretary passage was never seen. Not changed.


**3. Item limit, GPU part** (17 check stories, 102 articles per run, seeds 42, 43, 44; 128 distinct matched rows judged
with limit and seed hidden; Claude judged, not spot-checked; a row is wrong if any line in it is not the same point).

| Mark | Limit 5 → 8 (per seed) | Result |
|---|---|---|
| One-point rows +25%, ranges apart | 28, 33, 33 → 38, 44, 36: mean +25.5% | Met, **barely**: one verdict could change it |
| Wrong share at most +2 points; no other story | 22.3% → 19.9%; none | Met |
| Dropped share at most +2 points | 9.7% → 8.1% | Met |
| Cut off at most 1% | 0% | Met |
| Output tokens at most ×1.5 | ×1.39 | Met |
| Must-have coverage not lower (18 articles) | core 92.6% → 94.4%; all 82.3% → 83.9%; ranges overlap | Met (a tie) |

- At limit 5, 97 to 99% of answers held exactly 5 items; at limit 8, 37 to 46% held 8.
- Outside the marks: dates used as figures rose from 1, 0, 0 to 0, 4, 4. The old prompt-choice rule allowed 2.
- **Wrong rows are about 1 in 5 at either limit** (56 of 268 rows over six runs; the same in news and in
  entertainment, 21% each). Rule 11 allows 5% in the final test. These are not final-test data, and its 150 unseen
  links are still to be done, but this predicts a failure.

**3. Item limit, CPU timing** (emulated i5-8500T, 18 labelled articles, seed 42, each limit after a warm-up call):

| Per article | Limit 5 | Limit 8 |
|---|---|---|
| Mean / median / longest | 27.8 / 27.3 / 33.7 s | 36.9 / 37.6 / 44.3 s |
| Reading / writing | 6.7 / 21.1 s | 6.8 / 30.2 s |
| Output tokens; errors; cut off | 356; 0; 0 | 509; 0; 0 |

×1.33 time. At 10 stories of 6 articles, about 28 → 37 minutes of model time a day. No CPU mark was set. Memory not
measured. **Not adopted:** the app stays at 5.

