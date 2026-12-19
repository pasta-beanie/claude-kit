"""repos: every git repo in the workspace, and which ones need attention.

  repos              repos with uncommitted work, unpushed commits, no remote, or no commits yet
  repos --all        every repo, clean ones too
  repos --remote     also ask each remote whether it answers (network; slower)
  repos --json

Reads only: no fetch, no commit, no stash.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .common import SKIP_DIRS, WORKSPACE, inside_workspace, run


def _already_upstream(g: list[str], b: str) -> bool:
    """True only when every path branch b changes already reads the same on the remote default branch (a squash-merge).
    Any doubt, or any failing git call, is False, so the branch stays reported."""
    def git(*args):
        try:
            r = subprocess.run(g + list(args), capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return 1, ""
        return r.returncode, r.stdout
    default = next((ref for ref in ("origin/HEAD", "origin/main", "origin/master")
                    if git("rev-parse", "--verify", "-q", ref)[0] == 0), None)
    if not default:
        return False
    rc, base = git("merge-base", default, b)
    if rc or not base.strip():
        return False
    rc, names = git("diff", "--no-renames", "--name-only", "-z", base.strip(), b)
    if rc:
        return False
    paths = [p for p in names.split("\0") if p]
    if not paths:
        return True   # the branch changes nothing net
    rc, _ = git("--literal-pathspecs", "diff", "--quiet", default, b, "--", *paths)
    return rc == 0


def find_repos(root: Path = WORKSPACE) -> list[Path]:
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        p = Path(dirpath)
        if ".git" in dirnames or ".git" in filenames:
            out.append(p)
        # Claude worktrees (.claude/worktrees) belong to their repo; the .claude repo itself is listed (15 Dec 2026:
        # skipping all of .claude hid the orchestration repo from `repos` and `today`)
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not (d == "worktrees" and p.name == ".claude")]
    return sorted(out)


def state(repo: Path, remote: bool = False) -> dict:
    g = ["git", "-C", str(repo)]
    label = repo.relative_to(WORKSPACE) if inside_workspace(repo) else repo   # outside: the full path
    s = {"path": str(label), "issues": []}
    head = run(g + ["rev-parse", "--abbrev-ref", "HEAD"]).strip()
    s["branch"] = head or "(no commits)"
    if not run(g + ["rev-parse", "--verify", "-q", "HEAD"]).strip():
        s["issues"].append("no commits yet")
    porcelain = run(g + ["status", "--porcelain"]).splitlines()
    s["changed"] = sum(not l.startswith("??") for l in porcelain)
    s["untracked"] = sum(l.startswith("??") for l in porcelain)
    if s["changed"]:
        s["issues"].append(f"{s['changed']} changed")
    if s["untracked"]:
        s["issues"].append(f"{s['untracked']} untracked")
    url = run(g + ["remote", "get-url", "origin"]).strip()
    s["remote"] = url or None
    if not url:
        s["issues"].append("no remote")
    up = run(g + ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"]).strip()
    if up:
        lr = run(g + ["rev-list", "--left-right", "--count", f"{up}...HEAD"]).split()
        if len(lr) == 2:
            behind, ahead = int(lr[0]), int(lr[1])
            s["ahead"], s["behind"] = ahead, behind
            if ahead:
                s["issues"].append(f"{ahead} unpushed")
            if behind:
                s["issues"].append(f"{behind} behind (as of the last fetch)")
    elif url and head and head != "HEAD":
        s["issues"].append(f"branch {head} has no upstream")
    last = run(g + ["log", "-1", "--format=%ct"]).strip()
    s["last_commit_days"] = round((time.time() - int(last)) / 86400, 1) if last else None
    others = [b for b in run(g + ["branch", "--format=%(refname:short)"]).split() if b != head]
    s["other_branches"] = len(others)
    s["stranded"] = {}   # other local branches with commits that no remote has (local only, no network)
    for b in others:
        n = run(g + ["rev-list", "--count", b, "--not", "--remotes"]).strip()
        if n.isdigit() and int(n) and not _already_upstream(g, b):
            s["stranded"][b] = int(n)
            s["issues"].append(f"{b}: {n} commit(s) not on any remote")
    if remote and url:
        ok = run(["git", "ls-remote", "--exit-code", "-h", url], timeout=15) != ""
        s["remote_ok"] = ok
        if not ok:
            s["issues"].append("remote does not answer")
    return s


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="repos", description=__doc__.split("\n")[0])
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--remote", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    repos = find_repos()
    with ThreadPoolExecutor(8) as ex:
        S = list(ex.map(lambda r: state(r, a.remote), repos))
    if a.json:
        print(json.dumps(S, indent=1))
        return 0
    show = S if a.all else [s for s in S if s["issues"]]
    width = max((len(s["path"]) for s in show), default=10)
    for s in show:
        age = "" if s["last_commit_days"] is None else f"{s['last_commit_days']:>5.0f} d"
        print(f"{s['path']:<{width}}  {s['branch'][:18]:<18} {age:>7}  {', '.join(s['issues']) or 'clean'}")
    clean = len(S) - sum(bool(s["issues"]) for s in S)
    print(f"\n{len(S)} repos, {clean} clean" + ("" if a.remote else ". Add --remote to check the remotes answer."))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
