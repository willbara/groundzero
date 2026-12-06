# The story summary

Last updated 2026-12-03. Code: `gz/pipeline/summary.py` (prompt, schema, settings, the code check; version `sum1`).
State and pass marks: [notes.md](../notes.md) §5 S. **Frozen and tested 2026-12-01: failed three marks (below).**

## What it does

A card at the top of a story, above Headlines, that tells the story in about 20 seconds.

- **Input:** the lines the story's Facts card shows (`verify.check_lines` after the group check): one line per
  matched group, each individual voice, and each claim whose sentence shows its speaker. At most 12 and at most 3
  from one outlet (changed 2026-12-02, see below), in article-time order, each cut at 500 characters, with the outlet name, the publication time and, for a claim, its
  speaker. The story title once, as context. No article text.
- **The call:** one per extracted story, after the group check (`facts_job.do_diff`). The model picks 2 to 4 lines
  and **shortens each one into one sentence**, naming the line it shortened. It may not join facts from two lines.
- **The code check** (`sentence_fails`), against only the line the sentence shortens:
  - every number, name and quoted word is in the line (a claim's speaker counts as in it);
  - every other content word is in the line (same stem);
  - a negation or hedge ("not", "could", "reportedly") on the part it keeps stays; none is added;
  - a claim keeps its speaker and a word like "said"; a line that says "according to", "said" or "reported" keeps
    such a word;
  - at most 40 words.
- **What is kept:** a failed sentence after the first is left out, as is one that uses a line already used, and one
  that shares a figure and a name with an earlier sentence (the same point twice). If the first sentence fails, or
  fewer than 2 sentences or 2 outlets are left, the card shows the chosen lines themselves, word for word
  ("picked"); if those lines are all from one outlet, one line from another outlet in the model's list (a matched
  line first) is added. Fewer than 2 lines or 2 outlets: no card.
- **Fails closed:** a failed call saves no lines; the page shows no card. On every page build, `recheck` keeps only
  lines the Facts card still shows; a written card that lost a line shows the rest as picked lines.
- Saved with the facts (`story_facts`, key `summary`); what failed the check is kept there for auditing and never
  reaches the page.

Settings, frozen with the prompt: temperature 0, seed 42, thinking off, up to 300 output tokens, JSON
`{"summary": [{"from": line number, "text": "..."}]}` with at most 4 items, no string length limit.

| Frozen | SHA-256 |
|---|---|
| `PROMPT` | `302eff4667b09f7093e8dd6d749aa25a6b1bdb4f3691602270ee3049a3afb737` |
| `SCHEMA` (JSON, sorted keys) | `9cb5b1d51c1d54af6e36b337b0390bc831fd07591615f2e7bff6f1abffc0f6d6` |
| `gz/pipeline/summary.py` | `566c945f670ec3cee0e2d65a6efb75ebd3405e2f5d0a09ad95152b518b2df333` |

Change any of these only with a new test on new stories.

## How it was tuned (2026-12-01)

On the 66 stories with saved facts in a copy of the inbox (GPU, `scripts/summary_eval.py`; results in
`data/summary-test/`). These stories are not used for the test.

1. **Sentences written from up to 3 lines, word-share check (≥ 0.65 of content words in the cited lines):** 40 of
   66 cards passed as written; **5 of about 110 shown sentences distorted** the source: an earlier event made of the
   current one ("had previously paused"), two details fused into one ("a device guarded by Malachi von Doom"), one
   person's words given to two, an invented purpose ("to prevent future phishing attempts"), and witnesses joined
   to a different line's incidents. Four of the five joined facts from two lines.
2. **One line per sentence, every word in the line:** 49 of 66 written, 13 picked, 4 no card. Every shown sentence
   was read against its line: none distorted it. The catches include an invented middle initial, a name filled in
   for "there", outlet names and publication times written as facts, a dropped "according to", and a claim written
   as fact. Most rejections are harmless paraphrases ("broke into" for "broken into") the check cannot tell apart.
