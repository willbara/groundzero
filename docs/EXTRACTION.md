# Extraction baseline

What the model should pull from one article, and how each fact must be shaped. This is the standard the prompt versions
are written against and the benchmarks are scored against. Add to it only once there is a repeatable way to measure a
change (see "How it is measured").

The pipeline decides what is useful. Grouping matches facts across outlets, groups figures only when they are equal, and
keeps attributed claims apart from facts. Publishing dates and bylines come from the RSS feed, not from extraction.

## What to extract

An article is worth a handful of facts, in this order of priority:

1. **The event.** What happened, who did it, where, and when (the event time, not the publish time). Always present,
   always first.
2. **Decisions and outcomes.** Actions by named actors: votes, rulings, orders, arrests, launches, resignations, deals,
   and what resulted.
3. **Quantities.** Counted or measured things: casualties, money, percentages, rates, sizes. Each has a label, a unit and
   a scope ("arrests, 14, in Houston, last week"). A date is never a figure; it belongs inside the sentence it dates.
4. **Attributed claims.** What named people or organisations say, allege, predict or deny, including press-release
   statements and each side of a dispute. Kept as claims with `who`, never as facts. An anonymous source is
   "Unnamed source".
5. **What happens next.** Deadlines, scheduled dates, next steps, pending decisions.

**Skip:** background and history (unless the event cannot be understood without it); unattributed opinion, speculation
and editorialising; scene-setting and colour; page furniture (bylines, times, copyright lines, captions, "read more" and
subscribe prompts); anything that needs outside knowledge; a repeat of a fact already extracted.

## What each fact must be

- **Verifiable.** A short, verbatim quote that contains every name and number the fact states.
- **Self-contained.** The fact names its subject. No "he", "the company", "the incident": it must read correctly on its
  own and match the same fact in another outlet, because the cross-outlet match compares the fact sentences.
- **Atomic.** One claim per fact.
- **Faithful.** It says only what the quote supports, and keeps hedges ("allegedly", "at least", "could").
- **Correctly typed.** `fact` is stated as true by the article. `claim` is something a person or group says. `figure` is
  a counted or measured quantity.
- **Ranked.** Most important first; in breaking news, the newest development leads.
- **Right-sized.** Normally 3 to 8 facts. A thin or opinion piece gets fewer; zero is acceptable.

## By article type

- **Breaking news:** lead with the newest development; keep uncertainty and moving numbers ("at least 12 dead").
- **Opinion and analysis:** claims only, attributed to the author.
- **Review:** specs and prices as figures; the verdict as a claim by the reviewer.
- **Press release:** everything is a claim by the company.

## How it is measured

The bench scores whether a quote is real (the support check in `gz/pipeline/verify.py`), plus facts per article, speed and
memory. That does not say whether the facts chosen are the right ones. Two further measures:

- **Coverage.** A hand-labelled set of articles lists the must-have items for each (the event, the main figure, the main
  claim). A prompt or model is scored on how many it covers. The current set is 32 articles with 121 must-haves.
- **Shape rules**, cheap enough to run on every bench: at most 1 fact led by a pronoun or a bare "the incident", at most
  2 dates used as figures, and at most 3 claims with no named speaker, per run.

Prompt versions live in `gz/llm/prompts/`. Compare them with `scripts/bench.py --prompt <version>`, the screen with
`scripts/prompt_screen.py`, and the group-level test with `scripts/prompt_test.py`.

## The prompt in use

`[chat] prompt = "v14"` in `config/models.toml`. It is built on v4 (the first to meet the shape rules) with the item
limit raised to 8, then three line changes:

- v11: a claim's speaker is never empty; the article's own words say who did what.
- v14 (on top of v11): "a date or a year is never a value" on the figure field.

**Why v14.** At limit 8, v4l8 wrote up to 6 figures per run whose value was only a date ("2009", "May 2024"). v14 is the
only candidate that met the shape rule on every screen run (4 of 4), and it found the most shared facts across outlets
(19.5% against 13.9% for v4l8, ranges apart).

**Prompt screen, limit 8** (corpus of 57 articles, the 32-article label set, GPU, seeds 42, 1, 2, 3; mean [range]):

The coverage columns in this table were scored on the 117-item labels from before the 2026-12-10 audit and have not been
re-run; the model table in [MODEL_BENCHMARKS.md](research/MODEL_BENCHMARKS.md) uses the 121-item labels.

| Prompt | Change | All must-haves | Core events | Shape met | Shared facts found |
|---|---|---|---|---|---|
| v4l8 (fallback) | v4 wording, limit 8 | 79.0 [76.4–81.1] | 91.4 | 0 of 4 | 13.9 [11.8–14.5] |
| v11 | v4l8 + speaker rule | 83.3 [80.2–85.8] | 93.1 | 0 of 4 | 17.9 |
| **v14** | v11 + date-value rule | 81.4 [80.2–84.0] | 89.7 | **4 of 4** | **19.5 [17.1–21.1]** |
| v9 (re-run) | v8 lean, 8 facts, 240-character quotes | 85.1 | 91.4 | 2 of 4 (pronouns) | 15.8 |
| v15, v16, v17 | v14 variants | 81.1–83.5 | 87.1–92.2 | 1–3 of 4 | 16.8–17.4 |

v9's coverage lead comes partly from its longer quotes, and it breaks the pronoun limit. Asking for "as many as the
article warrants" on v4's text lowered coverage. v14 won on the shape rule and fact matching, not on coverage, where it
ties.

**Held-out test, v4l8 against v14** (40 stories never used in development, GPU, seeds 42–44, scored on the groups the page
shows after the group check; 250 groups judged blind):

| | v4l8 | v14 |
|---|---|---|
| Right groups shown per run | 89–94 | 88–104 (a tie by range) |
| Wrong shown | 0–2.2% (3 of 277) | 1.0–3.2% (6 of 290) |
| Items per article, output tokens | 6.82, 476 | 6.91, 481 (+1%) |
| Answers cut at 1,024 tokens | 0 | 0 |

A second judge (Claude Sonnet, blind re-judge of the same 250 groups) reproduced the numbers and found a tie. The judges
differ on 7 groups, all borderline. Counting a group wrong if either judge says so: v14 3.4% (worst run 4.4%), v4l8 1.4%.
The held-out set takes the stories with the most outlets first, so it may not carry over to 2–3-source stories.

**Adopted 2026-12-02.** Conditions: v4l8 stays as the fallback; watch the wrong-group rate in live use, since v14's is
nominally about twice v4l8's on this test.

Older prompts (v1, v4, v6, v8, v9 at limit 5) and the 2026-11-24 choice of v4 are in git history
(see the git history of this file).
