"""eyes: Claude's way of seeing a video or image file, the visual twin of ears.

  eyes FILE                  a video: contact sheet, brightness / motion / colour over time,
                             black and frozen stretches, a rough flash check; an image: size,
                             brightness, contrast and its main colours
  eyes FILE --frames 24      more frames on the contact sheet
  eyes FILE --start 10 --seconds 30
  eyes ls | eyes where

Writes var/eyes/<time>_<name>/ in the kit (or $EYES_DIR): summary.md, sheet.png, timeline.png
(video) or palette.png (image). Claude reads summary.md, then looks at the PNGs.

The flash check is rough, not a certified photosensitivity test: it counts pairs of opposing
brightness changes of at least 10% of full scale on a downscaled picture, and flags any second
with more than 3 (the WCAG / Harding threshold, simplified: it ignores area and red flashes).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
EYES_DIR = Path(os.environ.get("EYES_DIR") or KIT / "var" / "eyes")
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp", ".gif", ".heic"}
AW, AH, AFPS = 96, 54, 12         # analysis picture: small and fast
FLASH_STEP = 0.10                 # brightness change (0-1) that counts as half a flash
FLASH_LIMIT = 3                   # flashes per second


def probe(path: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"eyes: ffprobe could not read {path}: {r.stderr.strip()[:200]}")
    d = json.loads(r.stdout)
    v = next((s for s in d["streams"] if s.get("codec_type") == "video"), None)
    a = next((s for s in d["streams"] if s.get("codec_type") == "audio"), None)
    if v is None:
        raise SystemExit(f"eyes: {path.name} has no picture (for sound use: ears listen)")
    num, _, den = (v.get("avg_frame_rate") or "0/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0.0
    return {"width": v.get("width"), "height": v.get("height"), "codec": v.get("codec_name"), "fps": fps,
            "duration": float(d["format"].get("duration") or v.get("duration") or 0),
            "frames": int(v["nb_frames"]) if v.get("nb_frames", "").isdigit() else None,
            "pix_fmt": v.get("pix_fmt"), "audio": a.get("codec_name") if a else None,
            "size_mb": int(d["format"].get("size", 0)) / 1e6, "bitrate_kbps": int(d["format"].get("bit_rate", 0)) / 1000}


def frames(path: Path, w: int, h: int, fps: float | None, start: float, seconds: float | None, rgb=True):
    """Frames scaled to w x h as a numpy array (n, h, w, 3) uint8."""
    import numpy as np
    cmd = ["ffmpeg", "-v", "error", "-nostdin"]
    if start:
        cmd += ["-ss", str(start)]
    cmd += ["-i", str(path)]
    if seconds:
        cmd += ["-t", str(seconds)]
    vf = f"scale={w}:{h}:flags=area" + (f",fps={fps}" if fps else "")
    cmd += ["-an", "-vf", vf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode:
        raise SystemExit(f"eyes: ffmpeg could not decode {path.name}: {r.stderr.decode(errors='ignore')[:200]}")
    x = np.frombuffer(r.stdout, np.uint8)
    n = len(x) // (w * h * 3)
    return x[: n * w * h * 3].reshape(n, h, w, 3)


def luma(f):
    import numpy as np
    f = f.astype(np.float32) / 255
    return 0.2126 * f[..., 0] + 0.7152 * f[..., 1] + 0.0722 * f[..., 2]


def stretches(mask, dt: float, min_s: float) -> list[tuple[float, float]]:
    out, start = [], None
    for i, m in enumerate(list(mask) + [False]):
        if m and start is None:
            start = i
        elif not m and start is not None:
            if (i - start) * dt >= min_s:
                out.append((round(start * dt, 2), round(i * dt, 2)))
            start = None
    return out


def flashes(y_mean, fps: float) -> list[tuple[float, int]]:
    """Seconds with more than FLASH_LIMIT flashes: (second, count). Brightness is followed as a
    zigzag: each swing of at least FLASH_STEP against the last direction is a transition, and two
    transitions (up then down, or down then up) make one flash."""
    import numpy as np
    trans, ref, d = [], float(y_mean[0]) if len(y_mean) else 0.0, 0
    for i, v in enumerate(map(float, y_mean)):
        if d >= 0 and v > ref and d == 1:
            ref = v
        elif d <= 0 and v < ref and d == -1:
            ref = v
        elif v - ref >= FLASH_STEP and d != 1:
            trans.append(i / fps); d, ref = 1, v
        elif ref - v >= FLASH_STEP and d != -1:
            trans.append(i / fps); d, ref = -1, v
    tr = np.array(trans)
    out = []
    for sec in range(int(len(y_mean) / fps) + 1):
        n = int(np.sum((tr >= sec) & (tr < sec + 1))) // 2
        if n > FLASH_LIMIT:
            out.append((sec, n))
    return out


def cycle(y, fps: float) -> tuple[float, float] | None:
    """(period s, strength 0-1) of the strongest repeating brightness cycle between 0.25 s and a
    third of the clip, or None when nothing repeats clearly (autocorrelation peak under 0.5)."""
    import numpy as np
    y = np.asarray(y, float) - np.mean(y)
    n = len(y)
    if n < fps * 2 or not np.any(y):
        return None
    ac = np.correlate(y, y, "full")[n - 1:] / (np.arange(n, 0, -1) * np.var(y))
    lo, hi = int(0.25 * fps), int(n / 3)
    if hi <= lo + 2:
        return None
    seg = ac[lo:hi]
    peaks = [i for i in range(1, len(seg) - 1) if seg[i] >= seg[i - 1] and seg[i] > seg[i + 1]]
    if not peaks:
        return None
    k = max(peaks, key=lambda i: seg[i])
    return ((k + lo) / fps, float(seg[k])) if seg[k] >= 0.5 else None


def video(path: Path, out: Path, n_frames: int, start: float, seconds: float | None) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    P = probe(path)
    dur = (seconds or max(P["duration"] - start, 0)) or 1
    # contact sheet: n frames spread evenly, at a readable size
    cols = 6 if n_frames > 12 else 4
    rows = int(np.ceil(n_frames / cols))
    tw = 320
    th = int(round(tw * (P["height"] or 9) / (P["width"] or 16) / 2) * 2)
    F = frames(path, tw, th, n_frames / dur, start, seconds)[:n_frames]
    fig, axes = plt.subplots(rows, cols, figsize=(cols * 3.2, rows * 3.2 * th / tw + 0.4), facecolor="black")
    for k, ax in enumerate(np.ravel(axes)):
        ax.set_axis_off()
        if k < len(F):
            ax.imshow(F[k])
            ax.set_title(f"{start + (k + 0.5) * dur / n_frames:.1f} s", color="#aaa", fontsize=8, loc="left")
    fig.suptitle(f"{path.name}   {P['width']}x{P['height']}  {P['fps']:.2f} fps  {P['duration']:.1f} s",
                 color="white", fontsize=10, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(out / "sheet.png", dpi=90, facecolor="black")
    plt.close(fig)
    # timeline at AFPS on a small picture
    A = frames(path, AW, AH, AFPS, start, seconds)
    Y = luma(A)
    y_mean = Y.mean(axis=(1, 2))
    contrast = Y.std(axis=(1, 2))
    motion = np.r_[0, np.abs(np.diff(Y, axis=0)).mean(axis=(1, 2))]
    a = A.astype(np.float32)
    rg, yb = a[..., 0] - a[..., 1], 0.5 * (a[..., 0] + a[..., 1]) - a[..., 2]
    colour = (np.sqrt(rg.std(axis=(1, 2)) ** 2 + yb.std(axis=(1, 2)) ** 2)
              + 0.3 * np.sqrt(rg.mean(axis=(1, 2)) ** 2 + yb.mean(axis=(1, 2)) ** 2)) / 255   # Hasler-Susstrunk
    t = start + np.arange(len(y_mean)) / AFPS
    dt = 1 / AFPS
    black = stretches(y_mean < 0.03, dt, 0.25)
    frozen = stretches(np.r_[False, motion[1:] < 0.0015], dt, 1.0)
    cuts = [round(float(t[i]), 2) for i in np.where(motion > max(0.12, 6 * np.median(motion) + 1e-6))[0]]
    fl = flashes(y_mean, AFPS)
    pulse = cycle(y_mean, AFPS)
    fig, axs = plt.subplots(4, 1, figsize=(14, 8), sharex=True, facecolor="black")
    for ax, (v, lab, col) in zip(axs, [(y_mean, "brightness", "#ffd27a"), (contrast, "contrast", "#9ad"),
                                        (motion, "motion", "#f88"), (colour, "colourfulness", "#b8f")]):
        ax.set_facecolor("black")
        ax.plot(t, v, color=col, lw=1)
        ax.set_ylabel(lab, color="#ccc")
        ax.tick_params(colors="#888")
        for a0, a1 in black:
            ax.axvspan(a0 + start, a1 + start, color="#333")
        for c in cuts:
            ax.axvline(c, color="#555", lw=0.6)
        for s, _ in fl:
            ax.axvspan(start + s, start + s + 1, color="#f00", alpha=0.25)
    axs[-1].set_xlabel("seconds", color="#ccc")
    fig.tight_layout()
    fig.savefig(out / "timeline.png", dpi=90, facecolor="black")
    plt.close(fig)

    def span(lst):
        return ", ".join(f"{start + a:.1f}-{start + b:.1f} s" for a, b in lst[:8]) + (" ..." if len(lst) > 8 else "")
    calm = "still" if np.median(motion) < 0.005 else "gently moving" if np.median(motion) < 0.02 else "busy"
    tone = "dark" if np.median(y_mean) < 0.25 else "bright" if np.median(y_mean) > 0.6 else "mid-toned"
    col = "nearly monochrome" if np.median(colour) < 0.05 else "vivid" if np.median(colour) > 0.25 else "muted colour"
    L = [f"# Eyes: {path.name}\n",
         f"{P['width']}x{P['height']}, {P['fps']:.2f} fps, {P['duration']:.1f} s, {P['codec']} ({P['pix_fmt']}), "
         f"{P['size_mb']:.1f} MB at {P['bitrate_kbps']:.0f} kb/s, sound: {P['audio'] or 'none'}"
         + (f". Looked at {start:g} to {start + dur:.1f} s" if start or seconds else "") + ".\n",
         "## In one look\n",
         f"A {tone}, {col}, {calm} picture. Brightness {np.median(y_mean):.2f} (0-1, median; range "
         f"{np.percentile(y_mean, 5):.2f}-{np.percentile(y_mean, 95):.2f}), contrast {np.median(contrast):.2f}, "
         f"motion {np.median(motion):.4f} median and {np.percentile(motion, 95):.4f} at its busiest, "
         f"colourfulness {np.median(colour):.2f}.\n",
         (f"Brightness pulses every {pulse[0]:.2f} s ({60 / pulse[0]:.0f} per minute, strength {pulse[1]:.2f}).\n"
          if pulse else "No steady brightness pulse.\n"),
         "## Watch for\n",
         f"- **Cuts or jumps**: {len(cuts)}" + (f" at {', '.join(f'{c:g}' for c in cuts[:12])} s" if cuts else "") + "\n",
         f"- **Black**: {span(black) or 'none'}\n",
         f"- **Frozen (no motion for 1 s or more)**: {span(frozen) or 'none'}\n",
         f"- **Flashing (rough check, more than {FLASH_LIMIT} a second)**: "
         + (", ".join(f"{start + s:g} s ({n})" for s, n in fl[:10]) if fl else "none found") + "\n",
         "\n## Images\n\n- [sheet](sheet.png)\n- [timeline](timeline.png)\n",
         "\n## Claude's notes\n\n_(written after looking at the images)_\n"]
    return L


def image(path: Path, out: Path) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    P = probe(path)
    w, h = P["width"], P["height"]
    sw = 256
    sh = max(2, int(round(sw * h / w)))
    A = frames(path, sw, sh, None, 0, None)[0]
    Y = luma(A[None])[0]
    px = A.reshape(-1, 3).astype(np.float32)
    # main colours: a few rounds of k-means from a spread of starting points
    rng = np.random.default_rng(0)
    C = px[rng.choice(len(px), 6, replace=False)]
    for _ in range(12):
        lab = np.argmin(((px[:, None] - C[None]) ** 2).sum(-1), 1)
        C = np.array([px[lab == k].mean(0) if np.any(lab == k) else C[k] for k in range(len(C))])
    share = np.bincount(lab, minlength=len(C)) / len(lab)
    order = np.argsort(-share)
    fig, (a0, a1) = plt.subplots(1, 2, figsize=(12, 5), facecolor="black", gridspec_kw={"width_ratios": [3, 1]})
    a0.imshow(A)
    a0.set_axis_off()
    for i, k in enumerate(order):
        a1.barh(i, share[k], color=C[k] / 255)
        a1.text(share[k] + 0.01, i, "#%02x%02x%02x  %.0f%%" % (*C[k].astype(int), 100 * share[k]), color="#ccc", va="center")
    a1.set_xlim(0, 1)
    a1.invert_yaxis()
    a1.set_axis_off()
    fig.tight_layout()
    fig.savefig(out / "palette.png", dpi=90, facecolor="black")
    plt.close(fig)
    clip_lo, clip_hi = float((Y < 0.02).mean()), float((Y > 0.98).mean())
    return [f"# Eyes: {path.name}\n",
            f"{w}x{h}, {P['codec']}, {P['size_mb']:.2f} MB.\n",
            "## In one look\n",
            f"Brightness {np.median(Y):.2f} (0-1), contrast {Y.std():.2f}, {clip_lo:.0%} crushed to black, "
            f"{clip_hi:.0%} blown to white.\n",
            "Main colours: " + ", ".join("#%02x%02x%02x (%.0f%%)" % (*C[k].astype(int), 100 * share[k]) for k in order) + "\n",
            "\n## Images\n\n- [palette](palette.png)\n",
            "\n## Claude's notes\n\n_(written after looking at the images)_\n"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="eyes", description=__doc__.split("\n")[0])
    ap.add_argument("file", help="a video or image file, or: ls, where")
    ap.add_argument("--frames", type=int, default=12)
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--seconds", type=float)
    ap.add_argument("--name")
    a = ap.parse_args(argv)
    if a.file == "where":
        print(EYES_DIR)
        return 0
    if a.file == "ls":
        for d in sorted(EYES_DIR.glob("*")):
            print(d.name)
        return 0
    if not shutil.which("ffmpeg"):
        print("eyes: needs ffmpeg (brew install ffmpeg)")
        return 1
    p = Path(a.file).expanduser()
    if not p.exists():
        print(f"eyes: no such file {p}")
        return 1
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in (a.name or p.stem))[:60]
    out = EYES_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}_{safe}"
    out.mkdir(parents=True, exist_ok=True)
    is_image = p.suffix.lower() in IMAGE_EXT
    L = image(p, out) if is_image else video(p, out, max(2, a.frames), a.start, a.seconds)
    import re
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(L))
    text = re.sub(r"(\n- [^\n]*)\n\n(?=- )", r"\1\n", text)       # bullets stay together
    text = re.sub(r"(\n- [^\n]*)\n\n(?=- )", r"\1\n", text)
    (out / "summary.md").write_text(text)
    print(f"eyes: {p.name} -> {out}\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
