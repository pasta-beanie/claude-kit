"""loud: measure a file's loudness and make a copy at the level a platform wants.

  loud FILE                        measure: integrated LUFS, true peak, loudness range
  loud FILE --for youtube          write FILE.youtube.<ext> at -14 LUFS, true peak under -1 dBTP
  loud FILE --lufs -18 --tp -1.5   any target
  loud --targets                   the platform presets

Two-pass ffmpeg loudnorm in linear mode: the whole file moves by one gain, so the dynamics and the
mix stay as they are. If the target would push the peaks over the ceiling, linear mode can't reach
it; loud says so and how far it got (lower the target or limit the master first). The original is
never changed. Video keeps its picture (copied, not re-encoded).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

TARGETS = {   # name: (integrated LUFS, true-peak ceiling dBTP), as the platforms publish them (2026)
    "youtube": (-14.0, -1.0), "spotify": (-14.0, -1.0), "instagram": (-14.0, -1.0), "tiktok": (-14.0, -1.0),
    "soundcloud": (-14.0, -1.0), "apple": (-16.0, -1.0), "podcast": (-16.0, -1.0), "bandcamp": (-14.0, -1.0),
    "broadcast": (-23.0, -1.0), "ambient": (-18.0, -1.0),
}
AUDIO_CODEC = {".wav": "pcm_s24le", ".aif": "pcm_s24be", ".aiff": "pcm_s24be", ".flac": "flac", ".mp3": "libmp3lame",
               ".m4a": "aac", ".mp4": "aac", ".mov": "aac", ".ogg": "libvorbis", ".opus": "libopus"}


def measure(path: Path, lufs: float = -14, tp: float = -1, lra: float = 20) -> dict:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path), "-vn", "-af",
                        f"loudnorm=I={lufs}:TP={tp}:LRA={lra}:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    if not m:
        raise SystemExit(f"loud: ffmpeg could not measure {path.name}: {r.stderr.strip()[-200:]}")
    return {k: float(v) if re.fullmatch(r"-?[\d.]+|-?inf", str(v)) else v for k, v in json.loads(m.group(0)).items()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="loud", description=__doc__.split("\n")[0])
    ap.add_argument("file", nargs="?")
    group = ap.add_mutually_exclusive_group()   # a preset and a number would fight: --for picks its own target
    group.add_argument("--for", dest="target", choices=sorted(TARGETS))
    group.add_argument("--lufs", type=float)
    ap.add_argument("--tp", type=float, default=None)
    ap.add_argument("--targets", action="store_true")
    a = ap.parse_args(argv)
    if a.targets or not a.file:
        for k, (i, t) in sorted(TARGETS.items(), key=lambda x: x[1]):
            print(f"  {k:<11} {i:g} LUFS, peaks under {t:g} dBTP")
        return 0
    p = Path(a.file).expanduser()
    if not p.exists():
        print(f"loud: no such file {p}")
        return 1
    M = measure(p)
    print(f"{p.name}: {M['input_i']:.1f} LUFS integrated, true peak {M['input_tp']:.1f} dBTP, "
          f"loudness range {M['input_lra']:.1f} LU")
    if not (a.target or a.lufs is not None):
        gaps = {k: i - M["input_i"] for k, (i, t) in TARGETS.items()}
        print("  vs youtube/spotify -14: {:+.1f} dB;  apple/podcast -16: {:+.1f} dB".format(gaps["youtube"], gaps["apple"]))
        return 0
    if not -99 <= M["input_i"] <= 0:
        why = "it is silent" if M["input_i"] < -99 else "it is over 0 LUFS, more than ffmpeg can normalise: turn it down first"
        print(f"loud: nothing written, {why}")
        return 1
    lufs, tp = TARGETS[a.target] if a.target else (a.lufs, -1.0)
    if a.tp is not None:
        tp = a.tp
    gain = lufs - M["input_i"]
    headroom = tp - (M["input_tp"] + gain)
    tag = a.target or f"{lufs:g}LUFS"
    out = p.with_name(f"{p.stem}.{tag}{p.suffix}")
    af = (f"loudnorm=I={lufs}:TP={tp}:LRA=50:measured_I={M['input_i']}:measured_TP={M['input_tp']}:"
          f"measured_LRA={M['input_lra']}:measured_thresh={M['input_thresh']}:offset={M['target_offset']}:linear=true")
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=sample_rate",
                            "-of", "csv=p=0", str(p)], capture_output=True, text=True).stdout.strip() or "48000"
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error", "-i", str(p), "-map", "0", "-c", "copy",
           "-af", af, "-ar", probe, "-c:a", AUDIO_CODEC.get(p.suffix.lower(), "pcm_s24le")]
    if p.suffix.lower() == ".mp3":
        cmd += ["-b:a", "320k"]
    elif p.suffix.lower() in (".m4a", ".mp4", ".mov"):
        cmd += ["-b:a", "256k"]
    r = subprocess.run(cmd + [str(out)], capture_output=True, text=True)
    if r.returncode:
        print(f"loud: ffmpeg failed: {r.stderr.strip()[-300:]}")
        return 1
    N = measure(out)
    print(f"-> {out.name}: {N['input_i']:.1f} LUFS, true peak {N['input_tp']:.1f} dBTP "
          f"(gain {gain:+.1f} dB, aimed at {lufs:g} LUFS / {tp:g} dBTP)")
    status = 0
    if headroom < -0.05:
        print(f"   Note: a plain gain change would have put the peaks {-headroom:.1f} dB over the ceiling, so ffmpeg "
              f"switched to dynamic mode: the level is reached, but the dynamics were squeezed. For an untouched mix, "
              f"limit the master first or choose a lower target.")
        status = 2
    if N["input_tp"] > tp + 0.05:
        print(f"   Note: the true peak ({N['input_tp']:.1f} dBTP) is over the {tp:g} ceiling; lossy encoding adds "
              f"overshoot. Try --tp {tp - 1:g}.")
        status = 2
    if abs(N["input_i"] - lufs) > 0.7:
        print(f"   Not reached: {N['input_i']:.1f} LUFS against {lufs:g}.")
        status = 2
    return status


if __name__ == "__main__":
    sys.exit(main())
