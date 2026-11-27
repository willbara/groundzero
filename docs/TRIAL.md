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

## Is the matching method itself the limit? (user's question, 2026-11-26, night)
Matching joins two sentences when their embeddings are close (0.88) or their numbers are equal. Embeddings measure
how alike two sentences are, not whether they say the same thing.
**Test, criterion set before running:** on the judged rows above, score each row by its weakest pair of model
sentences. If some threshold leaves **at most 5% wrong rows while keeping at least two thirds of the right ones**,
threshold tuning is worth pursuing (and would then need new stories). If none does, no threshold fixes this method.
The same for the shown source lines. No product change either way.

**Control, reported without a mark:** limit 5, three seeds, on the articles the old newest-first rule would have read,
judged the same blind way, to see whether the new choice changed how many matches are right or wrong.

## A second check on each matched pair (2026-11-26/27, night; user: "find the best strategy that provides a real upgrade")
**Strategy:** keep today's matching to **propose** groups, then have a local chat model read each pair of two outlets'
**shown source lines** and answer only "same point: yes or no". It can only remove links (rule 12) and writes nothing
shown. It differs from the failed "model does the matching" test, which asked one call to group a whole story.
**This breaks rule 2 (no model judges another), rule 7 (one call per article) and the section 4 decision "no model
matching". They are set aside for offline measurement only. Putting it in the app is the user's decision.**

**Gold labels:** the judged rows above, per pair (216 distinct pairs: 181 one point, 35 not; the 38 pairs found only
in wrong rows were labelled one by one, before any new matcher ran). Stories are split in two by a hash of the id.

**Pass marks, set before any run of the check:**
- Prompt and model are chosen on the development half only; every one tried is reported. The chosen one is then run
  **once** on the other half, and once on **fresh stories** never judged before (labelled before the check runs).
- On both, separately: at most **5%** of the pairs it lets through are not one point; it keeps at least **two thirds**
  of the right pairs; and after rows are cut to approved pairs, at most **5%** of rows are wrong.
- Then, only if met: on the CPU emulation, the check adds at most **30%** to a story's extraction time.
- Models: Qwen3.5-4B (already loaded) and the user's two Nemotron files. Temperature 0.
- A row is cut the way the word rule does it: the line with the most refused pairs goes first.

**Counting unit, to settle before the final test:** rule 11 says "links". Earlier reviews counted whole rows. Both are
reported here, and the check must pass both.

**User, same night, before any run of the check:** the rule against a model judging another and against extra calls
existed only for fear it would be too heavy on a CPU/RAM-only machine: "If you can make it run quick enough and
reliably... perhaps." Not an approval to ship. So the check has to show three things: **quick** (the 30% time mark),
**light** (it must use the chat model already loaded; a model that only works as a second one beside the extractor
does not qualify) and **reliable** (the wrong-pair, kept-pair and wrong-row marks).

**3. Item limit, CPU timing** (emulated i5-8500T, 18 labelled articles, seed 42, each limit after a warm-up call):

| Per article | Limit 5 | Limit 8 |
|---|---|---|
| Mean / median / longest | 27.8 / 27.3 / 33.7 s | 36.9 / 37.6 / 44.3 s |
| Reading / writing | 6.7 / 21.1 s | 6.8 / 30.2 s |
| Output tokens; errors; cut off | 356; 0; 0 | 509; 0; 0 |

×1.33 time. At 10 stories of 6 articles, about 28 → 37 minutes of model time a day. No CPU mark was set. Memory not
measured. **Not adopted:** the app stays at 5.

### Similarity cutoff (criterion set before running)
**Fails as set** (rows, weakest pair). On the model's sentences, what matching compares, **no** cutoff reaches 5% wrong
rows. On the shown source lines, 5% wrong rows keeps only 53% of the right ones (two thirds needed). By pair, which
was not the criterion, the shown lines do reach 4.0% wrong at 70% kept (cutoff about 0.89), a figure read off these
rows. Chance that a right pair scores above a wrong one: 0.75 on the model's sentences, 0.82 on the shown lines.

### The pair check, development half (141 pairs: 118 right, 23 wrong; 80 rows, 21 wrong). All 12 setups tried
"Both" asks in both orders and needs two yeses. Prompts: `data/choice-test/limit/verify_pairs.py` (local); "examples"
adds five invented examples. Marks: wrong pairs let through ≤5%, right pairs kept ≥67%, wrong rows after cutting ≤5%.