3. Tried and dropped: asking for at most 25 words (the model paraphrased more; 37 of 66 written); a word-share rule
   for repeats (true repeats 0.44–0.71, different points up to 0.75).

Known weakness: **repeats.** Two lines from different groups often make the same point, and the model picks both
despite the prompt. The figure-and-name rule catches some; on the tuning set about 1 in 10 written cards still
repeats a point (pass mark: at most 5%).

GPU time: median 0.9 s per story.

## The test (run 2026-12-01): failed three marks

70 new stories (3+ independent sources, never extracted, all first seen before the cut-off), extracted, support-
checked, group-checked and summarised by today's code on a copy of the inbox (`scripts/summary_test.py`; results in
`data/summary-test/test1/`: `run.json`, `judged.json`, `rerun-gpu.json`, `rerun-cpu.json`). Judged by Claude, one
judge, against the lines; the model's and the baseline's cards were judged side by side, so not blind.
One story is left out of the card marks: its lines lack the core event.

| Mark | Result | |
|---|---|---|
| Shown picked lines are exact source sentences | yes (code) | pass |
| Invented or distorted facts, claims as fact, wrong speakers: 0 | **1 borderline distortion** in 140 written sentences (s14027: "AI agents become the new customers" shortened to "AI agents are becoming the new cloud platform shift"); 0 invented, 0 claims as fact, 0 wrong speakers | **fail** |
| No card mixes stories or developments | **2** (s13013: the crypto finding and the training delay; s13675: Spotify Wrapped and Amazon Music). Both come from the story's own lines: the Facts card shows the same mix | **fail** |
| Main development included, ≥ 90% | 61/63 = 96.8% | pass |
| Leads with the newest development, ≥ 80% | 57/63 = 90.5% | pass |
| Repeats a point, ≤ 5% | **14/63 = 22.2%** (written cards: 10/45) | **fail** |
| Fair summary a reader can trust, ≥ 90% | 58/63 = 92.1% | pass |
| Written as the card, ≥ 60% | 46 of 64 cards = 72% (18 picked, 6 no card) | pass |
| One call per story, none on page loads or unchanged stories | yes (tests) | pass |
| Time on the emulated i5-8500T, ≤ +10% per story | median 15.9 s per call (1,350 tokens in, 150 out) = **+10.0%** against 26.8 s × 5.9 articles | at the limit |
| Peak RSS not higher | chat server peak 4.8 GB (2.1 GB anonymous); the 4.4 GB extraction figure was not measured the same way | inconclusive |
| Beats the no-model baseline on main development and order | on the 51 stories both have: main 49 vs 50 (tie), lead 45 vs 24 (88% vs 47%) | order yes, main tie |

Reliability: the same 70 requests sent again on the GPU gave the same form 68 times and the identical card 59 times
(84%). GPU time: about 1 s per story.

What failed, and where it comes from:
- **Repeats** are the main failure. Two outlets' lines that make the same point but were not matched by the diff and
  group check both reach the model, and it picks both despite the prompt.
- **Mixed cards** come from story grouping (§5 B): the summary can only be as clean as the story's lines.
- **The distortion** shortened a headline (an "Exclusive:" teaser). Headlines are compressed already; shortening
  them again is where meaning went.

## Change after the frozen test (2026-12-02), not re-tested

Story s15408 (a death with 23 articles from about 13 outlets) had no summary: the 12-line list was 7 lines from
Business Insider, 4 from NBC and 1 from NPR (the earliest articles come first), the model took its three sentences
from Business Insider, and the card needs 2 outlets. 8 of 59 saved stories failed that way. Two changes, neither
touching the prompt (its hash test still holds) or the check on a written sentence:
- `lines_of` lets one outlet put at most `PER_OUTLET` = 3 lines in the list (matched lines first, then reading order).
- `as_picked` adds one line from another outlet (matched first) when the lines the model cited are all from one.
It was run on the saved facts of the 8 stories (lists now span 4 or more outlets) and in unit tests, **not** on the
model: the sum1 marks (written 72% etc.) were measured on the old lists. Re-test with the sum2 work in  S.

