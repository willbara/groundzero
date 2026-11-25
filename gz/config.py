"""Configuration: config/gz.toml + config/models.toml + config/secrets.toml (gitignored) + env.

Precedence (highest first): constructor args, env vars (GZ_<SECTION>__<KEY>), .env, secrets.toml,
gz.toml, models.toml. Secrets (the API key) never appear in any API response.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, PydanticBaseSettingsSource, SettingsConfigDict, TomlConfigSettingsSource

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = Path(os.environ.get("GZ_CONFIG_DIR", ROOT / "config"))


def bench_file() -> Path:
    """The latest model benchmark (written by scripts/bench.py, read by the Pipeline view).
    GZ_BENCH_FILE overrides it; the test suite points it at nothing so UI tests don't depend on a bench run.
    Otherwise it is the bench of the prompt in use (latest-<version>.json), falling back to latest.json."""
    if os.environ.get("GZ_BENCH_FILE"):
        return Path(os.environ["GZ_BENCH_FILE"])
    d = ROOT / "tests" / "golden" / "bench"
    mine = d / f"latest-{get_config().chat.prompt}.json"
    return mine if mine.exists() else d / "latest.json"


def _p(path: str | Path) -> Path:
    p = Path(os.path.expanduser(str(path)))
    return p if p.is_absolute() else ROOT / p


class ServerCfg(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8000
    db_path: str = "data/gz.db"
    web_dir: str = "web"
    auth_token: SecretStr | None = None  # phase 8: required when binding beyond localhost
    scheduler: bool = True               # periodic runs (off automatically for a demo-clock fixture DB)
    log_level: str = "info"
    log_json: bool = True                 # JSON lines to data/logs/gz.log (rotated)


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


class NotifyCfg(BaseModel):
    ntfy_base: str = "https://ntfy.sh"


class RuntimeCfg(BaseModel):
    profile: str = "cpu"
    llama_server_cpu: str = ".local/llama.cpp/build-cpu/bin/llama-server"
    llama_server_gpu: str = ".local/llama.cpp/build-gpu/bin/llama-server"


class BudgetCfg(BaseModel):
    soft_ram_gb: float = 8.0     # target for the whole stack
    hard_ram_gb: float = 10.0    # the LXC container's limit


class EmulateCfg(BaseModel):
    enabled: bool = True
    cpus: str = "0-5"
    memory_max_gb: float = 10


class ChatCfg(BaseModel):
    url: str = "http://127.0.0.1:8081"
    model: str = "models/chat.gguf"
    name: str = ""
    ctx: int = 4096
    parallel: int = 1
    threads: int = 6
    max_tokens: int = 640
    temperature: float = 0.1
    seed: int = 42
    timeout_s: float = 180
    no_think: bool = True
    cache_ram_mb: int = 256       # llama-server's in-RAM prompt cache (its own default is 8192)
    prompt: str = "v4"            # extraction prompt version: a module in gz/llm/prompts/ (see docs/EXTRACTION.md)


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


class GpuCfg(BaseModel):
    ngl: int = 99
    chat_ctx: int = 8192
    chat_parallel: int = 2


class Candidate(BaseModel):
    name: str
    path: str
    no_think: bool = False


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GZ_", env_nested_delimiter="__", env_file=ROOT / ".env",
                                      extra="ignore")

    server: ServerCfg = Field(default_factory=ServerCfg)
    time: TimeCfg = Field(default_factory=TimeCfg)
    ingest: IngestCfg = Field(default_factory=IngestCfg)
    notify: NotifyCfg = Field(default_factory=NotifyCfg)
    runtime: RuntimeCfg = Field(default_factory=RuntimeCfg)
    budget: BudgetCfg = Field(default_factory=BudgetCfg)
    emulate: EmulateCfg = Field(default_factory=EmulateCfg)
    chat: ChatCfg = Field(default_factory=ChatCfg)
    embed: EmbedCfg = Field(default_factory=EmbedCfg)
    gpu: GpuCfg = Field(default_factory=GpuCfg)
    candidates: list[Candidate] = Field(default_factory=list)
    api_key: SecretStr | None = None
    api_base: str = "https://api.anthropic.com"

    @classmethod
    def settings_customise_sources(cls, settings_cls: type[BaseSettings], init_settings, env_settings,
                                   dotenv_settings, file_secret_settings) -> tuple[PydanticBaseSettingsSource, ...]:
        tomls = [CONFIG_DIR / n for n in ("secrets.toml", "gz.toml", "models.toml")]
        return (init_settings, env_settings, dotenv_settings,
                *(TomlConfigSettingsSource(settings_cls, toml_file=p) for p in tomls if p.exists()))

    @property
    def db_path(self) -> Path:
        return _p(self.server.db_path)

    @property
    def web_dir(self) -> Path:
        return _p(self.server.web_dir)


@lru_cache(maxsize=1)
def get_config() -> Config:
    return Config()
