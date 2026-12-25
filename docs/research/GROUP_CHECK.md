# The group check

Code: `gz/pipeline/groupcheck.py` (prompt, schema, settings; version `group3`) and `gz/pipeline/related.py` (the
price-line rule). Live since 2026-11-27; the question was reworded on 2026-12-23. Trial history is in [TRIAL.md](TRIAL.md).

## What it does

Code proposes a group of two or more outlets' sentences (`diff.py`, then the display rules in `verify.check_lines`).
The loaded chat model reads the lines the page would show, and is asked **twice**, the second time with the lines in
reverse order. Each time it names the specific fact the lines share, and lists the lines that report it.
A line stays only if it is listed both times.

- A group left with one outlet is not shown; its lines become individual voices.
- The fact the model names is saved for checking and never shown.
- It only removes lines (rule 12). It **fails closed**: a match with no approved verdict (call failed, or saved before
  the check existed) is not shown as a match.
- Each run checks saved results that still have an unchecked match. Answers are saved with the result, so a page
  doesn't change between builds.
- The price-line rule (`related.py`) also removes a line with fewer than 3 words once numbers and these words are
  ignored: a, at, buy, for, just, now, of, off, on, only, rent, save, the, to, was, with.

Settings, frozen with the prompt: temperature 0, seed 42, thinking off, up to 200 output tokens, JSON
`{"fact": text up to 200 characters, "state_it": line numbers}`, each line cut at 600 characters. Change any of these
only with a new test on new stories.

**Model.** The check runs on whatever model is loaded as `[chat]`. The live check was tested with Qwen3.5-4B (Q4_K_M).
Since the switch to Nemotron 3.5 Bolt E4B, the check runs on Nemotron, which needed `--reasoning-budget 0`; every chat model now
starts with `--reasoning off --reasoning-budget 0` (see [CONFIG.md](../CONFIG.md)); from
2026-12-11 to 2026-12-25 it was `--reasoning off` alone, and on b13559 4 of 29 Nemotron checks then returned no JSON. Without either, Nemotron spends the 200-token cap on its reasoning, and every check returns no
JSON (126 of 175 groups failed this way in the 2026-12-06 test). The Nemotron check has only the diagnostic below as a
test; see "Open".

Cost (Qwen 4B, emulated i5-8500T): +21.0% time per story, about 6 s per group.

## The standard it is judged by

Rule 11: a shown group must make one point, and no group may mix different stories.
Verdicts are per whole group, with a reason:

- **Right:** one specific fact, action or statement is told by every line. Different wording, extra detail, extra
  context around the fact, and different figures or days for the same specific thing are fine.
- **Wrong, detail:** only a name, number or word is shared ("30% off" on two products). A line that doesn't say what
  it is about ("$59.99", "(save $100)") is wrong too.
- **Wrong, points:** the same story or topic, but different points. Includes a group where one line covers two points
  and the others one each, so no fact is in all of them.
- **Wrong, label** (a condition I added; open to me): a line uses the fact only to name what it means. Results are
  reported with and without it.
- **Wrong, different stories:** counted separately. None may be shown.

Pass marks: at most **5%** of shown groups wrong; at least **75%** of right groups still shown; no shown group mixing
stories.

## Results

**Reworded question, 2026-12-23 (`group3`, ships now; tuning result, not a final test).** The earlier question
(`group2`) asked for the fact "most of these sentences state" and told the model to leave out a line that only mentions
the matter. It hid many right matches, most of them of two outlets where one line is longer than the other. The new one
asks whether a reader would learn the same thing from each line, and adds an example with a long and a short line.
Both were asked the same way, in both line orders, about two sets judged before the comparison: 276 matches from 100
development stories (251 right, 25 wrong), and 198 older practice matches (167 right, 31 wrong).

| Model | Set | Right kept, `group2` | Right kept, `group3` | Wrong shown, `group2` | Wrong shown, `group3` |
|---|---|---|---|---|---|
| Qwen3.5-4B | 276 new | 81.7% | **88.8%** | 0.5% | 3.0% |
| Qwen3.5-4B | 198 practice | 88.0% | **89.2%** | 3.2% | 3.8% |
| LFM3-1.7B | 276 new | 82.5% | 93.6% | 7.6% | **7.8%** |
| LFM3-1.7B | 198 practice | 77.8% | 89.2% | 10.9% | **12.3%** |

It shows more right matches at the cost of a few more wrong ones. LFM3-1.7B is over the 5% mark with either question.
A wrong match that was trimmed was judged again by the lines left, after the run. Nemotron has not been tried with the new
question. Everything below was measured with `group2`.

**Live check, Qwen 4B, 2026-11-27 (passed).** 123 stories, 419 articles, 179 groups, all judged blind before the check
ran.

| Check | Shown | Wrong shown | Right groups still shown | Different stories shown |
|---|---|---|---|---|
| **Whole group, asked twice (shipped)** | 133 | **3.0%** (4 of 133) | **83.0%** (127 of 153) | 0 |
| Same, without the label condition | 133 | 3.0% | 80.0% | 0 |
| Whole group, asked once | 144 | 4.9% | 87.6% | 0 |
| Pair check | 136 | 5.1% | 83.7% | 0 |

- Before the check, today's matching had 26 of 179 groups wrong (14.5%).
- Repeat GPU runs: 7 of 179 groups differed between runs; wrong 3.7% and 3.0%.
- CPU emulation: 4.3% wrong and 86.3% of right groups shown on all 179 groups. Time on 8 stories: +21.0%.

