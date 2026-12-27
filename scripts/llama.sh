#!/usr/bin/env bash
# Start/stop the two llama-server processes described in config/models.toml.
#
#   scripts/llama.sh start [chat|embed|all]   # default all
#   scripts/llama.sh stop  [chat|embed|all]
#   scripts/llama.sh status
#   scripts/llama.sh flags                    # check that the flags we use exist in this build
#   scripts/llama.sh run chat|embed           # foreground (systemd units)
#
# CPU profile without target emulation by default; GZ_EMULATE=1 pins to [emulate] cores and caps RAM.
# The app never spawns these; it only talks to their URLs. (The optional grouping model is the exception: gz/llm/grouping.py.)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; export ROOT
CFG="${GZ_MODELS_TOML:-$ROOT/config/models.toml}"
RUN="$ROOT/data/run"; LOG="$ROOT/data/logs"
mkdir -p "$RUN" "$LOG"

# Flatten the TOML into shell variables (stdlib tomllib; no deps).
eval "$(python3 - "$CFG" <<'PY'
import os, shlex, sys, tomllib
c = tomllib.load(open(sys.argv[1], "rb"))
def out(k, v):
    if isinstance(v, bool): v = int(v)
    if isinstance(v, str): v = os.path.expanduser(v)
    if isinstance(v, str) and k.split("_", 1)[1] in ("model", "llama_server_cpu", "llama_server_gpu"):
        v = v if os.path.isabs(v) else os.path.join(os.environ["ROOT"], v)
    print(f"{k}={shlex.quote(str(v))}")
for sec in ("runtime", "budget", "emulate", "chat", "embed", "gpu"):
    for k, v in c.get(sec, {}).items():
        out(f"{sec}_{k}", v)
# The embedding model file's own pooling and context (its [embed_models] entry; mean and 512 without one).
embed_file = os.path.basename(os.path.realpath(os.path.join(os.environ["ROOT"], os.path.expanduser(os.environ.get("GZ_EMBED_MODEL") or c["embed"]["model"]))))
prof = {"pooling": "mean", "ctx": 512, **c.get("embed_models", {}).get(embed_file, {})}
out("embed_pooling", prof["pooling"])
out("embed_ctx", prof["ctx"])
PY
)"

# Overrides (used by scripts/bench.py to run a candidate beside the normal servers)
chat_model="${GZ_CHAT_MODEL:-$chat_model}"
# the file the link names now: the server then reports its real name, and a restart follows the link
resolved="$(readlink -f "$chat_model" 2>/dev/null || true)"; chat_model="${resolved:-$chat_model}"
chat_url="${GZ_CHAT_URL:-$chat_url}"
embed_model="${GZ_EMBED_MODEL:-$embed_model}"
resolved="$(readlink -f "$embed_model" 2>/dev/null || true)"; embed_model="${resolved:-$embed_model}"
embed_url="${GZ_EMBED_URL:-$embed_url}"
emulate_enabled="${GZ_EMULATE:-$emulate_enabled}"                         # 1 = pin and cap as the target (off by default)
emulate_cpus="${GZ_EMULATE_CPUS:-$emulate_cpus}"                          # parallel benches: one core set each
emulate_memory_max_gb="${GZ_EMULATE_MEMORY_MAX_GB:-$emulate_memory_max_gb}"  # the cap is on a shared slice: raise it for several
emulate_speed_pct="${GZ_EMULATE_SPEED_PCT:-${emulate_speed_pct:-100}}"     # per-core speed; below 100 sets CPUQuota
reasoning="${GZ_REASONING:-off}"                                           # on | off: does the chat model think before it answers
TAG="${GZ_RUN_TAG:-}"
PROFILE="${GZ_PROFILE:-$runtime_profile}"
USE_PAGE=0   # 1 for `run`/`available`: the build chosen in Settings → Model (data/run/llama.cpu|gpu) replaces the config's
pick_bin() {
  if [[ "$PROFILE" == gpu ]]; then BIN="$runtime_llama_server_gpu"; else BIN="$runtime_llama_server_cpu"; fi
  if (( USE_PAGE )) && [[ -f "$RUN/llama.$PROFILE" ]]; then
    local b cand; b="$(tr -dc 'A-Za-z0-9._-' <"$RUN/llama.$PROFILE")"; cand="$ROOT/.local/llama-builds/$b/llama-server"
    if [[ -x "$cand" && ( "$b" =~ ^b[0-9]+-$PROFILE$ || ( "$PROFILE" == gpu && "$b" =~ ^b[0-9]+-gpu-vulkan$ ) ) ]]; then BIN="$cand"; export LD_LIBRARY_PATH="$(dirname "$cand")${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"; fi
  fi
}
pick_bin
port_of() { echo "${1##*:}"; }

