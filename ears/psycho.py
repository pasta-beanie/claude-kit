"""Loudness-weighted measures: how loud, how sharp and how wobbly a sound is *to the ear*.

Research note docs/ambient-styles.md (6 Dec 2026): the ear is most sensitive between 2 and 5 kHz, so a
steady tone there sounds far louder than its level says; sharpness (Zwicker, acum), fluctuation strength
(beating, worst at ~4 a second) and loudness together make up psychoacoustic annoyance. The spectral
centroid does not separate Ben's likes from his dislikes (live session, 5 Dec); these are meant to.

An approximation of Zwicker's model, written with numpy, not the standard implementation (ISO 532-1,
DIN 45692): critical bands on the Bark scale, Terhardt's threshold in quiet (which holds the 2-5 kHz dip),
specific loudness by Zwicker's power law, without masking spread between bands. Digital full scale is
taken as 100 dB SPL, so the numbers are relative: comparisons between captures are what they're for.

  loudness   sone (N), per 0.25 s, and N5 (the loudness exceeded 5 % of the time)
  sharpness  acum, the loudness-weighted mean height of the sound (1 acum: 1 kHz narrow noise at 60 dB)
  fluctuation  slow loudness wobble at 0.5-16 Hz (weighted to peak at 4 Hz), per critical band, summed:
               the beating of a loud tone counts most; reported with the band where it is strongest
  annoyance  Zwicker's psychoacoustic annoyance from N5, sharpness and fluctuation (roughness left out)
"""
from __future__ import annotations

import numpy as np

FULL_SCALE_DB = 100.0          # 0 dBFS taken as this many dB SPL
FRAME_S, HOP_S = 0.5, 0.25     # loudness and sharpness frames
ENV_HOP_S = 0.025              # the envelope used for fluctuation (40 a second: up to 20 Hz)
N_BARK = 24


def bark(f):
    f = np.asarray(f, float)
    return 13.0 * np.arctan(0.00076 * f) + 3.5 * np.arctan((f / 7500.0) ** 2)


def threshold_db(f):
    """Terhardt's threshold in quiet (dB SPL): high at the bottom, lowest near 3.3 kHz."""
    k = np.maximum(np.asarray(f, float), 20.0) / 1000.0
    return 3.64 * k ** -0.8 - 6.5 * np.exp(-0.6 * (k - 3.3) ** 2) + 1e-3 * k ** 4


def _bands(sr, n_fft):
    f = np.fft.rfftfreq(n_fft, 1.0 / sr)
    z = bark(f)
    idx = np.clip(np.floor(z).astype(int), 0, N_BARK - 1)
    centres = np.array([np.mean(f[idx == i]) if np.any(idx == i) else 0.0 for i in range(N_BARK)])
    return f, idx, centres


def specific_loudness(power_band_db, centres):
    """Zwicker's power law per band: sone per Bark (0 under the threshold in quiet)."""
    tq = threshold_db(np.maximum(centres, 20.0))
    e = 10.0 ** ((power_band_db - tq) / 10.0)
    n = 0.08 * (10.0 ** (tq / 10.0)) ** 0.23 * ((0.5 + 0.5 * e) ** 0.23 - 1.0)
    return np.maximum(n, 0.0)


def _frames_band_db(x, sr, frame_s, hop_s):
    n_fft = int(2 ** np.ceil(np.log2(frame_s * sr)))
    win = np.hanning(int(frame_s * sr))
    hop = int(hop_s * sr)
    f, idx, centres = _bands(sr, n_fft)
    rows, ts = [], []
    norm = np.sum(win ** 2) * n_fft / 2.0
    for start in range(0, max(1, len(x) - len(win) + 1), hop):
        seg = x[start:start + len(win)]
        if len(seg) < len(win):
            break
        p = np.abs(np.fft.rfft(seg * win, n_fft)) ** 2 / norm       # a full-scale sine -> ~0.5 per bin pair
        band = np.bincount(idx, weights=p, minlength=N_BARK)
        rows.append(10.0 * np.log10(np.maximum(band, 1e-20)) + FULL_SCALE_DB + 3.0)
        ts.append((start + len(win) / 2) / sr)
    return np.array(ts), np.array(rows), centres


