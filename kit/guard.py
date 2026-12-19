"""guard: before a push, check what would go out for secrets, big files, media and junk.

  guard              the current repo: staged changes and commits not yet pushed
  guard --all        every tracked file (an audit of the whole repo as it stands)
  guard --staged     only what is staged, no network (the pre-commit hook: hooks/pre-commit)
  guard PATH         another repo

Stops (exit 1) on: anything that looks like a key, token or private key; secret files (.env,
.dev.vars, *.pem, id_rsa, credentials.json, settings.local.json); files over 10 MB.
Asks you to look (exit 0) at: media files over 500 KB, above all in a public repo (other people's
media must never go into git); files over 2 MB; virtualenvs, node_modules, caches and .DS_Store;
lines that assign a password or secret to a literal.

Reads only. Secrets are shown masked. It checks what is staged and committed, not the working
tree: run it after `git add` / `git commit` and before `git push`.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

from .common import human, run

BIG_STOP = 10e6
BIG_LOOK = 2e6
MEDIA_LOOK = 500e3
MEDIA = {".wav", ".aif", ".aiff", ".flac", ".mp3", ".m4a", ".ogg", ".opus", ".mp4", ".mov", ".mkv", ".webm", ".avi",
         ".png", ".jpg", ".jpeg", ".gif", ".webp", ".tif", ".tiff", ".psd", ".exr", ".heic", ".pdf"}
# .dev.vars is Wrangler's local secrets file (plain KEY=value, so the quoted-literal rule below never sees it)
SECRET_FILES = re.compile(r"(^|/)(\.env(\.[\w.-]+)?|\.dev\.vars(\.[\w.-]+)?|[^/]*\.pem|[^/]*\.p12|id_(rsa|ed25519|ecdsa)|"
                          r"credentials\.json|settings\.local\.json|\.netrc|\.npmrc|\.pypirc|service[-_]account[^/]*\.json)$")
SECRET_OK = re.compile(r"\.(env|dev\.vars)\.(example|sample|template)$")
JUNK = re.compile(r"(^|/)(\.venv|venv|node_modules|__pycache__|\.pytest_cache|\.ipynb_checkpoints|\.wrangler)/|(^|/)\.DS_Store$")
TOKENS = [
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b")),
    ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("OpenAI-style key", re.compile(r"\bsk-(proj-)?[A-Za-z0-9_-]{32,}")),
    ("Stripe live key", re.compile(r"\b[sr]k_live_[A-Za-z0-9]{16,}")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("xAI (Grok) key", re.compile(r"\bxai-[A-Za-z0-9]{20,}")),
    ("private key", re.compile(r"-----BEGIN (RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY")),
    ("Cloudflare tunnel token", re.compile(r"\beyJhIjoi[A-Za-z0-9_-]{40,}")),
]
# BotFather's form: the bot's numeric id, a colon, the secret, with or without "bot" in front (the API address).
# One repeated letter after the colon is a placeholder, not a token (see shaped_secrets).
TELEGRAM = re.compile(r"(?<!\d)\d{6,12}:([A-Za-z0-9_-]{30,})")
# A bare random token with no prefix to know it by: 40 to 64 URL-safe characters standing alone as a value (after
# a space, quote, = or :). Python's secrets.token_urlsafe(32) gives 43 of them (the brain-search and gateway
# tokens); Cloudflare API tokens are 40. A run inside a longer base64 blob, a path or a dotted name does not count,
# and it must look like random bytes (looks_random), so long names and git hashes pass. bin/sync has the same rule.
BARE_TOKEN = re.compile(r"(?<![A-Za-z0-9_+/.-])[A-Za-z0-9_-]{40,64}(?![A-Za-z0-9_+/=.-])")
ASSIGN = re.compile(r"""(?i)(?<![a-z])(password|passwd|secret|api[_-]?key|auth[_-]?token|access[_-]?token|client[_-]?secret)\b"""
                    r"""\s*[:=]\s*['"]([^'"\s]{8,})['"]""")
PLACEHOLDER = re.compile(r"(?i)(x{4,}|your|example|changeme|placeholder|dummy|test|<|\.\.\.|\$\{|\{\{|os\.environ|getenv)")


def mask(s: str) -> str:
    return s[:4] + "…" + s[-2:] if len(s) > 8 else "…"


def looks_random(t: str) -> bool:
    """True for a string that could be random bytes in URL-safe base64: upper and lower case, two or more digits,
    about as many different characters as chance gives a string this long, and no alphabet run (ABCDEF, 012345).
    Misses about 1 real token in 100; a long name such as Win32_PerfFormattedData_PerfProc_Process is not one."""
    if not (any(c.isupper() for c in t) and any(c.islower() for c in t) and sum(c.isdigit() for c in t) >= 2):
        return False
    if len(set(t)) < 0.8 * 64 * (1 - (63 / 64) ** len(t)):
        return False
    run = longest = 1
    for a, b in zip(t, t[1:]):
        run = run + 1 if ord(b) - ord(a) == 1 else 1
        longest = max(longest, run)
    return longest < 6


def shaped_secrets(line: str) -> list[tuple[str, str]]:
    """(what it is, the text) for each secret in a line that is known by its shape alone, not by a prefix."""
    found = [("Telegram bot token", m.group(0)) for m in TELEGRAM.finditer(line) if len(set(m.group(1))) >= 6]
    return found + [(f"a bare token of {len(t)} characters", t) for t in BARE_TOKEN.findall(line) if looks_random(t)]


def git(repo: Path, *a):
    return run(["git", "-C", str(repo), *a])


def visibility(repo: Path) -> str:
    url = git(repo, "remote", "get-url", "origin").strip()
    if not url:
        return "no remote"
    m = re.search(r"github\.com[:/](.+?)(\.git)?$", url)
    if not m:
        return "unknown"
    out = run(["gh", "repo", "view", m.group(1), "--json", "visibility"], timeout=15)
    try:
        return json.loads(out)["visibility"].lower()
    except (ValueError, KeyError):
        return "unknown"


def unpushed(repo: Path) -> tuple[list[str], str]:
    """The git log arguments that select the commits not yet pushed, and a sentence saying so."""
    up = git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}").strip()
    if up:
        return [f"{up}..HEAD"], f"commits not yet on {up}"
    return ["HEAD", "--not", "--remotes"], "every commit on this branch (it has no upstream yet)"


def added_lines(repo: Path, rng: list[str]) -> list[str]:
    """Every line the commits in rng add, as git log -p shows them (bin/sync's check_outgoing reads the same)."""
    import subprocess
    r = subprocess.run(["git", "-C", str(repo), "log", "-p", "--no-color", "--format=", *rng], capture_output=True)
    return [line[1:] for line in r.stdout.decode(errors="ignore").splitlines() if line.startswith("+")]


def outgoing(repo: Path, everything: bool, staged: bool = False) -> tuple[dict[str, str], str]:
    """{path: object spec to read it from} and a sentence saying what was checked."""
    if staged:
        return {f: f":{f}" for f in git(repo, "diff", "--cached", "--name-only", "--diff-filter=AM", "-z").split("\0") if f}, "staged changes"
    if everything:
        files = git(repo, "ls-files", "-z").split("\0")
        return {f: f"HEAD:{f}" for f in files if f}, "every tracked file"
    files: dict[str, str] = {}
    rng, what = unpushed(repo)
    if git(repo, "rev-parse", "--verify", "-q", "HEAD").strip():
        args = ["log", "--format=", "--name-only", "--diff-filter=AM", "-z"] + rng
        for f in git(repo, *args).replace("\n", "\0").split("\0"):
            if f:
                files[f] = f"HEAD:{f}"
    for f in git(repo, "diff", "--cached", "--name-only", "--diff-filter=AM", "-z").split("\0"):
        if f:
            files[f] = f":{f}"
    return files, what + " and staged changes"


def blob_size(repo: Path, spec: str) -> int:
    s = git(repo, "cat-file", "-s", spec).strip()
    return int(s) if s.isdigit() else 0


def blob_text(repo: Path, spec: str) -> str | None:
    import subprocess
    r = subprocess.run(["git", "-C", str(repo), "cat-file", "-p", spec], capture_output=True)
    if r.returncode or b"\0" in r.stdout[:8000]:
        return None                          # binary or gone (deleted later in the range)
    return r.stdout.decode(errors="ignore")


BATCH_SIZE = re.compile(rb"[0-9a-f]{40,64} blob (\d+)")          # cat-file --batch-check: one line per blob
BATCH_BLOB = re.compile(rb"[0-9a-f]{40,64} blob (\d+)\n")        # cat-file --batch: the header before a blob's bytes


def batch_sizes(repo: Path, files: dict[str, str]) -> dict[str, int]:
    """blob_size for every path, from one git cat-file --batch-check. A path it cannot answer as a blob (a newline
    in its name, a missing object, a tree) gets blob_size as before."""
    ok = {f: s for f, s in files.items() if "\n" not in s}
    try:
        r = subprocess.run(["git", "-C", str(repo), "cat-file", "--batch-check", "-z"], capture_output=True,
                           input=b"".join(os.fsencode(s) + b"\0" for s in ok.values()))
        lines = r.stdout.split(b"\n") if r.returncode == 0 else []
    except OSError:
        lines = []
    if len(lines) != len(ok) + 1:            # one reply line per path, and a last empty piece
        lines = []
    sizes = {f: int(m.group(1)) for f, line in zip(ok, lines) if (m := BATCH_SIZE.fullmatch(line))}
    return {f: sizes[f] if f in sizes else blob_size(repo, s) for f, s in files.items()}


def _feed(pipe, specs: list[str]) -> None:
    """Write the specs to a cat-file --batch -z stream on its own thread, so reading the replies never waits on it."""
    with contextlib.suppress(OSError):       # git stopped reading: the reads below see that
        for s in specs:
            pipe.write(os.fsencode(s) + b"\0")
    with contextlib.suppress(OSError):
        pipe.close()


def _read_blob(out) -> bytes | None:
    """The next blob from a cat-file --batch stream, or None if the stream does not give one cleanly."""
    m = BATCH_BLOB.fullmatch(out.readline())
    if not m:
        return None
    size = int(m.group(1))
    data = out.read(size)
    return data if len(data) == size and out.read(1) == b"\n" else None


def blob_texts(repo: Path, files: list[tuple[str, str]]):
    """(path, blob_text) for each path in order. The blobs come through one git cat-file --batch stream, one at a time,
    so only one is held in memory. A path it cannot answer cleanly gets blob_text as before, from then on."""
    ok = [spec for _, spec in files if "\n" not in spec]
    proc = subprocess.Popen(["git", "-C", str(repo), "cat-file", "--batch", "-z"], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    threading.Thread(target=_feed, args=(proc.stdin, ok), daemon=True).start()
    try:
        clean = True
        for f, spec in files:
            data = None
            if clean and "\n" not in spec:
                data = _read_blob(proc.stdout)
                clean = data is not None
            if data is None:
                yield f, blob_text(repo, spec)
            else:
                yield f, None if b"\0" in data[:8000] else data.decode(errors="ignore")
    finally:
        proc.kill()
        proc.stdout.close()
        proc.wait()


def check(repo: Path, everything: bool, staged: bool = False) -> tuple[list[str], list[str], str, str, int]:
    files, what = outgoing(repo, everything, staged)
    vis = "not checked" if staged else visibility(repo)
    stop, look = [], []
    sizes = batch_sizes(repo, files)
    # the blobs read for their text: the ones below that are not too big and not media, in the same order
    texts = blob_texts(repo, [(f, files[f]) for f in sorted(files) if sizes[f] <= BIG_STOP and Path(f).suffix.lower() not in MEDIA])
    for f, spec in sorted(files.items()):
        size = sizes[f]
        if SECRET_FILES.search(f) and not SECRET_OK.search(f):
            stop.append(f"{f}: a secrets file by its name")
        if size > BIG_STOP:
            stop.append(f"{f}: {human(size)}, too big for git (Git LFS, or keep it out)")
        elif size > BIG_LOOK and Path(f).suffix.lower() not in MEDIA:
            look.append(f"{f}: {human(size)}")
        if Path(f).suffix.lower() in MEDIA and size > MEDIA_LOOK and size <= BIG_STOP:
            look.append(f"{f}: {human(size)} of media" + (" in a PUBLIC repo: is it yours to publish?" if vis == "public" else ""))
        if JUNK.search(f):
            look.append(f"{f}: belongs in .gitignore")
        if size > BIG_STOP or Path(f).suffix.lower() in MEDIA:
            continue
        _, text = next(texts)
        if not text:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            for name, rx in TOKENS:
                m = rx.search(line)
                if m:
                    stop.append(f"{f}:{n}: {name} {mask(m.group(0))}")
            for name, found in shaped_secrets(line):
                stop.append(f"{f}:{n}: {name} {mask(found)}")
            m = ASSIGN.search(line)
            # the "..." rule is for the value only: a dotted comment next to a literal must not hide it
            if m and not PLACEHOLDER.search(m.group(2)) and not PLACEHOLDER.search(line.replace("...", "")):
                look.append(f"{f}:{n}: {m.group(1)} set to a literal {mask(m.group(2))}")
    if not everything and not staged:
        # A secret committed and removed again is still in the history that a push sends: scan what the commits add.
        for line in added_lines(repo, unpushed(repo)[0]):
            for name, rx in TOKENS:
                m = rx.search(line)
                if m:
                    stop.append(f"an unpushed commit: {name} {mask(m.group(0))}")
            stop += [f"an unpushed commit: {name} {mask(found)}" for name, found in shaped_secrets(line)]
    return stop, look, what, vis, len(files)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="guard", description=__doc__.split("\n")[0])
    ap.add_argument("path", nargs="?", default=".")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--staged", action="store_true", help="only staged files, no network: for the pre-commit hook")
    a = ap.parse_args(argv)
    top = run(["git", "-C", a.path, "rev-parse", "--show-toplevel"]).strip()
    if not top:
        print(f"guard: {a.path} is not inside a git repo")
        return 1
    repo = Path(top)
    stop, look, what, vis, n = check(repo, a.all, a.staged)
    print(f"guard: {repo.name} ({vis}), checked {n} file(s): {what}\n")
    if stop:
        print("STOP, don't push:")
        print("\n".join(f"  - {s}" for s in dict.fromkeys(stop)))
    if look:
        print(("\n" if stop else "") + "Look first:")
        print("\n".join(f"  - {s}" for s in list(dict.fromkeys(look))[:40]) + ("\n  ..." if len(look) > 40 else ""))
    if not stop and not look:
        print("Nothing found. Clear to push.")
    return 1 if stop else 0


if __name__ == "__main__":
    sys.exit(main())