**Limits.** 4 wrong of 133 is a small count; a true rate somewhat above 5% can't be ruled out. I wrote the prompt and
made the verdicts; two of my own blind verdicts were inconsistent on review and were left as recorded. The stories were
smaller (3+ readable outlets) than the app's top ones. Still shown wrong: mostly bare deal lines that name no product.
Cost: of 85 stories with a right match, 14 now show none.

**Final test, 2026-12-03 (Qwen 4B): inconclusive, too few links.** `scripts/fact_final.py` on 70 stories never used in
development, extracted with the shipping prompt (v14), judged blind before the check ran.

| Article choice | Shown groups | Links | Wrong | Right kept | Cross-story | Invalid lines | Result |
|---|---|---|---|---|---|---|---|
| Current (ships) | 85 | 137 | 3.5% | 84.4% | 0 | 0 | inconclusive: links below 150 |
| Old (control) | 85 | 137 | 4.7% | 83.3% | 1 | 0 | fail: one cross-story link |

Marks, set before the run: at least 80 groups and 150 links; wrong at most 5%; at least 75% of right groups kept; no
cross-story link; no invalid line. The shipping choice met every quality mark but not the link count.

**Nemotron diagnostic, 2026-12-06 (`--reasoning-budget 0`).** `scripts/fact_final.py` on 70 stories that the 2026-12-03
test did not use (no overlap with it). Same prompt and settings, judged blind by me before the check ran. Files: `data/final-test/final-nemotron-budget0/`.

| Setup | Groups | Links | Wrong | Right kept | Cross-story | Errors | Result |
|---|---|---|---|---|---|---|---|
| Current (ships) | 113 | 166 | 1.8% | 75.0% | 0 | 0 | pass, right kept exactly at 75% |
| Old (control) | 118 | 175 | 3.4% | 75.7% | 0 | 0 | pass |

The first Nemotron run (`data/final-test/final-nemotron/`, no reasoning budget) had 126 check errors, so its scores
are not used. The 75.0% is at the mark, not clear of it, and this was one run with one reader. Its one diagnostic
run is not a clean final test.

**Nemotron final test with `group3`, 2026-12-25: narrow fail.** `scripts/fact_final.py` on 100 final stories never used for
tuning, prompt v14, marks as above, 257 proposed groups judged blind before the check ran (102 of them already judged
blind for other models). One reader (Claude). The check was run twice.

| Run | Groups | Links | Wrong | Right kept | Cross-story | Errors | Result |
|---|---|---|---|---|---|---|---|
| 1 | 190 | 307 | 5.3% | 91.5% | 0 | 0 | fail: wrong matches over 5% |
| 2 | 191 | 308 | 5.2% | 92.0% | 0 | 0 | fail: wrong matches over 5% |

It misses by one group (10 wrong; 9 would pass). Without the "label" verdicts it is 3.7% in run 1. Qwen3.5-4B on the same
stories: 211 groups, 1.4% wrong, 88.3% right kept. Nemotron keeps slightly more right matches and lets more wrong ones by.

## A second checker model

Practice set (377 groups; the 179 in brackets). Each setup is one GPU run with the frozen prompt, both line orders, plus
the two removal rules.

| Setup | Wrong shown | Right shown |
|---|---|---|
| Qwen 4B only (shipped) | 2.1% (1.5%) | 84.4% (83.0%) |
| Qwen3.5-9B only | 2.6% (0.7%) | 92.2% (91.5%) |
| **4B and 9B must both approve** | **0.4%** (0%) | **83.1%** (81.0%) |
| Gemma 4 E4B only | 1.5% | 82.5% |

Requiring both 4B and 9B to approve removes most wrong groups but on the CPU missed the homelab marks (+38.1% time,
9.5 GB at peak). On the homelab the single checker stays alone. The pair is only an option on a machine with that much memory.

**Tried and not built:** showing only matches of 3+ outlets (0 wrong of 78 on practice, but it keeps only 16–24% of
right groups); a second "shared fact" pass on hidden groups (met the target on practice by about one group, not tested
on new stories); triage variants (nothing reached +5 points right shown at 5% wrong). Their scripts are not kept in the repo.

## Open

- `group3` needs a final test on stories no earlier test has used, with the marks above fixed first.
- Nemotron, the default model, narrowly fails the final test with `group3` (2026-12-25).
- All results were judged by one reader. An independent judge would be a stronger test.

## How to repeat the test

1. **Build groups.** Read a copy of the inbox, never the live database. Run the app's own steps with its settings at
   the time. Keep the matched groups. Use only stories no earlier test used.
2. **Freeze first.** Write the pass marks, and save the check's SHA-256, before any test group exists.
3. **Judge blind.** Judge each whole group from the lines the reader sees, with a reason, before any check runs. Make
   the verdict files read-only.
4. **Run the check** on the loaded model, with the settings above. Repeat the run; GPU answers vary between runs.
5. **Score.** Shown = a group with 2 or more outlets after the check. Wrong share = wrong shown ÷ all shown. Right kept =
   right groups still shown ÷ all right groups. A right group that was trimmed stays right. A wrong group that was
   trimmed is judged again after the run.
6. **CPU.** Emulate the i5-8500T (cores 0-5, 10 GB), one request at a time. Time on 8 test stories with a group: pass 1
   reads only; restart the server; pass 2 reads and checks. Added time = (pass 2 − pass 1) ÷ pass 1, wall clock.
7. **Refine only on practice groups.** Any change after a group has been seen needs newer stories.

A pass does not make the check final. The final test needs at least 80 shown groups on articles never used in
development.
