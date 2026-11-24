# Extraction baseline

What the model should pull from one article, and how each fact must be shaped. This is the standard prompt
versions are written against and benchmarks are scored against. It is a baseline: add to it only once there
is a repeatable way to measure a change (see "How it is measured").

The pipeline decides what is useful. The diff stage matches facts across outlets (a fact two outlets both
report is corroborated), compares figures that share a label, and keeps attributed claims apart from facts.
Publishing dates and bylines come from the RSS feed, not from extraction.

## What to extract

An article is worth a handful of facts, in this order of priority:

1. **The event.** What happened, who did it, where, and when it happened (the event time, not the publish
   time). Always present, always first.
2. **Decisions and outcomes.** Actions by named actors: votes, rulings, orders, arrests, launches,
   resignations, deals, and what resulted.
3. **Quantities.** Counted or measured things: casualties, money, percentages, rates, sizes. Each has a
   label, a unit and a scope ("arrests, 14, in Houston, last week"). A date is never a figure; it belongs
   inside the sentence it dates.
4. **Attributed claims.** What named people or organisations say, allege, predict or deny, including
   press-release statements and each side of a dispute. Kept as claims with `who`, never as facts. An
   anonymous source is "Unnamed source".
5. **What happens next.** Deadlines, scheduled dates, next steps, pending decisions.

**Skip:** background and history (unless the event cannot be understood without it); unattributed opinion,
speculation and editorialising; scene-setting and colour; page furniture (bylines, publish and update times,
copyright lines, captions, "read more" and subscribe prompts); anything that needs outside knowledge; a
repeat of a fact already extracted.

## What each fact must be

- **Verifiable.** A short, verbatim quote that contains every name and number the fact states.
- **Self-contained.** The fact names its subject. No "he", "the company", "the incident": it must read
  correctly on its own and match the same fact in another outlet, because the cross-outlet match compares
  the fact sentences.
- **Atomic.** One claim per fact.
- **Faithful.** It says only what the quote supports, and keeps hedges ("allegedly", "at least", "could").
- **Correctly typed.** `fact` is stated as true by the article. `claim` is something a person or group says.
  `figure` is a counted or measured quantity.
- **Ranked.** Most important first; in breaking news, the newest development leads.
- **Right-sized.** Normally 3 to 5 facts. A thin or opinion piece gets fewer; zero is acceptable.

## By article type

- **Breaking news:** lead with the newest development; keep uncertainty and moving numbers ("at least 12 dead").
- **Opinion and analysis:** claims only, attributed to the author.
- **Review:** specs and prices as figures; the verdict as a claim by the reviewer.
- **Press release:** everything is a claim by the company.

## How it is measured

Today the bench scores whether a quote is real (the support check in `gz/pipeline/verify.py`), plus facts per
article, speed and memory. That does not say whether the facts chosen are the right ones. To measure this
baseline:

- **Coverage.** A hand-labelled set of about 20 articles lists the must-have items for each (the event, the
  main figure, the main claim). A prompt or model is scored on how many it covers.
- **Automatic shape checks**, cheap enough to run on every bench: a fact that starts with a pronoun or a bare
  "the incident"; a date used as a figure; a claim with no `who`; a fact with no event subject.

The prompt versions live in `gz/llm/prompts/` and are compared with `scripts/bench.py --prompt <version>`.
