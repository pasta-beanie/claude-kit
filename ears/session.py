"""A listening session on disk: ears/sessions/<time>_<label>/

  audio.wav            what was heard (float32 stereo)
  capture.json         source, label, events (with heard times), engine state at start and end
  engine_state.json    the engine state on its own (piece, parameters, mutes, device...)
  features.json        every measurement (summary + time series + onsets)
  *.png                spectrogram, waveform, features, self-similarity, stereo/rhythm
  summary.md           plain-language description (machine draft + Claude's notes)
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path

import numpy as np

from . import aspects, describe, plots
from .features import analyse
from .paths import EARS_DIR

SESSIONS = EARS_DIR / "sessions"
KEEP_DAYS = 7.0        # a session's audio is kept this long; its notes, numbers and images for ever


def _jsonable(o):
    if isinstance(o, dict):
        return {str(k): _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, np.ndarray):
        return _jsonable(o.tolist())
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return None if not math.isfinite(f) else round(f, 6)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    return o


def save(cap, name: str | None = None, images: bool = True) -> Path:
    from scipy.io import wavfile
    stamp = time.strftime("%Y%m%d-%H%M%S")
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in (name or cap.label))
    out = SESSIONS / f"{stamp}_{safe}"
    k = 1
    while out.exists():
        k += 1
        out = SESSIONS / f"{stamp}_{safe}-{k}"
    out.mkdir(parents=True)
    wavfile.write(out / "audio.wav", cap.sr, cap.audio.astype(np.float32))
    (out / "capture.json").write_text(json.dumps(_jsonable({
        "source": cap.source, "label": cap.label, "sr": cap.sr, "seconds": cap.seconds,
        "events": cap.events, "state_start": cap.state_start, "state_end": cap.state_end,
        "cyber": cap.notes.get("cyber")})))
    if cap.state_start is not None:
        (out / "engine_state.json").write_text(json.dumps(_jsonable({"start": cap.state_start, "end": cap.state_end}), indent=1))
    F = analyse(cap.audio, cap.sr, cap.events or None)
    st = F["structure_detail"]
    feats = {
        "summary": F["summary"],
        "series": F["series"],
        "onsets": F["onsets"],
        "rhythm": {k2: v for k2, v in F["rhythm_detail"].items() if k2 != "density_series"},
        "structure": {k2: v for k2, v in st.items() if k2 != "ssm" or len(v) <= 400},
    }
    (out / "features.json").write_text(json.dumps(_jsonable(feats)))
    try:
        A = aspects.aspects(F, cap.seconds, cap.events, cap.audio, cap.sr)
    except Exception as e:             # a judgement layer must never cost the listen itself
        A = {"error": {"score": None, "why": f"aspects failed: {e}"}}
    (out / "aspects.json").write_text(json.dumps(A, indent=1))
    imgs = plots.all_images(cap, F, out) if images else {}
    (out / "summary.md").write_text(summary_md(cap, F, imgs, out, A))
    return out


def summary_md(cap, F, imgs, out, A: dict | None = None) -> str:
    st = (cap.state_start or {}).get("piece") or {}
    head = f"# Ears: {cap.label} ({cap.source}, {cap.seconds:.1f} s, {time.strftime('%Y-%m-%d %H:%M')})\n\n"
    if st:
        sec = st.get("section")
        head += (f"Piece **{st.get('name')}**, seed {st.get('seed')}, {st.get('bpm'):g} BPM"
                 + (f", section {sec[1]}" if sec else "")
                 + (f", muted: {', '.join(cap.state_start.get('mutes'))}" if cap.state_start.get("mutes") else "")
                 + (f", solo: {', '.join(cap.state_start.get('solo'))}" if cap.state_start.get("solo") else "")
                 + ".\n\n")
    lines = [head, "## In one breath\n\n", describe.one_breath(F) + "\n"]
    tr = describe.trend(F)
    if tr:
        lines.append(tr + "\n")
    if A:
        lines.append("\n## Aspects (0-1)\n\n" + "\n".join(aspects.lines(A)) + "\n")
    lines.append("\n## Measured\n\n")
    lines += [f"- {b}\n" for b in describe.bullets(F, cap)]
    if imgs:
        lines.append("\n## Images\n\n" + "".join(f"- [{k}]({Path(v).name})\n" for k, v in imgs.items()))
    lines.append("\n## Claude's listening notes\n\n_(written after looking at the images)_\n")
    return "".join(lines)


def resolve(ref: str) -> Path:
    """A session by path, 'latest', 'previous', or any unique part of its folder name."""
    p = Path(ref)
    if p.is_dir() and (p / "features.json").exists():
        return p
    all_s = sorted(d for d in SESSIONS.glob("*") if (d / "features.json").exists())
    if not all_s:
        raise SystemExit("no Ears sessions yet: run  ears listen FILE")
    if ref in ("latest", "last"):
        return all_s[-1]
    if ref in ("previous", "prev"):
        return all_s[-2] if len(all_s) > 1 else all_s[-1]
    exact = [d for d in all_s if d.name == ref]
    if exact:
        return exact[0]
    hits = [d for d in all_s if ref in d.name]
    if not hits:
        raise SystemExit(f"no session matching {ref!r}")
    if len(hits) > 1:
        raise SystemExit(f"{ref!r} matches {len(hits)} sessions ({', '.join(d.name for d in hits)}); use a longer part")
    return hits[0]


def protected(names, root: Path | None = None) -> set[str]:
    """Sessions that keep their audio however old: those with a file named `keep` in them
    (`ears keep NAME` makes one)."""
    root = SESSIONS if root is None else Path(root)
    return {n for n in names if (root / n / "keep").exists()}


def prune(days: float = KEEP_DAYS, root: Path | None = None, now: float | None = None,
          keep: set[str] | None = None) -> tuple[int, float]:
    """Drop the audio of sessions older than `days` (by the time stamp in the folder name);
    summaries, features and images stay, so every session can still be read and compared.
    Sessions in `keep` are left whole: by default, in Ears' own folder, the protected ones
    (those marked with a keep file). Returns (sessions pruned, MB freed)."""
    own = root is None
    root = SESSIONS if own else Path(root)
    now = time.time() if now is None else now
    if keep is None:
        keep = protected([d.name for d in root.glob("*")]) if own else set()
    n, freed = 0, 0
    for d in sorted(root.glob("*")):
        wav = d / "audio.wav"
        if not wav.exists() or d.name in keep:
            continue
        try:
            t = time.mktime(time.strptime(d.name[:15], "%Y%m%d-%H%M%S"))
        except ValueError:
            t = wav.stat().st_mtime
        if now - t > days * 86400:
            freed += wav.stat().st_size
            wav.unlink()
            n += 1
    return n, freed / 1e6

