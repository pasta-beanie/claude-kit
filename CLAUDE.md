# claude-kit

Commands for Claude's own use on Ben's Mac: `ears`, `checkup`, `repos`, `space`. README.md says what each does.

- Every command reads and reports. Keep it that way: no command deletes, stops, commits or fetches.
- Python stdlib only for `kit/`; `ears/` uses numpy, scipy and matplotlib from the kit's `.venv`.
- `ears/` is a copy of sonic-bin's Ears. When sonic-bin's Ears gains a measurement worth having everywhere, copy the module over and rerun the tests. Don't import from sonic-bin.
- Launchers in `bin/` run Python with `-P`, so a project's own `ears/` folder can't shadow the kit's.
- Tests: `PYTHONPATH=. .venv/bin/python -m unittest tests.test_ears`.
- `var/` holds Ears sessions and is git-ignored.
