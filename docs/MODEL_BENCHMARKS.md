# Model benchmarks

This document finds the best pairing of an embedding model and a chat model that fits a low-RAM budget, stays fast on
CPU-only systems, and also works on larger systems. Chat models are compared on verified facts, the shape rule and
CPU time per article; embedding models on story grouping and the cross-outlet diff.

## What changed in this re-run

- **Candidates:** five new chat models added (Qwen3.5-2B, Llama 3.2 3B, Ministral 3 3B, Phi-4-mini, Qwen2.5-Coder 3B).
  Entries whose files were deleted are gone from the table and from `config/models.toml` (see "Removed").
- **Quality runs:** 3 GPU seeds (42, 1, 2) for every chat model at the default prompt, v14. Qwen3.5-4B and Nemotron were
  extended to 5 seeds (3 and 4). Nemotron was also run on v16 for seeds 1 and 2.
- **Timing:** one solo CPU run per model at seed 42. The CPU profile changed for this run: all 24 logical cores and
  12 threads (no pin to cores 0–5). The 10 GB RAM cap stayed. Earlier timings (6 pinned cores) are not comparable:
  the default is 26 s/article then and 33 s/article now.
- **Prompt variants:** the top three models were run on all 18 other prompt variants, **one run each at seed 42**.
  Seed-to-seed spread is 1–3 points, so differences smaller than that are not evidence.
- **Embeddings:** nine embedding models and quants, scored on story grouping and on the cross-outlet diff. Four 8B
  quants (Octen and Nemotron, Q4_K_M and Q8_0) were added this run.
- **Summary:** this table is rewritten; the chart is [img/model-benchmarks-2026-12.svg](img/model-benchmarks-2026-12.svg).

## Setup

- **Corpus:** `data/corpus.db`, `--per-feed 5`, 57 real full-text articles, the same for every run.
- **Settings:** temperature 0.1, `max_tokens` 1024, context 4096, thinking off. Prompt v14 unless noted.
- **Quality:** GPU build `b12680` (same llama.cpp commit as the CPU build), 3 seeds (5 for Qwen3.5-4B and Nemotron),
  mean and range.
- **Coverage:** share of the 32-article draft label set's must-haves (117 items) found in the kept facts, by keyword check.
  It shows the key elements are present, not that each fact is right.
- **Shape rule** (per run, from [EXTRACTION.md](EXTRACTION.md)): at most 1 pronoun-led fact, 2 dates used as figures,
  3 claims with no named speaker. "Shape rule: 3 of 3" means every seed met it.
- **Verified:** share of proposed facts that pass the quote gate. **Dropped:** share the gate rejected.

## Summary: chat models

Quality is the mean of GPU seeds (range in brackets): five for Qwen3.5-4B and Nemotron, three for the rest. CPU time is
one solo run; peak RAM is the model server's. Failed calls: none on any model since the Nemotron parsing fix (see
Findings). Before the fix, Nemotron had 2–3 per seed.

