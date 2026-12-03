# The group check

Last updated 2026-11-27. Code: `gz/pipeline/groupcheck.py` (prompt, schema, settings; version `group2`) and
`gz/pipeline/related.py` (the price-line rule). Live since 2026-11-27, 2:55 AM. Its trial history is in
[TRIAL.md](TRIAL.md).

## What it does

Code proposes a group of two or more outlets' sentences (`diff.py`, then the display rules in `verify.check_lines`).
The loaded chat model (Qwen3.5-4B, Q4_K_M) reads the lines the page would show, and is asked **twice**, the second time
with the lines in reverse order. Each time it names the one specific fact most of the lines state, and lists the lines
that state it. A line stays only if it is listed both times.

- A group left with one outlet is not shown; its lines become individual voices.
- The fact the model names is saved for checking and never shown.
- It only removes lines (rule 12). It **fails closed**: a match with no approved verdict (call failed, or saved before
  the check existed) is not shown as a match.
- Each run checks saved results that still have an unchecked match. Answers are saved with the result, so a page
  doesn't change between builds.
- The price-line rule (`related.py`) also removes a line with fewer than 3 words once numbers and these words are
  ignored: a, at, buy, for, just, now, of, off, on, only, rent, save, the, to, was, with.

Settings, frozen with the prompt: temperature 0, seed 42, thinking off, up to 200 output tokens, JSON
`{"fact": text up to 200 characters, "state_it": line numbers}`, each line cut at 600 characters. The prompt is in
`groupcheck.py`. Change any of these only with a new test on new stories.

Cost: +21.0% time per story on the emulated i5-8500T, about 6 s per group.

## The standard it is judged by

Rule 11 in [notes.md](../notes.md): a shown group must make one point, and no group may mix different stories.
Verdicts are per whole group, with a reason:

- **Right:** one specific fact, action or statement is told by every line. Different wording, extra detail, extra
  context around the fact, and different figures or days for the same specific thing are fine.
- **Wrong, detail:** only a name, number or word is shared ("30% off" on two products). A line that doesn't say what
  it is about ("$59.99", "(save $100)") is wrong too.
- **Wrong, points:** the same story or topic, but different points. Includes a group where one line covers two points
  and the others one each, so no fact is in all of them.
- **Wrong, label** (a condition I added; open to me): a line uses the fact only to name what it means.
  Report results with and without it.
- **Wrong, different stories:** counted separately. None may be shown.

Pass marks: at most **5%** of shown groups wrong; at least **75%** of right groups still shown; no shown group mixing
stories.

## Result: passed on never-judged groups

Test: 123 stories, 419 articles, 179 groups, all judged blind before the check ran. Only the first row could pass.

| Check | Shown | Wrong shown | Right groups still shown | Different stories shown |
|---|---|---|---|---|
| **Whole group, asked twice (shipped)** | 133 | **3.0%** (4 of 133) | **83.0%** (127 of 153) | 0 |
| Same, without the label condition | 133 | 3.0% | 80.0% | 0 |
| Whole group, asked once | 144 | 4.9% | 87.6% | 0 |
| Pair check | 136 | 5.1% | 83.7% | 0 |

- Today's matching, before the check: 26 of 179 groups wrong (14.5%).
- Repeat GPU runs: 7 of 179 groups differed between runs; wrong 3.7% and 3.0%, right shown 84.3% and 83.7%.
- CPU emulation (i5-8500T, cores 0-5, 10 GB): on all 179 groups, 4.3% wrong and 86.3% of right groups shown. Time on
  8 stories: 726 s reading alone, 879 s with the check (+21.0%; single stories +14% to +32%).

**Limits:**
- 4 wrong of 133 is a small count. A true rate somewhat above 5% can't be ruled out.
- I wrote the prompt and made the verdicts. Two of my own blind verdicts were inconsistent on review
  (`1e294b` too lenient, `155642` too strict; left as recorded).
