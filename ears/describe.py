"""Turn features into plain sentences (the machine draft of summary.md)."""
from __future__ import annotations


def _hz(f):
    if f is None:
        return "?"
    return f"{f / 1000:.1f} kHz" if f >= 1000 else f"{f:.0f} Hz"


def _pct(x):
    return f"{100 * x:.0f}%"


def one_breath(F: dict) -> str:
    s = F["summary"]
    L = s["loudness"]
    sp = s["spectrum"]
    rh = s["rhythm"]
    lufs = L["lufs_integrated"]
    level = ("silent" if lufs is None else "very quiet" if lufs < -35 else "quiet" if lufs < -25
             else "moderate" if lufs < -16 else "loud")
    cen = sp["centroid_median_hz"] or 0
    bright = "dark" if cen < 500 else "warm" if cen < 2000 else "bright" if cen < 5000 else "very bright"
    flat = sp["flatness_median"] or 0
    tex = "pure-toned" if flat < 0.01 else "mixed tone and noise" if flat < 0.2 else "noisy"
    ps = rh["per_second"]
    dens = "sparse" if ps < 1 else "moderately busy" if ps < 4 else "busy" if ps < 10 else "dense"
    reg = rh.get("regularity", 0) or 0
    if rh["count"] < 6:
        reg = 0
    pul = "strongly periodic" if reg > 0.6 else "loosely periodic" if reg > 0.3 else "irregular"
    rep = s["structure"]["repetition"]
    form = ("" if rep is None else ", highly repetitive" if rep > 0.85 else ", repeating with variation" if rep > 0.6
            else ", constantly changing")
    sil = s["silence"]["ratio"]
    space = (" Mostly silence: sounds are separated by quiet." if sil > 0.6 else "")
    trains = s["onset_kinds"].get("train", 0)
    tr = f" Includes {trains} click train(s) fast enough to buzz." if trains else ""
    return f"A {level}, {bright}, {tex} texture: {dens} ({ps:.1f} onsets/s) and {pul}{form}.{space}{tr}"


def bullets(F: dict, cap) -> list[str]:
    s = F["summary"]
    out = []
    L = s["loudness"]
    out.append(f"**Loudness**: {L['lufs_integrated'] if L['lufs_integrated'] is None else round(L['lufs_integrated'], 1)} LUFS integrated "
               f"(short-term {L['lufs_s_range'][0]:.1f} to {L['lufs_s_range'][1]:.1f}), peak {L['peak_db']:.1f} dBFS, "
               f"crest {L['crest_db']:.1f} dB "
               f"({'very spiky' if L['crest_db'] > 18 else 'punchy' if L['crest_db'] > 10 else 'sustained/dense'}).")
    sw, lr, jp = L.get("swell_lu"), L.get("lra_lu"), L.get("max_jump_db")
    if lr is not None:
        out.append(f"**Swell**: the loudness ranges over {lr:.1f} LU moment to moment"
                   + (f" and swells slowly over {sw:.1f} LU" if sw is not None else "")
                   + (" (it barely breathes)" if lr < 2 else " (it breathes)" if lr <= 14 else " (very uneven)")
                   + ("" if jp is None else f"; the biggest level jumps are {jp:.1f} dB"
                      + (": a click, a gate or a jarring step" if jp > 12 else ", smooth" if jp <= 3 else "")) + ".")
    sp = s["spectrum"]
    bands = sp["bands_share"]
    top = max(bands, key=bands.get)
    out.append(f"**Spectrum**: brightness (median centroid) {_hz(sp['centroid_median_hz'])}, 85% rolloff {_hz(sp['rolloff_median_hz'])}, "
               f"flatness {'?' if sp['flatness_median'] is None else format(sp['flatness_median'], '.3f')}. Energy by band: "
               + ", ".join(f"{k} {_pct(v)}" for k, v in bands.items()) + f" (most in {top})."
               + (" Noticeable content above 14 kHz." if bands.get("ultra", 0) > 0.05 else ""))
    if sp.get("timbral_motion_oct") is not None:
        sub, air = sp.get("sub25_share") or 0, sp.get("air10k_share") or 0
        out.append(f"**Timbre over time**: the brightness moves over {sp['timbral_motion_oct']:.2f} octaves"
                   + (" (frozen)" if sp["timbral_motion_oct"] < 0.15 else "") + f"; {sub:.2%} of the energy under 25 Hz"
                   + (" (rumble!)" if sub > 0.015 else "") + f", {air:.2%} over 10 kHz" + (" (hiss!)" if air > 0.035 else "") + ".")
    rh = s["rhythm"]
    kinds = {k: v for k, v in s["onset_kinds"].items() if v}
    per = rh.get("periods") or []
    ptxt = (f"; strongest periodicity every {1000 * per[0]['lag_s']:.0f} ms ({per[0]['per_minute']:.0f}/min, "
            f"strength {per[0]['strength']:.2f})" if per and per[0]["strength"] > 0.2 else "; no clear periodicity")
    out.append(f"**Rhythm**: {rh['count']} onsets ({rh['per_second']:.2f}/s){ptxt}. Median gap "
               f"{rh.get('ioi_median_ms', 0):.0f} ms, gap variation (CV) {rh.get('ioi_cv', 0):.2f}. Onset kinds: "
               + (", ".join(f"{v} {k}" for k, v in kinds.items()) or "none") + ".")
    pt = s["pitch"]
    if pt["partials"]:
        parts = ", ".join(f"{_hz(g['hz'])}" + (f" x{g['count']}" if g["count"] > 1 else "") +
                          f" ({g['total_s']:.1f} s, {g['level_db']:.0f} dB)" for g in pt["partials"][:6])
        out.append(f"**Tones**: steady partials at {parts}.")
    for b in pt["beating"]:
        if b["rate"] and b["depth"] > 0.3:
            out.append(f"**Beating**: the content at {_hz(b['hz'])} pulses {b['rate']:.2f} times/s (depth {_pct(b['depth'])}).")
    st = s["stereo"]
    op = st["onset_pans"]
    wid = st["width"] or 0
    image = ("essentially mono" if wid < 0.03 else "narrow" if wid < 0.15 else "wide" if wid < 0.45 else "very wide / out of phase")
    sided = op["left"] + op["right"]
    if wid < 0.15 and sided > 0.3 * max(1, sided + op["centre"]):
        image += " in its sustained sound, but many onsets are panned hard to the sides"
    out.append(f"**Stereo**: {image} overall (width {wid:.2f}, correlation "
               f"{'n/a' if st['correlation'] is None else round(st['correlation'], 2)}, mean pan {st['pan'] or 0:+.2f}); "
               f"onsets left {op['left']} / centre {op['centre']} / right {op['right']}"
               + (f"; {len(st['flips'])} sudden stereo flips (at {', '.join(str(f) for f in st['flips'][:6])} s)" if st["flips"] else "")
               + ".")
    lc = st.get("low_correlation")
    if lc is not None:
        out.append(f"**Low end**: below 180 Hz the left and right correlate {lc:.2f} "
                   + ("(mono-solid)" if lc >= 0.8 else "(loose)" if lc >= 0.4 else "(out of phase: it will vanish in mono)" if lc < 0 else "(smeared)")
                   + f", while the sound above 120 Hz is {wid:.2f} wide.")
    si = s["silence"]
    cuts = si["cuts"]
    out.append(f"**Silence**: {_pct(si['ratio'])} of the time below -60 dBFS; "
               + (f"{len(cuts)} hard cut(s) to digital silence ({', '.join(f'{c['ms']:.0f} ms at {c['t']:.2f} s' for c in cuts[:5])})"
                  if cuts else "no cuts to digital silence")
               + (f"; {len(si['gaps'])} quiet gaps of 100 ms or more" if si["gaps"] else "") + ".")
    stc = s["structure"]
    lags = stc["repeat_lags"]
    out.append(f"**Structure**: repetition {stc['repetition'] if stc['repetition'] is None else round(stc['repetition'], 2)}"
               + (f"; repeats most strongly every {lags[0]['lag_s']} s" if lags else "")
               + (f"; big changes at {', '.join(str(b) for b in stc['boundaries'])} s" if stc["boundaries"] else "; no big changes")
               + ".")
    ce = s.get("cause_effect")
    if ce and ce["scheduled"]:
        quiet = [f"{k} ({v['heard']}/{v['scheduled']})" for k, v in ce["per_layer"].items()
                 if v["scheduled"] >= 4 and v["heard"] < 0.7 * v["scheduled"]]
        out.append(f"**Cause and effect**: {ce['scheduled']} sounds scheduled, {ce['heard_as_onsets']} heard as distinct onsets"
                   + (f"; mostly masked or merged: {', '.join(quiet)}" if quiet else "; every layer is audible as onsets")
                   + (f". Sections: {', '.join(f'{x['name']}@{x['t']}s' for x in ce['sections'])}" if ce["sections"] else "")
                   + ".")
    return out