| Model | File | Verified (range) | Core events | All must-haves | Shape rule | Dropped | CPU s/article | CPU peak RAM | What it means |
|---|---|---|---|---|---|---|---|---|---|
| Unsloth Qwen3.5-9B UD-Q4_K_XL | 5.6 GB | 91.1% (90.1–91.6) | 100.0% | 85.5% | 2 of 3 | 4.0% | 71.3 | 6.82 | Best extractor measured: most facts kept, every core event on every seed. Breaks the shape rule on seed 42. CPU time is about twice the default's. Strong-profile candidate only. |
| **Unsloth Nemotron 3.5 Bolt E4B UD-Q3_K_XL** (default) | 4.0 GB | 89.2% (88.6–89.8) | 93.1% | 84.7% | 5 of 5 | 2.1% | 34.0 | 3.33 | **New default.** Ties the previous default on verified facts (0.3 points lower) and meets the shape rule on every seed, with no failed calls after the parsing fix. Drops fewer facts, finds more core events and uses less CPU RAM. Its file is 1.5 times larger and it is slightly slower on CPU. |
| Qwen3.5-4B Q4_K_M | 2.6 GB | 89.5% (88.8–90.5) | 89.7% | 81.1% | 5 of 5 | 3.2% | 32.9 | 4.60 | Previous default. Meets the shape rule on every seed, has a smaller file than Nemotron, and is the faster model on both CPU and GPU. Ties Nemotron on verified facts. |
| Gemma-4 E4B Q4_K_M | 4.7 GB | 87.2% (87.1–87.4) | 93.1% | 88.0% | 0 of 3 | 3.1% | 42.0 | 7.28 | Highest must-have coverage (88.0%), but fails the shape rule on every seed (pronoun and date limits). Highest peak RAM of any model (7.3 GB). |
| LFM3-1.7B Q8_0 | 1.8 GB | 87.1% (86.3–87.6) | 88.5% | 77.4% | 0 of 3 | 9.9% | 25.4 | 2.22 | Fastest on CPU and smallest in RAM, but drops 9.9% of facts and fails the shape rule on every seed. A speed fallback, not a default. |
| Unsloth Qwen3.5-2B UD-Q8_K_XL | 2.7 GB | 82.1% (81.0–83.5) | 90.8% | 67.0% | 0 of 3 | 9.8% | 33.8 | 3.22 | Fails the shape rule badly: 25–38 claims per run with no named speaker. Not a candidate. |
| Granite 4.2 3B Q8_0 | 3.7 GB | 77.1% (76.3–78.0) | 87.4% | 76.7% | 0 of 3 | 15.0% | 43.5 | 4.18 | Drops 15% of facts and has the lowest core-event rate of the usable models. Not a candidate. |
| Llama 3.2 3B Instruct UD-Q8_K_XL | 4.0 GB | 77.0% (75.3–79.6) | 72.4% | 53.8% | 0 of 3 | 17.7% | 35.0 | 4.77 | Lowest must-have coverage (53.8%) and drops 17.7%. Not a candidate. |
| Ministral 3 3B Instruct UD-Q8_K_XL | 4.2 GB | 72.2% (70.1–73.9) | 85.1% | 72.0% | 3 of 3 | 22.5% | 55.2 | 5.00 | Meets the shape rule, but verifies only 72% and drops 22.5%. Not a candidate. |
| Qwen2.5-Coder 3B Instruct Q8_0 | 3.1 GB | 58.0% (56.4–59.5) | 69.0% | 42.7% | 0 of 3 | 38.3% | 35.9 | 3.62 | Drops 38% of facts. Not a candidate. |
| Phi-4-mini Instruct Q8_0 | 3.9 GB | 56.9% (55.8–57.4) | 64.4% | 51.3% | 0 of 3 | 35.5% | 45.6 | 4.70 | Drops 36% of facts. Not a candidate. |

<p align="center">
  <img src="img/model-benchmarks-2026-12.svg" alt="Verified facts against CPU time, 11 chat models">
</p>

**How to read it:** the top-left corner is best (more facts kept, fast). Models far to the right are too slow for the
target; models below about 85% keep too few facts. Only Qwen3.5-9B is above 90%, and only the Qwen3.5-4B default and
Nemotron meet the shape rule on every seed while staying near 90%.

## Prompt variants (top three models, seed 42, one run each)

These runs predate the Nemotron parsing fix, which changed Nemotron's scores (see Findings). Nemotron's v14 and v16
were rerun with the fix; the other rows were not.

Models: the three best on verified rate in the chat summary, each at its best. Verified is the share of proposed facts
that pass the quote gate. "ok" = meets the shape rule on that run.

