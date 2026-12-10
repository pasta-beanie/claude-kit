"""Frozen copy of sonic-bin's sonic_bin/evo/fitness.py (9 Dec 2026, without evaluate()).

Fitness s4 (5 Dec): how good an ambient soundscape sounds, measured by Ears on an offline
pre-listen in its own room. See docs/fitness.md. (s3, which judged chip organisms on homeostasis,
novelty, structure, recovery, form and sound, is at git tag before-retire-chip.)

The organism plays for PRELISTEN_S seconds with its room and echo (depth=True), and the first
SKIP_S are not judged (the room fills, the parts fade in). Then:

  gate      0 for anything unhealthy, with the reason in notes: non-finite output, the safety
            mute, a peak over -1 dBFS, loudness outside -42..-12 LUFS, silence over 35 % (75 % for
            accents alone), over 1.5 % of the energy under 25 Hz or 3.5 % over 10 kHz, or frozen
            (loudness range under 0.5 LU and brightness moving under 0.15 octave)
  warmth    0.25  the brightness in 150-900 Hz, the body (60 Hz-2 kHz) carrying the energy, not noise
  swell     0.25  loudness breathes: short-term range 4-14 LU, slow swell 3.5-15 LU, and no jumps
  drift     0.20  the timbre travels: brightness range 1.2-4 octaves, spectral change 0.04-0.14
  space     0.15  wide above (width 0.18-0.55), mono-solid below 180 Hz (correlation 0.8 or more)
  calm      0.10  few note starts (0.05-1.5 a second), no beat, soft peaks (crest 12-22 dB)
  cohesion  0.05  it holds together: repetition 0.65-0.92

Each is 0-1 from _band: 1 on a plateau, falling smoothly to 0 over a margin either side. The
plateaus come from the ambient reference tracks (sonic_bin/styles/profiles/ambient.json; the
"ref" in each comment is their median). total = gate x the weighted sum.

role ("drone", "pad", "texture", "accents") judges one component on its own (only its layers
sound) against that component's own targets, so the four don't all drift toward one mid-range pad.
"""
from __future__ import annotations

import math

import numpy as np

PRELISTEN_S = 70.0
SKIP_S = 3.0                    # not judged: the room filling and the parts fading in
SCORING_VERSION = "s4p"         # bump on any change to the rules; recorded with every pre-listen
                                # (s4p, 8 Dec: the same rules, the pad heard in the world: styles/ambient.py)
                                # (s4m, 6 Dec evening: the same rules, heard in the merged ambient world)
                                # (s4w, 6 Dec: s4's rules, the organism heard in its world: evo/audition.py)
WEIGHTS = {"warmth": 0.25, "swell": 0.25, "drift": 0.20, "space": 0.15, "calm": 0.10, "cohesion": 0.05}
ORDER = tuple(WEIGHTS)

# the gate
PEAK_MAX_DB = -1.0
LUFS_RANGE = (-42.0, -12.0)
SILENCE_MAX = 0.35
SUB25_MAX, AIR10K_MAX = 0.015, 0.035
FROZEN_LRA, FROZEN_MOTION = 0.5, 0.15