- These were smaller stories (3+ readable outlets) than the app's top ones.
- Still shown wrong: mostly bare deal lines that name no product (the test's wrong groups were all two-outlet groups).
  Also the royal-estate story (s90): Monday's arrest matched with Wednesday's return to custody (rule 14), still shown
  on the saved results.
- Cost: 44 of the 48 right groups it hid, on the practice set, were two-line groups. Of 85 stories with a right match,
  14 now show none. Removed lines appear as individual voices.

**Not built, and why:**
- *Showing only matches of 3 or more outlets:* 0 wrong of 78 shown on the practice set, but only 24% of right groups
  kept (16% on the 179). Zero found is not zero: 0 of 78 still allows a true rate up to about 4%. Needs its own test.
- *A second chance* (run the "shared fact" prompt only on hidden groups): met the target on the practice set by about
  one group, after about two dozen setups. Not tested on new stories, so not built.
- *Triage* (2026-12-02,  N item 11; mark: right shown +5 points, wrong ≤5%, time ≤+10%): scored from the
  saved answers on the 377 practice groups, 2 runs. Nothing reaches +5 points at ≤5% wrong, even on seen groups.
  Today's check: 3.8% wrong, 85.3–85.9% right shown, 1.82 asks per group. Second chance with the "shared" prompt
  once, needing an earlier yes: 4.6%, 88.8%, 2.05 asks. Both "shared" orders without an earlier yes: 93.4% right
  shown but 6.7% wrong. One ask instead of two for groups whose lines are all within cosine 0.93: the same results
  with 9% fewer asks (speed only; untested on new stories, not made). A 9B tie-breaker cannot run beside the 4B on
  the homelab (9.5 GB at peak). Scripts: `data/choice-test/refine/triage.py`, `triage2.py`.

## Final test, 2026-12-03: inconclusive (too few links)

`scripts/fact_final.py` on a frozen inbox copy: 70 stories never used in development (the pool's whole final half),
extracted once with the shipping prompt (v14) and settings, each group judged blind and whole before the check ran.

| Article choice | Shown groups | Links | Wrong | Right kept | Cross-story | Invalid lines | Result |
|---|---|---|---|---|---|---|---|
| Current (ships) | 85 | 137 | 3.5% | 84.4% | 0 | 0 | inconclusive: links below 150 |
| Old (control) | 85 | 137 | 4.7% | 83.3% | 1 | 0 | fail: one cross-story link |

Marks, set before the run: at least 80 groups and 150 links; wrong at most 5%; at least 75% of right groups kept;
no cross-story link; no invalid line. The shipping choice meets every quality mark but not the link count. The three
wrong groups it still shows pair different points (a protester's plans vs his past protests) or share a detail only
(a failed bank's size vs what its buyer takes over; an actor's death date vs the episode honouring him). The old
choice's cross-story link paired a Gotham Awards winner line with a New York Film Critics Circle line. Files:
`data/final-test/final/` (judgments, outcomes, `spot-check.md`).

## A second checker model

Practice set (377 groups; the 179 in brackets). Each setup is one GPU run with the frozen prompt, both line orders, plus
the two removal rules.

| Setup | Wrong shown | Right shown |
|---|---|---|
| Qwen 4B only (shipped) | 2.1% (1.5%) | 84.4% (83.0%) |
| Qwen3.5-9B only | 2.6% (0.7%) | 92.2% (91.5%) |
| **4B and 9B must both approve** | **0.4%** (0%) | **83.1%** (81.0%) |
| Gemma 4 E4B only | 1.5% | 82.5% |
| 4B and Gemma, both approve | 0.4% | 77.5–78.1% |

- The two models are wrong on different groups, so requiring both to approve removes most wrong groups and costs some
  right ones.
- **Race on the CPU (not built):** 4B + 9B and 4B + Gemma were reliable, but missed the homelab marks. 4B + 9B: +38.1%
  time and 9.5 GB at peak. 4B + Gemma: +30.2% and 9.0 GB. 4B + Nemotron E4B missed reliability (74.7% right shown).
- Both fit on the dev GPU (10.5 of 16 GB). **On the homelab the 4B check stays alone.** The 4B + 9B pair is the
  dev-machine option only, and would need the same new-story test.

## How to repeat the test

Scripts, verdict files and saved answers live in `data/choice-test/` on the dev machine. They are not in git.

1. **Build groups.** Read a copy of the inbox, never the live database. Run the app's own steps with its settings at
   the time (prompt v4, 5-item limit, seed 42, the article choice, the current matching and word rules). Keep the
   matched groups. Use only stories no earlier test used.
2. **Freeze first.** Write the pass marks, and save the check's SHA-256, before any test group exists.
3. **Judge blind.** Judge each whole group from the lines the reader sees, with a reason, before any check runs. Make
   the verdict files read-only.
4. **Run the check** on the loaded model, with the settings above. Repeat the run; GPU answers vary between runs.
5. **Score.** Shown = a group with 2 or more outlets after the check. Wrong share = wrong shown ÷ all shown. Right kept =
   right groups still shown ÷ all right groups. A right group that was trimmed stays right. A wrong group that was
   trimmed is judged again after the run.
6. **CPU.** Emulate the i5-8500T (cores 0-5, 10 GB), one request at a time. Accuracy on all test groups. Time on 8 test
   stories with a group: pass 1 reads only; restart the server; pass 2 reads and checks. Added time = (pass 2 − pass 1)
   ÷ pass 1, wall clock. Run nothing else alongside.
7. **Refine only on practice groups.** Any change after a group has been seen needs newer stories.

A pass does not make the check final. The final test needs at least 80 shown groups on articles never used in
development, and my spot-check of `data/choice-test/final2/spot-check.md`.