| Model | Prompt | Order | Wrong of let through | Right kept | Wrong rows after | All three |
|---|---|---|---|---|---|---|
| Qwen3.5-4B | plain | one | 6.2% | 90% | 12.9% | no |
| Qwen3.5-4B | examples | one | 5.3% | 76% | 10.0% | no |
| Qwen3.5-4B | plain | both | 4.0% | 82% | 9.4% | no |
| **Qwen3.5-4B** | **examples** | **both** | **0.0%** | **68%** | **0.0%** | **yes** |
| Nemotron Q3 | plain / examples | one | 4.5% / 3.6% | 71% / 69% | 9.1% / 7.1% | no |
| Nemotron Q4 | plain / examples | one | 4.6% / 2.4% | 70% / 68% | 9.1% / 5.3% | no |
| Nemotron Q3 | plain / examples | both | 0.0% / 0.0% | 58% / 58% | 0.0% / 0.0% | no |
| Nemotron Q4 | plain / examples | both | 0.0% / 0.0% | 59% / 59% | 0.0% / 0.0% | no |

- **Chosen: Qwen3.5-4B, examples, both orders.** It is the only setup meeting all three, with the model already
  loaded. It clears "kept" by one point, and choosing 1 of 12 on one half flatters it: the next two tests decide.
- The cost in groups on this half: 80 rows (59 right, 21 wrong) became 37 (0 wrong).
- **Nemotron setup note:** with the app's request settings it sometimes starts thinking although thinking is off, and
  the output cap is spent before any answer. Fixed by launching with `--reasoning-budget 0` and leaving
  `reasoning_format` out of the request. The benchmark's 3 failed calls per run may be the same thing; not checked.

### The pair check on held-back and fresh stories (2026-11-27, just after midnight)
**Held-back half, once: passed.** 0 of 44 let through wrong; 63 right pairs, 70% kept; 48 rows (10 wrong) → 33 (0 wrong).

**Fresh stories: FAILED.** 30 stories never judged before (5 or 6 readable outlets), today's settings (limit 5, new
choice, seed 42). 70 matched rows, 150 pairs, all labelled before the check ran. Same chosen setup, unchanged.

| | Today's matching | After the check | Mark |
|---|---|---|---|
| Pairs not one point | 32 of 150 (21.3%) | 6 of 101 (**5.9%**); first run 5 of 100 (5.0%) | ≤5% |
| Right pairs kept | all 118 | 95 (81%) | ≥67%: met |
| Rows wrong | 22 of 70 (**31.4%**) | 5 of 46 (**10.9%**) | ≤5%: **failed** |
| Lines shown in matches; stories with a match | 176; 28 | 112; 23 | |
| Right rows (48): whole, trimmed, lost | | 33, 7, 8 | |

- **The check ran twice here.** The first run printed the pair result, then my reporting code crashed on the row count.
  One line of counting code was fixed; model, prompt and labels were unchanged. One pair's answer differed between the
  runs at temperature 0, so the answers are not repeatable to the pair. The row mark fails either way.
- Of the 6 wrong pairs let through, Claude would call **5 close calls**, most of one kind: what one sentence mainly
  says appears in the other as a detail (GDP revised to 4.3%, inside "Trump's latest complaint concerns data..."). They
  stay labelled "not one point": labels aren't changed after seeing answers. **Where this line falls is the user's call
  and should be settled before more tuning.**
- **The 0.889 shown-line cutoff** (written above before these stories were pulled): **failed**, 13.1% of pairs and
  17.0% of rows wrong. **Cutoff and check together** (not chosen in advance, so exploratory): pairs 3 of 86 (3.5%),
  rows 2 of 37 (5.4%), 70% of right pairs kept, 15 of 48 right rows lost. These stories are now used up.
- **CPU cost of the check not measured** (only if the marks passed). Per call about 80 to 90 tokens read, 7 written, two
  calls per pair; the fresh set has about 5 pairs per story.
- **Nothing from the check is in the app.**

