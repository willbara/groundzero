# Groundzero

A self-hosted news reader that groups coverage into stories and shows how many **independent** outlets covered each one. Syndicated copies count once.

It runs light on modest hardware and makes use of stronger machines. The accuracy bar is the same on both: a weaker machine may show fewer groups, never wrong ones.

| | |
|---|---|
| **Hardware** | CPU only. No GPU needed |
| **RAM** | Whole stack: 8 GB soft budget, 10 GB hard limit |
| **Data** | Stays on your machine. The page loads nothing from other hosts |
| **Stack** | Python 3.12, SQLite, llama.cpp for the local models |

## Features

**Feeds.** Add sources by URL or import OPML. Organize them into folders, and the app tracks each feed's health, backs off on errors, and fetches only what changed. Sites behind a paywall can be marked as such.

**Stories.** Articles are grouped into stories inside each folder, so a roundup or a shopping post never joins a news story. The Overview shows the top stories per category, and the Daily digest lists the day's biggest stories with folders that collapse. Search and All headlines cover everything, and the Coverage page shows who covered a story and who didn't.

**Blindspots.** Shows stories that other outlets covered and your sources missed, with a coverage table.

**Facts.** For the most-covered stories, a local model pulls out facts. Each fact must quote its article word for word, keep its numbers and keep its attribution, and code checks all of that. Facts from different outlets appear side by side with each outlet's own sentence. The app never says whether outlets agree.

**Reading.** Save articles, mute words, pick a theme, and choose a 12-hour clock. Browsers receive live progress during a run.

**Your data.** Export and restore settings and saved articles as JSON, download a checked copy of the whole database, or import and export OPML. Scheduled backups are built in.

**Images and icons.** Article images and source icons are fetched and served by the app, so the page never contacts a publisher.

## Quick start

```sh
uv sync
scripts/dev.sh                   # http://127.0.0.1:8000
scripts/dev.sh --fixture         # the demo's 23 Nov fixture (needs demo/)
```

Add feeds in **Sources** (or import OPML), then press **Run now**. For background collection with the chat model off, use `scripts/inbox.sh start`. For a production-style run, use `uv run python -m gz`.

## Model servers

Models run under llama.cpp, pinned to commit `12d47ba`. Everything lives in the repo under `.local/` and `models/`, both gitignored.

The chat model is Unsloth Nemotron 3.5 Bolt E4B (UD-Q3_K_XL), linked as `models/chat.gguf`. The embed model is multilingual-e5-small, which you build yourself from the official weights because the prebuilt conversions are unusable. Start both with `scripts/llama.sh start` (also `status`, `stop` and `flags`).

Ingest, coverage and headlines work without the servers. Clustering needs embed, and extraction needs chat.

<details>
<summary>Build llama.cpp and the embed model</summary>

```sh
uv venv .local/tools && uv pip install --python .local/tools/bin/python cmake
git clone --depth 1 https://github.com/ggml-org/llama.cpp .local/llama.cpp
git -C .local/llama.cpp checkout 12d47ba
PATH=$PWD/.local/tools/bin:$PATH cmake -S .local/llama.cpp -B .local/llama.cpp/build-cpu -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON \
  -DGGML_BMI2=ON -DGGML_AVX512=OFF -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF
PATH=$PWD/.local/tools/bin:$PATH cmake --build .local/llama.cpp/build-cpu -j --target llama-server llama-bench
```

Build the embed file with `scripts/convert_embed.py` (the commands are at the top of that script). A wrong tokenizer still loads, but makes every text look alike.

</details>

## How a run works

```
ingest → quality → embed → cluster → tally → extract → verify → diff
```

Runs happen hourly or on **Run now**, one at a time.

| Stage | Job | Model |
|---|---|:---:|
| ingest | Fetch feeds, record edits as revisions | |
| quality | Full text and quality checks | |
| embed | Article vectors, cached per model | embed |
| cluster | Join each article to its story | |
| tally | Count independent outlets, rank stories | |
| extract | Pull facts from one article per outlet | chat |
| verify | Keep only facts whose quote, numbers and attribution check out | |
| diff | Match facts across outlets, then drop lines that don't share the fact | embed, chat |

## Backups

Export and restore are under **Settings → Data**. Restore shows what it would change before it does anything.

Scheduled backups: `uv run python scripts/backup_db.py`.

To put a downloaded database in place, stop the app, move the old database and its `-wal` and `-shm` files aside together, copy the download to `data/inbox.db`, and start again.

<details>
<summary>Commands</summary>

```sh
scripts/inbox.sh stop
mkdir -p data/replaced && mv data/inbox.db* data/replaced/
cp ~/Downloads/groundzero-….db data/inbox.db
scripts/inbox.sh start
```

</details>

## Deploy

Use `scripts/install_units.sh` for systemd. For a container, `deploy/Containerfile` runs the app only; model servers stay on the host. Binding beyond localhost requires `GZ_SERVER__AUTH_TOKEN`. Settings are in [docs/CONFIG.md](docs/CONFIG.md).

## Tests

```sh
uv run pytest                    # no network, no model
uv run pytest -m llm             # needs running model servers
uv run pytest -m live            # three real feeds
```

Without `demo/`, tests run on made-up articles and skip the screen comparisons. `uv run pytest -rs` lists the skips.

## Documentation

| File | Covers |
|---|---|
| [docs/CONFIG.md](docs/CONFIG.md) | Configuration keys |
| [docs/EXTRACTION.md](docs/EXTRACTION.md) | What the model extracts and how it is scored |
| [docs/research/GROUP_CHECK.md](docs/research/GROUP_CHECK.md) | The group check and how it was tested |
| [docs/research/TRIAL.md](docs/research/TRIAL.md) | The live extraction trial |
| [docs/research/SUMMARY.md](docs/research/SUMMARY.md) | The story summary: shipped, frozen test failed, parked |
| [docs/research/GROUPING.md](docs/research/GROUPING.md) | Story-grouping research: parked |
| [docs/research/MODEL_BENCHMARKS.md](docs/research/MODEL_BENCHMARKS.md) | Model measurements |
| [tests/golden/README.md](tests/golden/README.md) | Golden test data and review sheets |

## Status

The service is built: the planned phases 0 to 8b are done.

> **Not yet reliable:** matching facts across outlets. A group can still join lines that don't make the same point. The [group check](docs/research/GROUP_CHECK.md), live since 2026-11-27, removes most such groups on the test set. It now runs on Nemotron, and that model has only a diagnostic result so far, not a clean test on new stories.

Still open: validation on the CPU-only target, a profile for stronger machines, and Miniflux and FreshRSS sync.

## Licence

Groundzero is licensed under the GNU Affero General Public License v3.0 (see [LICENSE](LICENSE)). If you run a modified copy as a network service, you must offer its source to its users.