## Candidate `sum2` (2026-12-02): not adopted

`summary.CANDIDATE` ("sum2", beside `sum1`, which ships): headline lines left out of the input, a prompt preamble
(copy cited names exactly, use lines from two outlets) and removal of a later sentence within cosine 0.95 of an
earlier one. On test1's saved inputs (GPU) it fixed the distortion (no headline is shortened) and left no story
without a card, but **19 of 69 cards still repeat a point (27.5%; mark 5%)**. Removing repeated lines from the
input instead (cosine 0.87, the only bar that could reach the mark) cut 38% of the input lines and still left 15 of
70 repeat cards (21%). e5 similarity measures what a sentence is about, not what it says, so no embedding bar
separates two wordings of one point from two points on one topic. Details below.

## Embedding trials on repeats (2026-12-02)

- [~] Repeats (22%, mark 5%): drop a later sentence whose embedding is too close to an earlier one (removal only;
  the embed server is already running). Set the bar on the tuning set and the test1 stories, not on new ones.
  **Built and measured 2026-12-02; the rule cannot reach the mark.** `sum2` (`summary.CANDIDATE`, beside `sum1`,
  which still ships): `remove_repeated_sentences` at cosine 0.95, plus a prompt preamble (copy cited names exactly,
  use two outlets). On test1's saved inputs (GPU, headline lines dropped as `sum2` does): 53 written, 17 picked, no
  story without a card (sum1: 45/18/6). Judged by Claude, same rule as test1: **19 of 69 cards still repeat a point
  (27.5%)**; of test1's 14 repeat cards, 4 are fixed and 10 remain. No cosine bar separates them: at 0.95 it reaches
  1 of the 19; at 0.89 it reaches 14 but cuts a sentence from 6 good cards and still leaves 5 (7%). 4 of the 19 are
  picked cards, so the repeat is already in the line list the model gets. **Not frozen. All 66 stories with saved
  facts in the backup appear in `tune-final.json`, including the 53 outside the later 13-story replay.** Next
  candidate to try: drop repeats from the *input* list (`lines_of`), where both forms get them, before any model
  call. Results: `data/summary-test/sum2-test1-gpu.json`.
  **Tried 2026-12-02 (approved); fails.** Input lines do not separate either: a cited pair of input lines ≥0.89 is in
  14 of the 19 repeat cards but also 8 of the 51 others, and 62 of 70 stories have such a pair. Only a bar of 0.87
  could reach the mark even in the best case, and it removes 38% of the input lines (749 → 464) and 49 of 264
  outlets. Run at 0.87 on test1's inputs (GPU; `data/summary-test/sum2_inputdedup.py`, results
  `sum2-inputdedup087-test1-gpu.json`): 51 written, 19 picked; judged by Claude with the same rule, **15 of 70 cards
  still repeat a point (21%; 11 if the four borderline "died" / "announced his death" pairs pass)**. Most repeats
  are two outlets' wordings of one point ("met… constructive" / "called the meeting productive"); e5 cannot tell
  them from two points about one topic. No embedding rule is left to try; the next option would be a model check
  (rule 7: needs my approval and CPU numbers).

## Repeated points: the `sum3` design (2026-12-03)

**Try one change to the existing summary call.** Ask it to select distinct points before shortening the lines.
Give it a concrete example of keeping the new clause when a source sentence also repeats an earlier point.
Use that same call to pick full source sentences for the fallback. Stop if the candidate cannot meet the quality
marks within +10% CPU time per story. The main risk is that the 4B model drops a useful detail or changes its
meaning while trying to remove a repeated clause.

