"""Ears images: the pictures Claude looks at to 'hear' a capture."""
from __future__ import annotations

import math

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

BG, FG, DIM = "#000000", "#e8e8e8", "#666666"
LAYER_COLOURS = ["#ff5a5a", "#ffb347", "#ffe066", "#8ce99a", "#66d9e8", "#748ffc", "#da77f2", "#f783ac", "#ced4da"]


def _style():
    plt.rcParams.update({
        "figure.facecolor": BG, "axes.facecolor": BG, "savefig.facecolor": BG,
        "axes.edgecolor": DIM, "axes.labelcolor": FG, "text.color": FG,
        "xtick.color": DIM, "ytick.color": DIM, "font.family": "monospace", "font.size": 8,
        "axes.titlesize": 9, "axes.titlecolor": FG, "axes.grid": False, "lines.linewidth": 0.8,
    })


def _markers(ax, cap, F, ymin=0, ymax=1, text=True):
    """Shade silence cuts, draw piece/section changes."""
    for c in F["summary"]["silence"]["cuts"]:
        ax.axvspan(c["t"], c["t"] + c["ms"] / 1000, color="#1c3d5a", alpha=0.6, lw=0)
    for e in cap.events:
        if e["kind"] == "stepchange":
            ax.axvline(e["t"], color="#ff5a5a", lw=1.0, alpha=0.9)
        if e["kind"] in ("section", "piece"):
            ax.axvline(e["t"], color="#ffffff", lw=0.6, ls="--", alpha=0.6)
            if text:
                ax.text(e["t"], ymax, " " + e.get("name", ""), va="top", fontsize=7, color=FG, transform=ax.get_xaxis_transform())


def _layer_rows(cap):
    names = []
    for e in cap.events:
        if e["kind"] == "onset" and e["layer_name"] not in names:
            names.append(e["layer_name"])
    st = (cap.state_start or {}).get("piece") or {}
    order = [l for l in st.get("layers", []) if l in names] + [n for n in names if n not in st.get("layers", [])]
    return order


