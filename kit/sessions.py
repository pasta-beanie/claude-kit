"""sessions: see what every Claude Code session on this Mac is doing, live, from the log Claude Pet's hook already writes.

  sessions                      every session active in the last 30 minutes: id, project, state, what it is on
  sessions --since 120          ...in the last 2 hours
  sessions 3dc380cd             the last 20 steps of one session (an id prefix is enough)
  sessions --follow             print each new step of every session as it happens (Ctrl-C stops)
  sessions --follow 3dc380cd    ...of one session
  sessions --json               the same, as JSON lines, for scripts and other agents
  sessions --pc                 the Windows PC's sessions instead (read over SSH; works with every option above)

States: working (a step in the last 2 minutes), waiting (asked Ben something), turn done, quiet, ended.
Made for other agents (Claude, Codex, Grok) to watch sessions (Ben, 15 Dec 2026). It only reads ~/.claude/pet.
What Ben typed and what Claude replied stay out unless --text is given: other agents may be outside services.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import subprocess
import sys
import time
from pathlib import Path

PET_DIR = Path(os.environ.get("PET_DIR", Path.home() / ".claude" / "pet"))
PC_HOST = os.environ.get("PC_HOST", "benjc@bencpc")   # the PC writes the same pet log since 15 Dec 2026


def pc(cmd: str, timeout: float = 20) -> str:
    """Run one cmd.exe command on the PC; "" when it is off."""
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", PC_HOST, cmd],
                           capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def parse(lines, since: float) -> list[dict]:
    rows = []
    for line in lines:
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict) and isinstance(d.get("t"), (int, float)) and isinstance(d.get("s"), str) and d["t"] >= since:
            rows.append(d)
    rows.sort(key=lambda d: d["t"])
    return rows


def day_names(since: float, now: float) -> list[str]:
    """The pet file names for every local day from the day of `since` to the day of `now`, oldest first."""
    day = datetime.date.fromtimestamp(since)
    last = datetime.date.fromtimestamp(now)
    names = []
    while day <= last:
        names.append(day.isoformat() + ".jsonl")
        day += datetime.timedelta(days=1)
    return names


def read_pc(since: float, now: float | None = None) -> list[dict] | None:
    """The PC's pet events from `since` on, or None when the PC can't be reached."""
    now = now or time.time()
    days = day_names(since, now)
    out = pc(" & ".join(f'type "%USERPROFILE%\\.claude\\pet\\{d}" 2>nul' for d in days) + " & echo __up__")
    if "__up__" not in out:
        return None
    return parse(out.splitlines(), since)
WORDS = ("prompt", "done", "wait")          # the kinds that carry Ben's or Claude's own words


def day_file(t: float | None = None) -> Path:
    return PET_DIR / (time.strftime("%Y-%m-%d", time.localtime(t or time.time())) + ".jsonl")


def read(since: float, now: float | None = None) -> list[dict]:
    """Every pet event from `since` on, oldest first, across every day file in the window."""
    now = now or time.time()
    lines = []
    for name in day_names(since, now):
        f = PET_DIR / name
        try:
            lines += f.read_text(errors="replace").splitlines()
        except OSError:
            continue
    return parse(lines, since)


def apply_plan(items: list, x: str) -> list:
    """The task list after one update: a whole list {"i": [[step, status], ...]}, or a change: {"adv": 1} (finish the
    step in progress, start the next), {"done": [n, ...]} and {"start": n} (1-based)."""
    try:
        u = json.loads(x)
    except ValueError:
        return items
    if not isinstance(u, dict):
        return items
    if isinstance(u.get("i"), list):
        return [[str(it[0]), str(it[1])] for it in u["i"] if isinstance(it, list) and len(it) > 1]
    items = [list(it) for it in items]
    if u.get("adv"):
        cur = next((k for k, it in enumerate(items) if it[1] == "in_progress"), None)
        if cur is not None:
            items[cur][1] = "completed"
        nxt = next((k for k, it in enumerate(items) if it[1] == "pending"), None)
        if nxt is not None:
            items[nxt][1] = "in_progress"
    for n in u.get("done") or []:
        if isinstance(n, int) and 0 < n <= len(items):
            items[n - 1][1] = "completed"
    n = u.get("start")
    if isinstance(n, int) and 0 < n <= len(items):
        for it in items:
            if it[1] == "in_progress":
                it[1] = "pending"
        items[n - 1][1] = "in_progress"
    return items


def plan_step(items: list) -> str:
    """The step in progress, with its place in the list, else the first not done."""
    for want in ("in_progress", "pending"):
        for k, it in enumerate(items):
            if it[1] == want:
                return f"{k + 1}/{len(items)} {it[0]}"
    return "all steps done" if items else ""


def describe(d: dict, text: bool = False) -> str:
    """One step in words."""
    e, x = d.get("e", ""), d.get("x", "") if isinstance(d.get("x"), str) else ""
    if e == "plan":
        return "task list updated"
    if e == "agent":
        return f"{x} ({d.get('k', 'agent')})"
    if e in WORDS and not text:
        return {"prompt": "Ben sent a message", "done": "turn finished", "wait": "asking Ben a question"}[e]
    return x


def state(last: dict, now: float) -> str:
    e = last.get("e")
    if e == "end":
        return "ended"
    if e == "wait":
        return "waiting"
    if e == "done":
        return "turn done"
    return "working" if now - last["t"] < 120 else "quiet"


def summary(rows: list[dict], now: float) -> list[dict]:
    """One entry per session, most recent first: id, project, state, last step, current plan step, age in seconds."""
    by: dict[str, dict] = {}
    for d in rows:
        s = by.setdefault(d["s"], {"id": d["s"], "project": "", "plan": "", "steps": 0, "agents": 0, "items": []})
        s["steps"] += 1
        s["agents"] += d.get("e") == "agent"
        if d.get("p"):
            s["project"] = d["p"]
        if d.get("e") == "plan" and not d.get("sub"):
            s["items"] = apply_plan(s["items"], d.get("x", ""))
            s["plan"] = plan_step(s["items"])
        if d.get("sub"):          # a subagent's own steps don't change what the session itself is doing
            continue
        s["last"] = d
    out = []
    for s in by.values():
        last = s.pop("last", None)
        s.pop("items")
        if last is None:
            continue
        s.update(state=state(last, now), doing=describe(last), age=round(now - last["t"]))
        out.append(s)
    return sorted(out, key=lambda s: s["age"])


def ago(secs: float) -> str:
    return f"{int(secs)}s" if secs < 90 else f"{int(secs // 60)}m" if secs < 5400 else f"{secs / 3600:.1f}h"


def line(d: dict, text: bool) -> str:
    return f"{time.strftime('%H:%M:%S', time.localtime(d['t']))} {d['s']} {d.get('p', ''):<14} {d.get('e', ''):<7} {describe(d, text)[:160]}"


def follow_pc(only: str, as_json: bool, text: bool) -> None:
    """Stream the PC's log: PowerShell waits on today's file and prints each new line."""
    ps = "Get-Content -Wait -Tail 0 (Join-Path $env:USERPROFILE ('.claude\\pet\\' + (Get-Date -Format yyyy-MM-dd) + '.jsonl'))"
    proc = subprocess.Popen(["ssh", "-o", "BatchMode=yes", PC_HOST, f'powershell -NoProfile -Command "{ps}"'],
                            stdout=subprocess.PIPE, text=True)
    try:
        for raw in iter(proc.stdout.readline, ""):
            rows = parse([raw], 0)
            if not rows:
                continue
            d = rows[0]
            if d["s"].startswith(only):
                print(json.dumps(d if text else {**d, "x": describe(d)}) if as_json else line(d, text), flush=True)
    finally:
        proc.kill()


def follow(only: str, as_json: bool, text: bool) -> None:
    f, pos = day_file(), None
    while True:
        if f != day_file():                      # midnight: start the new day's file from the top
            f, pos = day_file(), 0
        try:
            with open(f, errors="replace") as h:
                if pos is None:
                    h.seek(0, 2)
                else:
                    h.seek(pos)
                while True:
                    start = h.tell()
                    raw = h.readline()
                    if not raw.endswith("\n"):          # nothing new, or a line still being written
                        h.seek(start)
                        break
                    try:
                        d = json.loads(raw)
                    except ValueError:
                        continue
                    if isinstance(d, dict) and str(d.get("s", "")).startswith(only):
                        print(json.dumps(d if text else {**d, "x": describe(d)}) if as_json else line(d, text), flush=True)
                pos = h.tell()
        except OSError:
            pos = 0
        time.sleep(1)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="sessions", description=__doc__.split("\n")[0])
    ap.add_argument("session", nargs="?", default="", help="a session id or its first characters")
    ap.add_argument("--since", type=float, default=30, help="minutes to look back (default 30)")
    ap.add_argument("--follow", action="store_true", help="print new steps as they happen")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--text", action="store_true", help="include what Ben typed and the start of Claude's replies")
    ap.add_argument("--pc", action="store_true", help="the Windows PC's sessions instead of the Mac's")
    a = ap.parse_args(argv)
    if a.follow:
        try:
            (follow_pc if a.pc else follow)(a.session, a.json, a.text)
        except KeyboardInterrupt:
            pass
        return 0
    now = time.time()
    rows = read_pc(now - a.since * 60, now) if a.pc else read(now - a.since * 60, now)
    if rows is None:
        print("sessions: the PC is off or unreachable")
        return 2
    if a.session:
        mine = [d for d in rows if d["s"].startswith(a.session)][-20:]
        if not mine:
            print(f"sessions: nothing from {a.session} in the last {a.since:g} minutes")
            return 1
        for d in mine:
            print(json.dumps(d if a.text else {**d, "x": describe(d)}) if a.json else line(d, a.text))
        return 0
    found = summary(rows, now)
    if a.json:
        for s in found:
            print(json.dumps(s))
        return 0
    if not found:
        print(f"sessions: no Claude Code activity in the last {a.since:g} minutes")
        return 0
    for s in found:
        extra = f"  · plan: {s['plan']}" if s["plan"] else ""
        print(f"{s['id']}  {s['project'][:14]:<14} {s['state']:<9} {ago(s['age']):>4} ago  {s['doing'][:90]}{extra[:80]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