# measure -> (lo, hi, falloff below, falloff above, log2?): 1 inside [lo, hi], 0 a falloff away
BANDS = {
    "brightness_hz": (150.0, 900.0, 1.5, 1.5, True),          # ref 265 Hz (octaves of falloff)
    "body": (0.45, 0.90, 0.30, 0.10, False),                   # 60 Hz-2 kHz share
    "sub_share": (0.0, 0.55, 0.0, 0.25, False),                # under 60 Hz
    "high_share": (0.0, 0.30, 0.0, 0.25, False),               # 2-14 kHz
    "noisiness": (0.0, 0.15, 0.0, 0.25, False),                # flatness; 0 by 0.40
    "lra_lu": (4.0, 14.0, 3.5, 6.0, False),                    # ref 7.6 LU
    "swell_lu": (3.5, 15.0, 3.0, 8.0, False),
    "max_jump_db": (0.0, 3.0, 0.0, 9.0, False),                # smoothness: 0 by a 12 dB jump
    "motion_oct": (1.2, 4.0, 1.05, 2.5, False),                # ref 2.01; 0 at 0.15 and 6.5
    "spectral_change": (0.04, 0.14, 0.03, 0.10, False),        # ref 0.082
    "width": (0.18, 0.55, 0.13, 0.30, False),                  # ref 0.23; 0 at 0.05 and 0.85
    "low_correlation": (0.80, 1.0, 0.40, 0.0, False),          # 0 at 0.4
    "onsets_per_s": (0.05, 1.5, 1.0, 2.5, False),              # ref 0.61; 0 above 4; none is calm too
    "beat": (0.0, 0.12, 0.0, 0.23, False),                     # ref 0.024; 0 by 0.35
    "crest_db": (12.0, 22.0, 6.0, 6.0, False),                 # ref 17.3
    "repetition": (0.65, 0.92, 0.20, 0.05, False),             # ref 0.786; 0 at 0.45 and 0.97
}
# one component alone: its own targets (only the bands named change)
ROLE_BANDS = {
    "drone": {"brightness_hz": (40.0, 250.0, 1.0, 1.5, True), "width": (0.0, 0.20, 0.0, 0.25, False),
              "onsets_per_s": (0.0, 0.15, 0.0, 0.6, False), "motion_oct": (0.1, 1.5, 0.1, 2.0, False),
              "sub_share": (0.0, 0.75, 0.0, 0.2, False), "body": (0.2, 1.0, 0.2, 0.0, False),
              "lra_lu": (2.0, 12.0, 2.0, 6.0, False), "crest_db": (6.0, 18.0, 5.0, 6.0, False)},
    "pad": {"brightness_hz": (150.0, 2000.0, 1.0, 1.5, True), "width": (0.25, 0.60, 0.2, 0.3, False),
            "motion_oct": (1.0, 3.5, 0.9, 2.5, False), "crest_db": (12.0, 18.0, 5.0, 6.0, False)},
    "texture": {"brightness_hz": (400.0, 8000.0, 1.0, 1.0, True), "width": (0.30, 0.75, 0.2, 0.2, False),
                "spectral_change": (0.05, 0.16, 0.04, 0.10, False), "sub_share": (0.0, 0.05, 0.0, 0.15, False),
                "high_share": (0.0, 0.6, 0.0, 0.3, False), "body": (0.2, 0.9, 0.2, 0.1, False)},
    "accents": {"onsets_per_s": (0.08, 0.8, 0.08, 1.5, False), "beat": (0.0, 0.10, 0.0, 0.2, False),
                "crest_db": (14.0, 30.0, 6.0, 8.0, False), "lra_lu": (4.0, 25.0, 3.5, 8.0, False),
                "high_share": (0.0, 0.5, 0.0, 0.3, False)},
}
ROLE_SILENCE_MAX = {"accents": 0.75}


def _band(x, lo, hi, falloff, log: bool = False) -> float:
    """1 for x in [lo, hi], falling along a raised cosine to 0 at `falloff` beyond either edge
    (a pair: (below, above); in octaves if log). None (not measured) scores a neutral 0.5."""
    if x is None or not np.isfinite(x):
        return 0.5
    below, above = falloff if isinstance(falloff, (tuple, list)) else (falloff, falloff)
    if log:
        if x <= 0:
            return 0.0
        x, lo, hi = math.log2(x), math.log2(max(lo, 1e-9)), math.log2(hi)
    if x < lo:
        d = (lo - x) / below if below > 0 else math.inf
    elif x > hi:
        d = (x - hi) / above if above > 0 else math.inf
    else:
        return 1.0
    return 0.0 if d >= 1 else 0.5 + 0.5 * math.cos(math.pi * d)


def _b(M: dict, key: str, role: str | None = None, value=None) -> float:
    lo, hi, fb, fa, log = (ROLE_BANDS.get(role) or {}).get(key) or BANDS[key]
    return _band(M.get(key) if value is None else value, lo, hi, (fb, fa), log)


def metrics(F: dict, seconds: float | None = None) -> dict:
    """The flat measures s4 judges, from Ears' analysis (sonic_bin/ears/features.py)."""
    from .aspects import beat_strength
    S = F["summary"]
    sp, ld, st, bands = S["spectrum"], S["loudness"], S["stereo"], S["spectrum"]["bands_share"]
    dur = float(seconds or S["duration_s"])
    return {
        "peak_db": ld["peak_db"], "lufs": ld["lufs_integrated"], "crest_db": ld["crest_db"],
        "lra_lu": ld.get("lra_lu"), "swell_lu": ld.get("swell_lu"), "max_jump_db": ld.get("max_jump_db"),
        "brightness_hz": sp["centroid_median_hz"], "noisiness": sp["flatness_median"],
        "spectral_change": sp["flux_mean"], "motion_oct": sp.get("timbral_motion_oct"),
        "sub25_share": sp.get("sub25_share"), "air10k_share": sp.get("air10k_share"),
        "sub_share": bands["sub"], "body": bands["low"] + bands["mid"], "high_share": bands["high"],
        "width": st["width"], "low_correlation": st.get("low_correlation"),
        "onsets_per_s": S["rhythm"]["per_second"], "beat": beat_strength([o["t"] for o in F["onsets"]], dur)[0],
        "silence": S["silence"]["ratio"], "repetition": S["structure"]["repetition"],
    }


