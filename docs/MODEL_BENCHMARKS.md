# Model benchmarks

Chat models for fact extraction, measured with `scripts/bench.py`. Status 2026-11-27. The default stays
**Qwen3.5-4B Q4_K_M** until a candidate wins under the rule in [EXTRACTION.md](EXTRACTION.md). No candidate has won.
These runs used prompt v4; the default is now v14 (v4's wording with an 8-item limit and three added lines, 2026-12-02;
see [EXTRACTION.md](EXTRACTION.md)). Embedding
models are at the end. Differences here are a general picture: several gaps are within seed noise, and some may come
from the prompt rather than the model.

## Setup

- **Corpus:** `data/corpus.db`, `--per-feed 5`, 57 real full-text articles. The same articles for every run.
- **Prompt:** v4, temperature 0.1, seed 42 unless noted, `max_tokens` 640, context 4096, thinking off.
- **CPU profile** (target emulation): cores 0-5, 10 GB cap, llama.cpp `12d47ba`, AVX2 build.
- **GPU profile:** prebuilt release `b12680` (same commit), CUDA, cores 6-11. GPU output differs slightly from CPU, so
  compare GPU with GPU. Use CPU for timing and to confirm a finalist.
- **Timing:** run one model at a time. Runs that shared the machine with another job are marked contended; their speeds
  are not used.
- **Shape rule** (from EXTRACTION.md): per run, at most 1 pronoun-led fact, 2 dates used as figures, 3 claims with no
  named speaker.
- **Coverage:** share of the 18-article draft label set's must-haves (64) present in the kept facts, by keyword check.
  It shows the key elements are present, not that a fact is right. `scripts/coverage.py`.

## Summary

GPU means over seeds 42, 1, 2 and 3. CPU is solo, seed 42. Peak RSS is the model server's.

| Model | Verified (range) | Core events | All must-haves | Shape rule | CPU s/art | CPU peak RSS | Verdict |
|---|---|---|---|---|---|---|---|
| **Qwen3.5-4B Q4_K_M, v4** (default) | 87.6% (86.2–89.1) | 91.7% | 81.6% | fails 3 of 5 (dates) | 26.1 | 4.40 GB | default |
| Unsloth Qwen3.5-9B Q4_K_XL | **92.8%** (92.2–93.5) | **100%** | **88.7%** | fails 4 of 5 (no speaker) | 59.6 | 8.0 GB | best extractor; too slow and heavy for the target |
| Qwen 4B + thinking 512 | 89.0% | 95.0% | 83.0% | fails 3 of 5 | 56.8 | 4.62 GB | not adopted |
| Qwen 4B + thinking 1k | 89.0% | **100%** | 85.4% | fails 2 of 5 pronoun, 1 no speaker | 86.1 (3.4×) | 4.63 GB | core gain, fails shape rule |
| Qwen 4B + thinking 4k | 89.5% | 96.7% | 84.4% | not checked | not run | — | no better than 1k |
| Unsloth Nemotron E4B Q3 | 88.9% | 93.3% | 77.4% | not checked | 27.4 | 4.36 GB | candidate; gains within noise |
| Unsloth Nemotron E4B Q4 | 89.3% | 93.3% | 81.1% | not checked | 32.4 | 5.41 GB | candidate; slowest Unsloth quant |
| Nvidia Nemotron E4B Q4 | 87.1% | — | — | — | 32.6 | 7.93 GB | **deleted 2026-11-26** |
| LFM2.5-2.6B Q8_0 | 84.0% | 81.7% | 69.3% | fails every run | 29.4 | 3.21 GB | not better than Qwen |
| LFM3-1.7B F16 | 83.5% | 85.0% | 69.3% | fails every run | 29.3 | 3.72 GB | not the fast fallback |
| Granite 4.2 3B Q8_0 | 76.3% | 80.0% | 69.8% | meets every limit in 3 of 5 | 40.0 | 4.26 GB | lowest verified; slow |
| GPT-oss 20B Q4_K_M, v4, reasoning budget 0 | 75.0% (one run, seed 42) | not run | not run | not checked | 25.1 | 9.98 GB | not a candidate; lower verified, more dropped, over the 10 GB cap |

Dropped share (facts the quote gate rejected) on GPU: Qwen 4.3%, Qwen 9B 3.0%, Nemotron Q3 2.9%, Nemotron Q4 2.8%,
Granite 16.3%, LFM2.5 7.1%, LFM3 12.0%, GPT-oss 17.5% (CPU). Failed calls over 57 articles: none for Qwen, Qwen 9B, LFM, Granite
and GPT-oss; 3 each for the Nemotron Q3 and Q4 quants; 2 for the deleted Nvidia Nemotron Q4.

