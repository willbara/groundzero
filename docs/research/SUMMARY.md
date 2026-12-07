# The story summary

Status: **shipped as `sum1`; the frozen test failed three marks.** Parked for now. Code: `gz/pipeline/summary.py`.
The full earlier write-up is in the git history of this file.

## What it does

A card at the top of a story that tells it in about 20 seconds.

- **Input:** the lines the story's Facts card shows, after the group check. At most 12, at most 3 from one outlet,
  in article-time order, each cut at 500 characters, with outlet, publication time and, for a claim, its speaker.
  The title once, as context. No article text.
- **The call:** one per extracted story, after the group check. The model picks 2 to 4 lines and shortens each into
  one sentence, citing the line. It may not join facts from two lines.
- **Code check** (`sentence_fails`), against only the cited line: every number, name and quoted word is in the line;
  every other content word is too (same stem); negations and hedges stay; a claim keeps its speaker; at most 40 words.
- **Kept:** a failed sentence after the first is dropped, as is one reusing a line or repeating an earlier point: the
  same quotation (four or more words), a shared figure and name, or a claim by the same speaker naming the same two
  other people or places. A headline line is never shortened as prose, and a voice sentence that opens with a person
  pronoun after a claim by a named speaker is left out (it would read as that speaker). If the first fails, or fewer
  than 2 sentences or 2 outlets remain, the card shows the picked lines word for word, without the lines refused for a
  repeat or a dangling pronoun. Fewer than 2 lines or 2 outlets: no card.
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
changed since (the per-outlet cap and the picked-line fallback on 2 December, a speaker fix in `73d988a`, and the
headline, repeat and pronoun checks of 6 December), so the frozen test does not cover the shipped code exactly. Any new
claim needs a new test on new stories.

## Final tune (2026-12-06): more checks, replayed on the frozen cards

This change refuses a headline line as prose; leaves out a later sentence that quotes the same words (four or more),
shares a figure and name, or reports the same statement by the same speaker naming the same two other people or places;
and leaves out a voice sentence that opens with a person pronoun after a claim by a named speaker. A fallback to the
picked form does not put back a line refused for a repeat or a dangling pronoun.

Replayed on the 63 judged cards of the frozen test (the saved model replies, not a new call): **12 of 63 still repeat
(19%)**, down from 14. The two fixed cards are the repeated "Nobody's forcing anybody" quotation and the
two-leaders card; the borderline distortion (a shortened headline) and the "He hopes…" wrong referent are fixed
too. Written cards fall from 45 to 43 of 63 (68%), still above the 60% mark. No model call is added, so time and peak
RSS are unchanged.

This does not reach the 5% mark. The remaining repeats are paraphrases or mixed sentences (a repeat plus a new point),
which lexical checks cannot see. A second model call remains the only known route, and it needs approval and is over
the time cap.

## Tried and not adopted

- **`sum2` (2 December):** headlines left out of the input, a prompt preamble, and removal of a later sentence within
  cosine 0.95 of an earlier one. It fixed the distortion but still left 19 of 69 cards repeating (27.5%). Removing
  repeated input lines (cosine 0.87) cut 38% of the input and still left 15 of 70 (21%). The embedding similarity
  measures what a sentence is about, not what it says, so no bar separates one point worded two ways from two points.
- **`sum3` (3 December):** one call that selects distinct points and cites full sentences. It failed its screen:
  11 of 14 repeats still repeated, and one card read a speaker wrongly. Its scripts and tests were offline only and are
  not in the repo.
- **Deterministic repeat removal (6 December):** lexical overlap, quote matching and speaker/name matches were tested
  on the frozen cards. They fix the two literal cases above but cannot separate a paraphrase or a mixed sentence from
  a new point; a threshold low enough to catch them also drops honest sentences.

Options left for later, none approved: a model check after the draft (one more call, about +11.8% time by estimate),
a picked-only display (0% written cards, fails the 60% mark), or removing the card.

## Before another test

- Agree the article count the +10% time limit is measured against (the frozen figure is about 13% of extraction time at
  4.5 articles per story, about 10% at 5.9).
- Freeze the prompt, schema, settings and scoring before any test stories exist. Use unused stories and two blind
  judges who did not tune the prompt. Require at least 100 judged cards; with fewer, the result is inconclusive.

## Combined patch (2026-12-07): repeats by shared words, headlines by verbatim copy

Built from the 2026-12-06 patch above, plus a narrower repeat test and a narrower headline rule. Checked with no new
model call on recorded replies, and on two sets of stories that the rule was not tuned on (the second run is held out).

- **Repeat (`_same_point`):** two sentences, or two picked lines, make one point when they share 5 words in the same
  order, with at least two words that are not joining words. A shared name alone is not enough. Title lines are never
  compared with the body. Lexical overlap (4 shared stems at 40%) dropped distinct points on new stories, so it is gone.
- **Headline:** a title line may be written only as its own words (ignoring case, punctuation and quote marks). A
  shortened or rewritten headline is still refused as prose.
- **Pronoun:** the dangling rule covers "he" and "she" only. "They" after a claim can mean two people, as in
  "Kwan and his wife ... They are set to begin their calls".
- **Picked:** a repeated line is left out of the picked form, as in a written card.

| Set | Cards | Written, old → new | Changed cards | Judged |
|---|---|---|---|---|
| New stories, run 1 | 70 | 50 → 49 | 5 | 2 sentence repeats and 3 picked-line repeats removed |
| New stories, run 2 (held out) | 68 | 55 → 54 | 4 | 2 sentence repeats and 1 picked-line repeat removed; 1 distinct point lost (`s11354`, a takeover fact) |
| Frozen-test cards | 46 | 46 → 44 | 5 | 2 repeats; 1 quotation; 1 headline; 1 wrong referent |

Known limit: `s11354` (run 2) shares a bank name with the lead sentence and loses the buyer fact. The repeat test
cannot separate a name-heavy repeat from a name-heavy new fact. Repeats are not removed when they are paraphrases
with fewer than five shared words; the 5% mark is still not met.

### Model repeat check: tried, not adopted (2026-12-07)

After the drafted card, a second call (no reasoning, temperature 0, the card's sentences only) asks which later
sentences repeat an earlier one. Three prompts were run on the 147 combined cards that have two or more sentences
(recorded replies, no article text). Read by one reader (Claude):

| Prompt | Flags | Real repeats | New development (wrongly flagged) |
|---|---|---|---|
| 1: repeat means same fact | 21 | 11 | 10 |
| 2: repeat means main point already stated | 25 | about 16 | about 9 |
| 3: pairs, the earlier sentence named | 20 | about 12 | about 8 |

Sentences flagged by both 2 and 3: 17, of which about 12 are repeats and 5 are new developments (a pause, a blocked
ruling, a joint statement, a new battery fact). The model flags new developments as repeats even when told not to.

The check was not adopted: about 30% of its drops would remove a distinct point, against the rule that none may be
lost, and the repeat mark would still not reach 5%. A second call would also add prompt work to a summary step that
already sits at the +10% time cap (estimated from prompt size, not measured on the emulated CPU).
