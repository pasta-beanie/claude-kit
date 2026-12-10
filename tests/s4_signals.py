"""Known signals for the s4 tests (tests/test_aspects.py, tests/test_ears.py)."""
import numpy as np
from scipy import signal
SR = 48000

def t_(secs): return np.arange(int(secs * SR)) / SR

def band_noise(secs, lo, hi, seed):
    r = np.random.default_rng(seed)
    sos = signal.butter(4, [lo, hi], "bandpass", fs=SR, output="sos")
    return signal.sosfilt(sos, r.standard_normal(int(secs * SR)))

def pad(secs=60, swell_db=10.0, period=30.0, seed=1):
    t = t_(secs)
    chord = sum(np.sin(2*np.pi*f*t*(1 + 0.002*np.sin(2*np.pi*t/(7+i)))) / (i+1) for i, f in enumerate((110, 165, 220, 277, 330)))
    tex = band_noise(secs, 300, 2500, seed)
    tex2 = band_noise(secs, 300, 2500, seed+1)
    gain = 10 ** ((-swell_db/2 * np.cos(2*np.pi*t/period)) / 20)
    bright = 0.5 + 0.5*np.sin(2*np.pi*t/23)
    L = gain * (0.08*chord + 0.03*(0.3+bright)*tex)
    R = gain * (0.08*chord + 0.03*(0.3+bright)*tex2)
    fade = np.minimum(1, t/2)
    return (np.column_stack([L, R]) * fade[:, None]).astype(np.float32)

def bells(secs=60, seed=4):
    r = np.random.default_rng(seed)
    x = np.zeros(int(secs*SR))
    t = r.uniform(1, secs-4, int(secs/3.5))
    for s in t:
        i = int(s*SR); n = min(len(x)-i, 4*SR); tt = np.arange(n)/SR
        f = r.choice((660, 880, 990, 1320))
        x[i:i+n] += 0.25*np.exp(-tt/1.2)*(np.sin(2*np.pi*f*tt) + 0.3*np.sin(2*np.pi*2.76*f*tt))
    return x

def clicks(secs=60, bpm=120):
    x = np.zeros(int(secs*SR))
    for s in np.arange(0.25, secs, 60/bpm):
        i = int(s*SR); x[i:i+96] += 0.6*np.exp(-np.arange(96)/20)
    return x