def spectrogram(cap, F, path):
    _style()
    S = F["logspec"]
    fr = F["logspec_freqs"]
    hop = F["logspec_hop_s"]
    dur = cap.seconds
    fig, (ax0, ax) = plt.subplots(2, 1, figsize=(14, 6.5), sharex=True, gridspec_kw={"height_ratios": [1, 5]})
    rows = _layer_rows(cap)
    for i, name in enumerate(rows):
        ts = [e["t"] for e in cap.events if e["kind"] == "onset" and e["layer_name"] == name]
        ax0.vlines(ts, i + 0.1, i + 0.9, color=LAYER_COLOURS[i % 9], lw=0.8)
    ax0.vlines([o["t"] for o in F["onsets"]], -1, -0.2, color=FG, lw=0.6)
    ax0.set_yticks([-0.6] + [i + 0.5 for i in range(len(rows))], ["heard"] + rows)
    ax0.set_ylim(-1.1, max(1, len(rows)))
    ax0.set_title(f"{cap.label}  ({cap.source})  scheduled events per layer / onsets heard", loc="left")
    Sdb = 10 * np.log10(np.maximum(S, 1e-14))
    vmax = np.percentile(Sdb, 99.7)
    ax.pcolormesh(np.arange(S.shape[1] + 1) * hop, np.r_[fr, fr[-1] * 1.02], Sdb, vmin=vmax - 90, vmax=vmax,
                  cmap="magma", shading="auto", rasterized=True)
    ax.set_yscale("log")
    ax.set_ylim(20, cap.sr / 2)
    ax.set_yticks([30, 60, 100, 250, 1000, 2000, 4000, 10000, 16000], ["30", "60", "100", "250", "1k", "2k", "4k", "10k", "16k"])
    ax.axhline(16000, color="#66d9e8", lw=0.5, ls=":")
    ax.axhline(30, color="#66d9e8", lw=0.5, ls=":")
    ax.set_ylabel("Hz")
    ax.set_xlabel("seconds")
    ax.set_xlim(0, dur)
    _markers(ax, cap, F)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def waveform(cap, F, path, zoom_s: float = 2.0):
    _style()
    x = cap.audio
    sr = cap.sr
    dur = cap.seconds
    fig, axes = plt.subplots(3, 1, figsize=(14, 7), gridspec_kw={"height_ratios": [2, 2, 1.3]})
    for ax, (t0, t1), title in ((axes[0], (0, dur), "waveform (L above, R below), onsets heard"),
                                (axes[1], (0, min(zoom_s, dur)), f"first {zoom_s:g} s in detail")):
        a, b = int(t0 * sr), int(t1 * sr)
        cols = 1400
        k = max(1, (b - a) // cols)
        for ch, off, col in ((0, 0.55, FG), (1, -0.55, "#9aa5b1")):
            seg = x[a:a + ((b - a) // k) * k, ch].reshape(-1, k)
            tt = t0 + (np.arange(seg.shape[0]) * k) / sr
            ax.fill_between(tt, off + seg.min(1) * 0.5, off + seg.max(1) * 0.5, color=col, lw=0, step="post")
        for o in F["onsets"]:
            if t0 <= o["t"] <= t1:
                col = {"click": "#ff5a5a", "noise": "#ffe066", "tone": "#66d9e8"}.get(o["kind"].split("+")[-1], FG)
                ax.axvline(o["t"], color=col, lw=0.5, alpha=0.8)
        ax.set_xlim(t0, t1)
        ax.set_ylim(-1.1, 1.1)
        ax.set_yticks([0.55, -0.55], ["L", "R"])
        ax.set_title(title + "   red=click  yellow=noise  cyan=tone", loc="left")
        _markers(ax, cap, F, text=False)
    s = F["series"]
    ax = axes[2]
    ax.plot(s["t"], s["rms_db"], color=FG, label="RMS dBFS")
    ax.plot(s["t"], s["peak_db"], color=DIM, label="peak dBFS")
    ax.plot(s["t"], s["lufs_s"], color="#ffb347", label="LUFS short-term")
    ax.axhline(-1, color="#ff5a5a", lw=0.5, ls=":")
    ax.set_ylim(-80, 3)
    ax.set_xlim(0, dur)
    ax.legend(loc="lower right", fontsize=7, frameon=False, ncol=3)
    ax.set_xlabel("seconds")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def features_plot(cap, F, path):
    _style()
    s = F["series"]
    t = s["t"]
    fig, axes = plt.subplots(6, 1, figsize=(14, 11), sharex=True)
    ax = axes[0]
    ax.plot(t, s["centroid"], color=FG, label="centroid")
    ax.plot(t, s["rolloff"], color=DIM, label="rolloff 85%")
    ax.set_yscale("log")
    ax.set_ylim(30, 24000)
    ax.set_ylabel("brightness Hz")
    ax.legend(loc="upper right", fontsize=7, frameon=False, ncol=2)
    ax = axes[1]
    ax.plot(t, s["flatness"], color="#ffe066", label="flatness (0 tone .. 1 noise)")
    ax.plot(t, np.clip(s["flux"], 0, 1), color="#ff5a5a", label="flux (change)")
    ax.set_ylim(0, 1)
    ax.legend(loc="upper right", fontsize=7, frameon=False, ncol=2)
    ax = axes[2]
    ax.plot(t, s["density"], color=FG)
    ax.set_ylabel("onsets / s")
    ax = axes[3]
    ax.plot(t, s["width"], color="#66d9e8", label="width")
    ax.plot(t, s["corr"], color=FG, label="L/R correlation")
    ax.plot(t, s["pan"], color="#ffb347", label="pan")
    ax.set_ylim(-1.05, 1.05)
    ax.legend(loc="upper right", fontsize=7, frameon=False, ncol=3)
    ax = axes[4]
    for i, name in enumerate(("sub", "low", "mid", "high", "ultra")):
        ax.plot(t, s["band_" + name], color=LAYER_COLOURS[i * 2 % 9], label=name)
    macro = np.asarray(F.get("macro_lu", []), float)
    if len(macro):                                  # the slow swell (s4): an 18 s moving average of the loudness
        k10 = int(round(F["summary"]["duration_s"] / 0.1))
        tm = (np.arange(len(macro)) + (k10 - len(macro) + 1) / 2) * 0.1
        sw = F["summary"]["loudness"].get("swell_lu")
        ax.plot(tm, macro, color="#ffffff", lw=2.2, alpha=0.85,
                label="slow loudness LU" + ("" if sw is None else f" (swell {sw:.1f} LU)"))
    ax.set_ylim(-120, 0)
    ax.set_ylabel("band dB")
    ax.legend(loc="upper right", fontsize=7, frameon=False, ncol=6)
    ax = axes[5]
    ax.plot(t, s["novelty"], color="#da77f2")
    for b in F["summary"]["structure"]["boundaries"]:
        ax.axvline(b, color="#da77f2", lw=0.6, ls=":")
    ax.set_ylabel("novelty")
    ax.set_xlabel("seconds")
    for a in axes:
        _markers(a, cap, F, text=(a is axes[0]))
        a.set_xlim(0, cap.seconds)
    axes[0].set_title(f"{cap.label}: features over time", loc="left")
    fig.tight_layout()
    fig.savefig(path, dpi=100)
    plt.close(fig)


def ssm_plot(cap, F, path):
    _style()
    st = F["structure_detail"]
    S = st["ssm"]
    fig, (ax, ax2) = plt.subplots(2, 1, figsize=(7, 8.5), gridspec_kw={"height_ratios": [5, 1]})
    if len(S):
        n = S.shape[0]
        ext = n * st["step_s"]
        ax.imshow(S, origin="lower", cmap="magma", extent=[0, ext, 0, ext], vmin=-0.2, vmax=1)
        ax.set_title("self-similarity (bright = sounds alike)", loc="left")
        ax.set_xlabel("seconds")
        ax.set_ylabel("seconds")
        lp = st.get("lag_profile", [])
        if lp:
            ax2.plot(np.arange(1, len(lp) + 1) * st["step_s"], lp, color=FG)
            for L in st["repeat_lags"]:
                ax2.axvline(L["lag_s"], color="#ffb347", lw=0.6, ls=":")
        ax2.set_xlabel("lag s (how far apart two moments are)")
        ax2.set_ylabel("similarity")
        ax2.set_title("repetition by lag (peaks = the sound repeats after this long)", loc="left")
    fig.tight_layout()
    fig.savefig(path, dpi=100)
    plt.close(fig)


def goniometer(cap, F, path):
    _style()
    x = cap.audio.astype(np.float64)
    k = max(1, len(x) // 200000)
    L, R = x[::k, 0], x[::k, 1]
    M, S = (L + R) / math.sqrt(2), (L - R) / math.sqrt(2)
    fig, (ax, ax2, ax3) = plt.subplots(1, 3, figsize=(14, 4.6), gridspec_kw={"width_ratios": [1.1, 1, 1]})
    lim = max(0.05, float(np.percentile(np.abs(np.r_[M, S]), 99.9)) * 1.1)
    ax.hist2d(S, M, bins=180, range=[[-lim, lim], [-lim, lim]], cmap="magma", norm=matplotlib.colors.LogNorm())
    ax.set_aspect("equal")
    ax.set_xlabel("side (L-R)")
    ax.set_ylabel("mid (L+R)")
    ax.set_title("goniometer (vertical = mono)", loc="left")
    st = F["summary"]["stereo"]
    lc = st.get("low_correlation")
    ax.text(0.02, 0.02, f"correlation {st['correlation'] if st['correlation'] is None else round(st['correlation'], 2)}\n"
                        f"width {st['width'] if st['width'] is None else round(st['width'], 2)}\n"
                        f"low end (<180 Hz) correlation {'n/a' if lc is None else round(lc, 2)}"
                        + ("" if lc is None else " solid" if lc >= 0.8 else " LOOSE" if lc >= 0.4
                           else " SMEARED" if lc >= 0 else " OUT OF PHASE"),
            transform=ax.transAxes, fontsize=8)
    pans = [o["pan"] for o in F["onsets"]]
    ax2.hist(pans, bins=21, range=(-1, 1), color=FG)
    ax2.set_title("pan of each onset", loc="left")
    ax2.set_xlabel("left  ← pan →  right")
    rd = F["rhythm_detail"]
    h = rd.get("ioi_hist")
    if h:
        e = np.array(h["edges_s"])
        ax3.bar(np.sqrt(e[1:] * e[:-1]), h["counts"], width=np.diff(e), color=FG, align="center")
        ax3.set_xscale("log")
        ax3.set_xlabel("time between onsets (s)")
        ax3.set_title("inter-onset intervals", loc="left")
        if rd.get("autocorr"):
            a3 = ax3.twinx()
            a3.plot(rd["autocorr"]["lag_s"], rd["autocorr"]["value"], color="#ffb347", lw=0.7)
            a3.set_ylim(-0.2, 1)
            a3.set_ylabel("periodicity (autocorr)", color="#ffb347")
    fig.tight_layout()
    fig.savefig(path, dpi=100)
    plt.close(fig)


def cyber_plot(cap, F, path):
    """The self-regulation loop: each regulated sensor against its target band, the
    effectors (0-1 of their range), tension, step changes (red) and disturbances."""
    _style()
    cy = cap.notes.get("cyber") or {}
    sens, eff = cy.get("sensor", {}), cy.get("effector", {})
    targets = ((cap.state_start or {}).get("cyber") or {}).get("targets", {})
    limits = ((cap.state_start or {}).get("cyber") or {}).get("effector_limits", {})
    regulated = [n for n in targets if n in sens]
    rows = len(regulated) + 2
    fig, axes = plt.subplots(rows, 1, figsize=(14, 1.6 * rows + 1), sharex=True)
    for ax, name in zip(axes, regulated):
        d = np.array(sens[name])
        ax.plot(d[:, 0], d[:, 1], color=FG)
        t, tol = targets[name]
        ax.axhspan(t - tol, t + tol, color="#2b8a3e", alpha=0.25, lw=0)
        ax.axhline(t, color="#8ce99a", lw=0.6, ls=":")
        ax.set_ylim(0, 1)
        ax.set_ylabel(name)
    ax = axes[-2]
    for i, (name, d) in enumerate(eff.items()):
        d = np.array(d)
        lo, hi = (limits.get(name) or [0, 1])[:2]
        ax.plot(d[:, 0], (d[:, 1] - lo) / max(1e-12, hi - lo), color=LAYER_COLOURS[i % 9], label=name, lw=0.8)
    ax.set_ylim(-0.02, 1.02)
    ax.set_ylabel("effectors")
    ax.legend(loc="upper right", fontsize=6, frameon=False, ncol=5)
    ax = axes[-1]
    if cy.get("tension"):
        d = np.array(cy["tension"])
        ax.plot(d[:, 0], d[:, 1], color="#ffb347")
    ax.set_ylim(0, 1)
    ax.set_ylabel("tension")
    ax.set_xlabel("seconds")
    for a in axes:
        _markers(a, cap, F, text=False)
        a.set_xlim(0, cap.seconds)
    axes[0].set_title(f"{cap.label}: self-regulation (green band = target, red lines = step changes)", loc="left")
    fig.tight_layout()
    fig.savefig(path, dpi=100)
    plt.close(fig)


def all_images(cap, F, outdir):
    paths = {}
    figs = [("spectrogram", spectrogram), ("waveform", waveform), ("features", features_plot),
            ("selfsimilarity", ssm_plot), ("stereo_rhythm", goniometer)]
    if cap.notes.get("cyber"):
        figs.append(("cyber", cyber_plot))
    for name, fn in figs:
        p = outdir / f"{name}.png"
        fn(cap, F, p)
        paths[name] = p
    return paths
