# The story summary

**`sum4` replaced `sum1` on 2026-12-25.** Two successive versions cut repeats substantially in blind comparisons.
The current code and default model still need a fresh blind test. The December tests also found distorted facts,
lost details and a timing overrun. See [Marks missed](#marks-missed).

The implementation is in `gz/pipeline/summary.py` and `gz/pipeline/shorten.py`.

## What it does

A card at the top of a story that tells it in about 20 seconds: at most 3 sentences, each from one outlet's line, from at
least 2 outlets.

- **Input:** the lines the story's Facts card shows, after the group check. At most 12, at most 3 from one outlet, in
  article-time order, each cut at 500 characters, with outlet, publication time and, for a claim, its speaker. A match is
  shown by its clearest line. The title once, as context. No article text.
- **The draft (one call):** up to 4 facts. For each the model names the fact, lists every line that reports it, and
  shortens the first of them into one sentence. Naming the fact and its lines is what stops most repeats.
- **Code check** (`shorten.fails`), against only the cited line. A sentence is refused when a number, name, quoted word or
  other content word isn't in the line; when a negation, hedge, condition or source is dropped, or a hedge or negation
  added; when a plan is told as done; when "near" a place becomes "at" it; when it is cut off, too long, or speaks as "we"
  outside quotation marks. Spelling differences (4% and 4 percent) pass, and lost commas and a lost source are put back.
- **A refused sentence** moves to another line that says the same in the same order, or gives way to an outlet's own whole
  sentence of that fact.
- **The header** says "Written by the local model", or "Written by API model" when an API server wrote the card. Which one
  is saved with the card, so changing the setting later doesn't relabel it.
- **The first sentence** must stand by itself and name what the story is about.
- **The repeat check (short calls):** the group check's question over the card's sentences, in both orders. If both answers
  put two sentences together, "is this the same news?" is asked both ways. A sentence is cut only when all four answers
  agree. The fourth fact, or an outlet's sentence of a fact not told yet, takes its place; a cut sentence never returns.
- **Invalid replies.** A malformed draft or failed check produces no card and saves no replies. A cut requires a
  boolean `true` in both confirmations. When the app rebuilds a summary it can reuse a valid draft, but it asks
  again for repeat verdicts saved before this validation.
- **Saved cards.** Each page build rechecks citations against the Facts card. A line with a time bound such as
  "will not open until June" keeps the source wording through the full date. The model can omit a trailing
  aside. If a saved card rewrote the bound, the page shows the source lines. Older `sum1` cards remain eligible until the story is read again.
- **Order:** a run takes 8 stories together through the group check, the drafts and the repeat checks, so the server keeps
  each call's instructions loaded.
- Settings, frozen with the prompts: temperature 0, seed 42, thinking off, up to 450 output tokens for the draft and 120
  for "same news?".

## Tests (2026-12-25)

Each set contained 83 different held-out stories with at least three articles read. One reader (Claude) judged
the candidate and `sum1` cards mixed together, without knowing which was which. After set 1, the wording,
lead and citation checks were tightened on development stories. The revision was frozen before set 2. Further
changes followed set 2, including asking the final repeat question in both orders.

| | Set 1 (83 stories) | Set 2 (83 stories) | Shipped `sum1`, same stories |
|---|---|---|---|
| Cards that repeat a point | 1 | 4 | 88 of 166 (53%) |
| With borderline repeats | 3 | 7 | 103 of 166 (62%) |
| Main development missing | 4 | 6 | 8 of 166 |
| Weak or older lead | 6 | 14 | 28 of 166 |
| No card | 0 | 2 | 0 |

The reader assessed fairness on set 1 only and judged two `sum1` cards and none of the new cards unfair.

The first version repeated a point on **1 of 83** cards, compared with 42 of 83 for `sum1`. The revised version
repeated a point on **4 of 81** cards, compared with 46 of 83 for `sum1`. Two stories in set 2 produced no new card.

Pooling the two versions gives 5 of 164 cards (3.0%), or 10 of 164 (6.1%) including borderline repeats. Across
those cards, 94% included the main development and 88% had a good lead. These figures describe the two trials.

The default model, Nemotron 3.5 Bolt E4B, had a separate, unblinded reading on set 2 only. Two or three of 81
cards repeated a point. On 84% of cards, the model wrote most of the sentences.

**Timing.** On an emulated i5-8500T, the app processed seven stories of four articles each in its usual order.
Both versions took 214 s per story. The group check fell from 16.6 to 14.1 s, and the summary rose from 19.6 to 21.7 s. The server's peak memory did not
change (5.0 GB). For a single story read on demand, the summary step rose from 20.7 to 31.9 s. That added about
15% to the time for reading and group checking alone, compared with about 10% for `sum1`.

### First live cards, and three checks added after them (2026-12-25)

The first 30 cards made by the live app were read against their lines, not blind: 2 clearly repeated a point (4 more were
close), 3 had a wrong or overstated fact, 2 had a line the story had moved on from, and 3 mixed stories (from grouping).
Code now checks for the wrong facts and the old lines; the prompts are unchanged.

- **Amounts and "might":** a "nearly", "at least" or "up to" the sentence left out is put back, or the sentence is refused.
  So is one that keeps a thing its line says only "might" be, or gives a name for an "it" the line explains only later.
- **Lines the story has moved on from** are not given to the model: "is expected to sign the farm bill" once a headline or
  matched line, no older, says it was signed, or "will attend" once one says the same person will miss it.
- **Effect:** the wording checks touch 6 of 1,660 saved drafts. The old-line check left out 16 lines in 351 stories, all
  rightly by my reading, after its first form also caught ongoing things ("will let schools"). 4 of 251 earlier cards change.
  The faulty farm bill, AI agency, box office and church service cards came out right when made again.

### Marks missed

- **Invented or distorted facts: 0.** The blind reading found 4 in 164 cards: a planned sentencing told as done, "at" for
  "adjacent to", a sentence cited to the wrong line, and one that changed what a tool does. The first three now have a code
  check; the fourth is a known limit. Broken or cut-off sentences in 5 cards were fixed the same way. The cards were read
  again after these fixes, but not blind, so **0 is not proven on new stories**.
- **No mixed card:** 1, from grouping.
- **Time, at most +10% per story:** +11.3% over reading and group check alone. `sum1` is +10.1% on the same stories.
- **Wrong cuts, at most 1 in 10 (set for this test):** 5 of 23 cut sentences were a distinct point. "Same news?"
  is now asked both ways. Of the 21 sentences still cut, all report the kept sentence's event, but 4 (2 in 10) carried a
  detail worth having, such as a dismissed case that could be refiled.
- A release test also asks for two readers. This had one.

### Tried and not adopted for `sum4`

- **Guessing copied text ahead** (llama.cpp `--spec-type ngram-simple`): at best 2 s faster a story, and only 2 of 6 replies
  were the same as without it.
- **A smaller prompt cache** (`cache_ram_mb` 192): saved up to 4 s on some stories and nothing on others. The shared order
  does the same job without a setting.

## Before another test

- Freeze the code, prompts, schema, model, settings and scoring before selecting stories. Report changes as separate
  trials and count stories with no card separately. Use unused stories and two blind judges
  who did not tune the prompt. Require at least 100 judged cards; with fewer, the result is inconclusive.
- Give the +10% time limit with the articles per story and the call order it was measured in: both move it.

# Earlier design: `sum1` (2026-11-30 to 2026-12-25)

## What it did

A card at the top of a story that tells it in about 20 seconds.

- **Input:** the lines the story's Facts card shows, after the group check. At most 12, at most 3 from one outlet,
  in article-time order, each cut at 500 characters, with outlet, publication time and, for a claim, its speaker.
  The title once, as context. No article text.
- **The call:** one per extracted story, after the group check. The model picks 2 to 4 lines and shortens each into
  one sentence, citing the line. It may not join facts from two lines.
- **Code check**, against only the cited line: every number, name and quoted word is in the line;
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
which lexical checks cannot see.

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
