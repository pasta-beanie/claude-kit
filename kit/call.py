"""call: structured voice calls between Ben and Claude (Ben, 15 Dec 2026: "a more official call format").

  call agenda "topic"     write a call sheet (agenda from the job board and cortex) and print it
  call ask "topic"        Claude asks Ben for a call. Talking points come on stdin, one per line
                          (required: Claude prepares, leads, Ben just responds). Writes the sheet, then
                          sends Ben a Telegram voice note with the points as its caption
  call last               print the newest call sheet's path (for writing the minutes after)

The call itself happens in the Claude app's voice call. After it, Claude fills in the sheet's
Decisions and Actions (see the `call` skill). Sheets live in the private workspace, never in this repo.
"""
from __future__ import annotations

import re
import subprocess
import sys
import time
from pathlib import Path

WORKSPACE = Path.home() / "Documents" / "claude"
CALLS = WORKSPACE / ".claude" / "calls"
CORTEX = WORKSPACE / "brain" / "cli" / "cortex.py"
JOBS = WORKSPACE / ".claude" / "factory" / "jobs.py"
WAITING_STATES = ("planning", "queued", "blocked", "waiting")


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:40] or "call"


def section(text: str, heading: str) -> list[str]:
    """Bullet lines under a '## heading' in markdown, up to the next heading."""
    out, inside = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line[3:].strip().lower() == heading.lower()
            continue
        if inside and line.strip().startswith("- "):
            out.append(line.strip()[2:])
    return out


def open_jobs(listing: str) -> list[str]:
    """Job board rows that still need something: 'job N [state] title'."""
    out = []
    for line in listing.splitlines():
        m = re.match(r"\s*(\d+)\s+(\w+)\s+\S+\s+\d+\s+\S+\s+(.*)", line)
        if m and m.group(2) in WAITING_STATES:
            out.append(f"job {m.group(1)} [{m.group(2)}] {m.group(3).strip()}")
    return out


def build_sheet(topic: str, questions: list[str], jobs: list[str], when: str, points: list[str] | None = None) -> str:
    q = "\n".join(f"- {x}" for x in questions) or "- (nothing open)"
    j = "\n".join(f"- {x}" for x in jobs) or "- (board is clear)"
    tp = ""
    if points:
        tp = "## Talking points (Claude leads, Ben responds)\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(points, 1)) + "\n\n"
    return (
        f"# Call: {topic}\n\n{when}\n\n{tp}"
        f"## Agenda\n1. {topic}\n2. Anything waiting on Ben (below)\n3. Decisions read back, then close\n\n"
        f"## Waiting on Ben\n{q}\n\n## Job board\n{j}\n\n"
        "## Decisions\n- (filled in after the call)\n\n## Actions\n- (filled in after the call)\n"
    )


def short_caption(topic: str, questions: list[str], limit: int = 900, points: list[str] | None = None) -> str:
    lines = [f"Call about: {topic}"]
    if points:
        lines.append("My talking points (I'll lead, you just respond):")
        lines += [f"{i}. {p[:160]}" for i, p in enumerate(points[:6], 1)]
        return "\n".join(lines)[:limit]
    lines.append("Agenda: 1) the topic 2) what's waiting on you 3) decisions, close")
    if questions:
        lines.append("Waiting on you:")
        lines += [f"- {q[:120]}" for q in questions[:5]]
    return "\n".join(lines)[:limit]


def _run(args: list[str]) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=60, cwd=WORKSPACE).stdout
    except Exception:
        return ""


def gather() -> tuple[list[str], list[str]]:
    questions = section(_run(["python3", str(CORTEX)]), "Open questions and decisions")
    jobs = open_jobs(_run(["python3", str(JOBS), "list"]))
    return questions, jobs


def write_sheet(topic: str, points: list[str] | None = None) -> tuple[Path, list[str]]:
    questions, jobs = gather()
    CALLS.mkdir(parents=True, exist_ok=True)
    path = CALLS / f"{time.strftime('%Y-%m-%d-%H%M')}-{slug(topic)}.md"
    path.write_text(build_sheet(topic, questions, jobs, time.strftime("%d %b %Y, %H:%M"), points))
    return path, questions


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 1
    cmd, rest = argv[0], " ".join(argv[1:]).strip()
    if cmd == "last":
        sheets = sorted(CALLS.glob("*.md"))
        if not sheets:
            print("call: no call sheets yet", file=sys.stderr)
            return 1
        print(sheets[-1])
        return 0
    if cmd not in ("agenda", "ask"):
        print(f"call: unknown command {cmd!r} (agenda, ask, last)", file=sys.stderr)
        return 1
    if not rest:
        print(f'call: say what the call is about: call {cmd} "topic"', file=sys.stderr)
        return 1
    points = None
    if cmd == "ask":
        points = [] if sys.stdin.isatty() else [l.strip().lstrip("-* ").strip() for l in sys.stdin.read().splitlines()]
        points = [p for p in points if p]
        if not points:
            print('call: prepare talking points first, one per line on stdin: printf "point 1\\npoint 2\\n" | call ask "topic"', file=sys.stderr)
            return 1
    path, questions = write_sheet(rest, points)
    print(path.read_text())
    print(f"call sheet: {path}")
    if cmd == "ask":
        from kit import tell
        spoken = f"Hey Ben, can we hop on a quick call about {rest}? The agenda's in the caption. Open the Claude app and start a voice call when you're free."
        return tell.send(spoken, voice=True, caption=short_caption(rest, questions, points=points))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