def trend(F: dict) -> str | None:
    s = F["series"]
    import numpy as np
    n = len(s["t"])
    if n < 30:
        return None
    a, b = slice(0, n // 3), slice(2 * n // 3, n)
    parts = []
    for key, name, unit, thr in (("lufs_s", "loudness", " LU", 2.0), ("centroid", "brightness", " Hz", 300),
                                 ("density", "density", "/s", 1.0)):
        x0, x1 = np.nanmean(s[key][a]), np.nanmean(s[key][b])
        if np.isfinite(x0) and np.isfinite(x1) and abs(x1 - x0) > thr:
            parts.append(f"{name} {'rises' if x1 > x0 else 'falls'} ({x0:.0f} to {x1:.0f}{unit})")
    return ("Over the capture: " + ", ".join(parts) + ".") if parts else "Over the capture: no strong overall trend."


def for_radio(M: dict) -> str:
    """What a whole four sounds like, in a few plain words, for the public radio page (evo/radio.ears_for).
    M: the flat measures (evo/fitness.metrics) of the whole mix, so it names sounds, never parts: Ears
    can't tell which part made which sound. The cut-offs sit near the quartiles of 616 newborns' pre-listens
    (8 Dec 2026). "" if the measures are missing."""
    def num(k):
        v = M.get(k)
        return None if v is None else float(v)

    words = []
    b = num("brightness_hz")
    if b is not None:
        words.append("deep low rumble" if b < 180 else "dark, warm low end" if b < 350
                     else "warm, mid-toned" if b < 700 else "bright and airy")
    s = num("swell_lu")
    if s is not None:
        words.append("a steady level" if s < 1.5 else "slow swells" if s < 4 else "big slow swells")
    m = num("motion_oct")
    if m is not None:
        words.append("colour hardly changing" if m < 0.9 else "colour slowly shifting" if m < 1.7
                     else "restless colour")
    n = num("onsets_per_s")
    if n is not None and n >= 0.05:              # soft plucks under the wash often go unheard (8 Dec):
        words.append("sparse struck notes" if n < 0.3   # so no notes found says nothing, never "no notes"
                     else "scattered notes" if n < 1 else "busy notes")
    w = num("width")
    if w is not None and (w < 0.25 or w > 0.5):
        words.append("narrow" if w < 0.25 else "wide")
    return ", ".join(words)