build_cmd() {  # $1 = chat|embed  -> prints the llama-server argv
  local which="$1" ngl=0 ctx np
  [[ "$PROFILE" == gpu ]] && ngl="$gpu_ngl"
  if [[ "$which" == chat ]]; then
    ctx="$chat_ctx"; np="$chat_parallel"
    [[ "$PROFILE" == gpu ]] && { ctx="$gpu_chat_ctx"; np="$gpu_chat_parallel"; }
    # Nemotron 3.5 starts to think now and then with reasoning off; a budget of 0 ends that at once, so the JSON still comes.
    local budget=""; [[ "$reasoning" == off ]] && budget="--reasoning-budget 0"
    echo "$BIN" -m "$chat_model" --host 127.0.0.1 --port "$(port_of "$chat_url")" \
      -c "$ctx" -np "$np" -ngl "$ngl" -t "$chat_threads" --jinja \
      ${chat_cache_ram_mb:+--cache-ram "$chat_cache_ram_mb"} --reasoning "$reasoning" $budget ${GZ_CHAT_EXTRA_ARGS:-}
  else
    echo "$BIN" -m "$embed_model" --host 127.0.0.1 --port "$(port_of "$embed_url")" \
      --alias "$(basename "$embed_model")" --embeddings --pooling "$embed_pooling" -c "$embed_ctx" -ngl "$ngl" -t "$embed_threads"
  fi
}

