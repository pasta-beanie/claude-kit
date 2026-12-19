"""quota: how much of Codex's usage is left, before starting parallel Codex work.

Reads the newest rate-limit reading Codex writes in its own session files (~/.codex/sessions). Our runner starts
Codex with --ephemeral, which writes no session file, so the newest reading can be a day old: when it is older than
--max-age minutes, quota first makes one tiny read-only Codex call (about 5 s) to get a fresh one.
Tested 15 Dec 2026: the stale reading said 57% of the week used; a fresh one said 83%.

  quota              both windows, refreshing a stale reading
  quota --no-refresh only what is on disk
  quota --json
Exit 0 when Codex has room, 1 when a window is at or above --warn percent (default 80), 2 when no reading exists
or the newest one is still stale after a refresh (the refresh failed, so the numbers may be out of date).
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

SESSIONS = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"
LIMITS = re.compile(r'"rate_limits":\s*(\{.*?"secondary":\s*(?:null|\{[^}]*\})\s*)')


def latest(root: Path = SESSIONS, files: int = 40):
    """(seconds since the reading, {"primary": {...}, "secondary": {...}}) from the newest file that has a reading."""
    paths = sorted(root.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:files] if root.exists() else []
    for p in paths:
        found = None
        for line in p.read_text(errors="replace").splitlines():
            m = LIMITS.search(line)
            if not m:
                continue
            try:
                d = json.loads(m.group(1) + "}")
            except ValueError:
                continue
            if (d.get("primary") or {}).get("used_percent") is not None:
                found = d
        if found:
            return time.time() - p.stat().st_mtime, found
    return None


def refresh() -> None:
    """One tiny read-only Codex call: its session file carries a fresh reading."""
    try:
        subprocess.run(["codex", "exec", "-m", "gpt-6-luna", "-c", "model_reasoning_effort=low", "-s", "read-only",
                        "--skip-git-repo-check", "Reply with the single word ok."],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=90, cwd=str(Path.home()))
    except (OSError, subprocess.TimeoutExpired):
        pass


def windows(d: dict) -> list[dict]:
    out = []
    for key in ("primary", "secondary"):
        w = d.get(key) or {}
        if w.get("used_percent") is None:
            continue
        mins = w.get("window_minutes") or 0
        name = "week" if mins >= 7 * 24 * 60 else f"{mins // 60} h" if mins >= 60 else f"{mins} min"
        out.append({"window": name, "used": round(w["used_percent"]), "resets": w.get("resets_at")})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="quota", description=__doc__.split("\n")[0])
    ap.add_argument("--no-refresh", action="store_true")
    ap.add_argument("--max-age", type=int, default=30, help="minutes before a reading counts as stale (default 30)")
    ap.add_argument("--warn", type=int, default=80)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    got = latest()
    stale = False
    if not a.no_refresh and (got is None or got[0] > a.max_age * 60):
        refresh()
        got = latest()
        stale = got is None or got[0] > a.max_age * 60  # the refresh gave no fresh reading
    if got is None:
        print("quota: no Codex reading found")
        return 2
    age, d = got
    ws = windows(d)
    if a.json:
        print(json.dumps({"family": "codex", "age_s": round(age), "windows": ws}))
    else:
        old = f" (reading {round(age / 60)} min old)" if age > a.max_age * 60 else ""
        for w in ws:
            when = time.strftime("%a %H:%M", time.localtime(w["resets"])) if w["resets"] else "?"
            print(f"Codex {w['window']:<5} {w['used']:>3}% used, resets {when}{old}")
    if stale:
        print("quota: the refresh failed, so this reading is old and does not show current room", file=sys.stderr)
        return 2
    return 1 if any(w["used"] >= a.warn for w in ws) else 0


if __name__ == "__main__":
    raise SystemExit(main())