| Prompt | 9B verified | 9B shape | Nemotron Q3 verified | Nemotron shape | 4B verified | 4B shape |
|---|---|---|---|---|---|---|
| v1 | 94.4% | fail | 84.3% | fail | 90.0% | fail |
| v2 | 85.5% | fail | 89.9% | fail | 84.4% | fail |
| v3 | 93.6% | fail | 89.4% | fail | 89.8% | fail |
| v4 | 92.2% | fail | 89.5% | fail | 87.1% | ok |
| v4l8 | 92.2% | fail | 90.6% | fail | 88.9% | fail |
| v4q | 86.5% | fail | 86.8% | ok | 82.0% | fail |
| v5 | 92.6% | fail | 88.7% | fail | 87.9% | fail |
| v6 | 91.8% | fail | 87.2% | ok | 90.6% | fail |
| v7 | 91.1% | fail | 89.1% | fail | 90.9% | fail |
| v8 | 91.8% | ok | 87.2% | ok | 87.6% | fail |
| v9 | 90.6% | fail | 88.3% | ok | 87.0% | fail |
| v10 | 91.2% | fail | 87.4% | ok | 91.2% | fail |
| v11 | 92.7% | fail | 90.5% | fail | 92.6% | fail |
| v12 | 92.2% | fail | 89.5% | fail | 89.6% | fail |
| v13 | 93.4% | ok | 89.9% | ok | 91.2% | fail |
| v14 (default) | 91.6% | fail | 89.4% | ok | 89.5% | ok |
| v15 | 93.7% | ok | 89.3% | ok | 90.6% | fail |
| v16 | 88.9% | fail | 90.8% | ok | 87.3% | ok |
| v17 | 90.5% | fail | 87.9% | ok | 86.5% | fail |

- **Best shape-passing run per model (seed 42):** 9B **v15** (93.7%), Nemotron **v16** (90.8%), Qwen3.5-4B **v14** (89.5%, the
  current default). The highest raw score in the table, 9B v1 (94.4%), fails the shape rule.
- **These are single runs.** The 9B's scores range from 85.5% to 94.4% across prompts, and seed-to-seed spread on the
  same prompt was 1–3 points. v15 and v13 (93.4%) are not separated by this run.
- **Nemotron v16 did not hold up.** With the parsing fix it scored 90.2%, 87.4% and 89.1% (seeds 42, 1 and 2), a mean of
  88.9%, against 89.2% for v14 over five seeds. Qwen3.5-4B keeps v14 as the default.

## Embedding models

Embeddings are used for story grouping (articles into stories) and for the cross-outlet diff (which facts two outlets
share). Every model was run on the CPU profile. The e5, Qwen and EmbeddingGemma rows used 2 embed threads; the 8B rows
used 12. On Octen Q4 the two thread counts gave identical vectors, so only the timing differs.

### Story grouping

Scored with `scripts/cluster_gold.py` on the 676-article gold corpus, folders kept apart (the pass-mark view). Each
threshold is a separate clustering run. Grouping is **deterministic**: three e5 reruns gave identical numbers, so the
other models were run once.

| Model | Best F | Threshold | Precision | Recall | F at app default (0.922) |
|---|---|---|---|---|---|
| multilingual-e5-small Q8_0 (default) | 0.747 | 0.90 | 0.74 | 0.75 | 0.746 |
| Qwen3-Embedding-0.6B Q8_0 | 0.768 | 0.70 | 0.95 | 0.64 | 0.477 |
| Qwen3-Embedding-4B Q4_K_M | 0.781 | 0.55 | 0.73 | 0.84 | 0.487 |
| Qwen3-Embedding-4B Q8_0 | 0.789 | 0.55 | 0.75 | 0.84 | 0.490 |
| EmbeddingGemma 300M Q8_0 | 0.782 | 0.75 | 0.79 | 0.77 | 0.571 |
| Octen-Embedding-8B Q4_K_M | 0.814 | 0.60 | 0.89 | 0.75 | 0.474 |
| Octen-Embedding-8B Q8_0 | 0.801 | 0.65 | 0.91 | 0.72 | 0.472 |
| Nemotron-3-Embed-8B Q4_K_M | 0.833 | 0.50 | 0.87 | 0.80 | 0.411 |
| Nemotron-3-Embed-8B Q8_0 | 0.837 | 0.50 | 0.86 | 0.81 | 0.411 |

