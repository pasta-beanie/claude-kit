#!/bin/bash
# Set up claude-kit: its own .venv, then the commands linked into ~/.local/bin (already on PATH).
# Safe to run again.
set -e
KIT="$(cd "$(dirname "$0")" && pwd)"
PY=/Library/Frameworks/Python.framework/Versions/3.14/bin/python3
command -v "$PY" >/dev/null || PY=python3
[ -x "$KIT/.venv/bin/python" ] || "$PY" -m venv "$KIT/.venv"
"$KIT/.venv/bin/python" -m pip install -q -r "$KIT/requirements.txt"
mkdir -p "$HOME/.local/bin"
for c in "$KIT"/bin/*; do
  ln -sfn "$c" "$HOME/.local/bin/$(basename "$c")"
  echo "linked $(basename "$c")"
done
