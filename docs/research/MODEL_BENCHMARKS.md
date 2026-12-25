# Model benchmarks

Finds the best pairing of an embedding model and a chat model that fits a low-RAM budget, stays fast on CPU-only
systems, and also works on larger systems. Chat models are compared on verified facts, the shape rule and CPU time per
article. Embedding models are compared on story grouping and on the cross-outlet diff.

**Current result (2026-12):** Unsloth Nemotron 3.5 Bolt E4B (UD-Q3_K_XL) is the default chat model. Qwen3.5-4B is the
previous default and stays the faster of the two. e5 stays the embedding default. The tables were measured on llama.cpp
`b12680`; four of the chat models were checked again on `b13559`, the release the app now ships with
(see [Check on llama.cpp b13559](#check-on-llamacpp-b13559)). Earlier runs and the prompt sweep are
in git history (see the git history of this file).

## Setup

- **Corpus:** `data/corpus.db`, `--per-feed 5`, 57 real full-text articles, the same for every run. The articles belong to
  their outlets and are not in the repo; to repeat these runs, build your own corpus
  (see [tests/golden/README.md](../../tests/golden/README.md)). Your numbers will differ: compare models on your own corpus.
- **Settings:** temperature 0.1, `max_tokens` 1024, context 4096, thinking off, prompt v14 unless noted.
- **Quality:** GPU build `b12680` (the CPU runs used the same llama.cpp commit), 3 seeds (5 for Qwen3.5-4B and Nemotron),
  mean and range.
- **Timing:** one solo CPU run per model at seed 42, 12 threads on all 24 cores, with the 10 GB RAM cap. Timings from the
  earlier 6-core pin are not comparable.
- **Coverage:** share of the 32-article draft label set's must-haves (121 items, after the 2026-12-10 audit) found in the kept facts, by keyword
  check. Scored from the saved GPU v14 runs (3–5 seeds each) with today's quote gate; core events and all must-haves are
  the mean over seeds. The audit made labels stricter (scoped figures, required actor and predicate), so these are lower
  than the figures published before it. Rescoring the old 117-item labels reproduced the old table to within 0.1 point. It shows the key elements are present, not that each fact is right.
- **Shape rule** (from [EXTRACTION.md](../EXTRACTION.md)): at most 1 pronoun-led fact, 2 dates used as figures, 3 claims
  with no named speaker, per run. "3 of 3" means every seed met it.
- **Verified:** share of proposed facts that pass the quote gate. **Dropped:** share the gate rejected.

## Chat models

Quality is the mean of GPU seeds, with the range in brackets. CPU time is one solo run; peak RAM is the model server's.

| Model | File | Verified (range) | Core events | All must-haves | Shape rule | Dropped | CPU s/article | CPU peak RAM | Note |
|---|---|---|---|---|---|---|---|---|---|
| Unsloth Qwen3.5-9B UD-Q4_K_XL | 5.6 GB | 91.1% (90.1–91.6) | 89.7% | 76.9% | 2 of 3 | 4.0% | 71.3 | 6.82 | Best extractor measured. Breaks the shape rule on seed 42. About twice the default's CPU time. Strong-profile candidate only. |
| **Unsloth Nemotron 3.5 Bolt E4B UD-Q3_K_XL** (default) | 4.0 GB | 89.2% (88.6–89.8) | 79.3% | 72.8% | 5 of 5 | 2.1% | 34.0 | 3.33 | Ties the previous default on verified facts (0.3 lower) and meets the shape rule on every seed. Drops fewer facts, finds more core events, uses less RAM. Larger file and slightly slower on CPU. CPU time predates the parsing fix, which changes parsing only. |
| Qwen3.5-4B Q4_K_M | 2.6 GB | 89.5% (88.8–90.5) | 71.0% | 65.6% | 5 of 5 | 3.2% | 32.9 | 4.60 | Previous default, and the faster of the two tied models. Met the shape rule on all 5 seeds here, but on only 1 of 3 when run again (see the b13559 check). |
| Gemma-4 E4B Q4_K_M | 4.7 GB | 87.2% (87.1–87.4) | 78.2% | 77.2% | 0 of 3 | 3.1% | 42.0 | 7.28 | Highest coverage of all must-haves (77.2%, 0.3 above Qwen3.5-9B), fails the shape rule (pronoun and date limits). Highest peak RAM. |
| LFM3-1.7B Q8_0 | 1.8 GB | 87.1% (86.3–87.6) | 85.1% | 73.8% | 0 of 3 | 9.9% | 25.4 | 2.22 | Fastest and smallest, but drops 9.9% of facts and fails the shape rule. Speed fallback only. |
| Unsloth Qwen3.5-2B UD-Q8_K_XL | 2.7 GB | 82.1% (81.0–83.5) | 74.7% | 56.5% | 0 of 3 | 9.8% | 33.8 | 3.22 | 25–38 claims per run with no named speaker. Not a candidate. |
| Granite 4.2 3B Q8_0 | 3.7 GB | 77.1% (76.3–78.0) | 85.1% | 75.0% | 0 of 3 | 15.0% | 43.5 | 4.18 | Drops 15%. Not a candidate. |
| Llama 3.2 3B Instruct UD-Q8_K_XL | 4.0 GB | 77.0% (75.3–79.6) | 66.7% | 52.2% | 0 of 3 | 17.7% | 35.0 | 4.77 | Lowest must-have coverage. Not a candidate. |
| Ministral 3 3B Instruct UD-Q8_K_XL | 4.2 GB | 72.2% (70.1–73.9) | 79.3% | 64.8% | 3 of 3 | 22.5% | 55.2 | 5.00 | Meets the shape rule, but verifies only 72%. Not a candidate. |
| Qwen2.5-Coder 3B Instruct Q8_0 | 3.1 GB | 58.0% (56.4–59.5) | 62.1% | 35.2% | 0 of 3 | 38.3% | 35.9 | 3.62 | Drops 38%. Not a candidate. |
| Phi-4-mini Instruct Q8_0 | 3.9 GB | 56.9% (55.8–57.4) | 60.9% | 45.7% | 0 of 3 | 35.5% | 45.6 | 4.70 | Drops 36%. Not a candidate. |

<p align="center">
  <img src="img/model-benchmarks-2026-12.svg" alt="Verified facts against CPU time, 11 chat models">
</p>

Top-left is best. Models far to the right are too slow for the target; models below about 85% keep too few facts. Only
the Qwen3.5-9B is above 90%. In these runs only the two 4B-class models met the shape rule on every seed while staying near
90%; in the later check only Nemotron did so on both builds.

## Findings

- **Nemotron is the default.** Five seeds at the default prompt give 89.2% (88.6–89.8) against 89.5% for Qwen3.5-4B. It
  meets the shape rule on every seed, drops fewer facts (2.1% against 3.2%), and uses less CPU RAM. Its file is larger
  and slightly slower on CPU.
- **Nemotron needs its reasoning turned off on the server.** It writes its reasoning into the reply as a
  `<|channel>thought … <channel|>` block. The client strips that block (`gz/llm/client.py`). The fact-group check has a
  200-token output cap, and with reasoning on, the reasoning used up the cap, so no JSON came back. The fix was
  `--reasoning-budget 0`. Every chat model now starts with `--reasoning off --reasoning-budget 0` (see
  [CONFIG.md](../CONFIG.md)); on b13559, `--reasoning off` alone let 4 of 29 group checks think and return no JSON
  (2026-12-25). With the budget, the 2026-12-06 check
  replayed cleanly (zero errors, see [GROUP_CHECK.md](GROUP_CHECK.md)).
- **Qwen3.5-9B is the best extractor measured** (91.1% verified, 89.7% of core events on every seed). It breaks the shape
  rule on seed 42 and is about twice as slow on CPU. It is a strong-profile candidate only.
- **Gemma-4 and LFM3 fail the shape rule** on every seed. Gemma and Qwen3.5-9B get the most must-haves; LFM3 and
  Granite find more core events than the default. LFM3 is the fastest.
- **The other five new models do not beat the default**: Qwen3.5-2B, Llama 3.2 3B, Ministral 3 3B, Phi-4-mini and
  Qwen2.5-Coder 3B verify 56.9–82.1% of facts.
- **Prompt effects are small.** Across the prompt variants tried, the spread was about as large as the seed-to-seed spread
  (1–3 points). Nemotron's v16 advantage did not hold on repeat seeds (mean 88.9% against v14's 89.2%), so v14 stays.
- **What this does not show:** whether the extra verified facts are good facts, or whether the labels are complete.

## Check on llama.cpp b13559

On 2026-12-22 four chat models ran again on the GPU, on the old build (`b12680`) and the new one (`b13559`), with the same
app code, articles, prompt and seeds. Only the build differed. Nemotron ran 5 seeds, the others 3. No run had a failed call.

The pass marks were set before the runs. A model passes if its verified facts, core events and all must-haves each reach
the old build's range, it has no more failed calls, and it meets the shape rule on every seed if the old build did.

| Model | Build | Verified (range) | Core events | All must-haves (range) | Shape rule | Dropped (range) | Result |
|---|---|---|---|---|---|---|---|
| **Nemotron 3.5 Bolt E4B** (default) | `b12680` | 89.3% (88.6–89.8) | 79.3% | 72.8% (72.2–74.1) | 5 of 5 | 2.1% (1.8–2.3) | |
| | `b13559` | 88.7% (87.7–89.2) | 79.3% | 71.9% (69.4–73.1) | 5 of 5 | 2.8% (2.6–3.1) | Pass |
| Qwen3.5-4B | `b12680` | 89.8% (89.2–90.7) | 71.3% | 65.1% (61.1–67.6) | 1 of 3 | 3.1% (2.8–3.3) | |
| | `b13559` | 89.6% (89.2–90.3) | 69.0% | 65.7% (63.9–67.6) | 1 of 3 | 3.1% (2.2–3.8) | Pass |
| LFM3-1.7B | `b12680` | 87.5% (86.1–88.9) | 85.1% | 74.4% (73.1–76.9) | 0 of 3 | 9.9% (8.6–11.4) | |
| | `b13559` | 88.8% (87.3–90.4) | 86.2% | 76.5% (75.0–77.8) | 0 of 3 | 8.6% (6.7–10.0) | Pass |
| Qwen3.5-9B | `b12680` | 90.8% (89.5–91.5) | 89.7% | 76.9% (75.9–77.8) | 3 of 3 | 4.2% (3.3–5.9) | |
| | `b13559` | 91.2% (90.8–92.0) | 86.2% | 74.7% (73.1–75.9) | 2 of 3 | 3.8% (2.4–5.4) | **Fail** |

- **The default passes.** Nemotron drops slightly more facts on the new build (2.8% against 2.1%, and the ranges do not
  overlap). Dropped facts had no mark. The other three models show no such rise.
- **Qwen3.5-9B fails on two marks, both narrowly.** On every seed the new build finds 25 of the 29 labelled core events in
  these articles, against 26 on the old one. On two seeds the missing event's details are split over several facts, and the
  keyword check wants them in one; on the third the quote gate dropped the fact. One seed also has 2 pronoun-led facts,
  one over the limit. The old build broke the same rule on one seed in the table above.
- **Qwen3.5-4B does not reliably meet the shape rule.** It met it on 5 of 5 seeds in the earlier runs and on 1 of 3 in this
  check, on both builds, mostly because it lists dates as figures. The new build is not the cause: the old one does the same.
- **Not measured on `b13559`:** CPU time and memory, the other models in the table, and the embedding scores.

## Embedding models

Embeddings are used for story grouping (articles into stories) and for the cross-outlet diff (which facts two outlets
share). Every model ran on the CPU profile.

**Story grouping** (`scripts/cluster_gold.py`, 676 articles, folders kept apart). Grouping is deterministic.

| Model | Best F | Threshold | F at app default (0.922) |
|---|---|---|---|
| multilingual-e5-small Q8_0 (default) | 0.747 | 0.90 | 0.746 |
| Qwen3-Embedding-0.6B Q8_0 | 0.768 | 0.70 | 0.477 |
| Qwen3-Embedding-4B Q8_0 | 0.789 | 0.55 | 0.490 |
| EmbeddingGemma 300M Q8_0 | 0.782 | 0.75 | 0.571 |
| Octen-Embedding-8B Q4_K_M | 0.814 | 0.60 | 0.474 |
| Nemotron-3-Embed-8B Q8_0 | 0.837 | 0.50 | 0.411 |

The app's threshold (0.922) was tuned on e5. Every other model needs its own threshold before use, so each was swept on
its own. A paired bootstrap of e5 against EmbeddingGemma gave +0.030 F for EmbeddingGemma (95% range +0.008 to +0.060).
The label set is small (56 true stories of 2 or more), and both thresholds were picked on the same labels. **e5 stays the
default.** The 8B models are not adopted: a grouping sweep takes 72–80 minutes on 2 threads against about 2 minutes for e5.

**Cross-outlet diff** (`scripts/diff_eval.py`, 10 hand-built stories, rows from Qwen3.5-9B, prompt v15). At the default
threshold e5 finds the most shared facts (9.3%) but has the most errors (92% of rows true). The other models reach 100%
rows true at 0.84, with 4.6–6.5% of shared facts found. The 8B models match Qwen and find no more shared facts. The label
set is small (108 facts), so one or two facts move these numbers by 1–2 points.

**Notes**
- Qwen3-Embedding and Octen need `--pooling last` (the app's `[embed]` pooling is `mean`).
- Qwen3-Embedding at 16 articles per call overflows the 512-token embed context. The app's default batch of 16 would need
  changing before any Qwen model is used.

## Removed entries

Dropped because the file is gone or the model was deleted: GPT-oss 20B, Nvidia Nemotron E4B Q4, Qwen3.5-4B Q5_K_M,
Gemma-4 E4B Q5_K_M, LFM2.5-2.6B Q8_0, LFM3-1.7B F16, Unsloth Nemotron Q4, and Mistral Multimodal Embed 1B (llama.cpp
cannot load its architecture).

Also removed from `config/models.toml` on 2026-12-20: the thinking variants of Qwen 4B (512 / 1k / 4k), which broke the
no-reasoning rule, and entries whose files were gone (Gemma-4 E4B Q4_K_M, Granite 4.2 3B, Qwen3.5-2B, Llama 3.2 3B,
Ministral 3 3B, Phi-4-mini and Qwen2.5-Coder 3B).

## Data

- Raw outputs from these runs (per-fact outputs, bench JSON, embed-run logs) were pruned from the repo on 2026-12-06.
- Kept in the repo: the quality and CPU result files in `tests/golden/bench/`, and the v4 diff rows the diff test reads (`tests/golden/diff/rows-v4-s*.json`).
- The Qwen3.5-9B diff rows (`rows-9b-v15-s1`, `-s2`, `-s42`) are kept outside the repo, in the archive drive's `golden-rows-9b/` folder, with a checksum file. Put them back in `tests/golden/diff/` to rerun the scoring below.
- Candidates are in `[[candidates]]` in [config/models.toml](../../config/models.toml). Model files live in `models/`
  (gitignored).

## Reproduce

```sh
uv run python scripts/bench.py --corpus data/corpus.db --per-feed 5 --gpu-only --seed 42 --only <name>
uv run python scripts/bench.py --corpus data/corpus.db --per-feed 5 --gpu-only --prompt v15 --seed 42 --only <name>
uv run python scripts/coverage.py <name>-v14-gpu [...]         # must-haves and shape checks from saved facts
uv run python scripts/cluster_gold.py tests/golden/cluster/gold-corpus.json --sim 0.70 0.80 0.90   # embed server needed
uv run python scripts/diff_probe.py --prompt v15 --seed 42 --window 720 --save-rows tests/golden/diff/rows-9b-v15-s42.json
uv run python scripts/diff_eval.py tests/golden/diff/rows-9b-v15-s*.json          # embed server only
```

`--window 720`: the diff probe measures the window back from today, and the labelled stories are from 22–24 November.
The default 240 hours leaves none of them in the window.
