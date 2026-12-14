"""guard: before a push, check what would go out for secrets, big files, media and junk.

  guard              the current repo: staged changes and commits not yet pushed
  guard --all        every tracked file (an audit of the whole repo as it stands)
  guard --staged     only what is staged, no network (the pre-commit hook: hooks/pre-commit)
  guard PATH         another repo

Stops (exit 1) on: anything that looks like a key, token or private key; secret files (.env,
*.pem, id_rsa, credentials.json, settings.local.json); files over 10 MB.
Asks you to look (exit 0) at: media files over 500 KB, above all in a public repo (other people's
media must never go into git); files over 2 MB; virtualenvs, node_modules, caches and .DS_Store;
lines that assign a password or secret to a literal.

Reads only. Secrets are shown masked. It checks what is staged and committed, not the working
tree: run it after `git add` / `git commit` and before `git push`.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from .common import human, run

BIG_STOP = 10e6
BIG_LOOK = 2e6
MEDIA_LOOK = 500e3
MEDIA = {".wav", ".aif", ".aiff", ".flac", ".mp3", ".m4a", ".ogg", ".opus", ".mp4", ".mov", ".mkv", ".webm", ".avi",
         ".png", ".jpg", ".jpeg", ".gif", ".webp", ".tif", ".tiff", ".psd", ".exr", ".heic", ".pdf"}
SECRET_FILES = re.compile(r"(^|/)(\.env(\.[\w.-]+)?|[^/]*\.pem|[^/]*\.p12|id_(rsa|ed25519|ecdsa)|credentials\.json|"
                          r"settings\.local\.json|\.netrc|\.npmrc|\.pypirc|service[-_]account[^/]*\.json)$")
SECRET_OK = re.compile(r"\.env\.(example|sample|template)$")
JUNK = re.compile(r"(^|/)(\.venv|venv|node_modules|__pycache__|\.pytest_cache|\.ipynb_checkpoints)/|(^|/)\.DS_Store$")
TOKENS = [
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b")),
    ("Anthropic key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("OpenAI-style key", re.compile(r"\bsk-(proj-)?[A-Za-z0-9_-]{32,}")),
    ("Stripe live key", re.compile(r"\b[sr]k_live_[A-Za-z0-9]{16,}")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("private key", re.compile(r"-----BEGIN (RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY")),
    ("Cloudflare tunnel token", re.compile(r"\beyJhIjoi[A-Za-z0-9_-]{40,}")),
]
ASSIGN = re.compile(r"""(?i)\b(password|passwd|secret|api[_-]?key|auth[_-]?token|access[_-]?token|client[_-]?secret)\b"""
                    r"""\s*[:=]\s*['"]([^'"\s]{8,})['"]""")
PLACEHOLDER = re.compile(r"(?i)(x{4,}|your|example|changeme|placeholder|dummy|test|<|\$\{|\{\{|os\.environ|getenv)")


def mask(s: str) -> str:
    return s[:4] + "…" + s[-2:] if len(s) > 8 else "…"


def git(repo: Path, *a, text=True):
    return run(["git", "-C", str(repo), *a]) if text else None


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


def outgoing(repo: Path, everything: bool, staged: bool = False) -> tuple[dict[str, str], str]:
    """{path: object spec to read it from} and a sentence saying what was checked."""
    if staged:
        return {f: f":{f}" for f in git(repo, "diff", "--cached", "--name-only", "--diff-filter=AM", "-z").split("\0") if f}, "staged changes"
    if everything:
        files = git(repo, "ls-files", "-z").split("\0")
        return {f: f"HEAD:{f}" for f in files if f}, "every tracked file"
    files: dict[str, str] = {}
    up = git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}").strip()
    if up:
        rng, what = f"{up}..HEAD", f"commits not yet on {up}"
    else:
        rng, what = "HEAD", "every commit on this branch (it has no upstream yet)"
        rng = "HEAD --not --remotes"
    if git(repo, "rev-parse", "--verify", "-q", "HEAD").strip():
        args = ["log", "--format=", "--name-only", "--diff-filter=AM", "-z"] + rng.split()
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


def check(repo: Path, everything: bool, staged: bool = False) -> tuple[list[str], list[str], str, str, int]:
    files, what = outgoing(repo, everything, staged)
    vis = "not checked" if staged else visibility(repo)
    stop, look = [], []
    for f, spec in sorted(files.items()):
        size = blob_size(repo, spec)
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
        text = blob_text(repo, spec)
        if not text:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            for name, rx in TOKENS:
                m = rx.search(line)
                if m:
                    stop.append(f"{f}:{n}: {name} {mask(m.group(0))}")
            m = ASSIGN.search(line)
            if m and not PLACEHOLDER.search(m.group(2)) and not PLACEHOLDER.search(line):
                look.append(f"{f}:{n}: {m.group(1)} set to a literal {mask(m.group(2))}")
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
