"""offload: copy a big folder to another drive and prove the copy is whole. It never deletes.

  offload --drives                     mounted drives, with free space
  offload SRC /Volumes/SSD/archive     copy SRC into that folder (rsync), then verify every file
                                       by size and a SHA-256 of each one, and write a manifest
  offload SRC DEST --quick             verify by size, plus hashes of 200 files spread across the tree
  offload --verify SRC DEST/SRCNAME    verify an existing copy again, without copying

After a clean verify it prints the command that would remove the original, for Ben to run (or
to tell Claude to run). It refuses to copy onto the same drive unless --same-drive, and when the
drive hasn't the room.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .common import human


def drives() -> list[dict]:
    out = []
    for p in [Path("/")] + sorted(Path("/Volumes").glob("*")):
        try:
            if p != Path("/") and (p.is_symlink() or not os.path.ismount(p)):
                continue
            u = shutil.disk_usage(p)
        except OSError:
            continue
        out.append({"path": str(p), "free": u.free, "total": u.total, "dev": os.stat(p).st_dev})
    return out


def tree(root: Path, unreadable: list[str] | None = None) -> dict[str, int]:
    """{relative path: size} for every regular file (symlinks are listed with size -1).
    A folder Python cannot list is added to unreadable, if given, instead of being skipped silently."""
    files = {}
    on_error = (lambda e: unreadable.append(str(e.filename))) if unreadable is not None else None
    for dirpath, dirnames, filenames in os.walk(root, onerror=on_error):
        for f in filenames:
            p = Path(dirpath) / f
            rel = str(p.relative_to(root))
            files[rel] = -1 if p.is_symlink() else p.stat().st_size
    return files


def links(root: Path) -> dict[str, str]:
    """{relative path: link target} for every symlink, folders too (os.walk lists a linked folder but never enters it)."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for n in dirnames + filenames:
            p = Path(dirpath) / n
            if p.is_symlink():
                out[str(p.relative_to(root))] = os.readlink(p)
    return out


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(src: Path, dst: Path, quick: bool) -> tuple[list[str], dict]:
    problems = []
    unread = []
    a, b = tree(src, unread), tree(dst)
    problems += [f"could not read folder, so its files were not checked: {f}" for f in unread]
    real, folder_links = os.path.realpath(src), []
    for rel, target in sorted(links(src).items()):
        where = os.path.realpath(os.path.join(src, os.path.dirname(rel), target))
        if os.path.isabs(target) and (where == real or where.startswith(real + os.sep)):
            problems.append(f"link points back into the source, so it breaks once the original is removed: {rel} -> {target}")
        if (src / rel).is_dir():
            folder_links.append(f"{rel} -> {target}")
    b.pop(".offload-manifest.json", None)
    missing = sorted(set(a) - set(b))
    extra = sorted(set(b) - set(a))
    wrong = sorted(f for f in set(a) & set(b) if a[f] != b[f])
    problems += [f"missing in the copy: {f}" for f in missing[:20]]
    problems += [f"size differs: {f} ({a[f]} vs {b[f]})" for f in wrong[:20]]
    regular = [f for f in a if a[f] >= 0 and f not in missing and f not in wrong]
    pick = regular if not quick or len(regular) <= 200 else random.Random(0).sample(regular, 200)
    hashes, t = {}, time.time()
    for i, f in enumerate(pick):
        ha, hb = sha(src / f), sha(dst / f)
        hashes[f] = ha
        if ha != hb:
            problems.append(f"content differs: {f}")
        if time.time() - t > 5 and i % 200 == 0:
            print(f"  verified {i}/{len(pick)} files...", file=sys.stderr)
    info = {"files": len(a), "bytes": sum(max(0, s) for s in a.values()), "hashed": len(pick),
            "missing": len(missing), "size_differs": len(wrong), "extra_in_copy": len(extra), "sha256": hashes,
            "folder_links": folder_links}
    return problems, info


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="offload", description=__doc__.split("\n")[0])
    ap.add_argument("src", nargs="?")
    ap.add_argument("dest", nargs="?")
    ap.add_argument("--drives", action="store_true")
    ap.add_argument("--verify", action="store_true", help="only verify: SRC against the copy DEST")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--same-drive", action="store_true")
    a = ap.parse_args(argv)
    if a.drives or not a.src:
        for d in drives():
            print(f"{d['path']:<30} {human(d['free']):>9} free of {human(d['total'])}")
        if not any(d["path"].startswith("/Volumes/") for d in drives()):
            print("\nNo external drive mounted yet.")
        return 0
    src = Path(a.src).expanduser().resolve()
    if not src.is_dir():
        print(f"offload: {src} is not a folder")
        return 1
    if not a.dest:
        print("offload: where to? give a folder on the other drive (offload --drives lists them)")
        return 1
    if a.verify:
        copy = Path(a.dest).expanduser().resolve()
    else:
        dest = Path(a.dest).expanduser().resolve()
        dest.mkdir(parents=True, exist_ok=True)
        copy = dest / src.name
        if os.stat(dest).st_dev == os.stat(src).st_dev and not a.same_drive:
            print(f"offload: {dest} is on the same drive as {src}: that frees nothing. (--same-drive to do it anyway)")
            return 1
        need = sum(max(0, s) for s in tree(src).values())
        free = shutil.disk_usage(dest).free
        if need > free * 0.95:
            print(f"offload: needs {human(need)}, only {human(free)} free on the destination")
            return 1
        print(f"offload: copying {human(need)} from {src} to {copy}", flush=True)
        t = time.time()
        r = subprocess.run(["rsync", "-a", "--partial", "--stats", f"{src}/", f"{copy}/"])
        if r.returncode:
            print(f"offload: rsync stopped with code {r.returncode}; nothing is removed. Run the same command again to resume.")
            return r.returncode
        print(f"offload: copied in {time.time() - t:.0f} s, now verifying")
    problems, info = verify(src, copy, a.quick)
    man = copy / ".offload-manifest.json" if copy.exists() else None
    if man:
        man.write_text(json.dumps({"source": str(src), "copy": str(copy), "when": time.strftime("%Y-%m-%d %H:%M"),
                                   **{k: v for k, v in info.items() if k != "folder_links"}}, indent=1))
    print(f"\n{info['files']} files, {human(info['bytes'])}; {info['hashed']} checked by SHA-256"
          + (f"; {info['extra_in_copy']} extra file(s) in the copy" if info["extra_in_copy"] else ""))
    for f in info["folder_links"]:
        print(f"  symlinked folder, copied as a link: {f}")
    if problems:
        print("NOT safe to remove the original:")
        print("\n".join(f"  - {p}" for p in problems[:40]))
        return 1
    print("The copy is whole." + (" (Quick check: sizes for all, hashes for a sample.)" if a.quick else ""))
    print(f"To free the space, the original can now go:\n  rm -rf {shlex.quote(str(src))}")
    print("(offload never runs that itself.)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
