"""Configuration: config/gz.toml + config/models.toml + env.

Precedence (highest first): constructor args, env vars (GZ_<SECTION>__<KEY>), .env, gz.toml, models.toml.
"""
from __future__ import annotations

import ipaddress
import os
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict, TomlConfigSettingsSource

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = Path(os.environ.get("GZ_CONFIG_DIR", ROOT / "config"))


def bench_file() -> Path:
    """The latest CPU benchmark of the prompt in use (written by scripts/bench.py, shown in Settings → Model).
    GZ_BENCH_FILE overrides it; the test suite points it at nothing so UI tests don't depend on a bench run.
    The name follows bench.py's: latest.json for v1, latest-<version>.json for later prompts. There is no fallback
    to another prompt's file: its numbers would be shown as this prompt's."""
    if os.environ.get("GZ_BENCH_FILE"):
        return Path(os.environ["GZ_BENCH_FILE"])
    v = get_config().chat.prompt
    return ROOT / "tests" / "golden" / "bench" / ("latest.json" if v == "v1" else f"latest-{v}.json")


def _p(path: str | Path) -> Path:
    p = Path(os.path.expanduser(str(path)))
    return p if p.is_absolute() else ROOT / p


class ServerCfg(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8000
    db_path: str = "data/gz.db"
    web_dir: str = "web"
    auth_token: SecretStr | None = None  # phase 8: required when binding beyond localhost
    scheduler: bool = True               # periodic runs (off automatically for a frozen-clock DB)
    log_level: str = "info"
    log_json: bool = True                 # JSON lines to data/logs/gz.log (rotated)
    # Settings → Model's server controls (gz/servers.py): the systemd --user unit of each server. Defaults are the
    # homelab's installed units (scripts/install_units.sh); scripts/inbox.sh sets the live inbox's. {} = show only.
    units: dict[str, str] = {"app": "groundzero", "chat": "groundzero-llama@chat", "embed": "groundzero-llama@embed"}
    start_script: str | None = None       # starts a unit systemd no longer knows: `<script> serve chat|embed`


class TimeCfg(BaseModel):
    display_tz: str = "America/Chicago"


class IngestCfg(BaseModel):
    user_agent: str = "Groundzero/0.1 (+personal news digest)"
    timeout_s: float = 20
    per_host_concurrency: int = 2
    total_concurrency: int = 8
    fulltext_rate_per_host_s: float = 2.0
    fulltext_max_per_run: int = 600
    images_max_per_run: int = 600
    allow_private_cidrs: list[str] = Field(default_factory=list)


class RuntimeCfg(BaseModel):
    profile: str = "cpu"
    llama_server_cpu: str = ".local/llama.cpp/build-cpu/bin/llama-server"
    llama_server_gpu: str = ".local/llama.cpp/build-gpu/bin/llama-server"
    llama_build: str = ""    # the release the benchmarks were measured on, e.g. "b12680"
    llama_commit: str = ""   # its source commit


class BudgetCfg(BaseModel):
    soft_ram_gb: float = 8.0     # target for the whole stack
    hard_ram_gb: float = 10.0    # the LXC container's limit


class EmulateCfg(BaseModel):
    enabled: bool = True
    cpus: str = "0-5"
    memory_max_gb: float = 10
    speed_pct: int = 100  # per-core speed; below 100 the CPU-profile servers get a CPUQuota (scripts/llama.sh)


class ChatCfg(BaseModel):
    url: str = "http://127.0.0.1:8081"
    model: str = "models/chat.gguf"
    name: str = ""
    ctx: int = 4096
    parallel: int = 1
    threads: int = 6
    max_tokens: int = 1024
    temperature: float = 0.1
    seed: int = 42
    timeout_s: float = 180
    cache_ram_mb: int = 256       # llama-server's in-RAM prompt cache (its own default is 8192)
    prompt: str = "v14"           # extraction prompt version: a module in gz/llm/prompts/ (see docs/EXTRACTION.md)


def place_of(url: str) -> str:
    """Where a server is: "here" (this computer), "network" (a private address or a local name) or "outside"."""
    host = (urlsplit(url).hostname or "").lower()
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if host == "localhost":
            return "here"
        return "network" if "." not in host or host.endswith((".local", ".lan", ".internal", ".home.arpa")) else "outside"
    if ip.is_loopback:
        return "here"
    # 100.64.0.0/10 is what Tailscale and similar private networks hand out
    shared = ip.version == 4 and ip in ipaddress.ip_network("100.64.0.0/10")
    return "network" if ip.is_private or shared else "outside"


class ChatApiCfg(BaseModel):
    """An OpenAI-compatible server for the chat model (gz/llm/api.py), used when Settings → Model says so. Set in the
    environment or .env, which Settings → Model → API server → Edit writes (gz/chatapi.py)."""
    url: str = ""                  # up to and including /v1, e.g. "https://api.openai.com/v1", "http://127.0.0.1:11434/v1"
    key: SecretStr | None = None   # sent as a bearer token; a server of your own may need none
    model: str = ""                # the name the server knows the model by
    parallel: int = Field(2, ge=1, le=32)   # requests at once
    timeout_s: float = 180

    @field_validator("url")
    @classmethod
    def _address(cls, v: str) -> str:
        v = v.strip().rstrip("/")
        if not v:
            return v
        u = urlsplit(v)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ValueError("expected an address like https://api.example.com/v1")
        if u.username or u.password or u.query or u.fragment:
            raise ValueError("put the key in GZ_CHAT_API__KEY, not in the address")
        if u.hostname.startswith(("169.254.", "fe80:")):   # link-local, where cloud machines keep their own credentials
            raise ValueError("a link-local address can't be used")
        if u.scheme == "http" and place_of(v) == "outside":
            raise ValueError("a server outside your network must use https, or the key and articles travel unencrypted")
        return v if u.path else f"{v}/v1"   # just a host and port: every such server has its API at /v1

    @property
    def ready(self) -> bool:
        return bool(self.url and self.model)


class EmbedCfg(BaseModel):
    url: str = "http://127.0.0.1:8082"
    model: str = "models/embed.gguf"
    name: str = "multilingual-e5-small-spm"
    pooling: str = "mean"
    ctx: int = 512
    threads: int = 2
    batch: int = 16
    query_prefix: str = ""
    passage_prefix: str = ""
    timeout_s: float = 60


class EmbedModel(BaseModel):
    """What one embedding model file needs (config/models.toml `[embed_models."<file>"]`). `name` keys the vector
    cache, so it must differ between models; a file with no entry gets its file name and these defaults."""
    name: str = ""
    pooling: str = "mean"         # per model: e5 = mean, bge = cls, Qwen3-Embedding = last
    ctx: int = 512
    batch: int = 16               # articles per /v1/embeddings call
    query_prefix: str = ""        # e5 needs query:/passage:, bge-m3 none
    passage_prefix: str = ""


class GroupingCfg(BaseModel):
    """An optional second embedding model used only to group articles into stories (gz/pipeline/pairs.py). `dir` holds
    `model.gguf` and `pairs.npz`; empty: stories are grouped with the main embedding model (gz/pipeline/cluster.py)."""
    dir: str = ""
    url: str = "http://127.0.0.1:8083"
    start: bool = True      # start its server for each run that needs it, and stop it after
    timeout_s: float = 60


class GpuCfg(BaseModel):
    ngl: int = 99
    chat_ctx: int = 8192
    chat_parallel: int = 2


class Candidate(BaseModel):
    name: str
    path: str
    no_think: bool = True   # False: start the server with reasoning on


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GZ_", env_nested_delimiter="__", env_file=ROOT / ".env",
                                      extra="ignore")

    server: ServerCfg = Field(default_factory=ServerCfg)
    time: TimeCfg = Field(default_factory=TimeCfg)
    ingest: IngestCfg = Field(default_factory=IngestCfg)
    runtime: RuntimeCfg = Field(default_factory=RuntimeCfg)
    budget: BudgetCfg = Field(default_factory=BudgetCfg)
    emulate: EmulateCfg = Field(default_factory=EmulateCfg)
    chat: ChatCfg = Field(default_factory=ChatCfg)
    chat_api: ChatApiCfg = Field(default_factory=ChatApiCfg)
    embed: EmbedCfg = Field(default_factory=EmbedCfg)
    grouping: GroupingCfg = Field(default_factory=GroupingCfg)
    gpu: GpuCfg = Field(default_factory=GpuCfg)
    candidates: list[Candidate] = Field(default_factory=list)
    embed_models: dict[str, EmbedModel] = Field(default_factory=dict)

    @classmethod
    def settings_customise_sources(cls, settings_cls: type[BaseSettings], init_settings, env_settings,
                                   dotenv_settings, file_secret_settings) -> tuple[PydanticBaseSettingsSource, ...]:
        tomls = [CONFIG_DIR / n for n in ("gz.toml", "models.toml")]
        return (init_settings, env_settings, dotenv_settings,
                *(TomlConfigSettingsSource(settings_cls, toml_file=p) for p in tomls if p.exists()))

    def use_embed_file(self, file: str) -> None:
        """Make `[embed]` describe the embedding model file now loaded: its entry in `[embed_models]`, or defaults
        and the file's own name. The embedder holds this same object, so it follows at once."""
        m = self.embed_models.get(file) or EmbedModel()
        for k in ("pooling", "ctx", "batch", "query_prefix", "passage_prefix"):
            setattr(self.embed, k, getattr(m, k))
        self.embed.name = m.name or Path(file).stem

    @property
    def db_path(self) -> Path:
        return _p(self.server.db_path)

    @property
    def web_dir(self) -> Path:
        return _p(self.server.web_dir)


@lru_cache(maxsize=1)
def get_config() -> Config:
    cfg = Config()
    link = _p(cfg.embed.model)
    if link.is_symlink() and link.exists():
        cfg.use_embed_file(link.resolve().name)
    return cfg
