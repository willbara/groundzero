# Configuration

Two layers, highest precedence first:

1. **Environment**: `GZ_<SECTION>__<KEY>`, e.g. `GZ_SERVER__PORT=8000`, `GZ_CHAT__URL=http://box:8081`.
   A `.env` file in the repo root is read too (gitignored).
2. **`config/gz.toml`** (app) and **`config/models.toml`** (model servers). No secrets in either.

Groundzero saves interface settings such as theme, mute words and extraction limits as JSON values in the
configured SQLite database's `settings` table. They survive server restarts and load when any browser opens
the app. If you move to a different database, use **Settings → Data & backups → Export JSON**
and restore with settings selected, or move the database using the backup instructions in the README.

Settings → Feeds & fetching (Advanced) can stand in for these `[ingest]` limits: `timeout_s`, `total_concurrency`,
`per_host_concurrency`, `fulltext_rate_per_host_s`, `fulltext_max_per_run` and `images_max_per_run`. While a setting
reads "Default", the value here (or in the environment) applies. The page offers only a few values, with a pause of at
least 1 s per site. The user agent and `allow_private_cidrs` can only be set here.

## config/gz.toml

| Key | Default | Meaning |
|---|---|---|
| `server.host` | `127.0.0.1` | Bind address. Anything but loopback requires `server.auth_token`. |
| `server.port` | `8000` | |
| `server.db_path` | `data/gz.db` | SQLite file (WAL). Relative paths are from the repo root. |
| `server.web_dir` | `web` | Frontend served at `/`. |
| `server.auth_token` | unset | Shared token. Enter it in the browser's sign-in form to set an HttpOnly cookie. Scripts use `Authorization: Bearer …`. Set it via the environment. |
| `server.scheduler` | `true` | Periodic runs. Always off for a fixture DB (frozen clock). |
| `server.log_level` | `info` | |
| `server.log_json` | `true` | JSON lines to `data/logs/gz.log` (5 × 5 MB rotation) when started with `python -m gz`, or with `GZ_LOG_FILE=data/logs/gz.log` set (`scripts/dev.sh` does). The Log button under App and engine in Settings → Manage models (developer tools on) shows its last lines. |
| `time.display_tz` | `America/Chicago` | Display only; everything is stored in UTC. The default for every time on the page; Settings → Appearance → Time zone overrides it. |
| `ingest.user_agent` | `Groundzero/0.1 (…)` | Honest default UA. Feeds can use a reader or browser profile instead. |
| `ingest.timeout_s` | `20` | Per request. |
| `ingest.per_host_concurrency` | `2` | Parallel requests to one host. |
| `ingest.total_concurrency` | `8` | |
| `ingest.fulltext_rate_per_host_s` | `2.0` | Minimum gap between article-page fetches to one host. |
| `ingest.fulltext_max_per_run` | `600` | Article pages fetched per run (one request per host every `fulltext_rate_per_host_s`). |
| `ingest.allow_private_cidrs` | `[]` | LAN ranges feeds may live on (e.g. `["192.168.1.0/24"]`). Loopback, link-local and cloud metadata are always refused. |

The app refuses changes (anything but reading) that a browser says came from another page, with or without a token.
It goes by `Sec-Fetch-Site`, else compares `Origin` with `Host`. So behind a proxy serving plain HTTP, keep the
original `Host` header, or the app's own page is refused too.

Without a token the app answers only requests addressed to `localhost`, a `127.x` address or `[::1]`, so that a
site can't reach it by pointing its own name at this machine (DNS rebinding). To open it by any other name, such as
through a proxy or tunnel that keeps its own `Host`, set `server.auth_token`.

## config/models.toml