def gate(M: dict, role: str | None = None) -> list[str]:
    """Why it is unhealthy ([] = healthy). Non-finite output and the safety mute are checked on
    the render itself (evaluate)."""
    bad = []
    if M["peak_db"] is not None and M["peak_db"] > PEAK_MAX_DB:
        bad.append(f"peak {M['peak_db']:.1f} dBFS (over {PEAK_MAX_DB:g})")
    lufs = M["lufs"]
    if lufs is None or not LUFS_RANGE[0] <= lufs <= LUFS_RANGE[1]:
        bad.append(f"loudness out of range ({lufs if lufs is None else round(lufs, 1)} LUFS)")
    smax = ROLE_SILENCE_MAX.get(role, SILENCE_MAX)
    if (M["silence"] or 0) > smax:
        bad.append(f"silence holes ({M['silence']:.0%} of the time, over {smax:.0%})")
    if (M["sub25_share"] or 0) > SUB25_MAX:
        bad.append(f"rumble: {M['sub25_share']:.1%} of the energy under 25 Hz")
    if (M["air10k_share"] or 0) > AIR10K_MAX:
        bad.append(f"hiss: {M['air10k_share']:.1%} of the energy over 10 kHz")
    if (M["lra_lu"] or 0) < FROZEN_LRA and (M["motion_oct"] or 0) < FROZEN_MOTION:
        bad.append("frozen: neither the loudness nor the brightness moves")
    return bad


def dimensions(M: dict, role: str | None = None) -> dict:
    """The six dimensions, each 0-1."""
    warmth = (_b(M, "brightness_hz", role)
              + _b(M, "body", role) * _b(M, "sub_share", role) * _b(M, "high_share", role)
              + _b(M, "noisiness", role)) / 3
    slow = [_b(M, "lra_lu", role)] + ([_b(M, "swell_lu", role)] if M.get("swell_lu") is not None else [])
    swell = float(np.mean(slow)) * _b(M, "max_jump_db", role)
    drift = 0.6 * _b(M, "motion_oct", role) + 0.4 * _b(M, "spectral_change", role)
    lc = M.get("low_correlation")
    space = 0.5 * _b(M, "width", role) + 0.5 * (_b(M, "low_correlation", role) if lc is not None else 0.7)
    calm = (_b(M, "onsets_per_s", role) + _b(M, "beat", role) + _b(M, "crest_db", role)) / 3
    cohesion = _b(M, "repetition", role)
    return {k: round(float(v), 4) for k, v in zip(ORDER, (warmth, swell, drift, space, calm, cohesion))}


def descriptors(M: dict) -> dict:
    """Where it sits in sound space (population niches and sharing read these)."""
    return {"lufs": M["lufs"], "centroid": M["brightness_hz"], "brightness_hz": M["brightness_hz"],
            "flatness": M["noisiness"], "noisiness": M["noisiness"], "spectral_change": M["spectral_change"],
            "density": M["onsets_per_s"], "silence": M["silence"], "width": M["width"],
            "low_correlation": M["low_correlation"], "swell_lu": M["swell_lu"], "lra_lu": M["lra_lu"],
            "motion_oct": M["motion_oct"], "repetition": M["repetition"]}


def score(F: dict, seconds: float | None = None, role: str | None = None) -> dict:
    """Gate, dimensions and total from an Ears analysis (what evaluate and Ears' aspects share)."""
    M = metrics(F, seconds)
    bad = gate(M, role)
    comp = dimensions(M, role)
    g = 0.0 if bad else 1.0
    return {"gate": g, "notes": [f"unhealthy: {b}" for b in bad], "components": comp, "metrics": M,
            "descriptors": descriptors(M), "total": round(g * sum(WEIGHTS[k] * v for k, v in comp.items()), 4)}


