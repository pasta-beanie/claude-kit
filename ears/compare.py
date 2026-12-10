"""Compare two Ears sessions: did a change do what it was meant to?

Writes ears/compare/<time>_<A>_vs_<B>/ with:
  compare.md     plain-language differences (biggest first) + a table of key numbers
  diff.json      every compared number, A, B, change
  compare_spectrograms.png, compare_features.png   side by side / overlaid
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np

from . import aspects
from .session import resolve
from .paths import EARS_DIR

COMPARE_DIR = EARS_DIR / "compare"

# (path in summary, label, unit, kind, threshold for "meaningful", words for up / down)
METRICS = [
    (("loudness", "lufs_integrated"), "loudness", "LUFS", "abs", 1.5, "louder", "quieter"),
    (("loudness", "crest_db"), "crest factor", "dB", "abs", 2.0, "spikier", "more sustained"),
    (("spectrum", "centroid_median_hz"), "brightness", "Hz", "rel", 0.12, "brighter", "darker"),
    (("spectrum", "rolloff_median_hz"), "rolloff", "Hz", "rel", 0.15, "more top end", "less top end"),
    (("spectrum", "flatness_median"), "noisiness", "", "abs", 0.03, "noisier", "more tonal"),
    (("spectrum", "flux_mean"), "spectral change", "", "rel", 0.2, "changes faster", "changes slower"),
    (("rhythm", "per_second"), "onset density", "/s", "rel", 0.15, "busier", "sparser"),
    (("rhythm", "regularity"), "regularity", "", "abs", 0.1, "more regular", "less regular"),
    (("rhythm", "ioi_cv"), "timing variation", "", "abs", 0.15, "more varied timing", "steadier timing"),
    (("stereo", "width"), "stereo width", "", "abs", 0.05, "wider", "narrower"),
    (("stereo", "correlation"), "L/R correlation", "", "abs", 0.15, "more mono-like", "less mono-like"),
    (("silence", "ratio"), "silence", "", "abs", 0.05, "more silence", "less silence"),
    (("structure", "repetition"), "repetition", "", "abs", 0.05, "more repetitive", "more varied"),
    (("loudness", "lra_lu"), "loudness range", "LU", "abs", 1.5, "breathes more", "steadier"),
    (("loudness", "swell_lu"), "slow swell", "LU", "abs", 1.5, "swells more", "swells less"),
    (("loudness", "max_jump_db"), "biggest level jumps", "dB", "abs", 3.0, "jumpier", "smoother"),
    (("spectrum", "timbral_motion_oct"), "timbral motion", "oct", "abs", 0.3, "travels further", "stays put more"),
    (("stereo", "low_correlation"), "low-end correlation", "", "abs", 0.15, "more mono-solid below 180 Hz",
     "looser below 180 Hz"),
    (("spectrum", "sub25_share"), "energy under 25 Hz", "", "abs", 0.005, "more rumble", "less rumble"),
    (("spectrum", "air10k_share"), "energy over 10 kHz", "", "abs", 0.01, "more air/hiss", "less air/hiss"),
]
BANDS = ("sub", "low", "mid", "high", "ultra")


def _get(d, path):
    for k in path:
        if d is None:
            return None
        d = d.get(k)
    return d


def diff(sa: dict, sb: dict) -> list[dict]:
    out = []
    for path, label, unit, kind, thr, up, down in METRICS:
        a, b = _get(sa, path), _get(sb, path)
        if a is None or b is None:
            continue
        ch = b - a
        size = abs(ch) / (abs(a) + 1e-9) if kind == "rel" else abs(ch)
        out.append({"metric": label, "unit": unit, "a": a, "b": b, "change": ch,
                    "relative": (ch / a) if a else None, "meaningful": bool(size >= thr),
                    "score": size / thr, "words": (up if ch > 0 else down)})
    for band in BANDS:
        a = _get(sa, ("spectrum", "bands_share", band))
        b = _get(sb, ("spectrum", "bands_share", band))
        if a is None or b is None:
            continue
        ch = b - a
        out.append({"metric": f"{band} band share", "unit": "", "a": a, "b": b, "change": ch, "relative": None,
                    "meaningful": abs(ch) >= 0.05, "score": abs(ch) / 0.05,
                    "words": f"more {band}" if ch > 0 else f"less {band}"})
    ka, kb = sa.get("onset_kinds", {}), sb.get("onset_kinds", {})
    for kind in sorted(set(ka) | set(kb)):
        a, b = ka.get(kind, 0), kb.get(kind, 0)
        da = a / max(sa["duration_s"], 1e-9)
        db_ = b / max(sb["duration_s"], 1e-9)
        if a or b:
            ch = db_ - da
            out.append({"metric": f"{kind} onsets per s", "unit": "/s", "a": da, "b": db_, "change": ch, "relative": None,
                        "meaningful": abs(ch) >= max(0.3, 0.2 * max(da, db_)), "score": abs(ch) / max(0.3, 0.2 * max(da, db_, 1e-9)),
                        "words": f"more {kind}" if ch > 0 else f"fewer {kind}"})
    out.sort(key=lambda d: -d["score"])
    return out


def _aspects(D: Path, f: dict) -> dict | None:
    """A session's aspects: as saved, or worked out from its features (older sessions)."""
    p = D / "aspects.json"
    if p.exists():
        return json.loads(p.read_text())
    try:
        return aspects.aspects(f, f["summary"]["duration_s"])
    except Exception:
        return None