**What repeated in frozen `sum1`.** I read the displayed sentences and their citations for the 14 cards flagged
in `data/summary-test/test1/judged.json` and `run.json`. There were 14 repeats in 63 judged cards (22.2%), 10
written and 4 picked. Each card counts once. I counted a shared assertion even if the wording or attribution
changed. Merely naming the same event does not count. For cards with a literal anchor, I counted the anchor first.

| Type | Count | Cards and repeated points |
|---|---|---|
| Paraphrase of one point | 7 | `s13220` Apple Music Replay launch, `s12453` Google SMS verification, `s15756` Meta's local events app, `s12707` the cryptography group's formation and purpose, `s15788` Google's Favorites rollout, `s15410` Pike's move out of the infirmary, `s15211` Trump's account of his and Eisenkot's views on Iran |
| Repeat in a sentence that adds a distinct point | 4 | `s15412` MLB lockout plus the salary-cap dispute, `s12950` the Cleveland dinner plus George's storyline, `s13700` leaked Razr images plus the display crease, `s14782` router incompatibility plus the copper-to-fiber upgrade |
| Literal anchor | 3 | `s16165` Michael Caine's name and age at death, `s15424` the 419–4 vote, `s12902` the repeated Braff quote |

`s12453` is borderline. I treated the vague mention of further account-safety improvements as context. Counting it
as a distinct point gives 6/5/3. At 63 cards, at most 3 can repeat, so at least 11 of these cases need fixing at the
same coverage. Perfect literal-anchor rules alone would leave 11/63 (17.5%). A name, tally or quote can also recur
in a genuinely different development. The saved embedding trials support dropping that approach. Output filtering
left 19/69 repeated cards. Input filtering left 15/70 and discarded 38% of the input lines.

**Options and cost.** The freeze recorded 15.9 s per summary (+10.0% against 26.8 s × 5.9 articles), with peak chat
RSS of 4.8 GB (2.1 GB anonymous). The extraction RSS figure of 4.4 GB used a different measurement, so extra peak
RSS is unresolved. All CPU figures below refer to dev-machine emulation. The real i5-8500T has no timing here.
Keep CPU only, one extraction call per article, thinking off and claims grounded in visible text. The group check
and existing story summary have approved scopes. A new call requires approval.

**Change the existing call**

- Choose distinct points in reading order and then shorten one checked source line per point. The model can catch
  paraphrases and literal anchors at selection and remove a repeated clause while keeping the new point. A false
  match can lose an update, a differing figure or a distinct statement. Editing can distort meaning or attribution
  even with the current word checks.
- One summary call, zero extra. **Estimate** about 15.9 s (+10%) if the request and reply stay near the frozen
  workload. Any increase above +10% breaks the mark. Use the same loaded model and context cap, with zero extra
  model weights and an unmeasured change in peak RSS.
- Replay the 14 repeat cases and 14 clean controls on CPU. Stop if more than 3 of the 14 repeats remain unresolved,
  a control loses a distinct main or newest point, a hard quality mark fails, or the candidate misses the CPU mark
  after trying the existing 8-line/300-character option on tuning stories.

**Separate model repeat check**

- After the draft and code checks, send one request with both forms' displayed sentences and citations. Ask for
  earlier and later IDs and whether the repeat is full or partial. This can detect all three types. Drop a full
  repeat. Keep a flagged mixed sentence unless a checked alternative already carries its new detail, so some
  partial repeats remain. Dropping a mixed sentence can erase the detail. A false positive can erase a correction
  or a different speaker's statement. The checker can mislead by selection. Its own wording stays off the page.
- Two summary-related calls, one extra. **Estimate** about +2.8 s for a short checker call using the recorded
  2.5 min / 54 group-check asks as a proxy. A different request length could change the cost. **Estimated total
  18.7 s, +11.8%. This breaks +10% on top of the existing summary.** Running serially on the same 4B adds zero
  model weights, with an unmeasured peak RSS change. The recorded 4B + 9B group-check run peaked at 9.5 GB.
