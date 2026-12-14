"""Render text to a WAV in Ben's Kokoro voice (blend 04: bf_emma + af_heart, speed 0.93).

Run by `tell --voice` with the Kokoro venv (~/.venvs/synestharium-voice), not the kit's own Python:
  python tell_voice.py OUT.wav < text
"""
import os
import sys

os.environ.setdefault("HF_HUB_OFFLINE", "1")  # the model is cached; never reach the network

import warnings

warnings.filterwarnings("ignore")

import numpy as np
import soundfile as sf
from kokoro import KPipeline

text = sys.stdin.read().strip()
p = KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M")
audio = np.concatenate([r.audio.numpy() for r in p(text, voice="bf_emma,af_heart", speed=0.93)])
sf.write(sys.argv[1], audio, 24000)
