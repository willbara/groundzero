# The story summary

Status: **shipped as `sum1`; the frozen test failed three marks.** Parked for now. Code: `gz/pipeline/summary.py`.
Plan and marks: [notes.md](../notes.md) §5 S. The full earlier write-up is in git history at `91fa4aa` (`docs/SUMMARY.md`).

## What it does

A card at the top of a story that tells it in about 20 seconds.

- **Input:** the lines the story's Facts card shows, after the group check. At most 12, at most 3 from one outlet,
  in article-time order, each cut at 500 characters, with outlet, publication time and, for a claim, its speaker.
  The title once, as context. No article text.
- **The call:** one per extracted story, after the group check. The model picks 2 to 4 lines and shortens each into
  one sentence, citing the line. It may not join facts from two lines.
- **Code check** (`sentence_fails`), against only the cited line: every number, name and quoted word is in the line;
  every other content word is too (same stem); negations and hedges stay; a claim keeps its speaker; at most 40 words.
- **Kept:** a failed sentence after the first is dropped, as is one reusing a line or sharing a figure and name with an
  earlier one. If the first fails, or fewer than 2 sentences or 2 outlets remain, the card shows the picked lines word
  for word. Fewer than 2 lines or 2 outlets: no card.
- **Fails closed:** a failed call saves nothing and the page shows no card. Each build rechecks the citations against
  the Facts card.
- Settings, frozen with the prompt: temperature 0, seed 42, thinking off, up to 300 output tokens, at most 4 items.

## Frozen test (2026-12-01): failed three marks

70 new stories, 3+ sources, never extracted before. Judged by one reader (Claude), not blind: written and picked cards
were judged side by side with the no-model baseline.

| Mark | Result |
|---|---|
| Invented or distorted facts, claims as fact, wrong speakers: 0 | **Fail:** 1 borderline distortion in 140 written sentences (a headline shortened again) |
| No card mixes stories or developments | **Fail:** 2 mixed cards, both from the story's own lines |
| Repeats a point, ≤ 5% | **Fail:** 14 of 63 (22%) |
| Main development ≥ 90%, newest lead ≥ 80%, fair summary ≥ 90% | Pass: 97%, 91%, 92% |
| Written as the card, ≥ 60% | Pass: 72% |
| Time, ≤ +10% per story on the emulated i5-8500T | At the limit: +10.0% |
| Peak RSS not higher | Inconclusive |

Repeats are the main failure: two outlets' lines making one point both reach the model, and it picks both. Mixed
cards come from grouping. The distortion came from shortening a headline.

**The freeze no longer matches the code.** The hashes recorded on 1 December describe that freeze. `summary.py` has
changed since (the per-outlet cap and the picked-line fallback on 2 December, and a speaker fix in `73d988a`), so the
frozen test does not cover the shipped code exactly. Any new claim needs a new test on new stories.

## Tried and not adopted

- **`sum2` (2 December):** headlines left out of the input, a prompt preamble, and removal of a later sentence within
  cosine 0.95 of an earlier one. It fixed the distortion but still left 19 of 69 cards repeating (27.5%). Removing
  repeated input lines (cosine 0.87) cut 38% of the input and still left 15 of 70 (21%). The embedding similarity
  measures what a sentence is about, not what it says, so no bar separates one point worded two ways from two points.
- **`sum3` (3 December):** one call that selects distinct points and cites full sentences. It failed its screen:
  11 of 14 repeats still repeated, and one card read a speaker wrongly. Its scripts and tests were offline only and are
  archived on the Seagate drive (`archive/2026-12-06-sum3-uncommitted`), not in the repo.

Options left for later, none approved: a model check after the draft (one more call, about +11.8% time by estimate),
a picked-only display (0% written cards, fails the 60% mark), or removing the card.

## Before another test

- Agree the article count the +10% time limit is measured against (the frozen figure is about 13% of extraction time at
  4.5 articles per story, about 10% at 5.9).
- Freeze the prompt, schema, settings and scoring before any test stories exist. Use unused stories and two blind
  judges who did not tune the prompt. Require at least 100 judged cards; with fewer, the result is inconclusive.