The app's grouping threshold (0.922) was tuned on e5. At that threshold the Qwen models, EmbeddingGemma and the 8B models
score 0.41–0.57, so the app would need a per-model threshold before any of them is used. Each model's threshold was swept on its own,
so the best F is the fair comparison. The sweep started at 0.70 for the first runs and was extended down to 0.50 for each Qwen model.
The 8B models were swept from 0.50 to 0.98. Nemotron's low-range pass (0.30–0.45) scored lower (0.762 Q4 and 0.755 Q8 at 0.45),
so its peak at 0.50 is inside the sweep.

**Paired bootstrap, e5 against EmbeddingGemma.** Resampling the labelled stories 1,000 times, EmbeddingGemma at 0.75 beats
e5 at 0.90 by +0.030 F on average (95% range +0.008 to +0.060) and wins in every resample. Both thresholds were picked on
the same labels, which the test does not account for, and the label set is small (56 true stories of 2 or more). e5 stays
the default.

### Cross-outlet diff

Scored with `scripts/diff_eval.py` on the 10 hand-built stories, replaying saved rows from **Qwen3.5-9B, prompt v15,
seeds 42, 1 and 2** (three row sets, so the three runs are the chat seeds). The fact-match threshold `FACT_SIM` (0.88)
was tuned on e5, so each model was swept from 0.80 to 0.94. Each cell in the table gives the values at
0.84 / 0.88 / 0.92.

| Model | Rows true | Shared facts found | Core events found | Unearned credits | Hidden facts |
|---|---|---|---|---|---|
| multilingual-e5-small Q8_0 (default) | 86.5 / 92.3 / 100.0 | 9.3 / 9.3 / 5.6 | 47.2 / 47.2 / 33.3 | 18.7 / 13.3 / 16.7 | 41.6 / 29.4 / 27.3 |
| Qwen3-Embedding-0.6B Q8_0 | 100.0 / 100.0 / 100.0 | 4.6 / 3.7 / 2.8 | 41.7 / 33.3 / 25.0 | 8.3 / 11.1 / 0.0 | 14.3 / 20.0 / 0.0 |
| Qwen3-Embedding-4B Q4_K_M | 100.0 / 100.0 / 100.0 | 5.6 / 4.6 / 4.6 | 41.7 / 41.7 / 41.7 | 6.7 / 9.8 / 0.0 | 11.1 / 17.8 / 0.0 |
| Qwen3-Embedding-4B Q8_0 | 100.0 / 100.0 / 100.0 | 4.6 / 4.6 / 4.6 | 41.7 / 41.7 / 41.7 | 7.7 / 0.0 / 0.0 | 12.5 / 0.0 / 0.0 |
| EmbeddingGemma 300M Q8_0 | 100.0 / 100.0 / 100.0 | 6.5 / 4.6 / 1.9 | 41.7 / 41.7 / 16.7 | 6.7 / 0.0 / 0.0 | 12.5 / 0.0 / 0.0 |
| Octen-Embedding-8B Q4_K_M | 100.0 / 100.0 / 100.0 | 4.6 / 4.6 / 4.6 | 41.7 / 41.7 / 41.7 | 7.1 / 7.7 / 0.0 | 12.5 / 14.3 / 0.0 |
| Nemotron-3-Embed-8B Q4_K_M | 100.0 / 100.0 / 100.0 | 4.6 / 4.6 / 0.9 | 41.7 / 41.7 / 8.3 | 0.0 / 0.0 / 0.0 | 0.0 / 0.0 / 0.0 |
| Octen-Embedding-8B Q8_0 | 100.0 / 100.0 / 100.0 | 4.6 / 4.6 / 4.6 | 41.7 / 41.7 / 41.7 | 7.1 / 7.7 / 0.0 | 12.5 / 14.3 / 0.0 |
| Nemotron-3-Embed-8B Q8_0 | 100.0 / 100.0 / 100.0 | 4.6 / 4.6 / 1.9 | 41.7 / 41.7 / 16.7 | 0.0 / 0.0 / 0.0 | 0.0 / 0.0 / 0.0 |

