#!/usr/bin/env bash
# Install the systemd --user units with this checkout's paths, then enable them.
#   scripts/install_units.sh            # app + chat + embed
#   scripts/install_units.sh --app-only
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
DEST="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
eval "$(python3 - "$ROOT/config/models.toml" <<'PY'
import sys, tomllib
c = tomllib.load(open(sys.argv[1], "rb")).get("emulate", {})
print(f"CPUS={c.get('cpus', '0-5')}; MEMMAX={c.get('memory_max_gb', 8)}")
PY
)"
mkdir -p "$DEST"
# sed replacement text: a backslash, & (e.g. "R&D") or the | delimiter in a checkout path would otherwise be
# read as an escape, the matched placeholder or the end of the text. Escaping keeps the real path in the unit.
sed_esc() { printf '%s' "$1" | sed -e 's/[\\&|]/\\&/g'; }
ROOT_ESC="$(sed_esc "$ROOT")"
UV_ESC="$(sed_esc "$UV")"
for f in "$ROOT"/deploy/systemd/*.service; do
  sed -e "s|@ROOT@|$ROOT_ESC|g" -e "s|@UV@|$UV_ESC|g" -e "s|@CPUS@|$CPUS|g" -e "s|@MEMMAX@|$MEMMAX|g" "$f" > "$DEST/$(basename "$f")"
  echo "installed $DEST/$(basename "$f")"
done
systemctl --user daemon-reload
if [[ "${1:-}" != --app-only ]]; then systemctl --user enable --now groundzero-llama@chat groundzero-llama@embed; fi
systemctl --user enable --now groundzero
echo "status: systemctl --user status groundzero 'groundzero-llama@*'"
