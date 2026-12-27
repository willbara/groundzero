<div align="center">

<h1>
  <img src="web/icon.svg" alt="" width="128" height="128"><br>
  Groundzero
</h1>

<img src="tests/golden/screens_live/overview.png" alt="Groundzero Overview showing top stories ranked by independent coverage" width="100%">

**An RSS reader that helps you read the whole story.**

Groundzero is a self-hosted RSS reader that groups coverage across outlets, counts independent reporting, and shows you what your feeds missed — all on your own machine.

[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-blue?style=flat-square)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![Self-hosted](https://img.shields.io/badge/self--hosted-yes-2ea44f?style=flat-square)
![CPU only](https://img.shields.io/badge/CPU--only-yes-6e7681?style=flat-square)
![Data stays local](https://img.shields.io/badge/data-stays%20local-8957e5?style=flat-square)
![Status: beta](https://img.shields.io/badge/status-beta-orange?style=flat-square)

<p align="center">
  <a href="#what-is-groundzero">Overview</a> &bull;
  <a href="#features">Features</a> &bull;
  <a href="#screenshots">Screenshots</a> &bull;
  <a href="#quick-start">Quick Start</a> &bull;
  <a href="#how-a-run-works">How It Works</a> &bull;
  <a href="#model-servers">Models</a> &bull;
  <a href="#documentation">Docs</a>
</p>

</div>

---

<a id="what-is-groundzero"></a>

## 📰 What is Groundzero?

Groundzero is an RSS reader for people who want to understand the news, not just scroll it. It collects your feeds, groups articles that cover the same story, counts how many **independent** outlets reported it, and shows you the stories your sources missed. Syndicated copies count once.

The point is not more headlines. It is a clearer view of what is actually happening, with the receipts kept close: facts must quote their article word for word, and every outlet is counted once.

It runs light on modest hardware and makes use of stronger machines. The accuracy bar is the same on both: a weaker machine may show fewer groups, never wrong ones.

| | |
|---|---|
| **Hardware** | CPU only. No GPU needed |
| **RAM** | Whole stack: 8 GB soft budget, 10 GB hard limit |
| **Data** | Stays on your machine unless you connect an online model. The page loads nothing from other hosts |
| **Stack** | Python 3.12, SQLite, llama.cpp for the local models |

<a id="features"></a>

## ✨ Features

### Feeds and reading

- **Add sources your way.** Add feeds by URL or import OPML. Organize them into folders, mark sites behind a paywall, and keep everything in one place.
- **Feeds that look after themselves.** Groundzero tracks each feed's health, backs off on errors, fetches only what changed, and records edits as revisions.
- **Read the way you want.** Search, All headlines, saved articles, mute words, themes and a 12-hour clock. Browsers receive live progress during a run.

### Stories and coverage

- **One story, not a pile of links.** Articles are grouped into stories inside each folder, so a roundup or a shopping post never joins a news story.
- **Overview and Daily digest.** The Overview shows top stories per category; the Daily digest lists the day's biggest stories with folders that collapse.
- **Coverage and Blindspots.** See who covered a story, who didn't, and which stories other outlets covered while your sources missed them.
- **Independent counts.** A story's rank is driven by the number of independent outlets reporting it. Syndicated copies count once, and so do several feeds from one publisher.

### Facts with receipts

- **Local extraction.** For the most-covered stories, a local model pulls out facts from one article per outlet.
- **Checked by code.** Each fact must quote its article word for word, keep its numbers and keep its attribution. Code verifies all of that before anything is shown.
- **Side by side, never a verdict.** Facts from different outlets appear with each outlet's own sentence. The app never says whether outlets agree.

### Private by default

- **Nothing leaves the page.** Article images and source icons are fetched and served by the app, so the page never contacts a publisher.
- **Your data stays yours.** Export and restore settings and saved articles as JSON, download a checked copy of the whole database, or import and export OPML. Scheduled backups are built in.
- **No cloud required.** The app runs on CPU, with no GPU and no third-party API keys. Model servers are optional; ingest, coverage and headlines work without them.
- **Or bring your own model.** If your machine can't run the chat model well, connect [any OpenAI-compatible server](#api-server), online or on your own network. It is off until you choose it, and the app tells you where article text goes.


<p align="center">
  <img src="tests/golden/screens_live/digest.png" alt="Daily digest" width="49%">
  <img src="tests/golden/screens_live/blind.png" alt="Blindspots, comparing one outlet's coverage with everyone else's" width="49%">
</p>

<details>
<summary><strong>More screens</strong></summary>

![Headlines, grouped by story](tests/golden/screens_live/headlines.png)

![Feeds, with feed health and full-text coverage](tests/golden/screens_live/sources.png)

![Coverage view](tests/golden/screens_live/coverage.png)

</details>

<a id="quick-start"></a>

## ⚡ Quick start

You need Python 3.12 and [uv](https://docs.astral.sh/uv/). An optimal full stack wants about 8–10 GB of RAM; no GPU is required.

```sh
uv sync
scripts/dev.sh                   # http://127.0.0.1:8000
```

Add feeds in **Feeds** (or import OPML), or load the example list:

```sh
uv run python scripts/add_feeds.py
```

Then press **Run now**. To start the chat and embedding servers as user services, use `scripts/dev.sh --with-llm`. For background collection with the chat model off, use `scripts/inbox.sh start`. For a production-style run, use `uv run python -m gz`.

<a id="how-a-run-works"></a>

## 🔁 How a run works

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

<a id="model-servers"></a>

## 🧠 Model servers

Models run under llama.cpp, pinned to release `b13559` (commit `6a72ead`). **Settings → Manage models → llama.cpp build** installs and switches to other releases. Everything lives in the repo under `.local/` and `models/`, both gitignored. Chat models go in `models/chat/` and embedding models in `models/embedding/`; `models/chat.gguf` and `models/embed.gguf` are links to the one each server loads, and **Settings → Manage models** switches them (and downloads from Hugging Face into the right folder).

The recommended chat model is NVIDIA Nemotron 3.5 Bolt E4B, quantised by Unsloth (UD-Q3_K_XL). Download `NVIDIA-Nemotron-3.5-Bolt-E4B-UD-Q3_K_XL.gguf` from [unsloth/NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF](https://huggingface.co/unsloth/NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF) into `models/chat/`, then link it as `models/chat.gguf` (`ln -s chat/<file> models/chat.gguf`), or pick it under **Settings → Model**. The embed model is [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small), which you build yourself from the official weights because the prebuilt conversions are unusable. Start both with `scripts/llama.sh start` (also `status`, `stop` and `flags`). See [docs/research/MODEL_BENCHMARKS.md](docs/research/MODEL_BENCHMARKS.md) for model comparisons.

Without model servers, a run still fetches feeds and tallies existing groups. New articles appear in All headlines and wait for the embedding server before joining stories. Fact extraction needs the chat server.

<a id="api-server"></a>

### Using an API server instead

The chat model can run on any server that works like OpenAI's API: an online provider, or Ollama, LM Studio, vLLM or llama-server elsewhere on your computer or network. Choose **Settings → Model & facts → API server** and enter its address (usually ending in `/v1`), the model's name and, if it needs one, its token. **Edit** changes them later. The local embedding server is still needed: grouping always happens on your machine.

- **What is sent.** The title and first part of each article a run reads, and the sentences being matched and summarised. With an online provider that text leaves your machine, and its terms and prices apply. The app asks before switching to one.
- **The token** is kept in the `.env` file in the app's folder, not in the database, exports or backups, and the page is never sent it. Changing the address asks for it again.
- **Cost.** **Token limit per run** (500,000 by default) stops a run from starting more stories once it has used that many. Each run's log shows what it used. It is a limit per run, not per day, so set a spending limit with your provider too.
- **Accuracy.** Quotes are checked by code whichever model is used, but the measurements in these docs are for the local models only.

### Switching and comparing models

**Settings → Manage models** has a section for the chat model and one for the grouping (embedding) model. Either server can be pointed at another file there (it restarts on it), files can be downloaded from Hugging Face into the right folder, and files nothing uses can be deleted. A chat model starts with reasoning off; with developer tools on, a switch under the CPU/GPU one turns it on for any model.

Next to each file the page shows how it has performed **on your own runs**, not a benchmark: for chat models the share of facts whose quote was found in the article, the middle time per article, facts kept, tokens written per second and the server's peak memory; for embedding models articles per second and peak memory. The numbers come from the newest calls of each file and the setup it last ran in (CPU or GPU, reasoning, context size), so a file shows dashes until it has done a run. Memory is read from the server process when a run ends, so it appears for servers on this computer.

Switching the main embedding model makes the next run embed articles in the window again. The similarity threshold was tuned for the default model. A replacement may need a different threshold, pooling method or prefix. See [model configuration](docs/CONFIG.md).

The optional `[grouping]` model uses its own cutoff for story joins. When configured to start automatically, it runs a second server while it embeds articles. Fact matching still uses the main embedding model. [Grouping research](docs/research/GROUPING.md) explains when the similarity setting applies.

<details>
<summary><strong>Build llama.cpp and the embed model</strong></summary>

```sh
uv venv .local/tools && uv pip install --python .local/tools/bin/python cmake
git clone --depth 1 --branch b13559 https://github.com/ggml-org/llama.cpp .local/llama.cpp-b13559
PATH=$PWD/.local/tools/bin:$PATH cmake -S .local/llama.cpp-b13559 -B .local/llama.cpp-b13559/build-cpu -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON \
  -DGGML_BMI2=ON -DGGML_AVX512=OFF -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF
PATH=$PWD/.local/tools/bin:$PATH cmake --build .local/llama.cpp-b13559/build-cpu -j --target llama-server llama-bench
```

Build the embed file with `scripts/convert_embed.py` (the commands are at the top of that script) into `models/embedding/`, and link it as `models/embed.gguf`. A wrong tokenizer still loads, but makes every text look alike.

</details>

<a id="backups"></a>

## 💾 Backups

Export and restore are under **Settings → Data & backups**. Restore shows what it would change before it does anything.

The app makes its own copies. **Settings → Data & backups → Backups** chooses the schedule (off, every day or Mondays), the time, how many copies to keep (7 by default; 7, 14, 30, 90 or any number from 1 to 365 of your own; each is about the size of the database, and the page shows their total), and the folder. The default folder is `data/backups/` in the app's folder; a relative path starts there. Each copy is checked before it is kept and has a `.sha256` file beside it. Only copies that match their checksum are counted and deleted as new ones are made. A copy missed while the app was off is made when it starts. Copies hold the articles, settings and sources, not pictures. Run one by hand with the **Back up now** button, or with `uv run python scripts/backup_db.py`. A copy on the same disk does not survive that disk, so copy the newest one somewhere else too.

To put a downloaded database in place, stop the app, move the old database and its `-wal` and `-shm` files aside together, copy the download to `data/gz.db`, and start again.

<details>
<summary><strong>Commands</strong></summary>

```sh
scripts/inbox.sh stop
mkdir -p data/replaced && mv data/gz.db* data/replaced/
cp ~/Downloads/groundzero-….db data/gz.db
scripts/inbox.sh start
```

</details>

<a id="deploy"></a>

## 🚀 Deploy

This runs the app and both model servers on one Linux host as `systemd --user` services. The target is a CPU-only machine with 6 cores and about 10 GB of RAM for the whole stack.

1. Install [uv](https://docs.astral.sh/uv/), then run `uv sync --frozen` in the checkout.
2. Build llama.cpp and the embed model ([Model servers](#model-servers)). Build on the host itself: the CPU build targets AVX2 and does not use `-march=native`, so the build runs on any AVX2 CPU.
3. Put the chat model in place as described in [Model servers](#model-servers).
4. Install the services:

   ```sh
   scripts/install_units.sh
   ```

   It checks for `uv`, the llama-server build and both model files, and stops without installing anything if one is missing. Then it writes the units, sets each model server's memory limit from `[units]` in `config/models.toml`, turns on lingering so the services start after a reboot, and enables the app and both model servers. `--app-only` leaves the model servers alone; the app then runs without a model.

5. Check it:

   ```sh
   systemctl --user status groundzero 'groundzero-llama@*'
   curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8081/health
   curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8082/health
   ```

   Then open http://127.0.0.1:8000 and add feeds under **Feeds**.

**Other machines.** The app listens on `127.0.0.1` only. To reach it from the network, set both of these in `.env` (read by the services, never committed):

```sh
GZ_SERVER__HOST=0.0.0.0
GZ_SERVER__AUTH_TOKEN=a-long-random-string
```

Then run `systemctl --user restart groundzero`. The app refuses to listen beyond loopback without the token. Open only the port you need in the firewall, or put a proxy with TLS in front of it. The model servers always stay on `127.0.0.1`.

**Upgrade.** From the checkout: `git pull && uv sync --frozen && scripts/install_units.sh`, then `systemctl --user restart groundzero 'groundzero-llama@*'`. A run in progress stops; start it again.

**Container.** `deploy/Containerfile` runs the app alone; the model servers stay on the host. It uses the host's network so the default URLs reach them:

```sh
podman build -f deploy/Containerfile -t groundzero .
podman run -d --name groundzero --network=host -v gz-data:/app/data \
  -e GZ_SERVER__AUTH_TOKEN=a-long-random-string groundzero
```

Stop the systemd app first; both use port 8000.

Settings are in [docs/CONFIG.md](docs/CONFIG.md).

<a id="tests"></a>

## 🧪 Tests

```sh
uv run pytest tests/unit -q      # fast: no network, model or browser
uv run pytest                    # full suite, no network or model
uv run pytest -m llm             # needs running model servers
uv run pytest -m live            # three real feeds
```

CI runs `ruff` and the offline unit, API and Chromium tests on every push and pull request.

The grouping, coverage and link scores in the docs were measured on real articles, which belong to their outlets and are
not in this repo. The tracked labels carry fingerprints instead of text, and `scripts/build_synthetic.py` builds a set of
invented articles anyone can run the scripts on. To reproduce a score, build your own corpus and labels; see
[tests/golden/README.md](tests/golden/README.md).

<a id="documentation"></a>

## 📚 Documentation

| File | Covers |
|---|---|
| [docs/CONFIG.md](docs/CONFIG.md) | Configuration keys |
| [docs/EXTRACTION.md](docs/EXTRACTION.md) | What the model extracts and how it is scored |
| [docs/research/GROUP_CHECK.md](docs/research/GROUP_CHECK.md) | The group check and how it was tested |
| [docs/research/TRIAL.md](docs/research/TRIAL.md) | The live extraction trial |
| [docs/research/SUMMARY.md](docs/research/SUMMARY.md) | The story summary: how it works, its tests and the marks it misses |
| [docs/research/GROUPING.md](docs/research/GROUPING.md) | Story grouping methods and earlier experiments |
| [docs/research/MODEL_BENCHMARKS.md](docs/research/MODEL_BENCHMARKS.md) | Model measurements |
| [tests/golden/README.md](tests/golden/README.md) | Golden test data, the invented sample set, and how to rebuild the real-article scores locally |

<a id="status"></a>

## 📌 Status

The core service is built and usable.

> **Matching facts across outlets still needs work.** On December 25, the [group check](docs/research/GROUP_CHECK.md) with Nemotron, the default model, kept 91.5–92.0% of correct matches. In two runs on the same 100 stories, 5.3% and 5.2% of the matches shown were wrong. Both runs exceeded the 5% limit.

Still open: validation on the CPU-only target, a profile for stronger machines, and Miniflux and FreshRSS sync.

<a id="contributing"></a>

## Contributing

Bug reports and pull requests are welcome. Before sending a change, run:

```sh
uv run ruff check .
uv run pytest tests/unit -q
```

<a id="security"></a>

## Security

Groundzero binds to `127.0.0.1` by default and refuses requests addressed to other host names unless `server.auth_token` is set. See [SECURITY.md](SECURITY.md) for how to report a vulnerability privately.

<a id="credits"></a>

## Credits

Built on [llama.cpp](https://github.com/ggml-org/llama.cpp). The interface uses Inter, JetBrains Mono and Source Serif 4, all under the SIL Open Font License (see `web/fonts/`).

<a id="licence"></a>

## ⚖️ Licence

Groundzero is licensed under the GNU Affero General Public License v3.0 (see [LICENSE](LICENSE)). If you run a modified copy as a network service, you must offer its source to its users.
