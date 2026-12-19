# claude-kit

A light set of commands that help Claude work on this Mac without wearing it out: hear and see media, check the machine and the Pi, keep track of every repo, stop secrets before a push, say when a long job ends, move big folders to another drive safely, proofread posts, talk OSC, set platform loudness, and sum up the day. Every launcher in `bin/` is on the PATH (linked into `~/.local/bin`), so they work from any folder.

None of them delete, stop, commit or deploy anything. They read and report; what to do about it stays Ben's call. (Exceptions: `ding` runs the command you hand it; `offload` copies, `loud` and `proof --fix-dashes` write new files next to the original, and `osc send` sends what you tell it, and `tell` sends Ben a Telegram message. `listen` is the one that acts: it hands Ben's own Telegram texts to Claude. `drop` queues a link or idea and has Haiku file it in the brain.)

| Command | What it's for |
|---|---|
| `ears` | Hear any audio or video file: measurements, a plain description and five pictures |
| `checkup` | The Mac in one screen: disk, memory, load, battery and heat, busy processes, servers on ports, what's running from the workspace, old Claude worktrees |
| `repos` | Every git repo in `~/Documents/claude` that has uncommitted work, unpushed commits, no remote, or no commits |
| `space` | Free space; a gate for heavy commands; where the space went |
| `eyes` | See any video or image: contact sheet, brightness / motion / colour over time, pulse, cuts, black and frozen stretches, a rough flash check |
| `guard` | Before a push: secrets, secret files, big files, media in public repos, junk |
| `sync` | Commit, pull and push the workspace and every repo in `sync.conf`, on the Mac or in Git Bash on Windows |
| `pi` | The Raspberry Pi in one look: heat, throttling, services, tunnel, public radio, whether its sonic-bin is behind |
| `ding` | Run a long command, then a notification and a synthesized chime (rising for done, falling for failed) |
| `tell` | Send Ben a Telegram message (his own chat only, at most one per 30 s) |
| `pcjob` | Run a job's worker briefs in parallel on the Windows PC with headless Claude; Syncthing brings the results back, and each run goes in the waste report |
| `quota` | How much of Codex's 5-hour and weekly usage is left, refreshing a stale reading first; exit 1 at 80% or more. Run it before parallel Codex work |
| `sessions` | What every Claude Code session on this Mac is doing, live (state, step, plan); `--follow` streams new steps, `--json` for other agents, `--pc` for the Windows PC. Ben's words stay out unless `--text` |
| `nudge` | Get a message to a busy session after its next tool step instead of when its turn ends (`nudge <id> "..."`; `nudge --list`) |
| `call` | A proper voice call with Ben: `call agenda "topic"` writes a call sheet (agenda from cortex and the job board), `call ask "topic"` (Claude's talking points on stdin, required) also sends him a voice note asking for a 5-minute call, points as the caption, `call last` finds the sheet to write up. Sheets live in the private workspace. Tests: `tests.test_call` |
| `listen` | Ben texts the bot, Claude on the Mac does it and replies (his chat only; `listen on`/`off`/`status`) |
| `drop` | One drop box for videos, articles and ideas: send the bot a link or `idea: ...` (or run `drop "..."` on the Mac); Instagram Reels, and video files sent with no caption, are transcribed on the Mac and their frames read too (`kit/reel.py`, no Instagram login, video deleted after); Haiku summarises it into the brain, real ideas go on the job board (ready at once unless they cost money, publish or delete), and the bot says when it's filed (`drop list`, `drop retry`) |
| `wrapup` | End-of-session checklist: uncommitted and unpushed work, guard, what's still running, disk |
| `wrapup-hook` | Runs `wrapup --sync` by itself when a Claude Code session ends (even one deleted from the sidebar). `wrapup-hook install` once; `wrapup-hook last` / `log` to check |
| `offload` | Copy a big folder to another drive, verify every file by SHA-256, then print (never run) the command to remove the original |
| `proof` | Check a Substack draft: em dashes, references, evidence vs speculation labels, uncited claims, long sentences, filler, UK/US spelling |
| `osc` | Listen to, send and rate-watch OSC (TouchDesigner, sonic-bin, EEG bridges), in plain Python |
| `loud` | Measure LUFS and true peak; write a copy at a platform's level (YouTube, Spotify, Apple, podcast...) |
| `slim` | What every Claude session loads before you type (skills, plugins, connectors, CLAUDE.md, hook text), what it costs, how often each was used in the last 30 days, and which to cut. `slim off <id>` / `slim on <id>` switch local skills and plugins (after Ben's yes), `slim keep <id>` stops flagging what Ben wants kept; for app connectors and claude.ai plugins it says where to click |
| `today` | What got done: commits per repo since midnight or over N days, and the Pi's births |

## Use eyes and ears as a Claude Code plugin

`eyes` and `ears` are also packaged as two skills, so any Claude Code user can give their agent a way to look at a render and listen to a mix:

```
/plugin marketplace add pasta-beanie/claude-kit
/plugin install eyes-and-ears@claude-kit
```

The skills clone this repo to `~/.claude-kit`, make its `.venv` there and run `bin/eyes` and `bin/ears` from it. They do not run `install.sh` and link nothing onto the PATH. The other commands in this kit are personal tools for my own machines and are not part of the plugin.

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

## tell

```bash
tell "Render finished: 12 stills in out/stills"
echo "long report" | tell -
tell --voice "Your render is done"   # a voice note in Ben's Kokoro voice (blend 04), macOS say as fallback
```

Ben, 14 Dec 2026: "this is for you to contact me". Goes only to Ben's own chat through the bot in `~/.claude/agent-os/telegram.json` (mode 600, never in git). One message per 30 s at most; a refused send exits 2. Messages over 4000 characters are cut. Tests: `tests.test_tell`.

## listen

```bash
listen on       # start now and at every login (launchd job io.bnsh.telegram-listen)
listen off      # stop it and keep it off
listen status   # on or off, plus the last log lines
```

Ben, 15 Dec 2026: "set up telegram so i can send you messages". A launchd job long-polls the same bot `tell` uses. Each text from Ben's own chat goes to headless `claude -p` (Opus, medium effort, auto permission mode) in `~/Documents/claude`, and the answer comes back as a reply. Texts within two hours continue the same conversation, so "yes" answers a question Claude asked; `/new` starts fresh. Messages from any other chat, groups, edits and non-text are dropped without reaching Claude. The hard rules still hold: money, messaging other people, deletions and credentials get asked about, not done. The log (`~/.claude/agent-os/listen.log`) keeps times and lengths, never message text. Messages Telegram held while the Mac was off (up to 24 h) are handled when it comes back. Tests: `tests.test_listen`.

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
wrapup --sync      # the checklist, then `sync` (commits and pushes the workspace)
```

Ends with a list of ok and !! lines: uncommitted, untracked, unpushed, a guard check of what would be pushed, dev servers and processes still running from the workspace (with their pids, so only the ones this session started get stopped), Claude worktrees, free disk and the kit's own files. The last item reminds the session to save its lessons with `/save` and, if `brain` is installed, says how many captures are waiting in its inbox.

## offload

```bash
offload --drives                                  # mounted drives and free space
offload ~/.ollama/models /Volumes/SSD/ollama      # copy, verify every file, write a manifest
offload ~/Movies /Volumes/SSD --quick             # sizes for all, SHA-256 for 200 files
offload --verify ~/Movies /Volumes/SSD/Movies     # check an existing copy again
```

Refuses to copy onto the same drive (that frees nothing) or onto a drive without room. rsync resumes an interrupted copy. After a clean verify it prints the `rm -rf` that would free the space; it never runs it. A copy with a missing file or one changed byte is caught (tested).

## proof

```bash
proof draft.md
proof draft.md --links         # also check every link answers
proof draft.md --fix-dashes    # write draft.fixed.md with em dashes made commas (read it after)
```

Must fix (exit 1): em dashes, footnotes used but not defined, numbered citations without a References section, no references at all. Worth a look: en dashes and `--` used as dashes, unused footnotes, no References heading, heavy hedging with no section labelled speculation, no Evidence / Speculation labels, claims ("studies show", percentages) without a citation in the paragraph, sentences over 35 words, filler, academic words (moreover, thus, utilise...), mixed UK and US spelling. Code blocks and front matter are skipped.

## osc

```bash
osc listen 7000                         # every message, timestamped
osc listen 7000 --rates                 # a live table: address, rate, last values
osc listen 9000 --filter /eeg --seconds 10
osc send 127.0.0.1:7000 /td/fader 0.75  # ints, floats, strings by how they look
osc send :7000 /x f:1 s:42 T            # or forced: i: f: s:, and T F N
osc ping                                # round-trip self test
```

Messages and bundles, types i f s b h d T F N, in plain Python. A port TouchDesigner already listens on can't be shared: listen on another port and point the sender there.

## loud

```bash
loud mix.wav                    # LUFS, true peak, loudness range, and the gap to -14 and -16
loud mix.wav --for youtube      # mix.youtube.wav at -14 LUFS, peaks under -1 dBTP
loud mix.wav --lufs -18 --tp -1.5
loud --targets
```

Two-pass ffmpeg loudnorm, one gain for the whole file when that's possible. When a plain gain would clip, ffmpeg squeezes the dynamics to get there, and loud says so (exit 2), as it does when lossy encoding pushes the peak over the ceiling. Video keeps its picture. The original is never changed.

## today

```bash
today                 # since midnight
today --days 7        # with a day-by-day strip
today --md            # markdown for a journal or a progress post
```

Commits across every workspace repo (all branches), files touched, and the Pi nursery's births. Automatic commits repeated four times or more are collapsed into one line.

## Setup

```bash
./install.sh
```

Makes the kit's `.venv` (numpy, scipy, matplotlib, pinned to sonic-bin's versions), then links `bin/*` into `~/.local/bin`. Safe to run again. Needs ffmpeg (Homebrew) for `eyes` and for any `ears` file that isn't WAV.

## sync

```bash
sync             # sync the workspace and every repo inside it
sync --dry-run   # show what would happen; fetches from GitHub, commits and pushes nothing
sync --list      # each repo and its mode
```

Keeps `~/Documents/claude` the same on two machines through GitHub. Run it when you sit down and before you leave. Plain bash and git, so it runs on macOS and in Git Bash on Windows.

`sync.conf` at the workspace root lists each repo with a mode: `auto` (commit everything, pull, push; for private repos), `push` (pull and push existing commits, never auto-commit; for public repos) or `skip`. A repo on disk that isn't listed is reported and left alone.

It prints one line per repo: `✓` synced, `⚠` needs a look, `✗` failed. On a conflict it aborts the rebase so the repo is back as it was, names the files and carries on. It refuses to commit a file whose name or contents look like a secret, a file over 50 MB, or a name Windows can't create.

## Licence

MIT. See `LICENSE`.
