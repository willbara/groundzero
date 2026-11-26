# Groundzero

A self-hosted news digest for small CPU-only machines. It fetches your feeds, groups articles into
stories, counts **independent** sources (syndicated copies count once), and for the most-covered
stories asks a small local model (llama.cpp) for facts. Every fact must quote the article verbatim,
carry the quote's numbers and keep its attribution; plain code checks that, not another model. (One
exception: a sentence quoted in two parts around "X said" and copied as one is kept as an attributed claim,
shown whole.) The check does
not cover the rest of the model's wording, so the Facts groups show the articles' sentences instead (see Status).

`demo/` is the original UI mock and test fixture (read-only, gitignored, so a fresh clone doesn't have it). The app
runs without it; `scripts/dev.sh --fixture`, creating the database in `scripts/inbox.sh start` (the feed list comes from
there) need it, and so do some of the tests. `notes.md` is the current plan and todo list.

## Run it

```sh
uv sync                                   # Python 3.12 + deps (uv installs the interpreter)
scripts/dev.sh                            # http://127.0.0.1:8000, auto-reload, empty database
scripts/dev.sh --fixture                  # or: the demo's 23 Nov fixture, frozen at 17:15 CST
```

Without the fixture, start from an empty DB: add feeds (or import OPML) in **Sources**, then **Run now**. The first
feed you add by hand also creates the first folder. **New folder** in Sources makes more (so does importing OPML);
the pencil on a folder renames it, and an empty folder can be deleted.
Article pictures are fetched by runs and served by the app, so the page contacts no publisher. They are kept beside
the database (`data/<name>-images/`) while the page can show them; database backups don't include them.
A source without a bundled icon gets its site's favicon the same way (`data/<name>-icons/`).
To keep a local instance collecting feeds in the background (chat model off), use
`scripts/inbox.sh start` (details at the top of the script).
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
2. Models in `models/`: `chat.gguf` (symlink to the chosen candidate) and `embed.gguf` (symlink to
   `multilingual-e5-small-spm-Q8_0.gguf`). **Build the embed file yourself** from the official model with the
   commands at the top of `scripts/convert_embed.py`. A conversion with the wrong tokenizer loads and answers,
   but makes every text look alike (both prebuilt files tried failed: one was like this, one did not load).
   With the embed server up, `uv run pytest -m llm -k reference` checks the file against the official model.
   Benchmark candidates are listed in `config/models.toml`.
3. `scripts/llama.sh flags`, then `scripts/llama.sh start` and `scripts/llama.sh status`.

Ingest, coverage and headlines work without them; clustering needs the **embed** server and
extraction needs **chat**. When a server is down, that stage fails with a clear log line and the next
run recovers.

## Pipeline

ingest → quality → embed → cluster → tally → extract → verify → diff, one run at a time,
on a schedule (hourly by default) or with **Run now**. Progress streams to every open browser (SSE).

| Stage | What it does | Model? |
|---|---|---|
| ingest | Conditional GET per feed, per-host limits, backoff, health; edits on known URLs become revisions; deletes old articles, and run history as old, if set in Settings (off by default) | no |
| quality | Full text with trafilatura or a CSS selector; F/P/T text quality; subscribe-wall detection | no |
| embed | Article vectors from the embed server, cached per model | embed |
| cluster | Join the closest story (embedding plus shared uncommon words), in the same folder, within the window; entity/time check; roundups stay alone; stable story IDs | no |
| tally | Independent sources (copy detection), ranking, tiers, lead headline | no |
| extract | Tier B stories: one article per independent outlet, token-truncated, JSON-schema output | chat |
| verify | Quote found verbatim, numbers match, attribution kept → verified / moved / dropped | no |
| diff | Facts matched across outlets or kept per outlet, each with its source sentence (differing-figure cards are off) | embed |

## Tests

Without `demo/data.js`, feed fetching, grouping and fact extraction through the pipeline run on made-up articles
(`tests/standin.py`). Other tests that read the demo are skipped, including the screen comparisons, so a pass there
covers less (`uv run pytest -rs` lists the skips). `GZ_NO_DEMO=1 uv run pytest` checks this on a copy that has the
demo.

```sh
uv run pytest                 # unit + integration + browser (Playwright), no network, no model
uv run pytest -m live         # 3 real feeds
uv run pytest -m llm          # against running llama-servers (scripts/llama.sh start chat / embed)
uv run python scripts/eval_cluster.py   # cluster P/R/F1 vs fixture labels (needs the embed server)
uv run python scripts/bench.py          # model benchmark on the CPU profile (needs model files)
```

A fake llama-server (`tests/fakellama.py`) and recorded model outputs built from the fixture's
prepared facts (`tests/llmfix.py`) make the extraction pipeline testable without a model.

## Export, restore and backups

All under **Settings → Data**.

- **OPML** carries sources and their folders to or from another reader.
- **Export JSON** has settings, folders, sources and saved articles with their text. **Restore** shows what it would
  do first. It only adds what's missing, and replaces your settings only if you tick that. Sources restored this way
  are fetched like any other, under the same address checks. Exports made before 2026-11-26 lack saved articles' text.
- **Download copy** is the whole database, checked, without the pictures (runs fetch recent ones again). To put one
  in place, stop the app, move the old database aside **along with its `-wal` and `-shm` files** (left beside a
  different database, they can corrupt it), copy the download to that name, and start the app. For the live inbox:

  ```sh
  scripts/inbox.sh stop
  mkdir -p data/replaced && mv data/inbox.db* data/replaced/
  cp ~/Downloads/groundzero-….db data/inbox.db
  scripts/inbox.sh start
  ```
- On a schedule: `uv run python scripts/backup_db.py` (online, integrity-checked, rotated).

## Deploy

- systemd (user): `scripts/install_units.sh` installs `groundzero.service` and
  `groundzero-llama@{chat,embed}.service` with this checkout's paths and the core/RAM limits from
  `config/models.toml`.
- Container (app only; model servers stay on the host): see `deploy/Containerfile`. Binding beyond
  localhost requires `GZ_SERVER__AUTH_TOKEN`.
- Schema changes: `gz/migrations/NNNN_*.sql` (see the README there).

Configuration reference: [docs/CONFIG.md](docs/CONFIG.md).

## Status

The service itself (phases 0 to 8b of the original plan) is built. The model work is also done: llama.cpp
is built and pinned, Qwen3.5-4B Q4_K_M is the chat model, extraction prompt v4 is the default, and the support
check, the benchmark and the scoring tools are in place (`docs/EXTRACTION.md`; the full measurements are in an older `notes.md`: `git show 64d2455:notes.md`).
The `-m llm` tests pass against running servers. One model call per article, with the output checked by plain
code, is a design rule.

In the Facts groups (matched rows, individual voices, attributed claims), the screens and the export show only
each outlet's own sentences, copied from its article and re-checked before display. The model still chooses which
sentences are facts or claims, and matching compares its wording of them. The support check's panel shows that
wording too.

**Not trustworthy yet: the cross-outlet comparison.** On stories it was not built on, a "shared" row has
credited an outlet with something that outlet never reported. A fact sentence written by the model can add words its
source does not have (the support check tests the quote, numbers and attribution, not every word); it is no longer
shown as a fact, but matching relies on it. It
also finds only a small share of the facts outlets have in common, and a row can hide a different fact merged
into it. Whether a sentence is a claim at all is the model's choice, so "Attributed" can sit on a plain statement.
"Figures differ" cards are off: on fresh stories most were false. A claim names a speaker only when its own sentence
shows that name speaking, and a matched sentence with nothing specific in common is taken out of the match. On 78
unseen stories, 6.9% of matches were still off topic (`tests/golden/diff/HOLDOUT-REVIEW.md`). It misses
most disagreements that outlets word differently. Story grouping was retuned on real articles: on a held-out
batch, 94% of what it grouped belonged together, while about a third of each story's articles still landed
elsewhere (`scripts/cluster_gold.py`). `scripts/diff_eval.py` scores the diff against hand labels. The
accuracy bar this has to meet, the todo list and the backlog are in `notes.md`.

Still open from the original plan, because they need the real target machine or more hardware: validation on
the CPU-only target (AVX2 build, real timings, `cap` and `cutoff`), multi-worker hand-off to a desktop GPU,
llama-swap for per-folder models, and Miniflux/FreshRSS sync.
