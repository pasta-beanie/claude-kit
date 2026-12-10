"""Build the LinkedIn carousel for claude-kit (10 Dec 2026): seven 1080 x 1350 slides and one PDF.

Every picture and number on the slides comes from the kit's real output that day: Ears sessions,
an Eyes look at a bnsh_av render, and lines copied from checkup, pi, guard and proof. Run with the
kit's venv from the kit folder:

    .venv/bin/python docs/posts/2026-12-10-linkedin-claude-kit/make_slides.py

It reads the session folders named below from var/ (git-ignored, so on another machine re-run the
listens first: see post.md).
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
KIT = HERE.parents[2]
sys.path.insert(0, str(KIT))
VAR = KIT / "var"
CURIOUS = VAR / "ears/sessions/20261210-201504_post-curious"
CHIME_OK = VAR / "ears/sessions/20261210-201508_post-chime-ok"
CHIME_FAIL = VAR / "ears/sessions/20261210-201510_post-chime-fail"
SPIRALS = Path.home() / "Documents/claude/channels/bnsh_av/sphere-states/3_spirals.mp4"

W, H = 1080, 1350
M = 84                                   # margin
BG = (8, 8, 10)
INK = (240, 236, 228)
DIM = (150, 146, 140)
FAINT = (70, 68, 66)
GOLD = (255, 210, 122)
ROSE = (255, 136, 136)
VIOLET = (187, 136, 255)
TEAL = (122, 214, 200)
N = 7

AV = "/System/Library/Fonts/Avenir Next.ttc"
MONO = "/System/Library/Fonts/SFNSMono.ttf"


def font(size, bold=False, mono=False):
    if mono:
        return ImageFont.truetype(MONO, size)
    return ImageFont.truetype(AV, size, index=0 if bold else 7)   # 0 Bold, 7 Regular in Avenir Next.ttc


def wrap(d: ImageDraw.ImageDraw, text: str, f, width: int) -> list[str]:
    out = []
    for para in text.split("\n"):
        line = ""
        for w in para.split(" "):
            t = (line + " " + w).strip()
            if d.textlength(t, font=f) <= width:
                line = t
            else:
                out.append(line)
                line = w
        out.append(line)
    return out


def text(d, xy, s, f, fill=INK, width=W - 2 * M, gap=1.25) -> int:
    """Draw wrapped text; return the y below it."""
    x, y = xy
    asc, desc = f.getmetrics()
    for line in wrap(d, s, f, width):
        d.text((x, y), line, font=f, fill=fill)
        y += int((asc + desc) * gap)
    return y


def slide(k: int, kicker: str, kicker_col=GOLD):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((M, M - 10), kicker.upper(), font=font(26, bold=True), fill=kicker_col)
    foot = font(24, mono=True)
    d.text((M, H - M + 14), "github.com/pasta-beanie/claude-kit", font=foot, fill=DIM)
    s = f"{k}/{N}"
    d.text((W - M - d.textlength(s, font=foot), H - M + 14), s, font=foot, fill=DIM)
    return im, d


def panel(im, d, box, title=None):
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, radius=18, fill=(18, 18, 22), outline=(44, 44, 50), width=2)
    if title:
        for i, c in enumerate([(255, 95, 87), (254, 188, 46), (40, 200, 64)]):
            d.ellipse((x0 + 24 + i * 28, y0 + 22, x0 + 40 + i * 28, y0 + 38), fill=c)
        d.text((x0 + 120, y0 + 16), title, font=font(22, mono=True), fill=DIM)


def term(d, x, y, lines, size=25, gap=1.42) -> int:
    f = font(size, mono=True)
    asc, desc = f.getmetrics()
    for s, col in lines:
        d.text((x, y), s, font=f, fill=col)
        y += int((asc + desc) * gap)
    return y


def chime_spec(wav: Path, w: int, h: int, notes: list[tuple[float, str]], lo=150.0, hi=2000.0,
               nper=8192, rng_db=70.0) -> Image.Image:
    """A clean log-frequency spectrogram (lo-hi Hz) of a chime, with its notes marked."""
    from matplotlib import colormaps
    from scipy import signal
    from scipy.io import wavfile
    sr, x = wavfile.read(wav)
    x = x.astype(np.float32) / (32768 if x.dtype.kind == "i" else 1)
    if x.ndim == 2:
        x = x.mean(axis=1)
    f, t, Z = signal.stft(x, sr, nperseg=nper, noverlap=nper - 256)
    S = 20 * np.log10(np.abs(Z) + 1e-9)
    fl = np.geomspace(lo, hi, h)
    img = np.array([np.interp(fl, f, S[:, j]) for j in range(S.shape[1])]).T[::-1]
    img = np.clip((img - (img.max() - rng_db)) / rng_db, 0, 1)
    rgb = (colormaps["magma"](img)[..., :3] * 255).astype(np.uint8)
    out = Image.fromarray(rgb).resize((w, h), Image.LANCZOS)
    dd = ImageDraw.Draw(out)
    for hz, lab in notes:
        yy = h - 1 - int(np.log(hz / lo) / np.log(hi / lo) * (h - 1))
        dd.text((w - 150, yy - 30), lab, font=font(22, mono=True), fill=INK)
    return out


def crop_spec(session: Path, frac=(0.0, 1.0), fmax_cut=0.0) -> Image.Image:
    """The spectrogram panel of an Ears image, without its axes."""
    sp = Image.open(session / "spectrogram.png").convert("RGB")
    x0, x1 = 66, 1519
    a, b = x0 + int((x1 - x0) * frac[0]), x0 + int((x1 - x0) * frac[1])
    return sp.crop((a, 156 + int(fmax_cut * 500), b, 659))


def frames(path: Path, times: list[float], size=470) -> list[Image.Image]:
    out = []
    for t in times:
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
                            "-vf", f"scale={size}:{size}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
        out.append(Image.frombytes("RGB", (size, size), r.stdout[: size * size * 3]))
    return out


def brightness(path: Path):
    from kit.eyes import AFPS, AH, AW, frames as eframes, luma
    A = eframes(path, AW, AH, AFPS, 0, None)
    return luma(A).mean(axis=(1, 2)), AFPS


def s1():
    im, d = slide(1, "claude-kit  ·  open on GitHub")
    y = text(d, (M, 190), "I gave my AI assistant senses.", font(92, bold=True), gap=1.08)
    y = text(d, (M, y + 34), "Fourteen small commands that let Claude hear, see and feel the Mac it works on, "
                             "so it can look after the machine while it works.", font(40), fill=DIM)
    sp = crop_spec(CURIOUS, (0.3, 1.0)).resize((W - 2 * M, 400), Image.LANCZOS)
    im.paste(sp, (M, y + 56))
    d.text((M, y + 56 + 400 + 16), "how Claude \"hears\" a Synestharium track", font=font(22, mono=True), fill=DIM)
    return im


def s2():
    im, d = slide(2, "Exteroception  ·  ears", GOLD)
    y = text(d, (M, 150), "It can't hear.\nSo it measures.", font(78, bold=True), gap=1.08)
    sp = crop_spec(CURIOUS).resize((W - 2 * M, 350), Image.LANCZOS)
    im.paste(sp, (M, y + 36))
    y += 36 + 350 + 40
    d.text((M, y), "ears, in its own words:", font=font(26, mono=True), fill=DIM)
    y = text(d, (M, y + 46), "“A moderate, warm, pure-toned texture: sparse and loosely periodic, constantly changing.”",
             font(38), gap=1.2)
    y = term(d, M, y + 30, [("-20.4 LUFS   brightness 543 Hz   6 steady partials", GOLD),
                            ("the tone at 660 Hz beats 2.0 times a second", GOLD)], size=27)
    text(d, (M, y + 26), "Any audio or video file. Loudness, spectrum, rhythm, stereo, structure. "
                         "Lifted out of my generative music system, sonic-bin.", font(30), fill=DIM)
    return im


def s3():
    im, d = slide(3, "Exteroception  ·  eyes", VIOLET)
    y = text(d, (M, 150), "It can't watch.\nSo it looks closely.", font(78, bold=True), gap=1.08)
    fr = frames(SPIRALS, [1.5, 4.25, 7.0], size=(W - 2 * M - 2 * 18) // 3)
    s = fr[0].size[0]
    for i, f in enumerate(fr):
        im.paste(f, (M + i * (s + 18), y + 40))
    y += 40 + s + 70
    d.text((M, y - 44), "brightness over 15 seconds", font=font(24, mono=True), fill=DIM)
    yb, fps = brightness(SPIRALS)
    x0, x1, h = M, W - M, 220
    t = np.linspace(x0, x1, len(yb))
    v = y + h - (yb - yb.min()) / (np.ptp(yb) + 1e-9) * h
    d.line(list(zip(t, v)), fill=VIOLET, width=4)
    for k in range(1, 4):                                   # the measured period, marked
        xx = x0 + (x1 - x0) * (k * 4.75) / (len(yb) / fps)
        d.line([(xx, y - 6), (xx, y + h + 6)], fill=FAINT, width=2)
    text(d, (M, y + h + 28), "“Brightness pulses every 4.75 s.”  eyes, on a 15-second render of mine",
         font(30), fill=DIM)
    return im


def s4():
    im, d = slide(4, "Interoception  ·  checkup  space  pi", TEAL)
    y = text(d, (M, 150), "A sense of its own body.", font(68, bold=True), gap=1.08)
    y = text(d, (M, y + 20), "Interoception is the brain's sense of the body from the inside. "
                             "These commands are the Mac's version, and the Raspberry Pi's.", font(34), fill=DIM)
    box = (M, y + 36, W - M, y + 36 + 600)
    panel(im, d, box, "zsh")
    yy = term(d, M + 34, box[1] + 76, [
        ("$ checkup", INK),
        ("Attention: disk is getting full (4 GB free)", ROSE),
        ("Disk     4 GB free of 245 GB (98% used)", DIM),
        ("", DIM),
        ("$ pi", INK),
        ("  ok sonic-nursery     active", TEAL),
        ("  ok public radio      200, 10 fours on air", TEAL),
        ("  sonic-bin on the Pi: 7 commits behind", ROSE),
        ("", DIM),
        ("  ... caches cleared, Pi updated, no restarts ...", FAINT),
        ("", DIM),
        ("Disk     10.5 GB free", TEAL),
        ("All well on the Pi.", TEAL),
    ], size=24, gap=1.32)
    return im


def s5():
    im, d = slide(5, "Inhibition  ·  guard  proof", ROSE)
    y = text(d, (M, 150), "And brakes.", font(78, bold=True), gap=1.08)
    y = text(d, (M, y + 20), "Several of my repos are public. guard runs before every push; proof checks every "
                             "post against my house rules. I planted problems to test both.", font(34), fill=DIM)
    box = (M, y + 40, W - M, y + 40 + 330)
    panel(im, d, box, "guard")
    term(d, M + 34, box[1] + 76, [
        ("STOP, don't push:", ROSE),
        ("  - .env: a secrets file by its name", INK),
        ("  - config.py:1: AWS access key AKIA…OP", INK),
        ("  - config.py:2: GitHub token ghp_…aa", INK),
        ("  - huge.bin: 12 MB, too big for git", INK),
    ], size=24, gap=1.42)
    box2 = (M, box[3] + 30, W - M, box[3] + 30 + 300)
    panel(im, d, box2, "proof draft.md")
    term(d, M + 34, box2[1] + 76, [
        ("Must fix:", ROSE),
        ("  - em dash: “never silent — even at rest”", INK),
        ("Worth a look:", GOLD),
        ("  - claim without a citation: “Studies show…”", INK),
        ("  - mixed spelling: colour and color", INK),
    ], size=24, gap=1.42)
    return im


def s6():
    im, d = slide(6, "ding", GOLD)
    y = text(d, (M, 150), "It made its own notification sound. Then it listened to it.", font(64, bold=True), gap=1.1)
    y = text(d, (M, y + 20), "When a long job ends, ding plays a chime synthesized in plain Python. "
                             "Claude can't hear it, so it checked the pitches with ears.", font(34), fill=DIM)
    for i, (sess, label, note, notes, rng) in enumerate([
            (CHIME_OK, "done", "bells rising: D, A, D (150 to 2000 Hz)",
             [(587.3, "D 587"), (880.0, "A 880"), (1174.7, "D 1175")], (150.0, 2000.0)),
            (CHIME_FAIL, "failed", "E falls to D sharp, 330 to 311 Hz (zoomed in)",
             [(329.6, "E 330"), (311.1, "D# 311")], (285.0, 355.0))]):
        sp = chime_spec(sess / "audio.wav", W - 2 * M, 250, notes, *rng,
                        **({"nper": 32768, "rng_db": 30.0} if i else {}))
        yy = y + 46 + i * 340
        im.paste(sp, (M, yy))
        d.text((M, yy + 262), label, font=font(30, bold=True), fill=GOLD if i == 0 else ROSE)
        d.text((M + 130, yy + 266), note, font=font(28), fill=DIM)
    return im


def s7():
    im, d = slide(7, "Used the same day", GOLD)
    y = text(d, (M, 150), "The same evening, other Claude sessions used it 62 times.", font(58, bold=True), gap=1.08)
    y = text(d, (M, y + 20), "41 looks and 21 listens, checking TouchDesigner renders before describing them to me.",
             font(34), fill=DIM)
    groups = [("Exteroception", "ears  eyes  osc", GOLD), ("Interoception", "checkup  space  pi  repos  today", TEAL),
              ("Inhibition", "guard  proof  wrapup", ROSE), ("Action", "ding  loud  offload", VIOLET)]
    yy = y + 56
    for name, cmds, col in groups:
        d.rounded_rectangle((M, yy, W - M, yy + 104), radius=16, fill=(18, 18, 22), outline=col, width=2)
        d.text((M + 30, yy + 14), name, font=font(26, bold=True), fill=col)
        d.text((M + 30, yy + 54), cmds, font=font(29, mono=True), fill=INK)
        yy += 120
    text(d, (M, yy + 16), "They read and report. Nothing deletes, stops or deploys on its own.", font(30), fill=DIM)
    return im


def main():
    out = []
    for k, fn in enumerate([s1, s2, s3, s4, s5, s6, s7], 1):
        im = fn()
        p = HERE / f"{k}-{fn.__name__}.png"
        im.save(p, optimize=True)
        out.append(im)
        print(p.name)
    out[0].save(HERE / "carousel.pdf", save_all=True, append_images=out[1:], resolution=144)
    print("carousel.pdf")


if __name__ == "__main__":
    main()