**Accident (Claude's).** The first try at the fresh check imported the wrong `run.py` and restarted the item-limit
test, overwriting 3 of its 6 result files (limit 5 seeds 42 and 43, limit 8 seed 42) before it was stopped. The fresh
check had not run, and every score above was already computed. 14 of the 128 judged rows were then in no file; all
128 were restored from the session transcript, each verified by the hash of its text, into `judged-rows.json`
(the 216 pairs and both halves count as before). Answer keys and results are now read-only. The per-run files for
those three runs are lost, so their per-run figures can't be recomputed from disk. The reruns differed from the
originals: same seed, GPU, two slots, output not repeatable.

**Not run yet:** the control (old newest-first choice, judged for matching). The labelling line above comes first.

## Whole groups under the user's rule (2026-11-27)

**Rejudged (direction only; all 198 saved groups had been seen).** Old verdicts and check answers were hidden. Today's
matching: 31 of 198 groups wrong (15.7%); 10 of 70 (14.3%) on the 30 fresh stories, which the stricter pair labels had
put at 31.4%. 25 groups moved from wrong to right and 3 the other way, mostly from the new rule. Claude added one
condition: a line must tell the shared fact, not only use it to name the thing it means ("label", 7 groups; without
it 24 of 198 wrong, 12.1%). **Judging noise:** on review Claude found two of its own blind verdicts inconsistent
(`1e294b` too lenient, `155642` too strict; left as recorded), and the label condition is the hardest to apply evenly.
Equal-number groups and similar-sentence groups were about equally wrong (16.7%, 14.7%), so neither rule can be cut.

**Development on those groups** (targets set first: at most 5% wrong, at least 75% of right groups still shown).
Prompts were written after reading these groups, so the scores flatter them. All removal-only, loaded Qwen3.5-4B.

| Check | Calls | Wrong shown, all seen | Right groups kept |
|---|---|---|---|
| none (today) | 0 | 31/198 = 15.7% | 100% |
| whole group, asked once | 198 | 9/163 = 5.5% | 90% |
| **whole group, asked twice, lines reversed the second time** | 396 | 6/154 = 3.9% | 87% |
| pair check, prompt rewritten, both orders | 850 | 8/160 = 5.0% | 90% |

**Test on never-judged stories: marks written before any of its groups existed.**
- Candidate: whole group asked twice (`group2`), frozen in `data/choice-test/regroup/check.py`. Only it can pass; the
  once-only and pair checks are reported beside it.
- Stories: every one left in the Nov 26 inbox copy with 3 or more readable outlets that no earlier test used. Only 7
  with 5 or 6 are left, so these are **smaller stories** than before.
- Judging: Claude judges every group whole, with a reason, before the check runs (`regroup/rubric.md`). A trimmed
  right group counts as right; trimmed wrong groups are judged afterward.
- **Pass:** wrong shown groups at most 5%; right groups still shown at least 75%; no shown group mixing different
  stories. Fewer than 80 shown groups is inconclusive. The label condition applies (also reported without it).
- A pass doesn't put it in the app: CPU time comes next (adds at most 30% to a story's extraction time), then the
  user's approval.

