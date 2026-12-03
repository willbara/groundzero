# The story summary

Last updated 2026-12-01. Code: `gz/pipeline/summary.py` (prompt, schema, settings, the code check; version `sum1`).
Plan and pass marks: [notes.md](../notes.md) §5 S. **Frozen and tested 2026-12-01: failed three marks (below).**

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
separates two wordings of one point from two points on one topic. Details: notes.md §5 S.
