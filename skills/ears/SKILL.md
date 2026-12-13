---
name: ears
description: Listen to an audio file (or the sound of a video) before describing, judging or shipping it. Use after rendering or generating any audio, music, mix or soundtrack, and whenever the user asks how something sounds, whether it clips, has silence, rumble or hiss, how loud it is, or whether a change did what it should. Produces measurements and pictures of the sound.
---

# Ears

You cannot hear. This measures the file and draws it, so what you say about the sound rests on something.

## Set up once

The tools live in the claude-kit repo and run from their own virtual environment. They need a recent Python (tested on 3.14; the pinned numpy, scipy and matplotlib will not install on old ones) and `ffmpeg` on the PATH. Nothing is installed outside the folder.

```bash
[ -d ~/.claude-kit ] || git clone https://github.com/pasta-beanie/claude-kit ~/.claude-kit
[ -x ~/.claude-kit/.venv/bin/python ] || (cd ~/.claude-kit && python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt)
```

Do not run the repo's `install.sh`: it links a dozen other personal commands onto the PATH.

## Listen

```bash
~/.claude-kit/bin/ears listen song.mp3                           # the whole file (at most 10 minutes)
~/.claude-kit/bin/ears listen render.wav --start 30 --seconds 60 --name take2
~/.claude-kit/bin/ears listen clip.mp4                           # the audio track of a video
~/.claude-kit/bin/ears compare previous latest                   # did the change do what it should?
~/.claude-kit/bin/ears ls
```

Each listen writes a session folder (`~/.claude-kit/var/ears/sessions/<time>_<name>/`, or `$EARS_DIR`) with `summary.md`, `aspects.json`, `features.json` and five images: spectrogram, waveform, features over time, self-similarity, and stereo and rhythm. Read `summary.md`, then open the spectrogram and waveform with your image tool.

## What it measures

Loudness (LUFS, range, swell, jumps), spectrum (brightness, noisiness, bands, rumble and hiss), rhythm (onsets by kind, density, periodicity), steady partials and beating, stereo width and low-end correlation, silence and cuts, and structure (repetition, novelty).

## Limits

- The "aspects" scores (health, warmth, swell, drift, space, calm, cohesion) were tuned for ambient soundscapes. For other music, trust the measurements and ignore those scores.
- It will not start with under 3 GB of free disk, and it drops session audio older than 7 days (summaries and pictures stay).
- Tested on macOS. Linux should work; Windows is untested.
