"""A few judgements on top of Ears' measurements, each 0-1 with one plain reason (s4, 5 Dec:
the ambient critic; s3's sound, novelty and structure are at git tag before-retire-chip).

    health      the s4 gate: peak, loudness, silence holes, rumble under 25 Hz, hiss over 10 kHz, frozen
    warmth      the brightness, the body carrying the energy, tone rather than noise
    swell       the loudness breathes (short-term range, the slow swell) without jumps
    drift       the timbre travels (brightness range, spectral change)
    space       wide above, mono-solid below 180 Hz
    calm        few note starts, no beat, soft peaks
    cohesion    it holds together (repetition)
    beat        how much of a steady beat (75-200/min) the notes mark, above chance: for ambient,
                unwanted pulsing (it also counts against calm)
    audibility  the share of bass and melody notes that can be heard (None without note events)
    ease        gentle on the ear: how little of the loudness sits at 2-5 kHz, where the ear is most
                sensitive (psycho.py; 6 Dec: matched 13 of Ben's 15 live reactions, the centroid did not)

Health and the six dimensions use fitness.py, a frozen copy of sonic-bin's s4 fitness helpers (9 Dec
2026). They are tuned for ambient soundscapes: read them as "how ambient-healthy", not "how good",
for anything else. Beat and audibility are reported only.
"""
from __future__ import annotations

import numpy as np

ORDER = ["health", "warmth", "swell", "drift", "space", "calm", "cohesion", "beat", "audibility", "ease"]
EASE = (0.05, 0.12)           # 2-5 kHz share of the loudness: 1 at 0.05 (Ben's liked moments), 0 at 0.17
WORDS = {"health": "signal health", "warmth": "warmth", "swell": "swell", "drift": "drift", "space": "space",
         "calm": "calm", "cohesion": "cohesion", "beat": "beat (unwanted pulsing)", "audibility": "lead parts audible",
         "ease": "ease (gentle on the ear)"}
BEAT_PERIODS = (0.3, 0.8)     # a beat every 0.3-0.8 s (75-200 per minute)
BEAT_WINDOW = 8.0             # judged in 8 s windows (half overlapping), so tempo changes are fair
BEAT_TOL = 0.02               # a beat counts as marked by a note within 20 ms of it
BEAT_MIN_ONSETS = 8
_P = np.geomspace(*BEAT_PERIODS, 160)


def _best_marked(t: np.ndarray, span: float) -> tuple[float, float]:
    """(share of beats with a note within BEAT_TOL, period) for the best steady beat over all
    periods and phases."""
    best, best_p = -1.0, None
    for P in _P:
        ph = np.arange(0.0, P, BEAT_TOL / 2)[:, None]
        s = ph + np.arange(0.0, span, P)[None, :]
        ok = s < span
        i = np.clip(np.searchsorted(t, s), 1, len(t) - 1)
        hit = (np.minimum(np.abs(t[i - 1] - s), np.abs(t[i] - s)) <= BEAT_TOL) & ok
        m = hit.sum(1) / ok.sum(1)
        k = int(np.argmax(m))
        if m[k] > best:
            best, best_p = float(m[k]), float(P)
    return best, best_p


def _marked(t: np.ndarray, span: float, rng) -> tuple[float, float]:
    """(share of beats marked, above chance; beat period) for the onsets of one window. Chance is
    the same search over the same number of onsets at random (the search itself finds a lucky
    beat in anything, so it has to be measured, not assumed)."""
    best, p = _best_marked(t, span)
    chance = float(np.mean([_best_marked(np.sort(rng.uniform(0, span, len(t))), span)[0] for _ in range(4)]))
    return max(0.0, (best - chance) / (1 - chance + 1e-9)), p


def beat_strength(onset_t, duration: float) -> tuple[float, float | None]:
    """(strength 0-1, beat period in s): how much of a steady beat the notes mark. A click on
    every beat, or a groove whose beats are mostly played, scores near 1; held tones, long
    silences and onsets at random score near 0. Judged in BEAT_WINDOW windows (a tempo change
    is fair), weighted by how many notes each holds."""
    t = np.sort(np.asarray(onset_t, float))
    t = t[(t >= 0) & (t < duration)]
    if len(t) < BEAT_MIN_ONSETS:
        return 0.0, None
    w = min(BEAT_WINDOW, duration)
    rng = np.random.default_rng(0)
    scores, pers, n = [], [], []
    for a in np.arange(0.0, max(duration - w, 0) + 1e-9, w / 2):
        tw = t[(t >= a) & (t < a + w)] - a
        if len(tw) < 2:
            scores.append(0.0), pers.append(np.nan), n.append(1)
            continue
        sc, p = _marked(tw, w, rng)
        scores.append(sc), pers.append(p), n.append(len(tw) + 1)
    return float(np.mean(scores)), float(np.nanmedian(pers)) if np.isfinite(pers).any() else None


def note_starts(events: list | None) -> list:
    """Start times of the notes the engine played (onset events)."""
    return [e["t"] for e in events or [] if e.get("kind") == "onset"]


def heard_notes(events: list | None, onsets: list) -> list:
    """Start times of the notes the engine played that the audio has an onset for (-5..+30 ms):
    the engine's exact times, but only for notes you could hear start."""
    t = np.sort(np.asarray(onsets, float))
    if not len(t):
        return []
    out = []
    for x in note_starts(events):
        i = np.searchsorted(t, x - 0.005)
        if i < len(t) and t[i] <= x + 0.03:
            out.append(x)
    return sorted(set(out))


