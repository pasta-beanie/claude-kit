# claude-kit

Commands for Claude's own use on Ben's Mac: `ears`, `eyes`, `checkup`, `repos`, `space`, `guard`, `pi`, `ding`, `wrapup`, `offload`, `proof`, `osc`, `loud`, `today`, `sync`, `slim`, `tell`, `listen`, `pcjob`, `sessions`. README.md says what each does.

- Every command reads and reports. Keep it that way: no command deletes, stops, commits, fetches or deploys. The one exception is `sync` (Ben, 12 Dec 2026), whose job is to commit, pull and push every repo listed in the workspace's `sync.conf`. `slim off` (Ben, 13 Dec 2026: "when you see something that can speed up our workflow, flag it to me and if i approve get rid of it") moves a skill folder aside or turns a local plugin off in settings, only after Ben's yes in chat, and `slim on` undoes it. `ding` only runs the command it is handed; `offload` copies but never deletes; `loud` and `proof --fix-dashes` write new files beside the original. `tell` sends one Telegram message or voice note to Ben's own chat (Ben, 14 Dec 2026: "this is for you to contact me"). `listen` hands texts from Ben's own Telegram chat (and only his) to headless Claude in ~/Documents/claude and replies; `listen on`/`off` start and stop its launchd job (Ben, 15 Dec 2026). `pcjob` runs one headless Claude worker per brief on the Windows PC and lets Syncthing bring the results back (Ben, 15 Dec 2026: heavy tasks go to the PC when it is on); it works only inside `pc-jobs/<job>`.
- `pi` never starts, stops, restarts or pulls on the Pi.
- A new command: a module in `kit/` with `main(argv)` and a `__main__` guard, a launcher in `bin/` (copy one), then `./install.sh`.
- `kit/` is Python stdlib only, except `eyes`; `ears/` and `eyes` use numpy, scipy and matplotlib from the kit's `.venv`.
- `ears/` is a copy of sonic-bin's Ears. When sonic-bin's Ears gains a measurement worth having everywhere, copy the module over and rerun the tests. Don't import from sonic-bin.
- Launchers in `bin/` run Python with `-P`, so a project's own `ears/` folder can't shadow the kit's.
- Tests: `PYTHONPATH=. .venv/bin/python -m unittest tests.test_ears tests.test_wrapup tests.test_slim tests.test_guard tests.test_listen tests.test_pcjob tests.test_sessions`.
- `var/` holds Ears and Eyes sessions and the ding chimes, and is git-ignored.
- The repo is public (since 10 Dec 2026): no secrets, no personal media, nothing about other people. Run `guard --all` before every push.
- `bin/sync` is plain bash and git, no Python, so it also runs in Git Bash on the Windows PC. Keep it that way, and keep it working on macOS's bash 3.2. The repo list lives in `sync.conf` at the workspace root (private), never in this public repo.
