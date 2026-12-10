# claude-kit

A light set of commands that help Claude work on this Mac without wearing it out: hear audio, check the machine before heavy work, keep track of every repo, and notice when the disk is filling up. All four are on the PATH (linked into `~/.local/bin`), so they work from any folder.

None of them delete, stop or commit anything. They read and report; what to do about it stays Ben's call.

| Command | What it's for |
|---|---|
| `ears` | Hear any audio or video file: measurements, a plain description and five pictures |
| `checkup` | The Mac in one screen: disk, memory, load, battery and heat, busy processes, servers on ports, what's running from the workspace, old Claude worktrees |
| `repos` | Every git repo in `~/Documents/claude` that has uncommitted work, unpushed commits, no remote, or no commits |
| `space` | Free space; a gate for heavy commands; where the space went |

## ears

A copy of sonic-bin's Ears (`sound/python-music/sonic_bin/ears`, taken 9 Dec 2026), cut loose from the engine so it works on any file.

```bash
ears listen song.mp3                          # the whole file (at most 10 minutes)
ears listen render.wav --start 30 --seconds 60 --name take2
ears listen clip.mp4                          # the audio track of a video
ears compare previous latest                  # did the change do what it should?
ears ls
ears keep take2                               # keep its audio past the weekly prune
ears prune --days 7
ears where                                    # where sessions are stored
```

Each listen writes `var/ears/sessions/<time>_<name>/` in this kit (git-ignored; set `EARS_DIR` to change it) with `summary.md`, `aspects.json`, `features.json`, `audio.wav` and five images: spectrogram, waveform, features over time, self-similarity, and stereo and rhythm. WAV is read directly; anything else goes through ffmpeg.

What it measures is the same as sonic-bin's Ears: loudness (LUFS, range, swell, jumps), spectrum (brightness, noisiness, bands, rumble and hiss), rhythm (onsets by kind, density, periodicity), steady partials and beating, stereo width and low-end correlation, silence and cuts, and structure (repetition, novelty). See `sound/python-music/docs/ears.md` for the full table.

What's different from sonic-bin's copy:
- no live listening and no engine renders (those need sonic-bin running; use sonic-bin's own Ears for them)
- the aspects (health, warmth, swell, drift, space, calm, cohesion) use a frozen copy of sonic-bin's ambient fitness rules. They say "how healthy as an ambient soundscape", not "how good"
- a session keeps its audio past the prune when it holds a `keep` file (`ears keep`), instead of sonic-bin's dream and log rules
- `compare` works when a session was made with `--no-images` (sonic-bin's copy crashes there)
- a listen won't start under 3 GB free, and each listen drops session audio older than 7 days

Checked: 19 tests on known signals (sweeps, click trains, noise, panning, gaps, loudness calibration, beating, stereo flips, onset kinds, repetition, swell, rumble and hiss, any-format reading, sessions and compare): `PYTHONPATH=. .venv/bin/python -m unittest tests.test_ears`.

## checkup

```bash
checkup            # one screen, with an "Attention" line when something needs it
checkup --json
```

It warns when the disk has under 20 GB free, memory is tight, the CPU has been saturated for 5 minutes, the Mac is throttling from heat, or the battery is low and unplugged. Use it before a long render or build, and after a session to see what's still running (dev servers, Python processes) and from which project.

## repos

```bash
repos              # only the repos that need attention
repos --all
repos --remote     # also check each remote answers (network)
```

Reads only: no fetch, so "behind" is as of the last fetch.

## space

```bash
space                       # free space
space --min 5 && <render>   # refuse to start under 5 GB free
space --hogs                # biggest regenerable folders in the workspace (venvs, node_modules, caches, worktrees)
space --home                # biggest folders in the home folder, Library and Library/Caches (about a minute)
```

## Setup

```bash
./install.sh
```

Makes the kit's `.venv` (numpy, scipy, matplotlib, pinned to sonic-bin's versions), then links `bin/*` into `~/.local/bin`. Safe to run again. Needs ffmpeg (Homebrew) for anything that isn't WAV.
