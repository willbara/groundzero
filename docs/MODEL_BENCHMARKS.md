# Model benchmarks

Comparison of chat models for fact extraction (`scripts/bench.py`). Status as of 2026-11-27. The default stays
**Qwen3.5-4B Q4_K_M with prompt v4** until a candidate wins under the rule in [EXTRACTION.md](EXTRACTION.md).

Results here are a general picture, not a decision. Several gaps are within seed noise, and some differences may
come from the prompt rather than the model.

## Setup

- **Corpus:** `data/corpus.db`, `--per-feed 5`, 57 real full-text articles. Same articles for every run.
- **Prompt:** v4 (default), temperature 0.1, seed 42 unless noted, `max_tokens` 640, context 4096, `no_think = true`.
- **CPU profile (target emulation):** cores 0-5, 10 GB memory cap, llama.cpp commit `12d47ba`, AVX2 build.
- **GPU profile:** prebuilt release `b12680` (same commit), CUDA, cores 6-11. Output differs slightly from CPU,
  so compare GPU with GPU. Use CPU for timing and to confirm a finalist.
- **Timing rule:** only run one model at a time when timing. Runs that shared the machine with another benchmark are
  marked "contended" below and their speeds are not used.

**Metrics**

| Column | Meaning |
|---|---|
| Verified | Share of proposed facts that pass the quote gate (higher is better) |
| Dropped | Share of proposed facts the gate rejected (lower is better) |
| Facts/article | Verified facts per article sent |
| s/art | Seconds per article from llama-server timings |
| Peak RSS | High-water resident memory of the model server (VmHWM) |
| Anon | Anonymous (non-mapped) memory, the part that grows with requests |
| Failed | Article calls that failed (timeout or unparseable output), out of 57 |
| Coverage | Share of the labelled must-haves covered by a kept fact (see [Coverage](#coverage)) |
| Fit | Whole stack (model + embed + app, ~0.35 GB overhead) against soft 8 GB and hard 10 GB |

## Candidates

| Short name | File | Size on disk | Status |
|---|---|---|---|
| Qwen v4 (default) | `Qwen3.5-4B-Q4_K_M.gguf` | 2.7 GB | default |
| Unsloth Nemotron Q3 | `Unsloth-Nemotron-3.5-Bolt-E4B-UD-Q3_K_XL.gguf` | 4.2 GB | candidate |
| Unsloth Nemotron Q4 | `NVIDIA-Nemotron-3.5-Bolt-E4B-UD-Q4_K_XL.gguf` | 5.1 GB | candidate |
| Nvidia Nemotron Q4 | `Nvidia-Nemotron-3.5-Bolt-E4B-Q4_K_M.gguf` | 6.2 GB | **deleted 2026-11-26**; results kept below |
| Unsloth Qwen3.5-9B | `Unsloth-Qwen3.5-9B-UD-Q4_K_XL.gguf` | 6.0 GB | candidate (added 2026-11-27) |
| Qwen v4 + thinking 1k / 4k | `Qwen3.5-4B-Q4_K_M.gguf` (same file) | 2.7 GB | benchmark only (2026-11-27); see [below](#qwen-4b-with-thinking-2026-11-27) |

The Unsloth Q4 file came from `unsloth/NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF` (downloaded with the `hf` CLI).
The Nvidia and Unsloth Q3 files were added by hand; their sources aren't recorded here.

## Results

### GPU, four seeds (42, 1, 2, 3)

| Model | Verified mean | Range | Dropped | Facts/article | s/art | Peak RSS |
|---|---|---|---|---|---|---|
| Qwen v4 (default) | 87.6% | 86.2–89.1% | 4.3% | 4.12 | 1.9 | 3.0 GB |
| Unsloth Nemotron Q3 | 88.9% | 88.4–89.5% | 2.9% | 4.16 | 2.4 | 4.4 GB |
| Unsloth Nemotron Q4 | 89.3% | 89.0–89.8% | 2.8% | 4.13 | 2.9 | 5.2 GB |
| Nvidia Nemotron Q4 (deleted) | 87.1% | 86.4–87.8% | 3.0% | 4.14 | 2.8 | 6.3 GB |
| **Unsloth Qwen3.5-9B** (2026-11-27) | **92.8%** | 92.2–93.5% | 3.0% | 4.21 | 4.0 | 6.0 GB |
| Qwen v4, rerun beside it (2026-11-27) | 87.5% | 86.2–89.1% | 4.3% | 4.12 | 1.9 | 3.0 GB |
| Qwen v4 + thinking 512 (2026-11-27) | 89.0% | 88.3–89.7% | 3.3% | 4.28 | 4.8 | 3.0 GB |
| Qwen v4 + thinking 1k (2026-11-27) | 89.0% | 87.6–90.0% | 2.6% | 4.26 | 7.4 | 3.0 GB |
| Qwen v4 + thinking 4k (2026-11-27) | 89.5% | 87.5–90.5% | 3.5% | 4.29 | 24.6 | 3.0 GB |

Failed calls over 57 articles: Qwen 0, Unsloth Q3 3, Unsloth Q4 3, Nvidia 2, Qwen3.5-9B 0 (same count each seed).
The 2026-11-27 rerun of Qwen v4 under that day's code (the new article choice) matches the 2026-11-26 runs, so the
9B is compared with the same baseline. The inbox's chat server shared the GPU, so GPU speeds are rough.

### CPU, seed 42

| Model | Verified | Dropped | Facts/article | s/art | Peak RSS | Anon | Failed | Fit | Timing |
|---|---|---|---|---|---|---|---|---|---|
| Qwen v4 (default) | 85.4% | 5.2% | 4.00 | **26.1** | 4.40 GB | 1.80 GB | 0 | under soft | solo |
| Unsloth Nemotron Q3 | 88.8% | 2.6% | 4.16 | **27.4** | 4.36 GB | 0.58 GB | 3 | under soft | solo (first run) |
| Unsloth Nemotron Q4 | 88.9% | 2.7% | 4.09 | **32.4** | 5.41 GB | 0.60 GB | 3 | under soft | solo |
| Nvidia Nemotron Q4 (deleted) | 88.2% | 2.2% | 4.19 | 32.6 | 7.93 GB | 2.42 GB | 2 | over soft, under hard | first run |
| Unsloth Qwen3.5-9B (2026-11-27) | 91.6% | 4.2% | 4.21 | **59.6** | 7.99 GB | 2.42 GB | 0 | over soft, under hard | an inbox run overlapped 1.5 of 57 min |
| Qwen v4, rerun (2026-11-27) | 85.4% | 5.2% | 4.00 | 25.7 | 4.40 GB | 1.79 GB | 0 | under soft | an inbox run overlapped 2 of 24 min |
| Qwen v4 + thinking 512 (2026-11-27) | 89.4% | 4.0% | 4.28 | **56.8** | 4.62 GB | 2.01 GB | 0 | under soft | an inbox run overlapped 2 of 54 min |
| Qwen v4 + thinking 1k (2026-11-27) | 88.0% | 2.9% | 4.23 | **86.1** | 4.63 GB | 2.02 GB | 0 | under soft | an inbox run overlapped 2 of 82 min |

The Q4 run was first timed at 46.0 s/article while another benchmark ran alongside it. That figure is discarded; the
32.4 s/article above is the solo run.

### CPU, seed 1 (verified rates only)

| Model | Verified | Dropped | Facts/article | s/art | Timing |
|---|---|---|---|---|---|
| Qwen v4 | 85.2% | 5.3% | 3.95 | 25.8 | partly contended |
| Unsloth Nemotron Q3 | 89.1% | 2.6% | 4.14 | 37.4 | contended (not usable for speed) |
| Nvidia Nemotron Q4 (deleted) | 87.9% | 2.9% | 4.21 | 33.2 | contended |

Seed 2 on CPU was cancelled to save time. Seed-1 speeds are not used anywhere in this document.

### Speed summary

| Model | GPU s/art (4-seed mean) | CPU s/art (solo, seed 42) |
|---|---|---|
| Qwen v4 (default) | 1.9 | 26.1 |
| Unsloth Nemotron Q3 | 2.4 | 27.4 |
| Unsloth Nemotron Q4 | 2.9 | 32.4 |
| Unsloth Qwen3.5-9B | 4.0 | 59.6 |
| Qwen v4 + thinking 512 | 4.8 | 56.8 |
| Qwen v4 + thinking 1k | 7.4 | 86.1 |
| Qwen v4 + thinking 4k | 24.6 | not run |

Q4 against Qwen: about 50% slower on GPU and about 24% slower on CPU. Q4 against Q3: about 20% slower on GPU and
about 18% slower on CPU. On CPU, Q4 uses about 1.0 GB more resident memory than Qwen (5.4 vs 4.4 GB), but about 1.2 GB
less anonymous memory (0.6 vs 1.8 GB).

## Coverage

Coverage measures whether the labelled must-have facts appear in the kept facts. It uses the 18-article draft labels
(64 must-haves) and a keyword check, so it says whether the key elements are present, not whether a fact is right.
Labels are a draft for review. Scored by `scripts/coverage.py`.

| Model | Core events (GPU mean) | All must-haves (GPU, 4 seeds) | All must-haves (CPU, seed 42) |
|---|---|---|---|
| Qwen v4 | 91.7% (86.7–93.3) | 81.6% (81.1–83.0) | 83.0% |
| Unsloth Nemotron Q3 | 93.3% (all seeds) | 77.4% (all seeds) | 79.2% |
| Unsloth Nemotron Q4 | 93.3% (all seeds) | 81.1% (all seeds) | 77.4% |
| **Unsloth Qwen3.5-9B** | **100%** (all seeds) | **88.7% (86.8–90.6)** | 83.0% |
| Qwen v4, rerun (2026-11-27) | 91.7% (86.7–93.3) | 81.6% (81.1–83.0) | 83.0% |
| Qwen v4 + thinking 512 | 95.0% (93.3–100) | 83.0% (79.2–84.9) | 83.0% |
| Qwen v4 + thinking 1k | **100%** (all seeds) | 85.4% (81.1–90.6) | 86.8% |
| Qwen v4 + thinking 4k | 96.7% (93.3–100) | 84.4% (77.4–88.7) | not run |

Reading: all three extract the same core events. On secondary must-haves, Qwen and Q4 are about level on GPU, and
Qwen leads on CPU seed 42. Q3 is the lowest on GPU, at 77.4% on every seed. One must-have is about 1.6 points, so
the GPU gaps are about two to three must-haves on average.

### Unsloth Qwen3.5-9B: shape checks (2026-11-27)

The rule for changing the default (EXTRACTION.md) allows at most 1 pronoun-led fact, 2 dates used as figures and 3
claims without a named speaker per run.

| Run | 9B: pronoun / date-fig / no-speaker | Qwen v4 rerun: pronoun / date-fig / no-speaker |
|---|---|---|
| GPU seed 42 | 0 / 1 / **4** | 0 / **3** / **5** |
| GPU seed 1 | 0 / 1 / **7** | 0 / **4** / 1 |
| GPU seed 2 | 0 / 1 / **5** | 0 / 2 / 2 |
| GPU seed 3 | 0 / 1 / 3 | 0 / **3** / 0 |
| CPU seed 42 | 0 / 1 / **6** | 0 / 0 / 3 |

Reading:
- **The 9B is the best extractor measured.** It verifies 5.3 points more facts than Qwen v4 on the GPU (92.8% against 87.5%;
  the ranges don't overlap), finds every core event on every GPU seed, and covers about 7 points more must-haves
  (88.7% against 81.6%, again with no overlap). It writes the same number of facts and has no failed calls.
- **It breaks the unnamed-speaker limit** in 4 of 5 runs (3 to 7 claims). That is the same problem that ruled out v10.
  So it can't become the default as is. Qwen v4's rerun breaks the date limit in 3 of 5 runs, so this rule is now
  failed by the default too.
- **It is too slow and heavy for the target.** 59.6 s/article on the emulated i5-8500T, 2.3 times Qwen v4. Its peak
  memory of 8.0 GB puts the whole stack over the 8 GB soft budget, under the 10 GB hard limit. A day's extraction
  (10 stories) is about 13 minutes against 6.
- On the CPU its coverage advantage disappears on seed 42 (83.0%, level with Qwen). That is one run.

### Qwen 4B with thinking (2026-11-27)

The same 4B file and prompt v4 with thinking on (`no_think = false`), capped by llama.cpp's
`--reasoning-budget`: 1,024 thinking tokens (`max_tokens` 2048) or 4,096 (`max_tokens` 5120). GPU context 12,288
per slot. Candidates `qwen3.5-4b-q4_k_m-think1k` and `-think4k` in `config/models.toml`, which exist for this benchmark
only. The script and log are `data/bench/run-think-20261127.*`. Without a budget the model never finished: on a test
article it thought for 4,096 tokens at temperature 0.1, and 6,407 at 0.6, without reaching an answer.

Thinking doesn't slow the GPU (about 190 tokens/s either way). The model just writes more, and it uses almost all
of the budget it is given:

| | Tokens written per article (about) | GPU s/art | CPU s/art | A day's extraction on CPU (10 stories) |
|---|---|---|---|---|
| Qwen v4, no thinking | 340 | 1.9 | 25.7 | about 6 min |
| Thinking 1k | 1,380 | 7.4 | 86.1 (3.4×) | about 19 min |
| Thinking 4k | 4,520 | 24.6 | not run (about 4.5 min/article estimated) | — |

Shape checks (pronoun-led / date as figure / claim with no named speaker; limits 1 / 2 / 3 per run):

| Run | Thinking 1k | Thinking 4k |
|---|---|---|
| GPU seed 42 | 1 / 1 / 0 | **2** / 0 / 2 |
| GPU seed 1 | **2** / 1 / 3 | **2** / 0 / 1 |
| GPU seed 2 | 0 / 0 / 3 | **2** / 0 / **4** |
| GPU seed 3 | 0 / 1 / **5** | 0 / 0 / 1 |
| CPU seed 42 | **2** / 2 / 2 | not run |
| GPU mean | 0.75 / 0.75 / 2.75 | **1.5** / 0 / 2.0 |

For comparison, the GPU means are 0 / **3.0** / 2.0 for Qwen v4 without thinking and 0 / 1.0 / **4.75** for the 9B.
Counts are from the corrected pronoun counter (2026-11-27, below). The first count flagged "This year's El Niño" and
"The attack on Iran by the U.S. and Israel", which name their subject. That correction lowered four counts and
changed no verdict.
Kept facts: 266 per run with 1k thinking, 264 with 4k, against 257 without (+3%).

Reading:
- **Thinking finds every core event.** With 1k it found 100% on every GPU seed, against 86.7–93.3% without
  thinking; the ranges don't overlap. On the CPU it is level (93.3% both).
- **The other gains are within seed noise.** All must-haves: 85.4% against 81.6%, but the ranges overlap (81.1–90.6
  against 81.1–83.0). Verified: 89.0% against 87.5%, ranges overlap. Dropped falls from 4.3% to 2.6%. On CPU seed 42 it
  is ahead on all three (88.0% against 85.4% verified, 86.8% against 83.0% all must-haves). That is one run.
- **4k is no better than 1k** and takes 3.3 times as long. Its coverage is lower and more spread out.
- **It doesn't pass the rule for a new default.** It moves the problem from dates to pronouns: 1k is over the
  pronoun-led limit in 2 of 5 runs, and over the unnamed-speaker limit in 1. The 15% output rule passes on kept facts
  (+3%). That rule exists because output costs CPU time, and here the hidden thinking makes the model write four
  times as much. Thinking also conflicts with the design rule of no reasoning passes.
- **It fits in memory.** Peak RSS 4.63 GB on the CPU, 0.23 GB more than without thinking, under the soft budget.
  No call failed. The longest reply allowed (2,048 tokens) takes about 2 minutes at the CPU's 17 tokens/s, under the
  app's 180 s limit.

### Qwen 4B with a 512-token thinking budget (2026-11-27)

**Does the pronoun rule matter?** Yes, though it is a small effect at these counts. Groundzero takes each fact out of
its article and shows it beside the other outlets' lines, and the group check reads those lines with no article at
all. A line that doesn't say who it is about ("The group hacked at least a dozen companies") can't be read or matched
on its own. Because the group check is fail-closed, the usual cost is a missed match or a vague line, not a wrong
match. Of the 11 lines flagged in the thinking and 9B runs, 3 named their subject and were miscounts. The counter now
counts only bare starts (`scripts/coverage.py`, `pronoun_led`, with tests). The limit stays at 1 per run.

**No pronoun line is added to the prompt.** v4 already says "Never start with 'he', 'she', 'it', 'they', 'this',
'the company' or 'the incident'". v8 repeated such lines and still averaged 1.8, with lower coverage. The real cases
are about one per run. Changing the prompt and the budget together would also hide which one did what. So this run
is v4 unchanged with `--reasoning-budget 512` (`max_tokens` 1536), GPU seeds 42, 1, 2, 3 and CPU seed 42
(`data/bench/run-think512-20261127.*`).

**Pass marks, set before the first run:**
1. Core events: 100% on all four GPU seeds. This was the one gain of 1k thinking that wasn't within noise.
2. The shape rule in EXTRACTION.md on every one of the five runs: at most 1 pronoun-led fact, 2 dates as figures and
   3 claims with no named speaker.
3. Kept facts at most 15% over Qwen v4 without thinking (257 per run, so at most 295).

Reported without a mark: all must-haves, verified, dropped, CPU seconds per article, memory. Even if all three marks
are met, whether the CPU time is worth it, and the design rule of no reasoning passes, are the user's call.

**Result: marks 1 and 2 failed, mark 3 met.**

| Run | Core events | All must-haves | Shape (pronoun / date-fig / no-speaker) | Kept | Verified | s/art |
|---|---|---|---|---|---|---|
| GPU seed 42 | 100% | 84.9% | 0 / 1 / 2 | 265 | 88.6% | 5.2 (an inbox run shared the GPU) |
| GPU seed 1 | **93.3%** | 84.9% | 0 / **3** / 3 | 263 | 89.7% | 4.7 |
| GPU seed 2 | **93.3%** | 79.2% | 0 / 1 / **5** | 264 | 88.3% | 4.7 |
| GPU seed 3 | **93.3%** | 83.0% | 1 / 0 / 3 | 266 | 89.4% | 4.6 |
| CPU seed 42 | 100% | 83.0% | 0 / **4** / 1 | 262 | 89.4% | 56.8 |

1. Core events: 100% on one GPU seed of four (mark: all four). **Failed.**
2. Shape rule: over in 3 of 5 runs, twice on dates as figures and once on claims with no named speaker. **Failed.**
3. Kept facts: 264.5 per GPU run, 3% over 257. **Met.**

Reading: 512 tokens of thinking keeps the higher verified rate of longer thinking (89.0%, same as 1k), but loses
what made thinking interesting. Core events and must-haves fall back to within noise of no thinking, and dates as
figures return. The model writes about 870 tokens per article (about 525 of them thinking), and CPU time is 2.2×
(about 12 minutes for a day's extraction, against 6). So the gain on core events needs about a 1,024 budget, which
costs 3.4× on the CPU and fails the shape rule in 2 of 5 runs. No thinking setting tested passes the rule for a new
default.

## Prompt variants (Unsloth Q3)

Every prompt version in `gz/llm/prompts/` was run on the Unsloth Q3 on GPU, corpus, seed 42, with the same settings
as above. v4 has four seeds; the others have one seed, so differences under about 1.5 points on verified rate are
within noise (v4's four seeds spanned 88.4–89.5% on verified rate).

| Prompt | Verified | Dropped | Facts/article | s/art (GPU) | Failed | Core | All must-haves | Kept | Pronoun / date-fig / no-speaker |
|---|---|---|---|---|---|---|---|---|---|
| v1 (first) | 83.5% | 1.7% | 3.47 | 2.0 | 6 | 78.6% | 69.4% | 233 | 5 / 3 / 0 |
| v2 | 89.9% | 0.8% | 3.89 | 2.2 | 3 | 80.0% | 66.0% | 245 | 3 / 0 / 1 |
| v3 | 89.4% | 1.6% | 3.98 | 2.2 | 3 | 80.0% | 71.7% | 250 | 1 / 7 / 2 |
| **v4 (default)** | 89.5% | 2.2% | 4.19 | 2.4 | 3 | 93.3% | 77.4% | 261 | 1 / 2 / 1 |
| v4q | 86.4% | 4.5% | 4.02 | 2.4 | 3 | 86.7% | 75.5% | 253 | 0 / 0 / 2 |
| v5 | 89.4% | 2.6% | 4.16 | 2.4 | 3 | 93.3% | 77.4% | 258 | 0 / 3 / 1 |
| v6 | 86.8% | 4.2% | 4.04 | 2.5 | 2 | 86.7% | 73.6% | 254 | 0 / 3 / 0 |
| v7 | 88.5% | 3.5% | 5.26 | 3.1 | 3 | 93.3% | 83.0% | 327 | 0 / 2 / 4 |
| v8 | 87.2% | 2.3% | 3.95 | 2.4 | 2 | 86.7% | 69.8% | 252 | 0 / 1 / 0 |
| v9 | 89.7% | 2.2% | 5.05 | 3.2 | 2 | 100.0% | 81.1% | 314 | 0 / 1 / 1 |
| v10 | 87.4% | 3.4% | 4.02 | 2.9 | 2 | 100.0% | **84.9%** | 253 | 0 / 2 / 3 |

"Kept" is the number of verified or moved facts over 57 articles. The shape columns count pronoun-led facts,
dates used as figures, and claims without a named speaker, per run.

Reading:
- **v10 has the best coverage (84.9%) and passes the project's shape and output checks.** It keeps about the same
  number of facts as v4 (253 vs 261) and takes 2.9 s/article on GPU, about 20% longer than v4.
- **v9 and v7 get more coverage by writing more facts.** v9 writes about 20% more kept facts (314) and v7 about 25% more
  (327). Both break the project's 15% output limit for a prompt change.
- **v4 is not the best prompt for Q3 on coverage.** It ties v5 (77.4%) and trails v10, v7 and v9 on secondary must-haves.
- **v1 is the weakest,** with the most pronoun-led facts (5) and the most failed calls (6).
- **v4 was chosen for Qwen.** The project's notes record that v10 failed its marks on Qwen, so a prompt that suits
  Q3 may not suit Qwen. Check v10 on Qwen before changing the default.

### v10 against v4 over seeds (GPU)

v10 was run for seeds 42 (Q3 only) and 1–3 on both models; v4 has seeds 42, 1, 2 and 3 on both models.

| Model | Prompt | Verified (range) | Core events | All must-haves | Claims without a named speaker, per run |
|---|---|---|---|---|---|
| Qwen | v4 (4 seeds) | 87.6% (86.2–89.1) | 91.7% | 81.6% (81.1–83.0) | 5, 1, 2, 0 |
| Qwen | v10 (3 seeds) | 92.2% (91.4–93.0) | 97.8% | 81.8% (81.1–83.0) | 3, 7, 10 |
| Unsloth Q3 | v4 (4 seeds) | 88.9% (88.4–89.5) | 93.3% | 77.4% (all seeds) | 1, 1, 1, 1 |
| Unsloth Q3 | v10 (4 seeds) | 87.3% (86.5–87.9) | 96.7% | 81.1% (77.4–84.9) | 3, 4, 1, 1 |

Speed (GPU, seeds 1–3): Qwen v10 2.3–2.4 s/article against about 2.0 for v4; Q3 v10 2.9–3.0 s/article against about
2.4 for v4. Both are about 20% slower. The inbox's trial chat server was also on the GPU during these runs, so the
speeds are rough.

Reading:
- **Qwen:** v10 raises verified rate by about 4.6 points, with no overlap between the ranges. Coverage is level with v4.
  But v10 writes 7 and 10 claims without a named speaker in two of three seeds, against the project's limit of 3 per run.
- **Unsloth Q3:** v10 covers more must-haves (+3.7 points on average) but verifies fewer facts (−1.6 points, no overlap
  between ranges). Seed 1 has 4 unnamed claims, one over the limit.
- **Net:** v10 fails the shape rule on both models, so it cannot replace v4 as the default. The unnamed-speaker problem
  is the cause, which matches the project's earlier note that v10 failed its marks on Qwen. A version of v10 that
  requires a named speaker for claims is the obvious next prompt to test, but that is a new prompt, not a choice
  among these.

Caveats: label set is the 18-article draft; shape counts are per run, so one bad seed matters.

## Findings

1. **Both Unsloth Nemotron quants verify more facts than Qwen v4 on average; the Nvidia quant does not.** On GPU the
   Unsloth quants are about 1.3–1.7 points above Qwen, and Qwen's range overlaps both. Treat that as a likely edge,
   not a settled one.
2. **Unsloth Q4 is the best quant on verified rate, but only slightly.** Its GPU mean is 0.4 points above Q3, with
   overlapping ranges (a tie under the project's rule). It costs about 20% more GPU time and 0.8 GB more RSS.
3. **On coverage, Q4 matches Qwen on GPU, and Q3 is lowest.** Q3 misses more secondary must-haves than Qwen or Q4
   on GPU, and its result is the same on every seed. On CPU seed 42, Q4 is 5.6 points below Qwen on coverage, but that
   is one run.
4. **Qwen v4 is the fastest and lightest.** About 1.9 s/article on GPU and 26 s/article solo on CPU. Its verified rate is
   the lowest on CPU seed 42 (85.4%), and it drops more facts (about 4% vs about 3% on GPU).
5. **Q4 is the slowest Unsloth quant.** Solo on CPU it takes about 18% longer than Q3 and 24% longer than Qwen.
   Quality gains over Q3 are inside seed noise, so the time cost buys little.
6. **The Unsloth quants are memory-efficient.** Q3 keeps anonymous memory at about 0.6 GB on CPU, against Qwen's
   1.8 GB. Most of the resident size is mapped model weights.
7. **Nvidia Nemotron Q4 is out.** It had the lowest GPU verified rate of the Nemotron quants, the highest resident
   memory (7.9 GB on CPU, over the 8 GB soft budget with the rest of the stack), and 2 failed calls per run. The file
   is deleted.
8. **Quality differences are small relative to seed noise.** Across seeds each model's verified range is about 1–3
   points wide, and facts per article are about 4.1 for all models.
9. **The higher quant is not clearly better.** Q4 vs Q3 shows a small, not separated gain for more memory and time,
   and Q4 scores lower than Qwen on CPU coverage. This is consistent with the earlier Q5 result for Qwen and Gemma.

**What this does not show:** whether the extra verified facts are good facts, or whether the labels are complete.
The coverage set is a draft with 18 articles.

## Earlier results (2026-11-24)

Summarised from project notes, not re-scored on today's gate:

- **Qwen3.5 Q5_K_M:** no gain over Q4_K_M (83.7% vs 86.3% on the older gate). Deleted.
- **Gemma 4 E4B Q5_K_M:** no gain over Q4_K_M (81.4% vs 82.8%). Deleted.
- **Qwen3-4B-Instruct-2507:** weakest on the fixture bench. Deleted.
- **Gemma 4 E4B Q4_K_M:** most faithful, slowest. Kept as a fallback.
- **LFM3 1.7B Q8_0:** fastest and smallest, least faithful. Kept as a fallback.
- **Prompt versions v1–v9:** v4 is the default. Scores are in [EXTRACTION.md](EXTRACTION.md).

## Data notes

- Summary rows per run: `tests/golden/bench/latest-*.json` (the newest run for each name) and dated
  `bench-<stamp>-*.json` copies (never overwritten).
- `latest-v4.json` still holds the Nvidia row from the first CPU run. The Q4 seed-42 row was replaced by the solo run.
- Per-fact outputs: `data/bench/facts-<model>-<prompt>-<profile>-s<seed>.json`. Local only, not in git.
- On 2026-11-26 the GPU runs for Qwen v4 seeds 42 and 1 overwrote the per-fact files from 2026-11-24
  (`facts-qwen3.5-4b-q4_k_m-v4-gpu.json` and `-v4-gpu-s1.json`). Their summary rows still exist in the 2026-11-24
  dated bench files. Seeds 2 to 4 were backed up before the sweep touched them.
- Bench runs with `--only` merge into the existing `latest-*.json` only when the corpus and prompt match. Earlier
  fixture-based runs don't merge with corpus runs, so their `latest` files were replaced.
- The Pipeline view reads `tests/golden/bench/latest.json` (CPU, default prompt, fixture). Corpus runs with other
  suffixes don't change it.

## Reproduce

```sh
uv run python scripts/bench.py --corpus data/corpus.db --per-feed 5 --only <name> [--seed N] [--gpu-only]
uv run python scripts/bench.py --corpus data/corpus.db --per-feed 5 --only <name> --cpus 6-11 --port 8093 --mem-gb 10
uv run python scripts/coverage.py <dump-name> [...]    # e.g. qwen3.5-4b-q4_k_m-v4
```

Candidates are listed in `[[candidates]]` in [config/models.toml](../config/models.toml). Use a candidate's `name`
with `--only`. Models themselves live in `models/` (gitignored).
