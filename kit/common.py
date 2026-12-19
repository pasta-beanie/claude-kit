"""Shared bits for the kit's commands."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

WORKSPACE = Path(os.environ.get("CLAUDE_WORKSPACE") or Path.home() / "Documents" / "claude")
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".cache", "site-packages", ".next", "dist", "build"}


def inside_workspace(path) -> bool:
    """True for the workspace folder or anything under it. A plain string prefix also matches a sibling such as claude-old."""
    return bool(path) and (Path(path) == WORKSPACE or WORKSPACE in Path(path).parents)


def run(cmd: list[str], cwd=None, timeout: float = 20) -> str:
    """Output of a command, or '' if it fails. Never raises."""
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB", "MB") else f"{n:.1f} {unit}"
        n /= 1000
    return f"{n:.1f} TB"


def short(args: str, n: int = 40) -> str:
    """A process's command line, shortened: the program name, then what fits."""
    parts = args.split()
    if not parts:
        return args
    prog = Path(parts[0]).name
    rest = " ".join(p if "/" not in p else Path(p).name for p in parts[1:])
    s = f"{prog} {rest}".strip()
    return s if len(s) <= n else s[: n - 1] + "…"
