"""Motifs: follow a musical idea through a changing mix (offline; nothing here feeds the Pi or
the live loop).

Two separate claims, never mixed:
  ENGINE  what the engine played, from its own events (note starts with layer and pitch, and
          the pulse's step events for the bar lines). Exact.
  AUDIO   whether the audio supports it, note by note:
            stem margin   (offline, when each layer was captured before the master) how far the
                          note's own layer stands above all the other layers, in the note's band
                          (unpitched hits: in the octave where they stand out most)
            mix salience  (any capture) how far the note's pitch stands out of the mix against
                          the frequencies around it

Each role's notes are cut on the bar lines into one-bar cells. A cell is compared with the
cells of the last WINDOW_BARS bars of the same role and labelled
  literal            same rhythm, same notes
  transposed         same rhythm and intervals, moved up or down
  changed ending     same rhythm, the opening the same, the end different
  same rhythm        same rhythm, other notes
  same notes         same notes, other rhythm
  varied             none of the above, but mostly the same (similarity >= VARIED_MIN): half how
                     many note places it shares, half how many notes it shares in place and in
                     pitch (relative to its first note, so a moved figure still counts). Notes
                     added, dropped or changed are counted. This is how organisms repeat: a
                     figure comes back with a note more or less, its pitches moved on
  new                none of these: a new motif (M1, M2 ... per role)
Unpitched roles (texture, drums) compare rhythm and sound kind only. Per bar it also notes
which roles play, drop out, come back or change sound, and whether the mix got brighter (a
change of timbre, reported as that and never as development).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

WINDOW_BARS = 8
ROLE_OF_PREFIX = (("pulse", "pulse"), ("bass", "bass"), ("harm", "harmony"), ("mel", "melody"), ("tex", "texture"))
LETTER = {"melody": "M", "bass": "B", "harmony": "H", "texture": "T", "pulse": "P"}
RANK = {"literal": 5, "transposed": 4, "changed ending": 3, "varied": 2.5, "same rhythm": 2, "same notes": 2, "new": 0}
VARIED_MIN = 0.5            # similarity that counts as a varied return (random bars score about 0.1-0.3)
VARIED_KEEP = 0.5           # ... and, pitched, at least this share of its notes kept in place and pitch:
                            # the same rhythm with mostly new pitches is a new tune (5 Dec: 8 of the
                            # group's 12 "varied" melody bars were just that, at 51 %)
# audio thresholds: starting guesses, to be calibrated against listening (docs in the report)
STEM_OK_DB, STEM_WEAK_DB = 0.0, -6.0
MIX_OK_DB, MIX_WEAK_DB = 0.0, -6.0
BRIGHTER_OCT = 0.5
MARGIN_CAP_DB = 60.0


def role_of(layer: str) -> str:
    for prefix, role in ROLE_OF_PREFIX:
        if layer.startswith(prefix):
            return role
    return layer


@dataclass
class Note:
    t: float
    dur: float
    layer: str
    role: str
    voice: str
    hz: float | None
    bar: int = -1
    step: float = -1.0

    @property
    def semis(self):
        return None if not self.hz else 12.0 * math.log2(self.hz / 440.0)


# --- ENGINE: what was played ---------------------------------------------------------------
def notes_from_events(events: list, sr: int) -> tuple[list[Note], dict]:
    """Notes (with bar and step from the pulse's step events) and the bar lines {bar: t}.
    Held tones are left out: the event log has their starts but not their ends."""
    freq = {}
    for e in events:
        if e["kind"] == "freq":
            freq[(e["sample"], e["layer"])] = e["hz"]
    grid = sorted((e["t"], e["bar"], e["step"]) for e in events if e["kind"] == "step")
    bars = {}
    for t, b, s in grid:
        if s == 0:
            bars.setdefault(b, t)
    gt = np.array([g[0] for g in grid]) if grid else np.zeros(0)
    step_s = float(np.median(np.diff(gt))) if len(gt) > 1 else 0.125
    notes = []
    for e in events:
        if e["kind"] != "onset" or e.get("voice") == "tone":
            continue
        hz = freq.get((e["sample"], e["layer"]))
        n = Note(e["t"], (e.get("length") or 0) / sr, e["layer_name"], role_of(e["layer_name"]), e.get("voice", ""), hz)
        if len(gt):
            j = int(np.searchsorted(gt, e["t"] + 0.25 * step_s)) - 1
            if j >= 0:
                n.bar = grid[j][1]
                n.step = grid[j][2] + round((e["t"] - grid[j][0]) / step_s * 4) / 4
        notes.append(n)
    return notes, bars


def _cell(notes):
    """(rhythm, pitches, kinds) of one bar of one role. Pitches in whole semitones, or None."""
    ns = sorted(notes, key=lambda n: (n.step, n.semis or 0))
    rhythm = tuple(n.step for n in ns)
    pitched = all(n.semis is not None for n in ns) and ns
    pitches = tuple(int(round(n.semis)) for n in ns) if pitched else None
    return rhythm, pitches, tuple(sorted({n.voice for n in ns}))


def relation(a, b) -> tuple[str, dict]:
    """How cell a relates to an earlier cell b."""
    ra, pa, ka = a
    rb, pb, kb = b
    if pa is None or pb is None:
        if ra == rb:
            return ("literal", {}) if ka == kb else ("same rhythm", {"sound": (kb, ka)})
        return "new", {}
    if ra == rb:
        if pa == pb:
            return "literal", {}
        ia = tuple(x - pa[0] for x in pa)
        ib = tuple(x - pb[0] for x in pb)
        if ia == ib:
            return "transposed", {"by": pa[0] - pb[0]}
        k = 0
        while k < len(ia) and ia[k] == ib[k]:
            k += 1
        if k >= max(2, (len(ia) + 1) // 2):
            return "changed ending", {"from_note": k, "was": [pb[i] - pb[i - 1] for i in range(k, len(pb))],
                                      "now": [pa[i] - pa[i - 1] for i in range(k, len(pa))]}
        return "same rhythm", {}
    if pa == pb:
        return "same notes", {}
    return "new", {}


def similarity(a, b) -> tuple[float, dict]:
    """How much cell a is cell b again, 0-1, and what changed. Pitched: half the share of note
    places (steps) they have in common, half the share of notes the same in place and in pitch
    relative to each cell's first note. Unpitched: the share of places, if the sound is the same."""
    ra, pa, ka = a
    rb, pb, kb = b
    sa, sb = set(ra), set(rb)
    jr = len(sa & sb) / len(sa | sb) if sa | sb else 0.0
    if pa is None or pb is None:
        if (pa is None) != (pb is None) or ka != kb:
            return 0.0, {}
        return jr, {"same": len(sa & sb), "added": len(sa - sb), "dropped": len(sb - sa), "changed": 0}
    ta = {(r, p - pa[0]) for r, p in zip(ra, pa)}
    tb = {(r, p - pb[0]) for r, p in zip(rb, pb)}
    jn = len(ta & tb) / len(ta | tb) if ta | tb else 0.0
    places = {r for r, _ in ta & tb}
    changed = len({r for r, _ in ta} & {r for r, _ in tb}) - len(places)
    return 0.5 * jr + 0.5 * jn, {"same": len(ta & tb), "added": len(sa - sb), "dropped": len(sb - sa),
                                 "changed": max(0, changed), "kept": len(ta & tb) / max(1, len(ta))}


def _interval_words(semis: int) -> str:
    names = {0: "repeats the note", 1: "a half step", 2: "a step", 3: "a minor third", 4: "a third", 5: "a fourth",
             6: "a tritone", 7: "a fifth", 8: "a minor sixth", 9: "a sixth", 10: "a minor seventh", 11: "a seventh",
             12: "an octave"}
    a = abs(semis)
    if a == 0:
        return names[0]
    word = names.get(a, f"{a} semitones")
    return ("up " if semis > 0 else "down ") + word


def engine_claims(notes: list[Note], bars: dict) -> dict:
    """Per role and bar: its cell's motif and relation; per bar: who plays, drops out, changes sound."""
    by = {}
    for n in notes:
        if n.bar >= 0:
            by.setdefault((n.role, n.bar), []).append(n)
    roles = sorted({r for r, _ in by}, key=lambda r: list(LETTER).index(r) if r in LETTER else 99)
    played = {b for _, b in by}
    all_bars = [b for b in (sorted(bars) if bars else sorted(played)) if played and min(played) <= b <= max(played)]
    cells, findings = {}, []
    for role in roles:
        firsts = {}                                   # motif id -> its first statement (bar, cell)
        count = 0
        for b in all_bars:
            if (role, b) not in by:
                continue
            c = _cell(by[(role, b)])
            best = ("new", {}, None, None)
            for pb in range(max(all_bars[0], b - WINDOW_BARS), b):
                if pb in cells.get(role, {}):
                    rel, info = relation(c, cells[role][pb]["cell"])
                    if RANK[rel] > RANK[best[0]]:
                        best = (rel, info, pb, cells[role][pb]["motif"])
            if best[0] == "new" or best[0] in ("same rhythm", "same notes") and c[1] is not None:
                for qb in range(max(all_bars[0], b - WINDOW_BARS), b):      # mostly the same as a recent bar?
                    if qb in cells.get(role, {}):
                        sim, sinfo = similarity(c, cells[role][qb]["cell"])
                        if (sim >= VARIED_MIN and sinfo.get("kept", 1.0) >= VARIED_KEEP
                                and (best[0] != "varied" or sim > best[1]["similarity"])):
                            best = ("varied", {**sinfo, "similarity": round(sim, 2)}, qb, cells[role][qb]["motif"])
            rel, info, pb, motif = best
            if rel == "new" or rel in ("same rhythm", "same notes") and c[1] is not None:
                count += 1
                motif = f"{LETTER.get(role, role[:1].upper())}{count}"
                firsts[motif] = (b, c)
                fam, finfo = "first statement", {}
            elif rel == "varied":
                fam, finfo = "varied", info
            else:
                fb, fc = firsts[motif]
                fam, finfo = relation(c, fc) if fb != b else ("first statement", {})
            cells.setdefault(role, {})[b] = {"cell": c, "motif": motif, "rel": rel, "info": info, "vs_bar": pb,
                                             "family": fam, "family_info": finfo, "notes": by[(role, b)]}
    # presence and sound per bar
    for role in roles:
        prev = None
        for b in all_bars:
            cur = cells.get(role, {}).get(b)
            if prev is not None:
                if cur is None and prev is not None:
                    findings.append({"bar": b, "role": role, "what": "drops out"})
                elif cur is not None and prev["cell"][2] != cur["cell"][2]:
                    findings.append({"bar": b, "role": role, "what": "changes sound",
                                     "from": list(prev["cell"][2]), "to": list(cur["cell"][2])})
            elif cur is not None and b != all_bars[0] and any(cells.get(role, {}).get(x) for x in all_bars if x < b):
                findings.append({"bar": b, "role": role, "what": "comes back"})
            prev = cur
    for f in findings:
        f["t"] = bars.get(f["bar"])
        f["others_playing"] = [r for r in roles if r != f["role"] and f["bar"] in cells.get(r, {})
                               and f["bar"] - 1 in cells.get(r, {})]
    return {"roles": roles, "bars": all_bars, "bar_t": bars, "cells": cells, "changes": findings}


# --- AUDIO: what the sound supports ----------------------------------------------------------
def _spectrum(x: np.ndarray, sr: int, t0: float, t1: float):
    a = max(0, int(round(t0 * sr)) - int(0.001 * sr))   # from 1 ms before: a one-sample click must not fall outside
    b = max(a + 64, int(round(t1 * sr)))
    seg = x[a:b]
    if seg.ndim == 2:
        seg = seg.mean(axis=1)
    if len(seg) < 64:
        return None, None
    w = np.hanning(len(seg))
    n = 1 << max(13, int(math.ceil(math.log2(len(seg)))))
    S = np.abs(np.fft.rfft(seg * w, n)) ** 2
    return S, np.fft.rfftfreq(n, 1 / sr)


def _band(S, f, lo, hi):
    m = (f >= lo) & (f < hi)
    return float(S[m].sum()) if m.any() else 0.0


def _window(n: Note):
    """Pitched notes: their first 30-300 ms. Unpitched hits (clicks, noise): their first 10-50 ms."""
    if n.hz:
        return n.t, n.t + min(max(n.dur, 0.03), 0.3)
    return n.t, n.t + min(max(n.dur, 0.01), 0.05)


def stem_margin(n: Note, stems: dict, sr: int) -> float | None:
    """dB the note's own layer stands above all other layers, in its band (fundamental and the
    next two harmonics, a quarter octave either side; broadband for unpitched notes)."""
    if not stems or n.layer not in stems:
        return None
    t0, t1 = _window(n)
    own, f = _spectrum(stems[n.layer], sr, t0, t1)
    rest = None
    for name, x in stems.items():
        if name != n.layer:
            S, _ = _spectrum(x, sr, t0, t1)
            if S is not None:
                rest = S if rest is None else rest + S
    a, b = max(0, int(round(t0 * sr)) - int(0.001 * sr)), int(round(t1 * sr))
    if own is None or float(np.abs(stems[n.layer][a:b]).max(initial=0.0)) < 1e-7:
        return None                                   # the layer's stem is silent here: nothing to judge by
    if n.hz:
        bands = [(n.hz * k * 2 ** -0.25, n.hz * k * 2 ** 0.25) for k in (1, 2, 3)]
        e_own = sum(_band(own, f, lo, hi) for lo, hi in bands)
        e_rest = sum(_band(rest, f, lo, hi) for lo, hi in bands) if rest is not None else 0.0
        return _db(e_own, e_rest)
    # unpitched: octave by octave, where the hit has at least a tenth of its energy; the best
    # of those (a click is heard up high, where a melody has nothing)
    best = None
    for k in range(5, 15):                           # octaves from 32 Hz to 16 kHz
        lo, hi = 2.0 ** k, 2.0 ** (k + 1)
        e = _band(own, f, lo, hi)
        if e >= 0.1 * float(own.sum()) or k == 13:
            d = _db(e, _band(rest, f, lo, hi) if rest is not None else 0.0)
            best = d if best is None else max(best, d)
    return best


def _db(own: float, rest: float) -> float:
    """own over rest in dB, held within +-MARGIN_CAP_DB (+cap: nothing else sounds there)."""
    if rest <= own * 10 ** (-MARGIN_CAP_DB / 10):
        return MARGIN_CAP_DB
    if own <= rest * 10 ** (-MARGIN_CAP_DB / 10):
        return -MARGIN_CAP_DB
    return 10 * math.log10(own / rest)


def erb(hz: float) -> float:
    """The ear's critical bandwidth around hz (Glasberg & Moore), in Hz."""
    return 24.7 * (4.37 * hz / 1000 + 1)


def mix_salience(n: Note, mix: np.ndarray, sr: int) -> float | None:
    """Tone-to-noise ratio in the ear's own band (dB): the energy at the note's pitch (a
    quarter semitone either side) against everything else inside one critical band (ERB)
    around it, scaled to the whole band. Pitched notes only. Masking needs the masker inside
    that band, so this is closer to hearing than comparing single frequency bins. None for a
    note too short for that: its pitch smears over the whole band (chip blips of ~20 ms)."""
    if not n.hz:
        return None
    t0, t1 = _window(n)
    S, f = _spectrum(mix, sr, t0, t1)
    if S is None:
        return None
    a, b = max(0, int(round(t0 * sr)) - int(0.001 * sr)), int(round(t1 * sr))
    if float(np.abs(mix[a:b]).max(initial=0.0)) < 1e-7:
        return -MARGIN_CAP_DB                        # digital silence under the note: nothing supports it
    w = max(erb(n.hz), n.hz * (2 ** (1 / 24) - 1) * 4)
    lobe = 2.0 / (t1 - t0)                       # a note this long smears over +-lobe Hz (Hann main lobe)
    if lobe >= w / 2:
        return None                              # too short to tell its pitch from what is around it
    half = max(n.hz * (2 ** (1 / 48) - 1), lobe)
    tone = (f >= n.hz - half) & (f < n.hz + half)
    band = (f >= n.hz - w / 2) & (f < n.hz + w / 2)
    rest = band & ~tone
    if not tone.any() or not rest.any():
        return None
    noise = float(S[rest].mean()) * int(band.sum())
    return 10 * math.log10((float(S[tone].sum()) + 1e-20) / (noise + 1e-20))


def verdict(stem_db, mix_db) -> str:
    """supported / weak / not supported, from the stem margin if there is one, else the mix."""
    if stem_db is not None:
        return "supported" if stem_db >= STEM_OK_DB else "weak" if stem_db >= STEM_WEAK_DB else "not supported"
    if mix_db is not None:
        return "supported" if mix_db >= MIX_OK_DB else "weak" if mix_db >= MIX_WEAK_DB else "not supported"
    return "not checked"


def brightness_by_bar(mix: np.ndarray, sr: int, bar_t: dict) -> dict:
    out = {}
    bs = sorted(bar_t)
    for i, b in enumerate(bs):
        t0 = bar_t[b]
        t1 = bar_t[bs[i + 1]] if i + 1 < len(bs) else t0 + (t0 - bar_t[bs[i - 1]] if i else 2.0)
        S, f = _spectrum(mix, sr, t0, min(t1, len(mix) / sr))
        if S is not None and S.sum() > 0:
            out[b] = float((S * f).sum() / S.sum())
    return out


def analyse(events: list, mix: np.ndarray, sr: int, stems: dict | None = None) -> dict:
    notes, bars = notes_from_events(events, sr)
    E = engine_claims(notes, bars)
    for role, cs in E["cells"].items():
        for b, c in cs.items():
            sup = []
            for n in sorted(c["notes"], key=lambda n: n.step):
                s_db, m_db = stem_margin(n, stems, sr), mix_salience(n, mix, sr)
                sup.append({"t": round(n.t, 3), "step": n.step, "hz": n.hz, "stem_db": s_db, "mix_db": m_db,
                            "verdict": verdict(s_db, m_db)})
            c["audio"] = sup
    for ch in E["changes"]:
        b, role = ch["bar"], ch["role"]
        layers = sorted({n.layer for cs in E["cells"].get(role, {}).values() for n in cs["notes"]})
        ch["audio"] = _presence(stems, mix, sr, layers, E["bar_t"], b)
    br = {b: v for b, v in brightness_by_bar(mix, sr, E["bar_t"]).items() if b in E["bars"]}
    E["brightness"] = br
    return E


def _presence(stems, mix, sr, layers, bar_t, b):
    """The role's level against the rest, the bar before and this bar (dB), from the stems."""
    if not stems or b not in bar_t or b - 1 not in bar_t:
        return {"checked": False}
    t_prev, t_cur = bar_t[b - 1], bar_t[b]
    t_next = t_cur + (t_cur - t_prev)

    def level(t0, t1):
        own = sum(float((stems[L][int(t0 * sr):int(t1 * sr)] ** 2).sum()) for L in layers if L in stems)
        rest = sum(float((x[int(t0 * sr):int(t1 * sr)] ** 2).sum()) for name, x in stems.items() if name not in layers)
        return None if own == 0 and rest == 0 else _db(own, rest)   # silence: no level to compare
    before, after = level(t_prev, t_cur), level(t_cur, t_next)
    if before is None or after is None:
        return {"checked": False, "silent": True}
    return {"checked": True, "before_db": round(before, 1), "after_db": round(after, 1)}


# --- the report --------------------------------------------------------------------------
def _clock(t):
    return f"{int(t // 60)}:{t % 60:04.1f}" if t is not None else "?"


def report(E: dict, title: str = "") -> str:
    L = [f"# Motifs{': ' + title if title else ''}\n\n",
         "Two claims per line. **Engine** is what the engine played (its own events: exact). "
         "**Audio** is whether the sound supports it, note by note: the note's layer against all the "
         f"others in its band (stem margin; supported at {STEM_OK_DB:+.0f} dB or more, weak down to "
         f"{STEM_WEAK_DB:+.0f} dB) or, without stems, its pitch against the frequencies around it in the mix "
         f"(supported at {MIX_OK_DB:+.0f} dB, weak from {MIX_WEAK_DB:+.0f} dB). The thresholds are first guesses, "
         "to be checked against listening.\n\n"]
    bar_t = E["bar_t"]
    L.append("## Bar by bar\n\n")
    for b in E["bars"]:
        lines = []
        for role in E["roles"]:
            c = E["cells"].get(role, {}).get(b)
            if c is None:
                continue
            fam, finfo, motif = c["family"], c["family_info"], c["motif"]
            if fam == "first statement":
                what = f"{role} {motif} first heard ({len(c['notes'])} notes)"
            elif fam == "literal":
                what = f"{role} {motif} returns literally"
            elif fam == "transposed":
                what = f"{role} {motif} returns transposed {finfo['by']:+d} semitones"
            elif fam == "changed ending":
                k = finfo["from_note"]
                was = ", ".join(_interval_words(x) for x in finfo["was"])
                now = ", ".join(_interval_words(x) for x in finfo["now"])
                what = (f"{role} {motif} returns with a **changed ending**: the first {k} of {len(c['notes'])} notes the same, "
                        f"then {now} instead of {was}")
            elif fam == "varied":
                parts = [f"{finfo['same']} of {len(c['notes'])} notes as there"]
                for k, word in (("added", "added"), ("dropped", "dropped"), ("changed", "changed in pitch")):
                    if finfo.get(k):
                        parts.append(f"{finfo[k]} {word}")
                what = (f"{role} {motif} returns **varied** (like bar {c['vs_bar'] + 1}, {round(100 * finfo['similarity'])}% the same: "
                        + ", ".join(parts) + ")")
            else:
                what = f"{role} {motif} returns ({fam})"
            if c["rel"] == "literal" and fam != "literal" and c["vs_bar"] is not None:
                what += f" (as in bar {c['vs_bar'] + 1})"
            au = c["audio"]
            ok = sum(1 for a in au if a["verdict"] == "supported")
            checked = [a for a in au if a["verdict"] != "not checked"]
            if checked:
                vals = [a["stem_db"] if a["stem_db"] is not None else a["mix_db"] for a in checked]
                src = "stem margin" if checked[0]["stem_db"] is not None else "mix salience"
                audio = f"{ok} of {len(au)} notes supported ({src} {min(vals):+.0f} to {max(vals):+.0f} dB)"
                if fam == "changed ending":
                    ch = au[finfo["from_note"]:]
                    audio += "; the changed note" + ("s" if len(ch) > 1 else "") + ": " + ", ".join(
                        f"{a['verdict']} ({(a['stem_db'] if a['stem_db'] is not None else a['mix_db']):+.0f} dB)" for a in ch)
            else:
                audio = "not checked"
            if fam == "literal" and b != E["bars"][0] and all(a["verdict"] in ("supported", "not checked") for a in au):
                lines.append((role, what, audio, True))
            else:
                lines.append((role, what, audio, False))
        for f in [f for f in E["changes"] if f["bar"] == b]:
            if f["what"] == "changes sound":
                what = f"{f['role']} changes sound: {', '.join(f['from'])} -> {', '.join(f['to'])}"
            else:
                what = f"{f['role']} {f['what']}"
            if f["others_playing"]:
                what += f", while {', '.join(f['others_playing'])} keep{'s' if len(f['others_playing']) == 1 else ''} playing"
            a = f.get("audio", {})
            audio = (f"its level against the rest {a['before_db']:+.0f} dB -> {a['after_db']:+.0f} dB" if a.get("checked")
                     else "not checked (silent in the stems)" if a.get("silent") else "not checked (no stems)")
            lines.append((f["role"], what, audio, False))
        quiet = all(x[3] for x in lines)
        L.append(f"**bar {b + 1}** ({_clock(bar_t.get(b))})" + (" — as before\n\n" if quiet else "\n\n"))
        if not quiet:
            for role, what, audio, _ in lines:
                L.append(f"- {what}. *Engine:* played. *Audio:* {audio}.\n")
            L.append("\n")
    # timbre
    br = E.get("brightness", {})
    if len(br) >= 2:
        bs = sorted(br)
        d = math.log2(br[bs[-1]] / br[bs[0]])
        pitched_same = all(c["family"] in ("first statement", "literal")
                           for r in E["roles"] for c in E["cells"].get(r, {}).values() if c["cell"][1] is not None)
        if abs(d) >= BRIGHTER_OCT:
            L.append(f"## Timbre\n\nThe mix gets {'brighter' if d > 0 else 'darker'} by {abs(d):.1f} octaves from bar {bs[0] + 1} "
                     f"to bar {bs[-1] + 1} (spectral centroid {br[bs[0]]:.0f} -> {br[bs[-1]]:.0f} Hz). "
                     + ("**The notes do not change: this is timbre, not development.**\n\n" if pitched_same
                        else "The notes change too (above).\n\n"))
        else:
            L.append(f"## Timbre\n\nNo marked change in brightness ({br[bs[0]]:.0f} -> {br[bs[-1]]:.0f} Hz).\n\n")
    # summary
    fams = [c["family"] for r in E["roles"] for c in E["cells"].get(r, {}).values() if c["cell"][1] is not None]
    dev = sum(1 for x in fams if x not in ("first statement", "literal", "varied"))
    var = sum(1 for x in fams if x == "varied")
    new_ = sum(1 for x in fams if x == "first statement")
    bad = sum(1 for r in E["roles"] for c in E["cells"].get(r, {}).values() for a in c["audio"] if a["verdict"] == "not supported")
    L.append("## Summary\n\n"
             f"- Pitched roles (engine): {dev} return{'s' if dev != 1 else ''} with a clear change (changed ending, transposed)"
             f"; {var} varied return{'s' if var != 1 else ''} (mostly the same); {new_} new motif{'s' if new_ != 1 else ''}.\n"
             f"- Notes the audio does not support: {bad}.\n")
    return "".join(L)


def claims(E: dict) -> dict:
    """The few facts a test checks: bars (1-based) with a changed-ending return, the first
    sound change per role, whether the mix got brighter (and whether only the timbre did, the
    pitched notes unchanged), and the audio verdicts of the changed notes."""
    changed, changed_audio = [], []
    for r in E["roles"]:
        for b, c in sorted(E["cells"].get(r, {}).items()):
            if c["family"] == "changed ending":
                changed.append(b + 1)
                changed_audio += [a["verdict"] for a in c["audio"][c["family_info"]["from_note"]:]]
    varied = sorted({b + 1 for r in E["roles"] if r in ("melody", "bass", "harmony")
                     for b, c in E["cells"].get(r, {}).items() if c["family"] == "varied"})
    sound = {f["role"]: f["bar"] + 1 for f in E["changes"] if f["what"] == "changes sound"}
    br = E.get("brightness", {})
    bs = sorted(br)
    brighter = len(bs) >= 2 and math.log2(br[bs[-1]] / br[bs[0]]) >= BRIGHTER_OCT
    same = all(c["family"] in ("first statement", "literal")
               for r in E["roles"] for c in E["cells"].get(r, {}).values() if c["cell"][1] is not None)
    return {"changed": sorted(set(changed)), "varied": varied, "sound_change": sound, "brighter": bool(brighter),
            "timbre_only": bool(brighter and same), "changed_audio": changed_audio}