| Section | Keys | Meaning |
|---|---|---|
| `runtime` | `profile`, `llama_server_cpu`, `llama_server_gpu` | `cpu` is the target profile; `gpu` is an optional dev speed-up. Binaries live outside the repo. |
| `budget` | `soft_ram_gb`, `hard_ram_gb` | Whole-stack RAM (chat + embed + app). Soft (8 GB) is the target to stay under; hard (10 GB) is the production LXC container's limit. `scripts/bench.py` reports each model against both. |
| `emulate` | `enabled`, `cpus`, `memory_max_gb`, `speed_pct` | Imitates the target: `taskset` + a RAM-capped user slice (set to the hard limit), read by `scripts/llama.sh`. Off by default; `GZ_EMULATE=1` turns it on for one start, and `scripts/bench.py` always turns it on. Installed units do not use it. |
| `units` | `chat_memory_max_gb`, `embed_memory_max_gb`, `cpus` | Limits for the installed systemd model servers, written as drop-ins by `scripts/install_units.sh`. `MemoryMax` per server (a ceiling; start at 5 and 2 GB, measure on the target). `cpus` pins them when set, e.g. `"0-5"`; empty means no pin. |
| `chat` | `url`, `model`, `name`, `ctx`, `parallel`, `threads`, `max_tokens`, `temperature`, `seed`, `timeout_s`, `cache_ram_mb`, `prompt` | `ctx` is total context split across `parallel` slots. `cache_ram_mb` caps llama-server's in-RAM prompt cache (`--cache-ram`; its default of 8192 MB fills up during a run and can add several GB). `name` is only a fallback label; the UI shows what `/props` reports. `prompt` picks the extraction prompt, a module in `gz/llm/prompts/` (`v14` now; chosen against `docs/EXTRACTION.md`). |
| `chat_api` | `url`, `key`, `model`, `parallel`, `timeout_s` | Not in the file: set these in the environment (below). |
| `embed` | `url`, `model`, `threads`, `timeout_s` | `model` is the link `models/embed.gguf` into `models/embedding/`. What depends on the model file is in `[embed_models]`. |
| `embed_models` | one table per embedding model file | `name` (keys the vector cache: a new name embeds the window again), `pooling`, `ctx`, `batch`, `query_prefix`, `passage_prefix`. A file with no entry gets its file name, mean pooling, 512 context, batches of 16 and no prefixes. e5 needs `query: `/`passage: ` prefixes, bge-m3 none, Qwen3-Embedding `pooling = "last"`. `scripts/llama.sh` and the app both read the entry of the file the link names. |
| `grouping` | an optional second embedding model used only to group articles into stories | `dir` (a folder with `model.gguf` and `pairs.npz`; empty, the default, groups with the main embedding model), `url`, `start` (start its server for each run that needs it and stop it after), `timeout_s`. Facts are always matched with the main embedding model. Similarity threshold and Name and time check apply only when a run falls back to the main model. The inspector shows the rule recorded for each join. Older joins have no recorded rule. |
| `gpu` | `ngl`, `chat_ctx`, `chat_parallel` | Only for `profile = "gpu"`. |
| `[[candidates]]` | `name`, `path`, `no_think` | Local model files `scripts/bench.py` compares; a missing file is skipped. |

`scripts/llama.sh` reads this file (the single source of truth). Overrides used by the benchmark:
`GZ_CHAT_MODEL`, `GZ_CHAT_URL`, `GZ_RUN_TAG`, `GZ_PROFILE`, `GZ_REASONING` (`on` or `off`).

**API server.** The chat model can run on any OpenAI-compatible server (`gz/llm/api.py`) instead of the app's own. Set it in
the environment or `.env`, then choose Settings → Model & facts → API server; or enter it there, which writes the first three to `.env` (`gz/chatapi.py`) and uses them at once. Changing
the address asks for the token again, so a saved token can't be pointed at another server. The page can't change values
the app was started with, such as a container's `-e`. In `.env`, put comments on lines of their own: systemd reads a
comment after a value as part of it.

| Variable | Default | Meaning |
|---|---|---|
| `GZ_CHAT_API__URL` | unset | The address up to and including `/v1`. `https`, or `http` for this computer, a private address (Tailscale's included) or a local name. |
| `GZ_CHAT_API__MODEL` | unset | The name the server knows the model by. |
| `GZ_CHAT_API__KEY` | unset | Sent as `Authorization: Bearer …`. Leave it unset for a server that needs none. |
| `GZ_CHAT_API__PARALLEL` | `2` | Requests at once (1 to 32). |
| `GZ_CHAT_API__TIMEOUT_S` | `180` | Per request. |

Output length, temperature and seed come from `[chat]`. A field the server refuses is left out from then on; if it has no
JSON-schema output, the schema is put in the prompt. A model that thinks before it answers is sent `reasoning_effort: "none"`, and gets more
output length if it still thinks. Article length is counted at 4 characters per token. A busy server
(429 or 5xx) is asked again up to 3 times. While an API server is in use, the app stops its own chat server if systemd runs
it. In the container, pass the variables with `-e`.

**GPU builds.** Under Settings → Manage models → llama.cpp build, choose GPU and then CUDA or Vulkan before installing. The choice filters downloads. Use selects the installed build for the GPU servers. Both variants of one release can coexist. Vulkan builds need a working Vulkan driver and are listed only when the release includes the Linux x64 archive.

**Model files.** Chat models live in `models/chat/` and embedding models in `models/embedding/`; the two links `models/chat.gguf` and `models/embed.gguf` name the ones in use. Settings → Manage models switches either link (and restarts that server if it is running), downloads into the right folder and shows what each file has measured on this computer's own runs (`llm_calls`, `gz/perf.py`: for chat the middle seconds per article, tokens per second, facts kept and the share verified; for embedding articles per second; for both the server's peak memory, read from its process when a run ends, and the context it ran with), instead of the benchmark files. Files loose in `models/` are filed into their folder when the app starts. Switching the main embedding model embeds articles in the window again on the next run. Its similarity threshold was tuned on e5. The optional grouping model uses its own cutoff.

**Reasoning.** Every chat model starts with `--reasoning off --reasoning-budget 0`, so none spends its output on thinking
(with the first flag alone, Nemotron 3.5 still thought in some group checks and gave no JSON). Settings → Manage models
(developer tools on) has a Reasoning off/on switch for any chat model. The choice is the file `data/run/chat.reasoning`:
`scripts/llama.sh run` (the installed units) starts the server with it, and fact extraction then stops sending
`enable_thinking=false`. Group checks and summaries always ask for no thinking. Hand-started servers (`start`: tests,
benchmarks) ignore the file; use `GZ_REASONING`.