- If approved, replay the 14 saved repeat cards and the controls. Check whether the removals keep the new details
  and time the checker separately. The original call would have to save enough measured CPU time to fund the new
  check, including if it runs only on some stories.

**Outlets' sentences only**

- The existing setting shows the full source lines, including repeats the shortening may have cut. A picked-only
  call could return ordered line IDs and avoid paraphrases and literal anchors by choosing one source per point.
  It can avoid a mixed repeat only when another full line delivers the new point cleanly. The no-model version
  uses the baseline, matched lines first and newest publication first within that set. Exact-copy removal and
  approved groups catch some repeats. Paraphrases, mixed clauses and anchors across groups can still recur.
  Exact article-bound sentences prevent invented wording. Selection can omit the main event, lead with stale
  news or put unrelated points together.
- The existing switch keeps one call, the measured +10.0% and the same model memory. IDs only also keeps one
  call. **Estimate** about 8 s (+5%) using the frozen CPU rerun's 6.7 s median prefill and about 60 ms per
  generated token for an assumed 20-token reply. No-model pick uses zero summary calls and zero summary inference
  time. Both add zero model weights. App CPU and RSS for picking lines and peak RSS for IDs only are unmeasured.
  A picked-only release gives 0% written cards and fails the 60% written mark.
- Score saved source lines in place of written text and replay `summary_test.py`'s baseline from `test1/run.json`
  without a chat call. Count repeats, missing main events and stale leads. For IDs only, use the same 28-card
  screen, including the four mixed cases.

**Remove the Summary card**

- Removes exposure to all three repeat types and to invented summary text. Readers lose the short overview and
  find the main and newest developments in Headlines and Facts.
- Zero summary calls, saving the measured 15.9 s representative summary call. Zero added summary inference or
  model RAM. Peak stack RSS savings are unmeasured because extraction still loads the same model.
- The existing card marks already rule it out as a summary. If removal is considered, a blind read of saved
  story pages with the card hidden can test how quickly readers find the main and newest developments.

