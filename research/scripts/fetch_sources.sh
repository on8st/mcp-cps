#!/bin/sh
# Recreate research/sources/ at the commits pinned in research/manifests/upstream-repos.tsv
set -eu
root=$(cd "$(dirname "$0")/../.." && pwd)
mkdir -p "$root/research/sources"
tail -n +2 "$root/research/manifests/upstream-repos.tsv" | while IFS="$(printf '\t')" read -r name url commit _rest; do
  dest="$root/research/sources/$name"
  [ -d "$dest/.git" ] || git clone -q "$url" "$dest"
  git -C "$dest" checkout -q "$commit"
  echo "$name $(git -C "$dest" rev-parse HEAD)"
done
