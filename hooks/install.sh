#!/bin/bash
# Link hooks/pre-commit into every repo sync.conf lists as auto or push (the repos agents work in).
# Leaves a repo alone if it already has a different pre-commit hook. Safe to re-run (Mac and PC).
HOOK="$(cd "$(dirname "$0")" && pwd)/pre-commit"
WS="$HOME/Documents/claude"
grep -E '^(auto|push) ' "$WS/sync.conf" | awk '{print $2}' | while read -r r; do
  d="$WS/$r"; git -C "$d" rev-parse --git-dir >/dev/null 2>&1 || { echo "skip (missing): $r"; continue; }
  # the repo's own hooks folder: --git-path would follow the global core.hooksPath (hooks/global) instead
  h="$(cd "$d" && git rev-parse --path-format=absolute --git-common-dir)/hooks/pre-commit"
  if [ -e "$h" ] && [ "$(readlink "$h")" != "$HOOK" ]; then echo "skip (has its own hook): $r"; continue; fi
  mkdir -p "$(dirname "$h")"; ln -sfn "$HOOK" "$h"; echo "ok: $r"
done
