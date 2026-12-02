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

`[chat] prompt` in `config/models.toml` selects it. The default is **v14** since 2026-12-02 (see "Prompt search at limit 8" below); v4l8 is the fallback. v4l8, the default from 2026-12-01, is v4's wording with an item limit of 8 instead of 5 and `chat.max_tokens` 1024 (re-scored with the group check on 40 new stories, GPU, seeds 42–44: right groups shown 20–22 → 29–30 (+41%, ranges apart); wrong 1/64 (1.6%) → 3/92 (3.3%; one seed 2/31 = 6.5%); items per article 4.96 → 6.98; output 348 → 487 tokens; no answer cut at 1,024; GPU extraction +35%. CPU ×1.33 is from the first test, not re-timed. `scripts/limit_test.py`, `scripts/limit_score.py`, `data/limit-test/run1/`). v4 was chosen on 2026-11-24 by this rule,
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

## Prompt search at limit 8 (2026-12-02;  N item 8)

Every candidate is v4l8 or v9 changed by exact line swaps (`gz/llm/prompts/v11.py` to `v17.py`). Screen: the corpus
(57 articles, the label set now 32 articles and 117 must-haves), GPU, seeds 42, 1, 2, 3, mean [min–max]
(`scripts/prompt_screen.py`). Fact matching: the 10 probe stories, five seeds (`scripts/diff_eval.py`, before the
group check).

| Prompt | Change | All must-haves | Core events | Shape met | Out chars | Rows true | Shared facts found | Core found (probe) |
|---|---|---|---|---|---|---|---|---|
| v4l8 (fallback) | — | 79.0 [76.4–81.1] | 91.4 [89.7–93.1] | 0/4 (dates 6, no speaker 6) | 1,108 | 92.7 | 13.9 [11.8–14.5] | 55.0 |
| v11 | a claim's speaker never empty; the article's own words for who did what | 83.3 [80.2–85.8] | 93.1 | 0/4 (dates 7) | 1,132 | 97.4 | 17.9 | 72.5 |
| v12 | "as many as the article warrants" | 76.7 | 88.8 | 0/4 | 1,112 | — | — | — |
| v13 | v11 + v12 | 81.6 | 94.8 | 0/4 | 1,102 | — | — | — |
| **v14** | v11 + "a date or a year is never a value" on the figure field | 81.4 [80.2–84.0] | 89.7 [82.8–93.1] | **4/4** | 1,149 | **98.7** | **19.5 [17.1–21.1]** | 75.0 |
| v15 | v14 + figures only for the numbers the story is about | 81.1 | 88.8 | 2/4 | 1,123 | 96.5 | 17.1 | 62.5 |
| v9 (re-run) | v8 lean, 8 facts, 240-character quotes | 85.1 [84.0–85.8] | 91.4 | 2/4 (pronouns) | 1,270 | 96.2 | 15.8 | 67.5 |
| v16 | v9 + v14's three lines | 82.8 | 92.2 | 3/4 | 1,267 | 93.9 | 17.4 | 77.5 |
| v17 | v16 with 160-character quotes | 83.5 | 87.1 | 1/4 | 1,225 | 97.1 | 16.8 | 77.5 |

- **v14 is the only prompt that met the shape rule on every run**, and the best on fact matching: shared facts found
  19.5% against 13.9% (ranges apart), rows true 98.7% against 92.7%. Its coverage gain over v4l8 is a tie by range
  (80.2 sits under v4l8's 81.1). Output +3.7% on the corpus.
- v9's coverage lead is partly its longer quotes (coverage counts the quote's words; v17 at 160 characters loses
  1.6 points), and it breaks the pronoun limit. Asking for "as many as the article warrants" on v4's text (v12) lowered
  coverage.
- At limit 8 the date rule is what fails: v4l8 writes up to 6 figures per run whose value is only a date ("2009",
  "May 2024"). v14's line on the value field brings it to at most 2.

**Held-out test, v4l8 against v14** (`scripts/prompt_test.py`, `data/prompt-test/held1/`): 40 stories never extracted
or used (3+ independent sources, chosen from a 168-hour window on a copy of the inbox, none sharing an article with the
corpus, every article first seen before the final-test cut-off), GPU, seeds 42–44, scored on the groups the page shows
after the group check. 250 distinct groups judged blind by Claude (one judge), 7 wrong; 6 borderline counted right.

| | v4l8 | v14 |
|---|---|---|
| Right groups shown per run | 89–94 | 88–104 (+3.6% on the mean; ranges overlap: a tie) |
| Wrong shown | 0–2.2% (3/277) | 1.0–3.2% (6/290) |
| Individual voices | 565–594 | 605–614 (ranges apart) |
| Items per article, output tokens | 6.82, 476 | 6.91, 481 (+1%) |
| Answers cut at 1,024 tokens | 0 | 0 |

v14 meets item 8's marks (shape rule met; all-must-haves coverage at least v4l8's; fact matching found more; output
+1–4%, under 15%). **What it won, and what it tied:** it wins on shape and on fact matching before the group check; on
the page after the group check it ties v4l8 on right groups, with wrong under 5% for both but nominally higher.
Core events covered are a tie by range with a lower mean (89.7 against 91.4), and its core found on the probe (75 against
55) is a tie by range too.

**Second opinion** (Claude Sonnet, 2026-12-02, blind re-judge of all 250 groups before seeing which prompt made them;
`data/prompt-test/held1/verdicts-sonnet.json`): all screen and probe numbers reproduced. Its verdicts: v4l8 right 89–94,
wrong 3/277; v14 right 86–104, wrong 7/290 (1.0–4.4%); a tie. The two judges differ on 7 of 250 groups, all borderline,
6 of them in v14 runs. Counting a group wrong if either judge says so: v14 3.4% wrong (worst run 4.4%), v4l8 1.4%. Its
verdict: adopt, with the conditions below. It also notes: right groups count overlapping sub-groups of one fact
separately (the Macy's story has 12 saying "postponed to Nov. 28"), and only 84 distinct groups appear in both arms;
the held-out set takes the stories with the most outlets first, the easiest to match, so it may not carry over to
2–3-source stories; v14 was chosen from 7 candidates on the same corpus and probe it is scored on, so the held-out tie
is the only independent result; v14 sits at the pronoun and date limits in one run each; dropping unnamed claims did
not lower kept claims (95 → 99.5 per run).

**Adopted 2026-12-02** (I said: adopt if the second opinion agrees). Conditions: v4l8 stays as the fallback; watch
the wrong-group rate in the live trial, since v14's is nominally about twice v4l8's on this test.