def _fmt(v, unit):
    if v is None:
        return "-"
    if unit == "Hz":
        return f"{v / 1000:.2f} kHz" if abs(v) >= 1000 else f"{v:.0f} Hz"
    if abs(v) >= 100:
        return f"{v:.0f}{(' ' + unit) if unit else ''}"
    return f"{v:.3g}{(' ' + unit) if unit else ''}"


def compare(ref_a: str, ref_b: str, name: str | None = None) -> Path:
    A, B = resolve(ref_a), resolve(ref_b)
    fa = json.loads((A / "features.json").read_text())
    fb = json.loads((B / "features.json").read_text())
    rows = diff(fa["summary"], fb["summary"])
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = COMPARE_DIR / f"{stamp}_{name or (A.name.split('_', 2)[-1] + '_vs_' + B.name.split('_', 2)[-1])}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "diff.json").write_text(json.dumps({"a": str(A), "b": str(B), "rows": rows}, indent=1))
    big = [r for r in rows if r["meaningful"]]
    lines = [f"# Ears compare\n\n**A** = `{A.name}`  \n**B** = `{B.name}`\n\n## What changed (B compared with A)\n\n"]
    if big:
        for r in big[:10]:
            rel = f" ({100 * r['relative']:+.0f}%)" if r["relative"] is not None and r["unit"] in ("Hz", "/s") else ""
            lines.append(f"- B is **{r['words']}**: {r['metric']} {_fmt(r['a'], r['unit'])} -> {_fmt(r['b'], r['unit'])}{rel}\n")
    else:
        lines.append("- No meaningful difference in any measured property.\n")
    small = [r for r in rows if not r["meaningful"]]
    if small:
        lines.append("\nUnchanged (within normal variation): " + ", ".join(r["metric"] for r in small) + ".\n")
    aa, ab = _aspects(A, fa), _aspects(B, fb)
    if aa and ab:
        d = aspects.deltas(aa, ab)
        lines.append("\n## Aspects (0-1, B compared with A)\n\n" + ("\n".join(d) if d else
                     "- No aspect moved by 0.1 or more.") + "\n\n| aspect | A | B |\n|---|---|---|\n"
                     + "".join(f"| {aspects.WORDS[k]} | {_fmt(aa[k]['score'], '')} | {_fmt(ab[k]['score'], '')} |\n"
                               for k in aspects.ORDER if k in aa and k in ab))
    lines.append("\n## Key numbers\n\n| metric | A | B | change |\n|---|---|---|---|\n")
    for r in rows:
        lines.append(f"| {r['metric']} | {_fmt(r['a'], r['unit'])} | {_fmt(r['b'], r['unit'])} | "
                     f"{'+' if r['change'] > 0 else ''}{_fmt(r['change'], r['unit'])} |\n")
    imgs = images(A, B, fa, fb, out)
    lines.append("\n## Images\n\n" + "".join(f"- [{Path(p).stem}]({Path(p).name})\n" for p in imgs))
    lines.append("\n## Claude's judgement\n\n_(written after looking at the images)_\n")
    (out / "compare.md").write_text("".join(lines))
    return out


def images(A: Path, B: Path, fa: dict, fb: dict, out: Path) -> list[Path]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.image as mpimg
    import matplotlib.pyplot as plt
    from .plots import _style
    _style()
    paths = []
    # spectrograms stacked (only when both sessions drew one: a listen with --no-images has none)
    if (A / "spectrogram.png").exists() and (B / "spectrogram.png").exists():
        fig, axes = plt.subplots(2, 1, figsize=(14, 11))
        for ax, d, tag in ((axes[0], A, "A"), (axes[1], B, "B")):
            ax.imshow(mpimg.imread(d / "spectrogram.png"))
            ax.set_axis_off()
            ax.set_title(f"{tag}: {d.name}", loc="left")
        fig.tight_layout()
        p = out / "compare_spectrograms.png"
        fig.savefig(p, dpi=100)
        plt.close(fig)
        paths.append(p)
    # features overlaid (A grey, B white), on each one's own time axis
    keys = [("lufs_s", "loudness LUFS-S", None), ("centroid", "brightness Hz", "log"), ("density", "onsets / s", None),
            ("flatness", "noisiness", None), ("width", "stereo width", None), ("novelty", "novelty", None)]
    fig, axes = plt.subplots(len(keys), 1, figsize=(14, 12), sharex=True)
    for ax, (k, lab, scale) in zip(axes, keys):
        for f, col, tag in ((fa, "#888888", "A"), (fb, "#ffffff", "B")):
            sr_ = f["series"]
            y = np.array([np.nan if v is None else v for v in sr_[k]], float)
            ax.plot(sr_["t"], y, color=col, lw=0.9, label=tag)
        ax.set_ylabel(lab)
        if scale:
            ax.set_yscale(scale)
        ax.legend(loc="upper right", fontsize=7, frameon=False, ncol=2)
    axes[-1].set_xlabel("seconds from the start of each capture")
    axes[0].set_title("A (grey) vs B (white)", loc="left")
    fig.tight_layout()
    p = out / "compare_features.png"
    fig.savefig(p, dpi=100)
    plt.close(fig)
    paths.append(p)
    return paths