Speed: on GPU, Qwen is 1.9 s per article; the 9B 4.0. On CPU, Qwen is 26 s per article, and Q4 is about 24% slower than
Qwen. Q4 is about 18% slower than Q3. Q4 uses about 1.0 GB more resident memory than Qwen, but about 1.2 GB less
anonymous memory.

## Findings

- **Qwen3.5-9B is the best extractor measured.** It verifies 5.3 points more facts than Qwen v4 on GPU (ranges do not
  overlap), finds every core event on every seed, and covers about 7 points more must-haves. But it breaks the
  unnamed-speaker limit in 4 of 5 runs (3 to 7 claims), so it cannot become the default as is. On the CPU it takes
  59.6 s per article (2.3× Qwen), and its peak of 8.0 GB puts the stack over the 8 GB soft budget. It is a strong-profile
  candidate, not a light one.
- **Thinking finds the core events, and breaks the shape rule.** With a 1,024-token thinking budget (capped with
  llama.cpp's `--reasoning-budget`) the 4B finds every core event on every GPU seed. The other gains are within seed
  noise. Its output is about 4× longer, and it is over the pronoun-led limit in 2 of 5 runs and the unnamed-speaker limit
  in 1. 512 tokens loses the core-event gain
  (1 of 4 seeds at 100%). 4,096 is no better than 1,024. Unlimited thinking never reached an answer. Thinking also conflicts
  with the design rule of no reasoning passes. Thinking candidates exist only for this benchmark, in `config/models.toml`.
- **LFM2.5 and LFM3 do not beat the default.** Neither passes the shape rule on any run. LFM2.5's thinking raises core
  events to 91.7% but lowers verified to 79.7%. LFM3 is no faster than Qwen on either profile, and its file is bigger.
  - LFM2.5's GGUF always opens a thinking block and ignores `enable_thinking`, so its no-thinking runs used
    `--reasoning-budget 0`. Its grammar sampler fails when the client sends `reasoning_format: none`, so `bench.py`
    passed `--no-reasoning-format` (benchmark only; the app's client is unchanged).
- **Granite 4.2 3B** has the best shape of the no-thinking candidates (three of five runs meet every limit), but the
  lowest verified rate, middling coverage and the slowest CPU time. Not a candidate for the default.
- **The two Nemotron quants** verify about 1.3 to 1.7 points more than Qwen on GPU. Qwen's range overlaps both, so treat
  that as a likely edge, not a settled one. Q4 is the best quant on verified rate, but only by 0.4 points over Q3 (a tie
  under the project's rule), for about 20% more GPU time. The Nvidia Nemotron Q4 was deleted: lowest verified of the
  Nemotron quants, 7.9 GB resident on CPU, and two failed calls per run.
- **GPT-oss 20B does not beat the default.** It verifies 10 points fewer facts than Qwen, drops 17.5% at the gate, and
  finds 3.0 facts per article against Qwen's 4.0. Speed on CPU is about the same, but its 11.6 GB file gives a 9.98 GB peak
  RSS, over the 8 GB soft and 10 GB hard limits. It always opens a harmony reasoning block, so it was run with
  `--reasoning-budget 0` (no reasoning, as the app requires). Its harmony wrapper tokens land in `content`, which the
  client does not strip, so every call failed on the first run. A local parser fix (not kept) made the calls parse.
- **Quality differences are small relative to seed noise.** Each model's verified range is about 1 to 3 points wide.
  Facts per article are about 4.1 for all of them.
- **What this does not show:** whether the extra verified facts are good facts, or whether the labels are complete.
  The coverage set is a draft of 18 articles.

## Prompt variants (Unsloth Q3)

Every prompt in `gz/llm/prompts/` was run on Unsloth Q3, GPU, seed 42 (v4 has four seeds). Differences under about 1.5
points on verified rate are within noise (v4's seeds spanned 88.4–89.5%).

| Prompt | Verified | Dropped | Core | All must-haves | Kept | Shape (pronoun / date / no speaker) |
|---|---|---|---|---|---|---|
| v1 (first) | 83.5% | 1.7% | 78.6% | 69.4% | 233 | 5 / 3 / 0 |
| v2 | 89.9% | 0.8% | 80.0% | 66.0% | 245 | 3 / 0 / 1 |
| v3 | 89.4% | 1.6% | 80.0% | 71.7% | 250 | 1 / 7 / 2 |
| **v4 (default)** | 89.5% | 2.2% | 93.3% | 77.4% | 261 | 1 / 2 / 1 |
| v4q | 86.4% | 4.5% | 86.7% | 75.5% | 253 | 0 / 0 / 2 |
| v5 | 89.4% | 2.6% | 93.3% | 77.4% | 258 | 0 / 3 / 1 |
| v6 | 86.8% | 4.2% | 86.7% | 73.6% | 254 | 0 / 3 / 0 |
| v7 | 88.5% | 3.5% | 93.3% | 83.0% | 327 | 0 / 2 / 4 |
| v8 | 87.2% | 2.3% | 86.7% | 69.8% | 252 | 0 / 1 / 0 |
| v9 | 89.7% | 2.2% | 100% | 81.1% | 314 | 0 / 1 / 1 |
| v10 | 87.4% | 3.4% | 100% | **84.9%** | 253 | 0 / 2 / 3 |

"Kept" is verified or moved facts over 57 articles.

- **v10 has the best coverage** and about the same kept facts as v4, at about 20% more GPU time. v9 and v7 gain coverage by
  writing 20 to 25% more facts, which breaks the 15% output limit for a prompt change.
- **v10 fails the shape rule on both models.** On Qwen it verifies 92.2% (against 87.6%) but writes 3, 7 and 10 claims
  with no named speaker across three seeds. On Q3 it covers 3.7 points more must-haves and verifies 1.6 points fewer.
  The unnamed-speaker problem is the cause. A v10 that requires a named speaker for claims is the obvious next prompt
  to test; that would be a new prompt.
- **v4 was chosen for Qwen.** A prompt that suits Q3 may not suit Qwen; check any prompt on Qwen before changing the default.

## Embedding models

The app embeds article text for story grouping and fact matching with **multilingual-e5-small Q8_0** (118M parameters,
132 MB, converted here with `scripts/convert_embed.py`). A candidate is measured with `scripts/cluster_gold.py` (grouping
on the hand labels) and `scripts/diff_eval.py` (fact matching), and timed on the CPU profile.

| Model | Loads in llama.cpp | Verdict |
|---|---|---|
| **multilingual-e5-small Q8_0** (default) | yes | default |
| Mistral Multimodal Embed 1B Q8_0 (2026-12-01) | **no**: `unknown model architecture: 'mistral_contrastive'` on both builds (`b12680`) | **not benchmarked**; cannot run in the stack |

**Mistral Multimodal Embed 1B** (`models/Mistral-Multimodal-Embed-1B-Q8_0.gguf`, 1.32 GB) is Mistral's image, video and
text dual encoder (1.24B parameters: text 783M, vision 409M, video 50M; 1,024-dimension vectors). Its GGUF declares the
architecture `mistral_contrastive`, which upstream llama.cpp does not have, and it carries no tokenizer or model settings
in its metadata (9 keys), so it needs its publisher's own Python loader. That breaks the llama.cpp-only runtime. Even if
support lands, expect it to be far slower than e5-small on the CPU (its text tower is about 7× the size, against 2.7 minutes
of embedding a day now) and about 0.8 GB more resident memory; the app embeds only text, so the vision and video parts
are dead weight. Revisit only if llama.cpp adds the architecture.

## Earlier results (2026-11-24, from project notes; not re-scored)

- **Qwen3.5 Q5_K_M:** no gain over Q4_K_M (83.7% vs 86.3% on the older gate). Deleted.
- **Gemma 4 E4B Q5_K_M:** no gain over Q4_K_M (81.4% vs 82.8%). Deleted.
- **Qwen3-4B-Instruct-2507:** weakest on the fixture bench. Deleted.
- **Gemma 4 E4B Q4_K_M:** most faithful, slowest. Kept as a fallback.
- **LFM3 1.7B Q8_0:** fastest and smallest, least faithful. Kept as a fallback.

## Data

- Summary rows per run: `tests/golden/bench/latest-*.json` (the newest run for each name) and dated `bench-<stamp>-*.json`
  copies (never overwritten).
- Per-fact outputs: `data/bench/facts-<model>-<prompt>-<profile>-s<seed>.json`. Local only.
- A pronoun counter fix on 2026-11-27 counts only bare starts ("This year's El Niño" names its subject). It lowered four
  counts and changed no verdict.
- Runs with `--only` merge into the existing `latest-*.json` only when the corpus and prompt match.
- The Pipeline view reads `tests/golden/bench/latest.json` (CPU, default prompt, fixture).

## Reproduce

```sh
uv run python scripts/bench.py --corpus data/corpus.db --per-feed 5 --only <name> [--seed N] [--gpu-only]
uv run python scripts/bench.py --corpus data/corpus.db --per-feed 5 --only <name> --cpus 6-11 --port 8093 --mem-gb 10
uv run python scripts/coverage.py <dump-name> [...]    # e.g. qwen3.5-4b-q4_k_m-v4
```

Candidates are listed in `[[candidates]]` in [config/models.toml](../config/models.toml). Use a candidate's `name` with
`--only`. Model files live in `models/` (gitignored). The Unsloth Q4 came from `unsloth/NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF`.
