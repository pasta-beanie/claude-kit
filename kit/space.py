"""space: room on the disk, and what in the workspace could be regenerated if it ran short.

  space                    free space
  space --min 5            exit 1 with a plain sentence if under 5 GB free (use before a render:
                           space --min 5 && <render command>)
  space --hogs             the biggest regenerable folders in the workspace: virtualenvs,
                           node_modules, caches, Claude worktrees, Ears session audio
  space --hogs --top 30
  space --home             the biggest folders in your home folder and its Library (slow: a minute or two)

Reads only. It never deletes: what to remove stays Ben's call.
"""
from __future__ import annotations

import argparse
import os
import shutil
import time
from pathlib import Path

from .common import WORKSPACE, human, run

REGENERABLE = {".venv": "virtualenv", "venv": "virtualenv", "node_modules": "node packages",
               "__pycache__": "python cache", ".pytest_cache": "test cache", ".next": "build output",
               "dist": "build output", ".cache": "cache"}


def free_gb(path: Path = Path.home()) -> float:
    return shutil.disk_usage(path).free / 1e9


def du(path: Path) -> int:
    out = run(["du", "-sk", str(path)], timeout=120)
    try:
        return int(out.split()[0]) * 1024
    except (IndexError, ValueError):
        return 0


def hogs(root: Path = WORKSPACE) -> list[tuple[int, str, Path]]:
    found: list[tuple[str, Path]] = []
    for dirpath, dirnames, _ in os.walk(root):
        p = Path(dirpath)
        keep = []
        for d in dirnames:
            if d in REGENERABLE:
                found.append((REGENERABLE[d], p / d))
            elif d == ".git":
                continue
            else:
                keep.append(d)
        if p.name == ".claude" and "worktrees" in dirnames:
            found.append(("Claude worktrees", p / "worktrees"))
            keep = [d for d in keep if d != "worktrees"]
        dirnames[:] = keep
    kit_ears = Path(__file__).resolve().parents[1] / "var" / "ears"
    if kit_ears.exists():
        found.append(("Ears sessions (kit)", kit_ears))
    out = []
    for kind, path in found:
        if kind == "python cache" and len(found) > 200:
            continue                             # thousands of tiny caches: not where the space is
        out.append((du(path), kind, path))
    return sorted(out, reverse=True)


def du_children(path: Path) -> list[tuple[int, Path]]:
    """Sizes of a folder's direct children. Folders it may not read are skipped quietly."""
    import subprocess
    try:
        r = subprocess.run(["du", "-k", "-d", "1", str(path)], capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        return []
    out = []
    for line in r.stdout.splitlines():
        k, _, p = line.partition("\t")
        if p and Path(p) != path and k.isdigit():
            out.append((int(k) * 1024, Path(p)))
    return sorted(out, reverse=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="space", description=__doc__.split("\n")[0])
    ap.add_argument("--min", type=float, help="exit 1 if less than this many GB are free")
    ap.add_argument("--hogs", action="store_true")
    ap.add_argument("--home", action="store_true")
    ap.add_argument("--top", type=int, default=15)
    a = ap.parse_args(argv)
    f = free_gb()
    if a.min is not None and f < a.min:
        print(f"space: only {f:.1f} GB free, under the {a.min:g} GB this needs. See  space --hogs")
        return 1
    print(f"{f:.1f} GB free")
    if a.hogs:
        t = time.time()
        rows = hogs()
        total = sum(r[0] for r in rows)
        print(f"\nRegenerable in {WORKSPACE} ({human(total)} in all, the biggest {min(a.top, len(rows))}):")
        for size, kind, path in rows[: a.top]:
            print(f"  {human(size):>9}  {kind:<20} {path.relative_to(WORKSPACE) if WORKSPACE in path.parents else path}")
        print(f"\n({time.time() - t:.0f} s) Nothing was deleted.")
    if a.home:
        home = Path.home()
        for where in (home, home / "Library", home / "Library" / "Caches"):
            rows = du_children(where)
            print(f"\nBiggest in {where} (of {human(sum(r[0] for r in rows))} readable):")
            for size, path in rows[: min(a.top, 10)]:
                print(f"  {human(size):>9}  {path.name}")
        print("\nNothing was deleted.")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
