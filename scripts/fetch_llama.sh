#!/usr/bin/env bash
# Download a llama.cpp release for the GPU profile, check both archives against GitHub's sha256 digest for
# the asset, and unpack them flat (llama-server and its CUDA libraries together) into .local/llama-cuda-<tag>/.
#
#   scripts/fetch_llama.sh b13171
#   LLAMA_FLAVOR=ubuntu-vulkan-x64 scripts/fetch_llama.sh b13171    # another release flavour (no cudart archive)
#
# This does NOT change config/models.toml. To use the build: point [runtime] llama_server_gpu at
# .local/llama-cuda-<tag>/llama-server, set llama_build and llama_commit to the values printed here, then re-bench
# every candidate on that build (scores are only comparable within one build).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REPO="ggml-org/llama.cpp"
tag="${1:?usage: fetch_llama.sh <release tag, e.g. b13171>}"
[[ "$tag" =~ ^b[0-9]+$ ]] || { echo "tag must look like b13171" >&2; exit 2; }
flavor="${LLAMA_FLAVOR:-ubuntu-cuda-13.5-x64}"
main_asset="llama-$tag-bin-$flavor.tar.gz"
cudart_asset="cudart-llama-$tag-bin-$flavor.tar.gz"
dest="$ROOT/.local/llama-cuda-$tag"
work="$(mktemp -d "$ROOT/.local/fetch-llama.XXXXXX")"
trap 'rm -rf "$work"' EXIT

release="$(curl -sfL "https://api.github.com/repos/$REPO/releases/tags/$tag")" || { echo "release $tag not found" >&2; exit 1; }

# GitHub's digest for one asset, e.g. sha256:abc... (empty if the release has no such asset)
asset_digest() {
  python3 -c 'import json,sys
assets = [a for a in json.load(sys.stdin)["assets"] if a["name"] == sys.argv[1]]
print(assets[0].get("digest", "") if assets else "")' "$1" <<<"$release"
}

fetch_verified() {  # $1 = asset name
  local want got
  want="$(asset_digest "$1")"
  [[ "$want" == sha256:* ]] || { echo "no sha256 digest for $1 in release $tag" >&2; exit 1; }
  curl -sfL --retry 3 -o "$work/$1" "https://github.com/$REPO/releases/download/$tag/$1"
  got="sha256:$(sha256sum "$work/$1" | cut -d' ' -f1)"
  [[ "$got" == "$want" ]] || { echo "digest mismatch for $1: want $want, got $got" >&2; exit 1; }
  echo "verified $1"
}

fetch_verified "$main_asset"
has_cudart=0
if python3 -c 'import json,sys; sys.exit(0 if any(a["name"]==sys.argv[1] for a in json.load(sys.stdin)["assets"]) else 1)' "$cudart_asset" <<<"$release"; then
  fetch_verified "$cudart_asset"; has_cudart=1
fi

# Both archives have one top-level folder; flatten it so llama-server sits beside its libraries.
rm -rf "$dest"; mkdir -p "$dest"
tar xzf "$work/$main_asset" -C "$dest" --strip-components=1
(( has_cudart )) && tar xzf "$work/$cudart_asset" -C "$dest" --strip-components=1

[[ -x "$dest/llama-server" ]] || { echo "llama-server missing after unpacking into $dest" >&2; exit 1; }
version="$(LD_LIBRARY_PATH="$dest" "$dest/llama-server" --version 2>&1 | head -1)"
commit="$(sed -n 's/.*commit \([0-9a-f]*\).*/\1/p' <<<"$version")"
echo "$version"
echo "installed: $dest/llama-server"
echo "config to set once benched: llama_build = \"$tag\", llama_commit = \"${commit:0:7}\""
