# claude-kit

Commands for Claude's own use on Ben's Mac: `ears`, `eyes`, `checkup`, `repos`, `space`, `guard`, `pi`, `ding`, `wrapup`, `offload`, `proof`, `osc`, `loud`, `today`. README.md says what each does.

- Every command reads and reports. Keep it that way: no command deletes, stops, commits, fetches or deploys. `ding` only runs the command it is handed; `offload` copies but never deletes; `loud` and `proof --fix-dashes` write new files beside the original.
- `pi` never starts, stops, restarts or pulls on the Pi.
- A new command: a module in `kit/` with `main(argv)` and a `__main__` guard, a launcher in `bin/` (copy one), then `./install.sh`.
- `kit/` is Python stdlib only, except `eyes`; `ears/` and `eyes` use numpy, scipy and matplotlib from the kit's `.venv`.
- `ears/` is a copy of sonic-bin's Ears. When sonic-bin's Ears gains a measurement worth having everywhere, copy the module over and rerun the tests. Don't import from sonic-bin.
- Launchers in `bin/` run Python with `-P`, so a project's own `ears/` folder can't shadow the kit's.
- Tests: `PYTHONPATH=. .venv/bin/python -m unittest tests.test_ears tests.test_wrapup`.
- `var/` holds Ears and Eyes sessions and the ding chimes, and is git-ignored.
- The repo is public (since 10 Dec 2026): no secrets, no personal media, nothing about other people. Run `guard --all` before every push.