def g_weight(z):
    z = np.asarray(z, float)
    return np.where(z <= 15.8, 1.0, 0.066 * np.exp(0.171 * z))


def fluct_weight(fm):
    """Fluctuation strength's dependence on the wobble rate: 1 at 4 Hz, falling either side."""
    fm = np.maximum(np.asarray(fm, float), 1e-6)
    return 1.0 / ((fm / 4.0) + (4.0 / fm)) * 2.0


def analyse(audio: np.ndarray, sr: int) -> dict:
    x = np.asarray(audio, float)
    if x.ndim == 2:
        from .features import mono_of
        x = mono_of(x) if x.shape[1] <= 2 else x.mean(axis=0)
    t, bdb, centres = _frames_band_db(x, sr, FRAME_S, HOP_S)
    if len(t) == 0:
        return {}
    zc = np.arange(N_BARK) + 0.5
    nsp = np.array([specific_loudness(r, centres) for r in bdb])          # frames x bands
    n = nsp.sum(axis=1)
    sharp = 0.11 * (nsp * g_weight(zc) * zc).sum(axis=1) / np.maximum(n, 1e-9)
    # fluctuation: each band's specific loudness at 40 frames a second, its wobble at 0.5-16 Hz
    te, edb, _ = _frames_band_db(x, sr, 0.05, ENV_HOP_S)
    env = np.array([specific_loudness(r, centres) for r in edb])          # frames x bands
    fl_band = np.zeros(N_BARK)
    fl_rate = np.zeros(N_BARK)
    if len(te) > 64:
        fm = np.fft.rfftfreq(len(te), ENV_HOP_S)
        keep = (fm >= 0.5) & (fm <= 16.0)
        w = fluct_weight(fm[keep])
        for b in range(N_BARK):
            e = env[:, b]
            mean = e.mean()
            if mean < 1e-4:
                continue
            spec = np.abs(np.fft.rfft(e - mean)) * 2.0 / len(e)            # wobble amplitude per rate
            depth = spec[keep] / mean                                    # relative to the band's loudness
            k = int(np.argmax(depth * w))
            fl_band[b] = float(np.sqrt(np.sum((depth * w) ** 2))) * mean    # loud bands count most
            fl_rate[b] = float(fm[keep][k])
    fluct = float(fl_band.sum())
    top = int(np.argmax(fl_band))
    n5 = float(np.percentile(n, 95))
    s_med = float(np.median(sharp[n > 0.05])) if np.any(n > 0.05) else 0.0
    ws = (s_med - 1.75) * 0.25 * np.log10(n5 + 10.0) if s_med > 1.75 else 0.0
    wf = 2.18 / max(n5, 1e-3) ** 0.4 * (0.4 * fluct)
    pa = n5 * (1.0 + np.sqrt(ws ** 2 + wf ** 2))
    return {
        "loudness_sone_median": round(float(np.median(n)), 3), "loudness_n5": round(n5, 3),
        "sharpness_median": round(s_med, 3), "sharpness_p90": round(float(np.percentile(sharp, 90)), 3),
        "fluctuation": round(fluct, 4), "fluctuation_band_hz": round(float(centres[top]), 1),
        "fluctuation_rate_hz": round(float(fl_rate[top]), 2),
        "annoyance": round(float(pa), 3),
        "high_loudness_share": round(float(nsp[:, (centres >= 2000) & (centres <= 5000)].sum() / max(nsp.sum(), 1e-9)), 4),
        "series": {"t": [round(float(v), 2) for v in t], "loudness": [round(float(v), 3) for v in n],
                   "sharpness": [round(float(v), 3) for v in sharp]},
    }