n_cpus() {  # cores in a taskset list such as "0-5" or "0,2,4-7"
  local n=0 part; IFS=, read -ra parts <<<"$1"
  for part in "${parts[@]}"; do
    if [[ $part == *-* ]]; then n=$((n + ${part#*-} - ${part%-*} + 1)); else n=$((n + 1)); fi
  done
  echo "$n"
}

wrap() {  # target emulation: pinned cores + shared RAM cap, and a CPU quota when speed_pct < 100 (CPU profile only)
  if [[ "$PROFILE" == cpu && "$emulate_enabled" == 1 ]]; then
    local quota=()
    (( emulate_speed_pct < 100 )) && quota=(-p "CPUQuota=$(( emulate_speed_pct * $(n_cpus "$emulate_cpus") ))%")
    systemctl --user set-property --runtime gz-llm.slice "MemoryMax=${emulate_memory_max_gb}G" >/dev/null 2>&1 || true
    echo systemd-run --user --scope --quiet --slice=gz-llm.slice -p "MemoryMax=${emulate_memory_max_gb}G" \
      "${quota[@]}" taskset -c "$emulate_cpus"
  fi
}

start_one() {
  local which="$1" pidf="$RUN/$1$TAG.pid"
  if [[ -f "$pidf" ]] && kill -0 "$(cat "$pidf")" 2>/dev/null; then echo "$which already running (pid $(cat "$pidf"))"; return; fi
  [[ -x "$BIN" ]] || { echo "llama-server not found at $BIN"; exit 1; }
  local model; [[ "$which" == chat ]] && model="$chat_model" || model="$embed_model"
  [[ -f "$model" ]] || { echo "model file missing: $model"; exit 1; }
  build_check
  # shellcheck disable=SC2046
  nohup $(wrap) $(build_cmd "$which") >"$LOG/llama-$which$TAG.log" 2>&1 &
  local pid=$!
  echo "$pid" >"$pidf"
  # A model this build cannot load (e.g. an architecture added in a later release) exits within a second.
  # Say so now, rather than leaving the caller to wait out its ready timeout.
  local i
  for ((i = 0; i < 10; i++)); do
    if grep -q "error loading model" "$LOG/llama-$which$TAG.log" 2>/dev/null || ! kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true; rm -f "$pidf"
      echo "$which failed to load $model:" >&2
      grep -m2 "error loading model" "$LOG/llama-$which$TAG.log" >&2 || tail -n 3 "$LOG/llama-$which$TAG.log" >&2
      exit 1
    fi
    sleep 0.5
  done
  echo "started $which (pid $pid, profile $PROFILE) → log data/logs/llama-$which$TAG.log"
}

build_check() {  # warn when the binary is not the commit the config names (llama_commit)
  local v; v="$("$BIN" --version 2>&1 | head -1)" || true
  if [[ -n "${runtime_llama_commit:-}" && "$v" != *"commit ${runtime_llama_commit}"* ]]; then
    echo "warning: $BIN reports '$v'; config llama_commit is ${runtime_llama_commit} (llama_build ${runtime_llama_build:-?})" >&2
  fi
}

stop_one() {
  local pidf="$RUN/$1$TAG.pid"
  if [[ -f "$pidf" ]]; then kill "$(cat "$pidf")" 2>/dev/null || true; rm -f "$pidf"; echo "stopped $1"; else echo "$1 not running"; fi
}

status() {
  for w in chat embed; do
    local url; [[ $w == chat ]] && url="$chat_url" || url="$embed_url"
    local code; code=$(curl -s -o /dev/null -w '%{http_code}' "$url/health" || true)
    local pid="-"; [[ -f "$RUN/$w.pid" ]] && pid=$(cat "$RUN/$w.pid")
    local rss="-"; if [[ "$pid" != "-" ]]; then rss=$(ps -o rss= -p "$pid" 2>/dev/null | awk '{printf "%.0f MB", $1/1024}' || true); fi
    echo "$w  $url  health=$code  pid=$pid  rss=$rss"
  done
}

flags() {
  local help; help="$("$BIN" --help 2>&1)" || true
  for f in --jinja --reasoning --reasoning-budget --embeddings --pooling -np -ngl -c -t --host --port; do
    grep -q -- "$f" <<<"$help" && echo "ok   $f" || echo "MISSING $f"
  done
  "$BIN" --version 2>&1 | head -2
  build_check
  [[ -n "${runtime_llama_commit:-}" ]] && echo "config build: ${runtime_llama_build:-?} (commit ${runtime_llama_commit})"
}

cmd="${1:-status}"; what="${2:-all}"
# Apply the same profile lookup to service preflight and the service itself.
if [[ "$cmd" == run || "$cmd" == available ]]; then
  USE_PAGE=1
  if [[ -f "$RUN/$what.profile" ]]; then
    p="$(tr -dc a-z <"$RUN/$what.profile")"; [[ $p == cpu || $p == gpu ]] && PROFILE="$p"
  fi
  pick_bin
fi
case "$cmd" in
  start) if [[ $what == all || $what == chat ]]; then start_one chat; fi
         if [[ $what == all || $what == embed ]]; then start_one embed; fi ;;
  stop)  if [[ $what == all || $what == chat ]]; then stop_one chat; fi
         if [[ $what == all || $what == embed ]]; then stop_one embed; fi ;;
  status) status ;;
  flags) flags ;;
  print) build_cmd chat; build_cmd embed; wrap ;;
  available) case "$what" in
    chat) [[ -x "$BIN" && -f "$chat_model" ]] ;;
    embed) [[ -x "$BIN" && -f "$embed_model" ]] ;;
    *) exit 2 ;;
  esac ;;
  run) [[ $what == chat || $what == embed ]] || { echo "run needs chat or embed"; exit 2; }
       # Foreground for systemd units, which apply CPUAffinity and MemoryMax.
       # Settings → Model's reasoning choice is a file too (GZ_REASONING overrides it).
       if [[ $what == chat && -z "${GZ_REASONING:-}" && -f "$RUN/chat.reasoning" ]]; then
         r="$(tr -dc a-z <"$RUN/chat.reasoning")"; [[ $r == on || $r == off ]] && reasoning="$r"
       fi
       # shellcheck disable=SC2046
       exec $(build_cmd "$what") ;;
  *) echo "usage: $0 start|stop|status|flags|print [chat|embed|all]"; exit 2 ;;
esac
