"""wrapup: the end-of-session checklist. What did this session leave behind?

  wrapup             for the repo you're in: uncommitted and unpushed work, a guard check of
                     what would be pushed, servers and processes still running from the
                     workspace, Claude worktrees, disk, the kit's own Ears/Eyes files,
                     and a reminder to /save the session's lessons
  wrapup PATH        for another repo
  wrapup --sync      the same, then run `sync` (commits and pushes the whole workspace)

Reads only, unless --sync is given. Each line is a thing done (ok) or a thing to deal with (!!).
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import checkup, guard, repos
from .common import WORKSPACE, human, inside_workspace, run
from .space import du, free_gb

KIT = Path(__file__).resolve().parents[1]


def sync_command() -> list[str] | None:
    """The command that runs the kit's `sync` script. It is a shell script, so Windows can't start it
    directly (WinError 193, seen 13 Dec 2026): there it goes through Git's sh. None if no sh is found."""
    script = str(KIT / "bin" / "sync")
    if os.name != "nt":
        return [script]
    for sh in (shutil.which("sh"), r"C:\Program Files\Git\bin\sh.exe", r"C:\Program Files\Git\usr\bin\sh.exe"):
        if sh and os.path.exists(sh):  # not Path: with os.name faked to nt (tests) it builds a WindowsPath
            return [sh, script]
    return None


def brain_inbox() -> str:
    """How many captures wait unfiled, asked of the `brain` command. '' if it isn't installed or fails."""
    if not shutil.which("brain"):
        return ""
    out = run(["brain", "status", "--count"], timeout=5).strip()
    return out if out.isdigit() else ""


def off_github(repo: Path) -> int:
    """Commits on this branch that no remote branch has (the same range guard.unpushed uses)."""
    n = run(["git", "-C", str(repo), "rev-list", "--count", "HEAD", "--not", "--remotes"]).strip()
    return int(n) if n.isdigit() else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="wrapup", description=__doc__.split("\n")[0])
    ap.add_argument("path", nargs="?", default=".")
    # Opt-in, not the default: every subagent runs plain `wrapup`, read-only reviewers included,
    # and sync pushes public repos (a push to bnsh.io publishes the site).
    ap.add_argument("--sync", action="store_true", help="then run `sync`; for the main session's end, never a subagent")
    a = ap.parse_args(argv)
    L, todo = [], 0

    def line(ok: bool, text: str):
        nonlocal todo
        todo += not ok
        L.append(f"  {'ok' if ok else '!!'}  {text}")

    top = run(["git", "-C", a.path, "rev-parse", "--show-toplevel"]).strip()
    if top:
        repo = Path(top)
        s = repos.state(repo) if WORKSPACE in repo.parents or repo == WORKSPACE else None
        L.append(f"Repo: {repo.name} ({s['branch'] if s else '?'})")
        if s:
            line(not s["changed"], f"{s['changed']} uncommitted change(s)" if s["changed"] else "nothing uncommitted")
            line(not s["untracked"], f"{s['untracked']} untracked file(s): commit, ignore, or leave on purpose"
                 if s["untracked"] else "no untracked files")
            if s.get("ahead"):
                line(False, f"{s['ahead']} commit(s) not pushed")
            elif s["remote"]:
                if "ahead" in s:
                    line(True, "everything committed is pushed")
                elif any(i.endswith("has no upstream") for i in s["issues"]) and off_github(repo):
                    line(False, f"branch {s['branch']} has no upstream, so its commits are not on GitHub "
                                f"(git push -u origin {s['branch']})")
                else:
                    line(True, "no upstream to compare with")
            else:
                line(False, "no remote")
            for b, n in s["stranded"].items():
                line(False, f"branch {b} has {n} commit(s) not on GitHub (git push -u origin {b})")
        stop, look, what, vis, n = guard.check(repo, False)
        if n:
            line(not stop, f"guard: {len(stop)} thing(s) that must not be pushed" if stop else
                 f"guard: nothing secret or oversized in {n} outgoing file(s)" + (f" ({len(look)} to look at)" if look else ""))
    else:
        L.append(f"{a.path} is not a git repo")

    procs = checkup.processes()
    ws = checkup.workspace_procs(procs)
    listen = [r for r in checkup.listening({p["pid"]: p for p in procs}) if inside_workspace(r["cwd"])
              and r["command"] not in ("claude", "Claude")]
    L.append("\nStill running from the workspace")
    if not ws and not listen:
        line(True, "nothing")
    for r in listen:
        line(False, f"port {r['port']}: {r['command']} (pid {r['pid']}, up {r['running']}) in "
                    f"{Path(r['cwd']).relative_to(WORKSPACE)}: stop it if this session started it")
    shown = {r["pid"] for r in listen}
    for p in ws:
        if p["pid"] not in shown:
            line(False, f"pid {p['pid']} up {p['running']}: {p['args'][:90]}")

    wt = checkup.worktrees()
    if wt:
        old = [w for w in wt if w["age_days"] > 7]
        L.append("\nClaude worktrees")
        line(not old, f"{len(wt)} worktree(s)" + (f", {len(old)} untouched for over a week" if old else ""))

    L.append("\nMachine")
    f = free_gb()
    line(f >= 20, f"{f:.1f} GB free on the disk")
    var = KIT / "var"
    if var.exists():
        size = du(var)
        line(size < 2e9, f"the kit's Ears/Eyes/ding files take {human(size)}" + (" (ears prune)" if size >= 2e9 else ""))
    L.append("\nBefore you end")
    L.append("  ->  save this session's durable lessons, decisions and facts: /save, or brain capture -t lesson \"...\"")
    waiting = brain_inbox()
    if waiting and waiting != "0":
        L.append(f"      {waiting} capture(s) already wait in the brain inbox for the gardener")
    L.insert(0, (f"{todo} thing(s) to deal with.\n" if todo else "All tidy.\n"))
    print("\n".join(L), flush=True)
    if a.sync:
        print("\nSync", flush=True)
        cmd = sync_command()
        if cmd is None:
            print("  !!  can't run sync: no sh found (install Git for Windows, or run `sync` from Git Bash)", flush=True)
            return 1
        code = subprocess.call(cmd)  # sync's exit code: 1 when a repo failed, 3 when only warnings (not a failure)
        return 0 if code == 3 else code
    return 0


if __name__ == "__main__":
    sys.exit(main())