Cost references are [the summary test](docs/SUMMARY.md#the-test-run-2026-12-01-failed-three-marks),
`data/summary-test/test1/rerun-cpu.json`, [the CPU replay](docs/TRIAL.md) item 17, and
[the group-check runs](docs/GROUP_CHECK.md). For either one-call option, measure the peak before claiming a RAM
pass. The whole stack has an 8 GB soft limit and a 10 GB hard limit (§2).

**Design for the one-call trial**

- Compare candidate lines by what they explicitly assert about an action, outcome or statement. In the prompt
  example, two outlets report that a signal failure closed a rail tunnel. A third says, “After the rail operator
  closed the north tunnel, the city said buses would replace trains through Friday.” Choose one closure account
  and keep “The city said buses would replace trains through Friday” from the third line. A later reopening is
  a separate development. Leave out the repeated clause only when the rest can stand on its own with its subject,
  speaker, qualifying words and time intact. When it cannot, choose another checked line or stop at two sentences.
  Keep the reply to cited prose and line IDs.
- Use the capped, checked Facts lines from `summary.lines_of` after the existing group check, with the story title
  as context. Skip headline lines for prose, as `sum2` did for the frozen distortion. Each written sentence cites
  one line and passes `sentence_fails`, including the speaker and quote checks. Only words the model was shown
  can support the shortening. Save and recheck citations as in `sum1` on this branch. Keep the current extraction
  and group-check settings, request caching and zero calls on page loads or unchanged requests. A failed request
  produces no card.
- Have the same response return an ordered list of IDs for an optional picked card. The model selects independently
  for the full sentences it was shown, since a full line can repeat a point that its shortening leaves out. Plain
  code checks the IDs, exact article-bound text, two outlets and the two-to-four-line limit. The fallback and the
  Outlets' sentences display use that list. If rechecking leaves too few valid lines or outlets, hide that card.
  Adding a line solely for outlet count can reintroduce repeats. This can reduce card coverage, so count every
  blank and every missing main development. Remove prompt text to pay for the new instructions and IDs, and
  measure rather than counting tokens as time saved.

**First screen (approved 2026-12-03)**

- Compare the offline-only `sum3` candidate with current `sum1`. Use the 14 frozen `test1` repeat cases and 14
  non-repeat controls, each with 10 originally written and 4 originally picked cards. Within each original form,
  take the non-repeat stories with the lowest SHA-256 of the UTF-8 story ID. Freeze those inputs and both prompts
  and schemas before sending any request. Run the same stories in the same order in each CPU emulation block,
  restarting chat between blocks. Use seed 42 and the same model and settings, with fresh replies for both arms.
  This approval covers summary calls for this screen only.
- **Judge later on the candidate.** At most 3 of the 14 repeat cases still repeat a point. No clean control card
  loses its main or newest development. Zero invented or distorted facts, claims written as fact or wrong speakers.
  A card that disappears despite enough distinct lines does not count as a repeat fixed. Keep the shuffled cards
  blind and the answer key separate.
- **Measure now.** The candidate median wall time per call must be no higher than `sum1`'s in this run. Record
  request timings and chat peak RSS. Leave the app on `sum1`.

**Open before any final test.** Agree which article count the +10% time limit is measured against. The frozen
15.9 s summary takes about 13% of extraction time at `test1`'s 4.5 articles per story (26.8 s each), versus about
10% at the 5.9 benchmark reference. Confirm who judges and whether enough eligible stories survive the exclusions.

## `sum3` screen (2026-12-03): failed

Claude judged all 56 cards and saved the verdicts before opening the
key (`data/summary-test/screen1/verdicts-claude.json`). One judge, who had seen which stories repeated before.

| Mark | Result |
|---|---|
| ≤3 of 14 repeat cases still repeat | **Fail:** 11 do (8 counting only sentences that add nothing). `sum1` repeated on all 14 |
| No wrong fact or speaker | **Fail:** on `s12453`, "his X post … his account" now reads as Pichai's; the user is never named. `s13658`'s "It did not disclose the terms" reads as The Information in both arms |
| No control loses its main or newest point | No new loss. Neither arm says the Star Wars teaser came out (`s13764`) |
| Median call time no higher than `sum1`'s | Met: 14.4 s against 14.5 s, with a median 20 more output tokens a story; a tie |
| A vanished card isn't a fix | No card vanished; no failed request |

- The separate pick for full sentences did nothing: in all 28 replies it copied the written sentences' line numbers.
- Of the 11 remaining repeats, 7 are on written cards.
- Claude also found repeats on 5 of the 14 "non-repeat" controls in each arm, some on `sum1` cards identical to
  ones `test1` passed, so the 22.2% repeat rate is probably too low.
- The candidate and the screen runner are offline only (`scripts/summary_repeat_candidate.py`,
  `scripts/summary_repeat_screen.py`, tests in `tests/unit/test_summary.py`); uncommitted.

This ends the one-call trial. All 28 screen stories are now seen, so passing on them would prove nothing by itself.

## Before another test

Written for `sum3`; the marks and method carry over to the next candidate.

1. **Tune on seen cases.** If the candidate survives the first screen and further work is approved, include the
   previously judged distortion and mixed cards in the expanded replay along with the 13 known `sum2` stories,
   using their pre-cut-off saved inputs. Run the expanded set at seeds 42, 7 and 123, counting overlapping outcome
   ranges as ties (§2). Review distinct details lost and any unsafe fallback at each seed. Freeze the winning
   prompt, schema, settings, source handling, cache version and scoring sheet with hashes before opening test
   inputs. The final uses the shipping seed 42.
2. **Use unused stories.** On a disposable copy of `data/backups/frozen/final-pool-2026-12-02.db`, draw up to 120
   stories with at least 3 independent sources, using sampling seed 20261202 and proportional draws across 3, 4 and 5+
   outlets. Extend the sampling window back to `2026-11-25T00:00:00Z` to reach the sample size. Use each story's
   usual extraction window. Exclude every story containing an article with missing `first_seen_at` or
   `first_seen_at >= 2026-12-02T06:00:00Z` before loading text. Exclude prior runs and the reserved stories via
   story IDs and article URLs, including both fact-test splits and the tuning corpus. The metadata count after
   those manifest exclusions is at most 136 with 3+ feeds (5 in the existing 72-hour sample window) before copy
   detection and further prior-use checks. Freeze the eligible manifest before generation. Exclude all 66 stories
   covered by `tune-final.json`. Use SQLite read-only for frozen originals and `gz.db.Database` only on the pruned
   working copy.
3. **Fix denominators and marks.** Require at least 100 judged main-mode cards from distinct stories. Count repeats
   per shown card, with multiple repeats in one card counting once, and include both written and fallback cards.
   Report every no-card story and why, and separately count cases where checked inputs lack the core event, as
   `test1` did. Score the source-only display against the picked marks as well. Require **≤5% repeats, 100% exact
   picked source sentences with their actual outlets, zero invention or distortion, zero claims turned into facts
   or wrong speakers, zero mixed stories or developments, ≥90% main development, ≥80% newest lead, ≥90% fair,
   and ≥60% written among shown cards**. Require the existing call limits, **≤+10%** summary CPU time per story
   and **no higher peak RSS** on matched measurement. Beat the deterministic no-model pick on both main and lead
   on the same stories where both show a card, with ties failing, and report coverage for both. Also report main
   and lead across all stories with a core event, counting blanks as misses. A shown mixed card blocks release
   even when the mix originated upstream. With fewer than 100 judged cards, call it
   inconclusive. At 100, 5 repeats meets the observed mark but has a one-sided exact 95% upper bound of about
   10.2%. With 0 or 1 repeats the upper bound is below 5%. Report the interval alongside the fixed mark. The
   earlier 50-card minimum alone cannot establish a rate below 5% at that confidence even with zero observed.
4. **Judge blind.** Use two human reviewers who did not tune the prompt, with the owner or a third reader
   resolving disagreements before unblinding. Establish the main and newest developments from the eligible
   source lines before reading any cards. Give reviewers independently shuffled cards with anonymous IDs, their
   checked source lines and attribution. Hide versions, settings, seeds, original verdicts and other arms' cards
   for the same story. Source wording can hint at the form. Record the specific repeated assertion or distinct
   detail lost, judge each shown sentence against its citation, then the entire card. Lock decisions before
   joining them to the manifest. Compare dropped and missing material afterwards using the same source rubric.
5. **Budget the model-on window.** **Estimate** about 15 min for the first screen's 56 calls at 15.9 s each, and
   about 42 min total through the three-seed replay of up to 44 seen stories, reusing saved inputs. **Estimate** about 5.2–6.4 h
   for a 120-story CPU final, including about 32 min of summary calls. Use the recorded 26.8 s/article and 4.5
   articles/story on `test1` (316/70) or the 5.9 benchmark reference, plus the recorded group-check proxy of 19.1
   s/story (153 s/8 stories) and 15.9 s per summary. Run extraction and group check once per held-out story, then
   score against the free baseline. **Estimate** another 1.5 h for a paired 15-story seen benchmark with and
   without the candidate, using the same workload figures. On the same emulation profile, restart between arms
   and measure the same time and peak RSS fields for app, embed and chat. Use extraction time as the denominator
   for the original +10% mark and report end-to-end time as well. Budget **about 7.4–8.6 h estimated** altogether
   if every stage runs, excluding setup and human judging. The first screen can end the trial in minutes. Real
   i5-8500T model-on time is unknown.

**Decisions after the screen.** Resolve the article count, reviewers and eligible story count before authorizing
any final test. If the one-call
candidate fails, stop work on written summaries under this brief. A picked-only or no-card release would change
the display goal. A checker needs explicit approval for the additional call and measured savings that pay for it
under the same +10% cap.
