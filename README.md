# Groundzero

A self-hosted news digest for small CPU-only machines. It fetches your feeds, groups articles into stories, and counts
**independent** sources (syndicated copies count once). For the most-covered stories, a small local model (llama.cpp)
pulls out facts. Every fact must quote its article verbatim, keep the quote's numbers and keep its attribution. Plain
code checks that; no other model does. Stories are grouped only by similarity, and the app does not say whether outlets
agree or differ.

- `notes.md`: the current plan, rules and todo list.
- `docs/`: [CONFIG.md](docs/CONFIG.md) settings, [EXTRACTION.md](docs/EXTRACTION.md) what the model extracts,
  [GROUP_CHECK.md](docs/GROUP_CHECK.md) the group check, [TRIAL.md](docs/TRIAL.md) the live trial,
  [MODEL_BENCHMARKS.md](docs/MODEL_BENCHMARKS.md) model measurements.
- `demo/` is the original UI mock and test fixture: read-only, gitignored, so a fresh clone doesn't have it. The app runs
  without it, but `scripts/dev.sh --fixture` and `scripts/inbox.sh start` need it, and so do some tests.

## Run it

```sh
uv sync                                   # Python 3.12 + deps (uv installs the interpreter)
scripts/dev.sh                            # http://127.0.0.1:8000, auto-reload, empty database
scripts/dev.sh --fixture                  # or: the demo's 23 Nov fixture, frozen at 17:15 CST
```

Without the fixture, add feeds (or import OPML) in **Sources**, then **Run now**. The first feed you add by hand also
creates the first folder. **New folder** makes more; the pencil renames one, and an empty folder can be deleted.

Article pictures and source icons are fetched by runs and served by the app, so the page contacts no publisher. They are
kept beside the database (`data/<name>-images/`, `data/<name>-icons/`); database backups don't include them.

To keep a local instance collecting feeds in the background (chat model off), use `scripts/inbox.sh start` (details at
the top of the script). For production-style running: `uv run python -m gz` (host, port, auth and JSON logs come from
config).

## Model servers (llama.cpp)

Everything is repo-local and gitignored: `.local/` (cmake venv and llama.cpp source and builds) and `models/`.

