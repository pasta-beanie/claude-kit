"""A Capture is what Ears listens to: stereo audio plus what the engine did meanwhile.

In this portable copy there is one source: a file (WAV directly; anything else ffmpeg can
decode, including the audio track of a video). sonic-bin's own copy also listens live and
renders offline through its engine; events stay in the shape so its captures still load.

Times: audio[i] is output time t = i / sr seconds from the start of the capture.
Every event carries 't' = when it is heard, on the same clock.
"""
from __future__ import annotations

import sys
import time
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Capture:
    audio: np.ndarray                  # (N, 2) float32
    sr: int
    source: str                        # live / offline / wav
    label: str                         # piece name, "live", wav name
    events: list = field(default_factory=list)     # dicts: t, kind, args...
    state_start: dict | None = None
    state_end: dict | None = None
    notes: dict = field(default_factory=dict)

    @property
    def seconds(self) -> float:
        return len(self.audio) / self.sr


def _decode(path: str, start: float, seconds: float | None, sr: int = 48000):
    """Any audio or video file -> (sr, float32 stereo) through ffmpeg."""
    import shutil
    import subprocess
    if not shutil.which("ffmpeg"):
        raise SystemExit("ears: this is not a WAV file and ffmpeg is not installed (brew install ffmpeg)")
    cmd = ["ffmpeg", "-v", "error", "-nostdin"]
    if start:
        cmd += ["-ss", str(start)]
    cmd += ["-i", path]
    if seconds:
        cmd += ["-t", str(seconds)]
    cmd += ["-vn", "-ac", "2", "-ar", str(sr), "-f", "f32le", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise SystemExit(f"ears: ffmpeg could not read {path}: {r.stderr.decode(errors='ignore').strip()[:300]}")
    x = np.frombuffer(r.stdout, np.float32).reshape(-1, 2)
    return sr, x.copy()


def from_file(path: str, start: float = 0.0, seconds: float | None = None) -> Capture:
    """A file, optionally a stretch of it (start, seconds)."""
    from pathlib import Path
    p = Path(path).expanduser()
    if not p.exists():
        raise SystemExit(f"ears: no such file {p}")
    if p.suffix.lower() == ".wav":
        try:
            cap = from_wav(str(p))
        except ValueError:                      # a WAV scipy can't read (24-bit packed, odd headers): ffmpeg can
            sr, x = _decode(str(p), start, seconds)
            return Capture(x, sr, "file", p.stem)
        a = int(start * cap.sr)
        b = None if not seconds else a + int(seconds * cap.sr)
        cap.audio = cap.audio[a:b]
        cap.source = "file"
        return cap
    sr, x = _decode(str(p), start, seconds)
    return Capture(x, sr, "file", p.stem)


def from_wav(path: str) -> Capture:
    from scipy.io import wavfile
    sr, x = wavfile.read(path)
    if x.dtype.kind == "i":
        x = x.astype(np.float32) / np.iinfo(x.dtype).max
    elif x.dtype.kind == "u":                   # 8-bit WAV: unsigned, centred on 128
        half = 2 ** (8 * x.dtype.itemsize - 1)
        x = (x.astype(np.float32) - half) / half
    x = np.asarray(x, np.float32)
    bad = int((~np.isfinite(x)).sum())
    if bad:                                     # one broken sample would turn every loudness number into nothing
        import sys
        print(f"ears: {bad} broken samples (not numbers) in {path}: heard as silence", file=sys.stderr)
        x = np.where(np.isfinite(x), x, np.float32(0))
    if x.ndim == 1:
        x = np.column_stack([x, x])
    from pathlib import Path
    return Capture(x[:, :2], int(sr), "wav", Path(path).stem)


def from_session(path) -> Capture:
    """Reload a saved session (audio.wav + capture.json)."""
    import json
    from pathlib import Path
    p = Path(path)
    cap = from_wav(str(p / "audio.wav"))
    meta = json.loads((p / "capture.json").read_text())
    cap.source, cap.label = meta["source"], meta["label"]
    cap.events = meta["events"]
    cap.state_start, cap.state_end = meta.get("state_start"), meta.get("state_end")
    if meta.get("cyber"):
        cap.notes["cyber"] = meta["cyber"]
    return cap
