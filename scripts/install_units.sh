#!/usr/bin/env bash
# Install the systemd --user units for this checkout, check the host has what they need, then enable them.
#   scripts/install_units.sh              # app, chat and embed servers
#   scripts/install_units.sh --app-only   # app only; the model servers are not touched
# Backups are taken by the app itself (Settings → Data → Backups), so there is no backup timer.
#   scripts/install_units.sh --render DIR # write the unit files to DIR only: no checks, no systemctl
# Memory limits and any core pin come from config/models.toml [units].
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP_ONLY=0
RENDER=""
case "${1:-}" in
  "") ;;
  --app-only) APP_ONLY=1 ;;
  --render) RENDER="${2:?--render needs a directory}" ;;
  *) echo "usage: $0 [--app-only | --render DIR]" >&2; exit 2 ;;
esac
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
DEST="${RENDER:-${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user}"

# Paths and limits, read from config/models.toml (stdlib tomllib; no extra dependencies).
eval "$(python3 - "$ROOT" <<'PY'
import os, shlex, sys, tomllib
root = sys.argv[1]
c = tomllib.load(open(os.path.join(root, "config", "models.toml"), "rb"))
def absolute(p):
    p = os.path.expanduser(p)
    return p if os.path.isabs(p) else os.path.join(root, p)
u = c.get("units", {})
vals = {
    "LLAMA_BIN": absolute(c["runtime"]["llama_server_cpu"]),
    "CHAT_MODEL": absolute(c["chat"]["model"]),
    "EMBED_MODEL": absolute(c["embed"]["model"]),
    "CHAT_MEM": u.get("chat_memory_max_gb", 5),
    "EMBED_MEM": u.get("embed_memory_max_gb", 2),
    "CPUS": u.get("cpus", ""),
}
for k, v in vals.items():
    print(f"{k}={shlex.quote(str(v))}")
PY
)"

# Refuse to install a unit that would fail at start: say what is missing, change nothing.
preflight() {
  local missing=0
  if [[ ! -x "$UV" ]]; then echo "missing: uv (https://docs.astral.sh/uv/)" >&2; missing=1; fi
  if (( ! APP_ONLY )); then
    [[ -x "$LLAMA_BIN" ]] || { echo "missing: llama-server at $LLAMA_BIN (build it: README, Model servers)" >&2; missing=1; }
    [[ -e "$CHAT_MODEL" ]] || { echo "missing: chat model at $CHAT_MODEL (README, Deploy, step 3)" >&2; missing=1; }
    [[ -e "$EMBED_MODEL" ]] || { echo "missing: embed model at $EMBED_MODEL (README, Model servers)" >&2; missing=1; }
  fi
  if (( missing )); then echo "Nothing was installed. Fix the above and run this again." >&2; exit 1; fi
}

# sed replacement text: a backslash, & (e.g. "R&D") or the | delimiter in a checkout path would otherwise be
# read as an escape, the matched placeholder or the end of the text. Escaping keeps the real path in the unit.
sed_esc() { printf '%s' "$1" | sed -e 's/[\\&|]/\\&/g'; }

if [[ -z "$RENDER" ]]; then preflight; fi
mkdir -p "$DEST"
ROOT_ESC="$(sed_esc "$ROOT")"
UV_ESC="$(sed_esc "$UV")"
shopt -s nullglob  # a kind of unit with none (no timers now) expands to nothing
for f in "$ROOT"/deploy/systemd/*.service "$ROOT"/deploy/systemd/*.timer; do
  sed -e "s|@ROOT@|$ROOT_ESC|g" -e "s|@UV@|$UV_ESC|g" "$f" > "$DEST/$(basename "$f")"
  echo "wrote $DEST/$(basename "$f")"
done

# Per-instance limits: a drop-in for each model server, so chat and embed get their own caps.
limits() {  # $1 = instance, $2 = MemoryMax in GB
  local d="$DEST/groundzero-llama@$1.service.d"
  mkdir -p "$d"
  {
    echo "# Written by scripts/install_units.sh from config/models.toml [units]. Re-run the installer to change it."
    echo "[Service]"
    echo "MemoryMax=$2G"
    if [[ -n "$CPUS" ]]; then echo "CPUAffinity=$CPUS"; fi
  } > "$d/limits.conf"
  echo "wrote $d/limits.conf"
}
limits chat "$CHAT_MEM"
limits embed "$EMBED_MEM"

if [[ -n "$RENDER" ]]; then echo "rendered to $DEST (nothing installed)"; exit 0; fi

# Services stop at logout unless lingering is on, and then they do not start after a reboot.
user="$(id -un)"
lingering() { [[ "$(loginctl show-user "$user" -p Linger --value 2>/dev/null)" == yes ]]; }
if ! lingering; then timeout 10 loginctl enable-linger "$user" >/dev/null 2>&1 || true; fi
if ! lingering; then
  echo "warning: lingering is off, so these services stop at logout and do not start after a reboot."
  echo "         Run: sudo loginctl enable-linger $user"
fi

systemctl --user daemon-reload
if (( ! APP_ONLY )); then systemctl --user enable --now groundzero-llama@chat groundzero-llama@embed; fi
systemctl --user enable --now groundzero
echo "status: systemctl --user status groundzero 'groundzero-llama@*'"
echo "a service that was already running keeps its old limits: restart it to apply new ones"
