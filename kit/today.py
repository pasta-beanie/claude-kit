"""today: what got done, across every repo in the workspace (and the Pi's nursery).

  today                 since midnight: commits per repo, files touched, the Pi's births
  today --days 7        the last week, with a day-by-day strip
  today --md            as markdown, ready to paste into a journal or a progress post
  today --no-pi         skip the SSH call

Reads only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from .common import WORKSPACE, run
from .repos import find_repos

BARS = " ▁▂▃▄▅▆▇█"


def commits(repo, since: str) -> list[dict]:
    out = run(["git", "-C", str(repo), "log", "--exclude=refs/stash", "--all", f"--since={since}", "--no-merges",
               "--format=@@%h%x09%cd%x09%s", "--date=format:%Y-%m-%d %H:%M", "--shortstat"])
    rows, cur = [], None
    for line in out.splitlines():
        if line.startswith("@@"):
            h, when, subj = line[2:].split("\t", 2)
            cur = {"hash": h, "when": when, "subject": subj, "files": 0}
            rows.append(cur)
        elif cur and "changed" in line:
            m = re.search(r"(\d+) files? changed", line)
            cur["files"] = int(m.group(1)) if m else 0
    return rows


def only_once(found: dict) -> dict:
    """A worktree (a factory job's .jobs/<repo>-N, say) shares its repo's history, and `log --all` lists the same
    commits in each copy: count every commit once, under the shortest path (the main checkout), so 94 brain
    commits are not shown nine times (seen 15 Dec 2026)."""
    seen, out = set(), {}
    for repo in sorted(found, key=lambda r: (".jobs" in r.parts, len(r.parts), str(r))):
        mine = [c for c in found[repo] if c["hash"] not in seen]
        seen.update(c["hash"] for c in found[repo])
        if mine:
            out[repo] = mine
    return dict(sorted(out.items()))


def pi_births(since: dt.datetime) -> int | None:
    from .pi import HOST, REPO
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", HOST,
                            f"grep -c '^{since:%Y-%m-%d}.* born ' {REPO}/logs/overnight.log" if since.date() == dt.date.today()
                            else f"awk '$1 >= \"{since:%Y-%m-%d}\" && / born /' {REPO}/logs/overnight.log | wc -l"],
                           capture_output=True, text=True, timeout=15)
        return int(r.stdout.strip()) if r.stdout.strip().isdigit() else None
    except (subprocess.TimeoutExpired, OSError):
        return None


def short(s: str, n: int = 100) -> str:
    s = s.split(". ")[0] if len(s) > n else s
    return s if len(s) <= n else s[: n - 1] + "…"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="today", description=__doc__.split("\n")[0])
    ap.add_argument("--days", type=int, default=0)
    ap.add_argument("--md", action="store_true")
    ap.add_argument("--no-pi", action="store_true")
    a = ap.parse_args(argv)
    start = dt.datetime.combine(dt.date.today() - dt.timedelta(days=max(0, a.days - 1) if a.days else 0), dt.time())
    since = start.strftime("%Y-%m-%d %H:%M")
    repos = find_repos()
    with ThreadPoolExecutor(8) as ex:
        found = dict(zip(repos, ex.map(lambda r: commits(r, since), repos)))
    found = {r: c for r, c in found.items() if c and "_archive" not in r.parts}
    found = only_once(found)
    births = None if a.no_pi else pi_births(start)
    total = sum(len(c) for c in found.values())
    label = "today" if not a.days or a.days == 1 else f"the last {a.days} days"
    h = "## " if a.md else ""
    print(f"{h}Done {label} ({start:%a %d %b}{'' if not a.days or a.days == 1 else ' to today'}): "
          f"{total} commit(s) in {len(found)} repo(s)" + (f"; the Pi's nursery bred {births}" if births is not None else ""))
    if a.days and a.days > 1:
        per = {}
        for c in found.values():
            for x in c:
                per[x["when"][:10]] = per.get(x["when"][:10], 0) + 1
        days = [(start + dt.timedelta(days=i)).strftime("%Y-%m-%d") for i in range(a.days)]
        peak = max(per.values(), default=1)
        strip = "".join(BARS[min(8, round(8 * per.get(d, 0) / peak))] if per.get(d) else "·" for d in days)
        print(f"\n{strip}   ({days[0][5:]} to {days[-1][5:]}, busiest {peak} commits)")
    for repo, cs in sorted(found.items(), key=lambda x: -len(x[1])):
        name = str(repo.relative_to(WORKSPACE))
        files = sum(x["files"] for x in cs)
        print(f"\n{'### ' if a.md else ''}{name}: {len(cs)} commit(s), {files} file(s) touched")
        counts = {}
        for x in cs:
            counts[x["subject"]] = counts.get(x["subject"], 0) + 1
        routine = {s_ for s_, n in counts.items() if n >= 4}       # automatic commits ("Log: record commit")
        real = [x for x in cs if x["subject"] not in routine]
        for x in real[:12]:
            when = x["when"][11:] if not a.days or a.days == 1 else x["when"][5:]
            print(f"- {when}  {short(x['subject'])}")
        if len(real) > 12:
            print(f"- ... and {len(real) - 12} more")
        for s_ in sorted(routine):
            print(f"- ({counts[s_]} x \"{short(s_, 50)}\")")
    if not found:
        print("\nNo commits yet. (Uncommitted work doesn't show here: see  repos)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
