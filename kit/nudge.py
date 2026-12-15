"""nudge: get a message to a busy Claude Code session now, not when its turn ends.

  nudge 0c58e1e6 "Ben says: merge to main when it is all done"   the session sees it after its next tool step
  nudge --list                                                     messages still waiting, and the last ones delivered

Session messages wait until a session finishes its turn, so a decision that changes the work arrives too late
(seen 15 Dec 2026: Ben's merge yes sat in a queue behind a long build). nudge writes the message to
~/.claude/nudges/<id>.txt; a PostToolUse hook in every session hands it over as context after the next tool call
and moves the file to delivered/. Use `sessions` for the ids. It only writes in ~/.claude/nudges.
"""
from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

DIR = Path.home() / ".claude" / "nudges"
ID = re.compile(r"[0-9a-f]{8}")


def write(session: str, text: str, folder: Path = DIR) -> Path:
    if not ID.fullmatch(session):
        raise SystemExit("nudge: give the session's first 8 characters (see `sessions`)")
    if not text.strip():
        raise SystemExit("nudge: nothing to send")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{session}.txt"
    stamp = time.strftime("%H:%M")
    with open(path, "a") as f:          # two nudges before the next step both arrive
        f.write(f"[{stamp}] {text.strip()}\n")
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="nudge", description=__doc__.split("\n")[0])
    ap.add_argument("session", nargs="?")
    ap.add_argument("text", nargs="*")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)
    if a.list or not a.session:
        for p in sorted(DIR.glob("*.txt")):
            print(f"waiting  {p.stem}  {p.read_text().strip()[:100]}")
        for p in sorted((DIR / "delivered").glob("*.txt"), key=lambda p: p.stat().st_mtime)[-5:]:
            print(f"given    {p.stem[:8]}  {p.read_text().strip()[:100]}")
        return 0
    path = write(a.session, " ".join(a.text))
    print(f"nudge: waiting for {a.session}'s next tool step ({path})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