1. **Build** (CPU, AVX2 not native: the dev box runs the same instruction set as the i5-8500T target, so its timings
   aren't flattered by AVX-512):
   ```sh
   uv venv .local/tools && uv pip install --python .local/tools/bin/python cmake
   git clone --depth 1 https://github.com/ggml-org/llama.cpp .local/llama.cpp
   PATH=$PWD/.local/tools/bin:$PATH cmake -S .local/llama.cpp -B .local/llama.cpp/build-cpu -G Ninja \
     -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON \
     -DGGML_BMI2=ON -DGGML_AVX512=OFF -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF
   PATH=$PWD/.local/tools/bin:$PATH cmake --build .local/llama.cpp/build-cpu -j --target llama-server llama-bench
   ```
   Pinned to commit **`12d47ba`** (2026-11-23): `git -C .local/llama.cpp checkout 12d47ba` before a rebuild.
2. **Models** in `models/`: `chat.gguf` (symlink to the chosen model, Qwen3.5-4B Q4_K_M) and `embed.gguf` (symlink to
   `multilingual-e5-small-spm-Q8_0.gguf`). **Build the embed file yourself** from the official model, with the commands
   at the top of `scripts/convert_embed.py`. A conversion with the wrong tokenizer loads and answers, but makes every
   text look alike. Check it with `uv run pytest -m llm -k reference` while the embed server is up. Benchmark candidates
   are listed in `config/models.toml`.
3. `scripts/llama.sh flags`, then `scripts/llama.sh start` and `scripts/llama.sh status`.

Ingest, coverage and headlines work without the servers. Clustering needs **embed**, and extraction needs **chat**. When
a server is down, that stage logs a clear error and the next run recovers.

## Pipeline

ingest → quality → embed → cluster → tally → extract → verify → diff, one run at a time, on a schedule (hourly by
default) or with **Run now**. Progress streams to open browsers (SSE).

| Stage | What it does | Model? |
|---|---|---|
| ingest | Conditional GET per feed, per-host limits, backoff and health; edits to known URLs become revisions; old articles deleted only if set in Settings (off by default) | no |
| quality | Full text with trafilatura or a CSS selector; text quality; subscribe-wall detection | no |
| embed | Article vectors from the embed server, cached per model | embed |
| cluster | Join the closest story (embedding plus shared uncommon words), in the same folder, within the window; roundups stay alone | no |
| tally | Independent sources (copy detection), ranking, tiers, lead headline | no |
| extract | Tier B stories: one article per independent outlet, token-truncated, JSON-schema output | chat |
| verify | Quote found verbatim, numbers match, attribution kept → verified, moved or dropped | no |
| diff | Facts matched across outlets, each with its source sentence; then the group check (`docs/GROUP_CHECK.md`) | embed, chat |

## Tests

```sh
uv run pytest                 # unit + integration + browser (Playwright), no network, no model
uv run pytest -m live         # 3 real feeds
uv run pytest -m llm          # against running llama-servers (scripts/llama.sh start chat / embed)
uv run python scripts/eval_cluster.py   # cluster P/R/F1 vs fixture labels (needs the embed server)
uv run python scripts/bench.py          # model benchmark on the CPU profile (needs model files)
```

Without `demo/data.js`, feed fetching, grouping and fact extraction run on made-up articles (`tests/standin.py`). Tests
that need the demo are skipped, including the screen comparisons, so a pass there covers less (`uv run pytest -rs`
lists the skips). `GZ_NO_DEMO=1 uv run pytest` checks this on a copy. A fake llama-server (`tests/fakellama.py`) and
recorded model outputs (`tests/llmfix.py`) make extraction testable without a model.

## Export, restore and backups

All under **Settings → Data**.

- **OPML** carries sources and folders to or from another reader.
- **Export JSON** has settings, folders, sources and saved articles with their text. **Restore** shows what it would do
  first. It only adds what's missing, and replaces your settings only if you tick that. Exports made before 2026-11-26
  lack saved articles' text.
- **Download copy** is the whole database, checked, without the pictures (runs fetch recent ones again). To put one in
  place, stop the app, move the old database aside **with its `-wal` and `-shm` files**, copy the download to that name,
  and start the app. For the live inbox:

  ```sh
  scripts/inbox.sh stop
  mkdir -p data/replaced && mv data/inbox.db* data/replaced/
  cp ~/Downloads/groundzero-….db data/inbox.db
  scripts/inbox.sh start
  ```
- On a schedule: `uv run python scripts/backup_db.py` (online, integrity-checked, rotated).

## Deploy

- **systemd (user):** `scripts/install_units.sh` installs `groundzero.service` and
  `groundzero-llama@{chat,embed}.service` with this checkout's paths and the core and RAM limits in `config/models.toml`.
- **Container** (app only; model servers stay on the host): `deploy/Containerfile`. Binding beyond localhost requires
  `GZ_SERVER__AUTH_TOKEN`.
- **Schema changes:** `gz/migrations/NNNN_*.sql` (see the README there).

Settings reference: [docs/CONFIG.md](docs/CONFIG.md).

## Status

The service is built (phases 0 to 8b of the original plan). The model work is done as far as it goes: Qwen3.5-4B Q4_K_M
is the chat model and prompt v4 the default. Full state, measurements and open items are in `notes.md` §1 and §5.

**Not yet reliable:** matching facts across outlets. A group can still join lines that don't make the same point. The
group check (live since 2026-11-27) removes most such groups on the test set, but it is not yet final-tested on new
stories. Until then, the Facts groups show each outlet's own sentences, copied from its article and re-checked.

Still open, because they need the real target machine or more hardware: validation on the CPU-only target (AVX2 build,
real timings, `cap` and `cutoff`), multi-worker hand-off to a desktop GPU, llama-swap for per-folder models, and
Miniflux/FreshRSS sync.
