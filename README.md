# claude-kit

A light set of commands that help Claude work on this Mac without wearing it out: hear and see media, check the machine and the Pi, keep track of every repo, stop secrets before a push, and say when a long job ends. All nine are on the PATH (linked into `~/.local/bin`), so they work from any folder.

None of them delete, stop, commit or deploy anything. They read and report; what to do about it stays Ben's call. (`ding` is the one exception: it runs the command you hand it.)

| Command | What it's for |
|---|---|
| `ears` | Hear any audio or video file: measurements, a plain description and five pictures |
| `checkup` | The Mac in one screen: disk, memory, load, battery and heat, busy processes, servers on ports, what's running from the workspace, old Claude worktrees |
| `repos` | Every git repo in `~/Documents/claude` that has uncommitted work, unpushed commits, no remote, or no commits |
| `space` | Free space; a gate for heavy commands; where the space went |
| `eyes` | See any video or image: contact sheet, brightness / motion / colour over time, pulse, cuts, black and frozen stretches, a rough flash check |
| `guard` | Before a push: secrets, secret files, big files, media in public repos, junk |
| `pi` | The Raspberry Pi in one look: heat, throttling, services, tunnel, public radio, whether its sonic-bin is behind |
| `ding` | Run a long command, then a notification and a synthesized chime (rising for done, falling for failed) |
| `wrapup` | End-of-session checklist: uncommitted and unpushed work, guard, what's still running, disk |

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

## eyes

```bash
eyes render.mp4                       # 12-frame contact sheet, timeline, summary
eyes render.mov --frames 24 --start 10 --seconds 30
eyes still.png                        # size, brightness, contrast, clipping, main colours
eyes ls | eyes where
```

Writes `var/eyes/<time>_<name>/` (or `$EYES_DIR`): `summary.md`, `sheet.png`, `timeline.png` (video) or `palette.png` (image). The summary gives brightness, contrast, motion and colourfulness, a steady brightness pulse if there is one (the sphere-states spirals breathe every 4.75 s), cuts, black and frozen stretches. The flash check is rough, not a certified photosensitivity test: it counts brightness swings of 10% of full scale on a small picture and flags seconds with more than 3 flashes.

## guard

```bash
guard              # this repo: staged changes and unpushed commits
guard --all        # every tracked file
guard ../other-repo
```

Exit 1 (stop) for key and token patterns (AWS, GitHub, Anthropic, OpenAI-style, Stripe live, Slack, Google, private keys, Cloudflare tunnel tokens), secret files by name (`.env`, `*.pem`, `id_rsa`, `credentials.json`, `settings.local.json`...) and files over 10 MB. Exit 0 with "look first" for media over 500 KB (flagged harder in a public repo), other files over 2 MB, venvs, caches, `.DS_Store`, and passwords or secrets set to a literal. Secrets are printed masked. On 10 Dec 2026 sonic-bin and bnsh.io had no secrets; only a few of Ben's own images were flagged.

## pi

```bash
pi
pi --json
pi --logs sonic-nursery     # journal lines of one user service (the Pi keeps none at the moment)
```

One SSH call to `bencpi@raspberrypi.local` (set `PI_HOST` to change). Shows uptime, temperature, throttling and under-voltage since boot, memory, disk, the three sonic-bin user services with how long they've been up and their restarts, cloudflared, failed units, the Pi's sonic-bin commit against the Mac's `origin/main`, the nursery log's last lines, and whether `radio.bnsh.io/radio.json` answers and how many fours are on air. Never starts, stops, restarts or pulls.

## ding

```bash
ding -- .venv/bin/python render.py --long
make && ding
ding --say -- ./build.sh
ding --quiet -- cmd           # notification only
```

The exit code passes through. Notifications say how long the job took when it ran over 20 s. The chimes are synthesized once in plain Python (inharmonic bell partials: D, A, D rising for done; E falling to D-sharp through a low-pass for failed) and saved in `var/ding/`.

## wrapup

```bash
wrapup             # for the repo you're in
wrapup ../other
```

Ends with a list of ok and !! lines: uncommitted, untracked, unpushed, a guard check of what would be pushed, dev servers and processes still running from the workspace (with their pids, so only the ones this session started get stopped), Claude worktrees, free disk and the kit's own files.

## Setup

```bash
./install.sh
```

Makes the kit's `.venv` (numpy, scipy, matplotlib, pinned to sonic-bin's versions), then links `bin/*` into `~/.local/bin`. Safe to run again. Needs ffmpeg (Homebrew) for `eyes` and for any `ears` file that isn't WAV.
