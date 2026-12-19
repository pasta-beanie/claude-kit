"""Ears, portable: Claude's way of hearing any audio file on this Mac.

  ears listen FILE [--start 30] [--seconds 60] [--name label]   any audio or video file (ffmpeg decodes)
  ears compare A B                    A, B: session folders, 'latest', 'previous' or part of a name
  ears ls                             list sessions
  ears keep NAME                      keep this session's audio past the prune
  ears prune [--days 7]               drop session audio older than that (summaries and images stay)
  ears where                          print where sessions are stored

Copied from sonic-bin's Ears (sound/python-music/sonic_bin/ears, 9 Dec 2026). The measurements are
the same; live listening and engine renders stay in sonic-bin. Sessions go to the kit's var/ears
(or $EARS_DIR). A listen does not start under 3 GB free, and every listen ends with the prune.
"""
from __future__ import annotations

import argparse
import shutil
import sys

MIN_FREE_GB = 3.0
MAX_SECONDS = 600.0          # longer files are cut to this unless --seconds says otherwise


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ears", description="Measure and draw what an audio file sounds like.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    li = sub.add_parser("listen", help="analyse an audio or video file")
    li.add_argument("file")
    li.add_argument("--start", type=float, default=0.0, help="seconds into the file to start")
    li.add_argument("--seconds", type=float, help=f"how much to hear (default: all, at most {MAX_SECONDS:g} s)")
    li.add_argument("--name", help="label for the session folder")
    li.add_argument("--no-images", action="store_true")
    co = sub.add_parser("compare", help="compare two sessions")
    co.add_argument("a")
    co.add_argument("b")
    co.add_argument("--name")
    sub.add_parser("ls", help="list sessions")
    kp = sub.add_parser("keep", help="keep a session's audio however old")
    kp.add_argument("ref")
    pr = sub.add_parser("prune", help="drop the audio of old sessions (summaries and images stay)")
    pr.add_argument("--days", type=float, default=7.0)
    sub.add_parser("where", help="print the sessions folder")
    args = ap.parse_args(argv)

    from .paths import EARS_DIR
    if args.cmd == "listen":
        EARS_DIR.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(EARS_DIR).free / 1e9
        if free < MIN_FREE_GB:
            print(f"ears: not started, only {free:.1f} GB free (it wants {MIN_FREE_GB:g}). Try: ears prune --days 1")
            return 1
        from . import capture, session
        cap = capture.from_file(args.file, args.start, args.seconds or MAX_SECONDS)
        if cap.seconds < 0.5:
            print(f"ears: only {cap.seconds:.2f} s of audio in {args.file}; nothing to hear")
            return 1
        out = session.save(cap, args.name, images=not args.no_images)
        print(f"ears: {cap.label} ({cap.seconds:.1f} s) -> {out}")
        print((out / "summary.md").read_text())
        n, mb = session.prune()
        if n:
            print(f"ears: dropped the audio of {n} session(s) older than {session.KEEP_DAYS:g} days, {mb:.0f} MB freed")
        return 0
    if args.cmd == "compare":
        from .compare import compare
        out = compare(args.a, args.b, args.name)
        print(f"ears: comparison -> {out}")
        print((out / "compare.md").read_text())
        return 0
    if args.cmd == "keep":
        from .session import resolve
        d = resolve(args.ref)
        if not (d / "audio.wav").exists():
            print(f"ears: {d.name} has no audio left to keep (it was pruned)")
            return 1
        (d / "keep").write_text("kept\n")
        print(f"ears: {d.name} keeps its audio")
        return 0
    if args.cmd == "prune":
        from .session import prune
        n, mb = prune(args.days)
        print(f"ears: dropped the audio of {n} session(s) older than {args.days:g} days, {mb:.0f} MB freed")
        return 0
    if args.cmd == "ls":
        from .session import SESSIONS
        for d in sorted(SESSIONS.glob("*")):
            print(d.name + ("" if (d / "audio.wav").exists() else "   (audio pruned)"))
        return 0
    if args.cmd == "where":
        print(EARS_DIR)
        return 0


if __name__ == "__main__":
    sys.exit(main())