**CPU marks (written before the CPU run):** on the i5-8500T emulation, one request at a time, (a) the same accuracy
marks on all 179 test groups, and (b) 8 test stories with a group, each read and then checked, take at most 30% longer
than reading them with no check (server restarted between the two passes, so neither reuses the other's cache).

### Result on never-judged stories (2026-11-27, about 1:00 AM): passed

123 eligible stories, 419 articles, 0 read errors, 179 groups. All judged before any check ran (2 first left out by
mistake were judged after the script stopped on the gap, before any model call). Four trimmed wrong groups were judged
after their runs.

**Today's matching:** 26 of 179 groups wrong (14.5%); 2 mix different stories. Without the label condition 19 (10.6%).

| Check (only the first row could pass) | Shown | Wrong shown | Right groups still shown | Different stories shown |
|---|---|---|---|---|
| **Whole group, asked twice** | 133 | 4 = **3.0%** (≤5%) | 127/153 = **83.0%** (≥75%) | 0 |
| Same, without the label condition | 133 | 3.0% | 80.0% | 0 |
| Whole group, once | 144 | 4.9% | 87.6% | 0 |
| Pair check | 136 | 5.1% | 83.7% | 0 |

- **Repeat runs (GPU):** 7 of 179 groups differed each time; wrong 3.7% and 3.0%, right shown 84.3% and 83.7%.
- **Uncertainty:** 4 wrong of 133 is a small count; a true rate somewhat above 5% can't be ruled out. One judge, who
  also wrote the prompt. Smaller stories (3+ readable outlets) than earlier tests.
- **Cost in matches:** stories with a right match 85 → 71 (14 lose all). A removed line stays under Individual voices
  once wired in as the word rule does it; that wiring is not built.
- **Still shown wrong:** mostly bare deal lines ("$59.99", "(save $710)") that name no product. Noted, not fixed: a
  rule for it would now be tuned on test stories.
- Stories used here are now seen. Spot-check sample for the user: `data/choice-test/final2/spot-check.md`.

**CPU emulation: passed both marks.** Accuracy on all 179 groups: 6/140 wrong (4.3%), right shown 132/153 (86.3%).
Time, 8 stories (28 articles, 17 groups): reading alone 726 s; reading with the check after each story 777 s + 102 s
= 879 s, **+21.0%** (at most 30%; single stories 14% to 32%). 6.0 s per group. A first baseline pass that overlapped
a test run on other cores read 729 s. The same loaded model; no second model. **Not in the app: needs the user's
approval.**

## Words missing from saved CBS text (found and fixed 2026-11-27)

CBS wraps in-text links in `<span class="link">`; the reader's precision mode drops such elements, words and all.
27 of 73 CBS full texts in the Nov 26 copy show visible gaps; on 14 re-downloaded pages, 10 had lost words (101
words). It can reverse meaning: "The Student List party [ousted Serbia's longtime strongman leader Aleksandar
Vucic], an ally of Russia's Vladimir Putin" was saved without the bracketed words. This breaks the release mark that
an outlet's words are copied exactly. **Fix:** that wrapper is unwrapped inside paragraphs (`gz/ingest/fulltext.py`,
with a test). On the 30 re-downloaded pages: all 6 gaps gone, no words lost, 16 pages from other outlets unchanged.
Those were about 2 pages per outlet, so other causes at other sites aren't ruled out.
**Articles already saved keep the broken text** (not rewritten).

App restarted 2:04 AM Nov 27 (no run in progress; page 200): CBS articles read from then on use the fix.

## All servers stopped (2026-11-27, 2:29 AM)

At the user's request, to start the next session fresh: app, chat server, embed server and usage sampler stopped with
`scripts/inbox.sh stop` (no run in progress; database check ok; ports free; no model on the GPU). **The trial was not
ended**: its setting is kept, and `scripts/inbox.sh start` resumes it. Nothing is collected or read while stopped, so
there is a **gap in the trial from 2:29 AM**; feeds may drop older items before the restart. Allow for the gap in the
one-day report and in anything measured per hour or per day.

## The group check goes live (2026-11-27, 2:55 AM; user: "make any changes ... all is fair game")

**Restarted 2:55 AM** with `scripts/inbox.sh start` (backup `data/backups/gz-20261127-025505.db` first). The trial's
gap ran 2:29 to 2:55 AM. From then on a match is shown only once the group check has approved it:

- **The frozen check** (`gz/pipeline/groupcheck.py`; prompt, schema and settings byte-identical to
  `data/choice-test/regroup/check.py`, the one that passed on 179 never-judged groups). It runs in the facts job after
  grouping, on the lines the page would show. Its answers are saved with the result (`group_check`), so a page doesn't
  change between builds. A later read reuses them for the same lines. One change: when the first ask leaves fewer than
  two outlets, the second isn't sent, because it couldn't bring a line back.
- **Fails closed:** a match with no verdict (call failed, or saved before the check) shows its lines as individual
  voices. Each run checks saved results whose page would show an unchecked match.
- **Two rules that only remove**, measured on the 377 practice groups with the saved answers. These groups are all
  seen, so this shows direction only:
  - *One line per outlet in a match.* Rows sharing one outlet's sentence no longer combine. All 4 combined rows of
    that shape were wrong, and no right group had an outlet with two lines. The repeat shows as "same sentence as
    above", an existing display.
  - *A line that is little more than a price leaves a match.* This is the price-line rule from refinement round 1.
  - Frozen check 3.8% wrong, 85.3% of right groups shown. With both rules: 2.1% wrong (6 of 280), 84.4% shown, the
    same in both saved runs. The price rule there ran after the check; in the app it runs before.
