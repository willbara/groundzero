# Extraction baseline

What the model should pull from one article, and how each fact must be shaped. This is the standard prompt
versions are written against and benchmarks are scored against. It is a baseline: add to it only once there
is a repeatable way to measure a change (see "How it is measured").

The pipeline decides what is useful. Grouping matches facts across outlets, groups figures only when they are
equal, and keeps attributed claims apart from facts. Publishing dates and bylines come from the RSS feed, not from
extraction.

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
- **Right-sized.** Normally 3 to 8 facts (the limit is 8 since prompt v4l8). A thin or opinion piece gets fewer; zero is acceptable.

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

## The prompt in use

`[chat] prompt` in `config/models.toml` selects it. The default is **v4l8** since 2026-12-01: v4's wording with an item limit of 8 instead of 5 and `chat.max_tokens` 1024 (re-scored with the group check on 40 new stories, GPU, seeds 42–44: right groups shown 20–22 → 29–30 (+41%, ranges apart); wrong 1/64 (1.6%) → 3/92 (3.3%; one seed 2/31 = 6.5%); items per article 4.96 → 6.98; output 348 → 487 tokens; no answer cut at 1,024; GPU extraction +35%. CPU ×1.33 is from the first test, not re-timed. `scripts/limit_test.py`, `scripts/limit_score.py`, `data/limit-test/run1/`). v4 was chosen on 2026-11-24 by this rule,
fixed before the final runs: it must meet the shape rules above (at most 1 pronoun-led fact, 2 dates used as
figures and 3 claims without a named speaker per run), must not write more than 15% more output than the
current prompt, and then has the best all-must-haves coverage; ties go to the shorter prompt.

Scores (Qwen3.5 4B Q4_K_M, GPU runs, 58 articles, 18 hand-labelled, mean over seeds, today's gate):

| Prompt | Core events | All must-haves | Verified | Dropped | Output (kept facts) | Shape rules met |
|---|---|---|---|---|---|---|
| v1 (first) | 76% | 67% | 89.4% | 1.6% | 273 | no |
| **v4 (default)** | 92% | 83% | 87.5% | 4.5% | 262 | **yes** |
| v6 lean | 98% | 84% | 89.9% | 2.5% | 275 | no (6.4 unnamed claims) |
| v8 lean + shape lines | 98% | 81% | 89.9% | 2.8% | 273 | no (1.8 pronoun-led, 2.2 date figures) |
| v9 lean + shape lines, 8 facts | 94% | 88% | 87.9% | 3.8% | 418 | no, and 60% more output |

A second check, on how well each prompt's facts match across outlets (`scripts/diff_eval.py`, 10 stories), found
no prompt that beats v4. Details are in the older `notes.md` (`git show 64d2455:notes.md`).

Results are from one 18-article labelled set, so a gap smaller than the spread across seeds is a tie. v9's
extra coverage is real (its seed range does not overlap v4's) but costs 60% more output, which is CPU time.
