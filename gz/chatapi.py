"""Settings → Model → API server → Edit: saving the server's address, model and token (gz/llm/api.py uses them).

They are kept in `.env` beside the app, never in the database, so no export or backup holds the token; and no reply of
the app's repeats it. The token is asked for again when the address changes: otherwise anyone who could open the page
could point the saved token at a server of their own.
"""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values
from pydantic import SecretStr, ValidationError

from .config import ROOT, ChatApiCfg

ENV_FILE = ROOT / ".env"
NAMES = {"url": "GZ_CHAT_API__URL", "model": "GZ_CHAT_API__MODEL", "key": "GZ_CHAT_API__KEY"}
# written without quotes, so that systemd (EnvironmentFile) and the app read a value alike
PLAIN = re.compile(r"[!%&()*+,\-./0-9:;<=>?@A-Z\[\]^_a-z{|}~]{1,1000}")


class Refused(ValueError):
    pass


def _secret(cfg: ChatApiCfg) -> str:
    return cfg.key.get_secret_value().strip() if cfg.key else ""


def _server(url: str) -> tuple:
    u = urlsplit(url)
    return u.scheme, u.hostname, u.port


def changed(cfg: ChatApiCfg, url: str, model: str, key: str | None) -> ChatApiCfg:
    """`cfg` with these in place of its own. `key`: None keeps the saved token, "" is no token."""
    url, model = url.strip(), model.strip()
    if not url or not model:
        raise Refused("Enter the address and the model name.")
    try:
        new = ChatApiCfg(url=url, model=model, parallel=cfg.parallel, timeout_s=cfg.timeout_s)
    except (ValidationError, ValueError) as e:
        why = e.errors()[0]["msg"].removeprefix("Value error, ") if isinstance(e, ValidationError) else str(e)
        raise Refused(f"Address: {why}") from None
    if key is None:
        key = _secret(cfg)
        if key and _server(new.url) != _server(cfg.url):
            raise Refused("The address changed, so enter the token again (or choose no token).")
    key = key.strip()
    for name, value in (("address", new.url), ("model name", model), ("token", key)):
        if value and not PLAIN.fullmatch(value):
            raise Refused(f"The {name} has a character that can't be used, such as a space or a quote.")
    new.key = SecretStr(key) if key else None
    return new


def save(cfg: ChatApiCfg) -> None:
    """Write them to `.env`, leaving its other lines as they are, readable by its owner only."""
    path = Path(ENV_FILE).resolve()
    values = {"url": cfg.url, "model": cfg.model, "key": _secret(cfg)}
    try:
        text = path.read_text() if path.exists() else ""
        before = dotenv_values(path) if text else {}
        # set for the process by something other than .env (a container's -e): it would win again at the next start
        if any(n in os.environ and os.environ[n] != before.get(n) for n in NAMES.values()):
            raise Refused("The API server is set where the app is started (its environment), so change it there.")
        ours = re.compile(rf"\s*(?:export\s+)?(?:{'|'.join(NAMES.values())})\s*=")
        lines = [x for x in text.splitlines() if not ours.match(x)]
        lines += [f"{NAMES[k]}={v}" for k, v in values.items() if v]
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".env.")  # mkstemp's files are 0600
        try:
            with os.fdopen(fd, "w") as f:
                f.write("\n".join(lines) + "\n")
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    except OSError as e:
        raise Refused(f"Couldn't save to .env: {e.strerror}") from e
    for k, n in NAMES.items():   # systemd copied .env into the environment at the start: keep the two the same
        if n in os.environ:
            if values[k]:
                os.environ[n] = values[k]
            else:
                del os.environ[n]