def beat(F: dict, seconds: float, events: list | None = None) -> tuple[float, float | None, str]:
    """The beat from the notes played and heard when the engine's events are there (audio onsets
    alone drift with each sound's attack), else from the onsets heard."""
    on = [o["t"] for o in F.get("onsets", [])]
    t = heard_notes(events, on)
    if len(note_starts(events)) >= BEAT_MIN_ONSETS:
        return (*beat_strength(t, seconds), "notes heard")
    return (*beat_strength(on, seconds), "onsets heard")


def audibility(events: list, mix, sr: int, stems: dict | None = None) -> tuple[float | None, dict]:
    """Share of the checked bass and melody notes the audio supports (motifs.py verdicts)."""
    from . import motifs
    if not events or not any(e.get("kind") == "step" for e in events):
        return None, {"why": "no note and step events"}
    E = motifs.analyse(events, np.asarray(mix, float), sr, stems)
    v = [a["verdict"] for role in ("melody", "bass") for c in E["cells"].get(role, {}).values() for a in c["audio"]]
    chk = [x for x in v if x != "not checked"]
    if not chk:
        return None, {"why": "no bass or melody notes long enough to judge"}
    ok = sum(x == "supported" for x in chk)
    return ok / len(chk), {"checked": len(chk), "supported": ok, "by": "stems" if stems else "mix"}


def aspects(F: dict, seconds: float, events: list | None = None, mix=None, sr: int | None = None,
            stems: dict | None = None) -> dict:
    """{aspect: {"score": 0-1 or None, "why": text}} from an Ears analysis (in memory, or the
    features.json a session saved)."""
    from .fitness import dimensions, gate, metrics
    M = metrics(F, seconds)
    out = {}
    bad = gate(M)
    lufs = M["lufs"]
    out["health"] = {"score": 0.0 if bad else 1.0,
                     "why": "; ".join(bad) or f"{lufs:.1f} LUFS, peak {M['peak_db']:.1f} dBFS, {M['silence']:.0%} silence, "
                                             f"{M['sub25_share']:.1%} under 25 Hz, {M['air10k_share']:.1%} over 10 kHz: healthy"}
    D = dimensions(M)

    def f(v, fmt):
        return "?" if v is None else format(v, fmt)
    why = {
        "warmth": f"brightness {f(M['brightness_hz'], '.0f')} Hz, body {f(M['body'], '.0%')} of the energy, "
                  f"noisiness {f(M['noisiness'], '.3f')}",
        "swell": f"loudness range {f(M['lra_lu'], '.1f')} LU, slow swell {f(M['swell_lu'], '.1f')} LU, "
                 f"biggest jumps {f(M['max_jump_db'], '.1f')} dB",
        "drift": f"brightness moves over {f(M['motion_oct'], '.2f')} octaves, spectral change {f(M['spectral_change'], '.3f')}",
        "space": f"width {f(M['width'], '.2f')} above 120 Hz, "
                 + (f"low end correlation {M['low_correlation']:.2f}" if M["low_correlation"] is not None else "no bass to judge"),
        "calm": f"{f(M['onsets_per_s'], '.2f')} note starts a second, beat {f(M['beat'], '.2f')}, crest {f(M['crest_db'], '.1f')} dB",
        "cohesion": f"repetition {f(M['repetition'], '.2f')}",
    }
    for k, v in D.items():
        out[k] = {"score": v, "why": why[k]}
    b, per, src = beat(F, seconds, events)
    out["beat"] = {"score": b, "why": (f"pulsing heard: {b:.0%} of the beats marked by {src}, one every {1000 * per:.0f} ms "
                                       f"({60 / per:.0f}/min)" if per and b >= 0.3 else
                                       f"no unwanted pulsing (few beats marked by {src})" if per else "no pulsing: too few onsets for a beat")}
    if mix is not None and sr:
        a, ai = audibility(events or [], mix, sr, stems)
        out["audibility"] = {"score": a, "why": ai.get("why") or
                             f"{ai['supported']} of {ai['checked']} bass/melody notes heard ({ai['by']})"}
    ps = F.get("summary", {}).get("psycho") or {}
    if "high_loudness_share" in ps:
        h = ps["high_loudness_share"]
        out["ease"] = {"score": float(np.clip(1 - (h - EASE[0]) / EASE[1], 0, 1)),
                       "why": f"{h:.0%} of the loudness at 2-5 kHz, sharpness {ps['sharpness_median']:.2f} acum, "
                              f"strongest wobble {ps['fluctuation_rate_hz']:.1f}/s around {ps['fluctuation_band_hz']:.0f} Hz"}
    return {k: {"score": None if v["score"] is None else round(float(v["score"]), 3), "why": v["why"]}
            for k, v in out.items()}


def lines(A: dict) -> list[str]:
    """Markdown bullets, one per aspect."""
    out = [f"- {A['error']['why']}"] if "error" in A else []
    for k in ORDER:
        if k in A:
            s = A[k]["score"]
            out.append(f"- **{WORDS[k]}** {'n/a' if s is None else f'{s:.2f}'}: {A[k]['why']}"
                       + (" *(reported only, not in fitness)*" if k in ("beat", "audibility", "ease") else ""))
    return out


def deltas(A: dict, B: dict, thr: float = 0.1) -> list[str]:
    """Plain sentences for aspects that moved by at least `thr` from A to B."""
    out = []
    for k in ORDER:
        a, b = (A.get(k) or {}).get("score"), (B.get(k) or {}).get("score")
        if a is None or b is None or abs(b - a) < thr:
            continue
        out.append(f"- **{WORDS[k]}** {'up' if b > a else 'down'}: {a:.2f} -> {b:.2f} ({B[k]['why']})")
    return out