- Tried and dropped, on the same groups: requiring the two asks to name the same fact (no cutoff removes any of the
  6 left), a named fact with "or" (13 right, 1 wrong), and lines naming different weekdays (9 right lost, 1 wrong
  caught).

**First live run (#69, 2:55 to 2:59 AM):** 3 new matches, 3 shown. On saved results: 41 matches, 32 shown, 27 lines
to individual voices, 12.9 s (GPU). Previewed on a copy first (Claude's reading; these stories were seen before, so
this is not a test):
- Hidden as it should be: s162 "five tons" (the named fact was the blast, which only CBS's line states), s204
  "re-air last year's parade Thursday" beside "postponed to Saturday".
- **Still shown wrong:** s90 "The suspects were taken into custody": Monday's arrest beside Wednesday's return to
  custody after court (rule 14).
- Right matches lost: the Bears-Lions and Chiefs-Bills games (s3513), the earlier Miami overrun's five deaths and "the
  second overrun" (s706), Hasan's sentence (s350), the FinCEN breach (s452). This is the known cost of the check, the
  two-line groups the "second chance" candidate aims at.

App restarted again at 3:04 AM, between runs: any failure inside the group check (not only a model error) now hides
that match instead of failing the run's diff stage. No change to what is asked or shown.

**Can matches be shown with none wrong?** (user's question, 2026-11-27, 3 AM; saved answers, no new calls; groups all seen)
- Asking more doesn't help: both prompts, every line order, +2 rules: 2.3% wrong, 80% of right groups shown. The same 5
  or 6 wrong groups survive every setup.
- All 6 left by the shipped setup are two-outlet groups. Showing only matches that **3 or more outlets** state gives 0
  wrong of 78 shown (377 groups) and 0 of 25 (the 179), but only 24% and 16% of right groups. On the live saved
  results, 13 matches instead of 33. Read off these groups, so it needs its own test on new stories. Zero found isn't
  zero: 0 of 78 still allows a true rate up to about 4% (95%), and 0 of 25 about 12%.

**A second model as checker** (user's question, 2026-11-27, about 3:20 AM; practice groups, all seen; one GPU run each
with the frozen prompt, both line orders, + the 2 rules; files in `data/choice-test/second-model/`). Wrong shown,
right shown, on the 377 (the 179 in brackets):

| Setup | Wrong shown | Right shown |
|---|---|---|
| Qwen 4B only (live) | 2.1% (1.5%) | 84.4% (83.0%) |
| Qwen3.5-9B only | 2.6% (0.7%) | 92.2% (91.5%) |
| Gemma 4 E4B only / Nemotron E4B Q3 only | 1.5% / 1.9% | 82.5% / 81.6% |
| **4B and 9B must both approve** | **0.4% (0%)**: 1 of 271, a "label" case | **83.1% (81.0%)** |
| 9B decides, 4B listed the line once | 1.7% (0.7%) | 90.0% (89.5%) |
| 9B reviews what the 4B hid | 3.3% (2.1%) | 91.2% (91.5%) |
| All four must approve | 0% (0%) | 71.9% (71.9%) |

- The models are wrong on different groups with the same prompt, so the wrong ones that are left come from each
  model's blind spots more than from the wording.
- A reviewer that can only bring matches back adds its own mistakes. Requiring both to approve removed 5 of the 6
  wrong groups and cost 4 right ones.
- Cost: both fit on the dev GPU (10.5 of 16 GB). On the i5-8500T, 2.7 + 6 GB of models plus embed and app is at the
  10 GB hard limit, so it would mean swapping models within a run; not measured, nor is the 9B's CPU time.

**A team of small models?** (user's question, same night; LFM3 1.7B added, same method; `second-model/teams.py`).
Model sizes added together, wrong / right shown on the 377:
- LFM3 1.7B alone, 1.8 GB: 7.9% / 80.0%. With the 4B, both approving, 4.5 GB: 1.7% / 70.9%.
- 4B + LFM + Nemotron, 8.7 GB: all approve 0.9% / 64.4%; 2 of 3, 1.8% / 85.6%.
- 4B + Nemotron 6.9 GB: 0.8% / 75.0%. 4B + Gemma 7.7 GB: 0.4% / 77.5%. 4B + 9B 8.7 GB: 0.4% / 83.1%.
- So for the same memory, one stronger partner beat two small ones. A weak checker that must approve also refuses
  many right groups, and voting keeps the right ones without cutting the wrong ones.

## The pairs, tested (marks written 2026-11-27, 3:58 AM, before any of these runs)
User: "Run the reigning pairs through tests. Find the one that wins." The 4B (Qwen3.5-4B, the live check) with one of:
**Qwen3.5-9B** (Unsloth UD Q4_K_XL), **Gemma 4 E4B** (Q4_K_M) or **Nemotron 3.5 Bolt E4B** (UD Q3_K_XL). A line is shown
only if both models list it in both line orders (frozen prompt, temperature 0). The second model is asked only about
matches the 4B approved, so its decisions are the same with fewer calls. Every other model on the CPU gets
`--reasoning-budget 0`, as on the GPU.

**New stories, the deciding test:** at 3:55 AM there were none (311 articles since the Nov 26 copy, no story with 3+
readable outlets made only of them). It stays as written in notes.md (at most 5% wrong in every run, at least 75% of right
groups shown, none mixing stories, at least 80 shown), with the three pairs added beside the 4B and "second chance".

**Marks for tonight; a pair must meet all three:**
1. *Reliable* (GPU, the 377 practice groups, 3 runs of each second model against the 4B's 2 saved runs; groups seen,
   so direction only): in every run at most 5% wrong and at least 75% of right groups shown.
2. *Quick* (i5-8500T emulation: cores 0-5, 10 GB, one request at a time; the 8 timing stories): reading, the 4B check,
   one switch to the second model, its check and one switch back add at most 30% to reading alone, the same mark the
   4B check met (+21.0%). Reading alone and the 4B check are tonight's earlier timings (726 s; 879 s with the check).
   A run reads every story, then checks; the switch happens once per run, not per story.
3. *Light:* only one chat model loaded at a time. The bigger chat model's peak memory plus the embed server and the
   app (1.54 GiB, the trial's highest) stays within 8 GB (soft); 10 GB is the hard limit.

**Winner:** of the pairs that meet all three, the one with the most right groups shown when the second model's
answers come from the CPU, on the 179 test groups (the 4B's answers from its CPU run). Within 2 points: fewer wrong,
then faster. If none is quick enough, none wins for the homelab; the best on the GPU marks is reported for the dev
machine only. Either way, only the new-story test makes a pair the one in the app.

### Results (2026-11-27, 4:00 to 4:15 AM; files in `data/choice-test/second-model/`)

| Pair | 1. Reliable (3 runs, the 377) | 2. Quick (≤30%) | 3. Light (≤8 GB) |
|---|---|---|---|
| 4B + Qwen3.5-9B | **met**: 0.4, 0.4, 0.7% wrong; 83.1% right each run (the 179: 0% wrong, 81.0%) | **missed**: +38.1% | **missed**: 9.51 GB |
| 4B + Gemma 4 E4B | **met**: 0.4% wrong each run; 77.5 to 78.1% right (the 179: 0%, 76.5 to 77.1%) | **missed**: +30.2% | **missed**: 8.98 GB |
| 4B + Nemotron E4B | **missed**: 75.0, 75.3, **74.7%** right (0.8% wrong) | not run | not run |

- CPU check on the 12 matches the 4B approved in the 8 timing stories: 9B 24 calls, 118.9 s (4.95 s a call); Gemma
  22 calls, 62.1 s (2.82 s). Loading took 2.2 to 2.7 s, with the model files already in the page cache. Both figures
  are kind to the pairs: the first call after a switch was not counted, and a homelab short of RAM will usually
  load from disk.
- Peak memory of the second model's server: 9B 7.66 GB, Gemma 7.13 GB. The 4B's was 4.4 GB. Add the embed server
  (0.20 GB) and the app (1.54 GiB).
- **No pair wins for the homelab.** By the rule written beforehand, the best on the GPU marks is reported for the dev
  machine only: **4B + 9B** (0.4% wrong, 83% of right groups, against 2.1% and 84% for the 4B alone). On the homelab
  the 4B's check alone stays.
- Not tried, and it would need marks set first: running the second model with a smaller context. The check needs
  under 1,000 tokens, and the server was given the extraction's 4,096; that may be much of the extra memory.
  Gemma would still be at the time limit.
