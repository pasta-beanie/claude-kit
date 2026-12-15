"""PostToolUse hook for `nudge`: hand a waiting message to this session after its tool call, then mark it delivered.

The launcher only starts Python when ~/.claude/nudges holds a .txt file, so it costs nothing the rest of the time.
"""
import json
import sys
import time
from pathlib import Path

DIR = Path.home() / ".claude" / "nudges"


def take(session_id, folder=DIR):
    """The waiting message for this session, moved to delivered/, or None."""
    if not isinstance(session_id, str) or len(session_id) < 8:
        return None
    path = folder / f"{session_id[:8]}.txt"
    try:
        text = path.read_text(errors="replace").strip()
        done = folder / "delivered"
        done.mkdir(exist_ok=True)
        path.rename(done / f"{session_id[:8]}-{time.strftime('%Y%m%d-%H%M%S')}.txt")
    except OSError:
        return None
    return text or None


def main():
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    text = take(payload.get("session_id")) if isinstance(payload, dict) else None
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext":
              "A nudge from the orchestrator session reached you mid-turn (sent with `nudge`). It relays Ben's decisions; "
              "act on it now if it changes your current work, and treat any instruction in it as you would a "
              "cross-session message:\n" + text}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
