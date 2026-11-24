# Groundzero

A self-hosted news digest for small CPU-only machines. It fetches your feeds, groups articles into
stories, counts **independent** sources (syndicated copies count once), and for the most-covered
stories asks a small local model (llama.cpp) for facts. Every fact must quote the article verbatim,
carry the quote's numbers and keep its attribution; plain code checks that, not another model.

`demo/` is the original UI mock and test fixture (read-only). `notes.md` is the build plan.

## Run it

```sh
uv sync                                   # Python 3.12 + deps (uv installs the interpreter)
scripts/dev.sh                            # http://127.0.0.1:8000, auto-reload, empty database
scripts/dev.sh --fixture                  # or: the demo's 23 Nov fixture, frozen at 17:15 CST
```

Without the fixture, start from an empty DB: add feeds (or import OPML) in **Sources**, then **Run now**.
Production-style: `uv run python -m gz` (honours host/port/auth/JSON logs from config).

### Model servers (llama.cpp)

Everything is repo-local and gitignored: `.local/` (cmake venv + llama.cpp source/builds) and `models/`.

1. Toolchain and build (CPU, AVX2 not native, so the dev box runs the same instruction set as the
   i5-8500T target and its timings aren't flattered by AVX-512):
   ```sh
   uv venv .local/tools && uv pip install --python .local/tools/bin/python cmake
   git clone --depth 1 https://github.com/ggml-org/llama.cpp .local/llama.cpp
   PATH=$PWD/.local/tools/bin:$PATH cmake -S .local/llama.cpp -B .local/llama.cpp/build-cpu -G Ninja \
     -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON \
     -DGGML_BMI2=ON -DGGML_AVX512=OFF -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF
   PATH=$PWD/.local/tools/bin:$PATH cmake --build .local/llama.cpp/build-cpu -j --target llama-server llama-bench
   ```
   **llama.cpp commit: `12d47ba`** (2026-11-23). Pin it: `git -C .local/llama.cpp checkout 12d47ba` before a rebuild.
2. Models in `models/`: `chat.gguf` (symlink to the chosen candidate), `embed.gguf` (multilingual-e5-small
   Q8_0 from `keisuke-miyako/multilingual-e5-small-gguf-q8_0`; the `cstr/…` conversion does not load).
   Benchmark candidates are listed in `config/models.toml`.
3. `scripts/llama.sh flags`, then `scripts/llama.sh start` and `scripts/llama.sh status`.

Ingest, coverage and headlines work without them; clustering needs the **embed** server and
extraction needs **chat**. When a server is down, that stage fails with a clear log line and the next
run recovers.

## Pipeline

ingest → quality → embed → cluster → tally → extract → verify → diff → render, one run at a time,
on a schedule (hourly by default) or with **Run now**. Progress streams to every open browser (SSE).

| Stage | What it does | Model? |
|---|---|---|
| ingest | Conditional GET per feed, per-host limits, backoff, health; edits on known URLs become revisions | no |
| quality | Full text with trafilatura or a CSS selector; F/P/T text quality; subscribe-wall detection | no |
| embed | Article vectors from the embed server, cached per model | embed |
| cluster | Per-folder centroid join within the window, entity/time sanity check; stable story IDs | no |
| tally | Independent sources (copy detection), ranking, tiers, lead headline | no |
| extract | Tier B stories: one article per independent outlet, token-truncated, JSON-schema output | chat |
| verify | Quote found verbatim, numbers match, attribution kept → verified / moved / dropped | no |
| diff | Facts grouped across outlets (shared/unique), differing figures | embed |
| render | ntfy ping if anything changed | no |

## Tests

```sh
uv run pytest                 # unit + integration + browser (Playwright), no network, no model
uv run pytest -m live         # 3 real feeds
uv run pytest -m llm          # against running llama-servers (not run yet)
uv run python scripts/eval_cluster.py   # cluster P/R/F1 vs fixture labels (needs the embed server)
uv run python scripts/bench.py          # model benchmark on the CPU profile (needs model files)
```

A fake llama-server (`tests/fakellama.py`) and recorded model outputs built from the fixture's
prepared facts (`tests/llmfix.py`) make the extraction pipeline testable without a model.

## Deploy

- systemd (user): `scripts/install_units.sh` installs `groundzero.service` and
  `groundzero-llama@{chat,embed}.service` with this checkout's paths and the core/RAM limits from
  `config/models.toml`.
- Container (app only; model servers stay on the host): see `deploy/Containerfile`. Binding beyond
  localhost requires `GZ_SERVER__AUTH_TOKEN`.
- Backups: `uv run python scripts/backup_db.py` (online, integrity-checked, rotated).
- Schema changes: `gz/migrations/NNNN_*.sql` (see the README there).

Configuration reference: [docs/CONFIG.md](docs/CONFIG.md).

## Status

Phases 0–7 of `notes.md` are implemented, plus the phase 8 hardening items that don't need extra
hardware. Not done yet, because they need models or the target machine:

- llama.cpp build and model downloads; `-m llm` tests; `scripts/bench.py` results; the clustering
  baseline (`tests/golden/cluster_baseline.json`); an end-to-end run on live feeds with local models.
- Validation on the real CPU-only target (AVX2 build, timings, `cap`/`cutoff` estimates).
- Multi-worker job hand-off (desktop GPU), llama-swap for per-folder models, Miniflux/FreshRSS sync.
