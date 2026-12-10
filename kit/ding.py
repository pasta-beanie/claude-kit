"""ding: run a long command, then say how it went: a notification and a little synthesized chime.

  ding -- python render.py --long        run it; chime and notify when it ends (exit code passes through)
  ding                                   just chime (e.g. at the end of a chain: make && ding)
  ding --fail                            the failure sound
  ding --say -- ./build.sh               also speak the result out loud
  ding --quiet -- cmd                    notification only, no sound

The chimes are made here, once, with plain Python (no samples): success is a rising fifth and
octave of soft bell partials, failure a falling minor second through a low-pass. They live in
var/ding/. Long jobs (over 20 s) get the time in the notification.
"""
from __future__ import annotations

import argparse
import math
import os
import shlex
import struct
import subprocess
import sys
import time
import wave
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
DING_DIR = KIT / "var" / "ding"
SR = 44100


def bell(f: float, dur: float, amp: float) -> list[float]:
    """An inharmonic bell: partials at slightly stretched ratios, each decaying at its own rate."""
    parts = [(1.0, 1.0, 1.6), (2.01, 0.45, 2.6), (2.76, 0.25, 3.8), (4.07, 0.12, 5.5), (5.43, 0.06, 7.0)]
    n = int(dur * SR)
    out = [0.0] * n
    for ratio, a, decay in parts:
        w = 2 * math.pi * f * ratio / SR
        for i in range(n):
            t = i / SR
            out[i] += amp * a * math.exp(-decay * t) * math.sin(w * i) * min(1.0, t * 400)
    return out


def mix(layers: list[tuple[float, list[float]]], dur: float) -> list[float]:
    out = [0.0] * int(dur * SR)
    for start, x in layers:
        s = int(start * SR)
        for i, v in enumerate(x[: len(out) - s]):
            out[s + i] += v
    return out


def write(path: Path, x: list[float]) -> None:
    peak = max(1e-9, max(abs(v) for v in x))
    g = 0.5 / peak
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, v * g)) * 32767)) for v in x))


def chime(kind: str) -> Path:
    p = DING_DIR / f"{kind}.wav"
    if p.exists():
        return p
    if kind == "ok":                               # D5, A5, D6: a rising open fifth then the octave
        x = mix([(0.0, bell(587.33, 1.6, 0.8)), (0.11, bell(880.0, 1.5, 0.6)), (0.22, bell(1174.66, 1.4, 0.45))], 1.8)
    else:                                          # E4 falling to D#4, darker and lower
        a = bell(329.63, 1.2, 0.8)
        b = bell(311.13, 1.4, 0.8)
        x = mix([(0.0, a), (0.28, b)], 1.8)
        y, k = 0.0, 0.18                           # one-pole low-pass: duller
        for i, v in enumerate(x):
            y += k * (v - y)
            x[i] = y
    write(p, x)
    return p


def notify(title: str, text: str) -> None:
    def q(s):
        return s.replace("\\", "\\\\").replace('"', '\\"')
    subprocess.run(["osascript", "-e", f'display notification "{q(text)}" with title "{q(title)}"'],
                   capture_output=True)


def play(kind: str) -> None:
    subprocess.run(["afplay", str(chime(kind))], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def took(s: float) -> str:
    return f"{s:.0f} s" if s < 90 else f"{s / 60:.1f} min" if s < 5400 else f"{s / 3600:.1f} h"


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    cmd = []
    if "--" in argv:
        i = argv.index("--")
        argv, cmd = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(prog="ding", description=__doc__.split("\n")[0])
    ap.add_argument("--fail", action="store_true")
    ap.add_argument("--say", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--title", default=None)
    ap.add_argument("rest", nargs="*", help="the command (or put it after --)")
    a = ap.parse_args(argv)
    cmd = cmd or a.rest
    if not cmd:
        if not a.quiet:
            play("fail" if a.fail else "ok")
        return 1 if a.fail else 0
    t0 = time.time()
    try:
        code = subprocess.call(cmd)
    except FileNotFoundError:
        print(f"ding: no such command: {cmd[0]}")
        code = 127
    except KeyboardInterrupt:
        code = 130
    dt = time.time() - t0
    name = a.title or Path(cmd[0]).name + (" " + " ".join(cmd[1:3]) if len(cmd) > 1 else "")
    ok = code == 0
    text = ("finished" if ok else f"failed (exit {code})") + (f" after {took(dt)}" if dt > 20 else "")
    notify(name[:60], text)
    if not a.quiet:
        play("ok" if ok else "fail")
    if a.say:
        subprocess.run(["say", f"{Path(cmd[0]).name} {text}"])
    print(f"ding: {shlex.join(cmd)[:80]} {text}", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