- **Rows true:** share of shared rows where every credited outlet really states the sentence (higher is better).
- **Shared facts found:** share of the 108 labelled shared facts that appear in a row crediting two or more outlets.
- **Unearned / hidden:** credits and facts that were merged in without the sentence saying them (lower is better).
- At its default threshold e5 finds the most shared facts (9.3%) but has the most errors (92% rows true). The other
  four reach 100% rows true at 0.84, with 4.6–6.5% of facts found. The label set is small (108 facts), so one or two
  facts move these numbers by 1–2 points.
- The 8B embedders form a different number of shared rows: at 0.88 Octen forms 6 and Nemotron 4, so Nemotron's 100% rows
  true is out of 4 rows. The 8B models find the same 4.6% of shared facts and 41.7% of core events as Qwen at 0.84–0.88.

### Embedding notes

- **Qwen3-Embedding needs `--pooling last`** (the app's `[embed]` pooling is `mean`; the scratch configs set it per model).
  EmbeddingGemma wants its own prompts (`task: search result | query: ` and `title: none | text: `).
- **Qwen3-Embedding at 16 articles per call overflows the 512-token embed context** ("Context size has been exceeded").
  These runs used one article per call. The app's default batch of 16 would need changing before any Qwen model is used.
- **Embed time** on 2 CPU threads, grouping of 676 articles, whole threshold sweep: e5 and EmbeddingGemma about 2 minutes;
  Qwen3-Embedding 0.6B about 7 minutes; Qwen3-Embedding 4B about 40–50 minutes (one article per call, so not directly comparable).
- **8B embedders** (Octen and Nemotron, Q4_K_M and Q8_0): one article per call, 512-token context. Octen needs
  `--pooling last`; Nemotron uses `mean`. Grouping sweep time, 676 articles: Octen Q4 about 72 min on 2 threads and 15 min on
  12; Nemotron Q4 about 80 min and 16 min; Octen Q8 19 min and Nemotron Q8 21 min (both 12 threads). Nemotron's low-range
  pass (0.30–0.45) took a further 16–23 min.
- **Mistral Multimodal Embed** is no longer in `models/`, so it is not in this run (see Earlier results).

## Removed entries

Dropped from the summary and the candidate list because the file is gone or the model was deleted or never ran here:
GPT-oss 20B (its file is no longer in `models/`), Nvidia Nemotron E4B Q4 (deleted
2026-11-26), Qwen3.5-4B Q5_K_M and Gemma-4 E4B Q5_K_M (deleted 2026-11-24), LFM2.5-2.6B Q8_0 and LFM3-1.7B F16 (files
no longer in `models/`), Unsloth Nemotron Q4 (file no longer in `models/`), and the earlier v4-only summary rows.
Thinking variants (Qwen 4B with thinking 512 / 1k / 4k) stay in `config/models.toml` as benchmark-only; they break the
no-reasoning rule and are not part of this summary.

## Findings

- **Qwen3.5-9B is the best extractor measured** (91.1% verified, every core event on every seed). It breaks the shape
  rule on seed 42 and is about twice as slow on CPU as the default (71 s/article). It is not the default, but this model
  deserves the 3-seed check with v15.
- **Nemotron's failed calls were a parsing bug, now fixed.** Nemotron writes its reasoning into the reply as a
  `<|channel>thought … <channel|>` block. The client only stripped `<think>` blocks, so valid JSON after the block failed to
  parse. Stripping the block in `gz/llm/client.py` removed every failed call, which had been 2–3 per seed. One reply was cut
  off by the 1024-token output limit; salvage keeps its complete facts. Nemotron's reasoning uses output tokens, so the
  limit matters more on CPU.
- **Nemotron E4B Q3 is the default.** With the parsing fix, five seeds at the default prompt give 89.2% (88.6–89.8)
  against the previous default's 89.5%. It meets
  the shape rule on every seed, drops fewer facts (2.1% against 3.2%) and uses less CPU RAM, but its file is larger and it is
  slightly slower on CPU (34 s/article against 33 s). The CPU time predates the fix, which changes parsing only.
- **Qwen3.5-4B is the smallest model that meets the shape rule on every seed** (2.6 GB, against 4.0 GB for Nemotron).
  It is also the faster of the two tied models, so it was the default until Nemotron was promoted on 2026-12-05 for its
  lower drop rate, higher core-event rate and lower CPU peak RAM.
- **Gemma-4 and LFM3 fail the shape rule** on every seed. Gemma gets the most must-haves; LFM3 is the fastest.
- **Five new models do not beat the default.** Qwen3.5-2B, Llama 3.2 3B, Ministral 3 3B, Phi-4-mini and Qwen2.5-Coder 3B
  verify 56.9–82.1% of facts. Phi-4-mini and Qwen2.5-Coder drop more than a third of their facts.
- **Prompt and model interact, but single-seed gains are noise.** The best seed-42 prompt differs by model (v15 for the 9B,
  v16 for Nemotron, v14 for the 4B). Nemotron's v16 advantage did not hold on repeat seeds.
- **The 8B embedders are not adopted.** Nemotron has the best grouping F (0.833 Q4, 0.837 Q8, at threshold 0.50) against
  0.747 for e5, and Octen reaches 0.814 and 0.801. The gain needs a per-model threshold (at the app's 0.922 they score
  0.41–0.47), and a grouping sweep takes 72–80 min on 2 threads against about 2 min for e5. On the cross-outlet diff they
  match Qwen at 0.84–0.88 and find no more shared facts.
- **What this does not show:** whether the extra verified facts are good facts, or whether the labels are complete.
  The coverage set is a draft of 32 articles (117 must-haves).

## Earlier results (not re-run)

- **Thinking variants** (2026-11-27): thinking finds the core events but breaks the shape rule, and costs 3–4× the CPU
  time. Not adopted.
- **Nemotron Q4 and Gemma/Qwen Q5 quants** (2026-11-24/26): no gain over Q3/Q4 and slower. Deleted.
- **Mistral Multimodal Embed 1B** (2026-12-01): not benchmarked; llama.cpp cannot load its architecture
  (`mistral_contrastive`), and the file is no longer in `models/`.

## Data

- Quality rows: `tests/golden/bench/bench-2026120{4,5}-*-v14-gpu*.json` (seeds 42, `-s1` to `-s4`); CPU timing:
  `bench-2026120{4,5}-*-v14.json`; prompt runs: `bench-2026120{4,5}-*-v<prompt>-gpu.json`. Per-fact outputs:
  `data/bench/facts-<model>-<prompt>-gpu[-s<seed>].json`, local only.
- Diff rows (new golden inputs for `diff_eval.py`): `tests/golden/diff/rows-9b-v15-s42.json`, `rows-9b-v15-s1.json`,
  `rows-9b-v15-s2.json`.
- 8B embedder runs (12 threads): `data/embed-runs/grp-8b-*-t12*.txt`, `data/embed-runs/diffsim-*-t12-*.txt`, and the driver
  `data/embed-runs/run_8b_t12.sh` with its log. Local only; the scratch configs are in `data/embed-runs/cfg-8b/`.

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
The default 240 hours leaves none of them in the window, and no fact is extracted.

Candidates are in `[[candidates]]` in [config/models.toml](../config/models.toml). Model files live in `models/`
(gitignored).
