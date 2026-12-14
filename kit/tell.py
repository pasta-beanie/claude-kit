"""tell: send Ben a Telegram message from any Claude session or agent.

  tell "Render finished: 12 stills in out/stills"
  echo "long report" | tell -              read the message from stdin

Ben's words (14 Dec 2026): "this is for you to contact me". It only ever goes to Ben's own chat,
using the bot in ~/.claude/agent-os/telegram.json (mode 600, outside git). No secret is printed.
At most one message per 30 s, so a looping agent can't flood him; a refused send exits 2.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

CONFIG = Path.home() / ".claude" / "agent-os" / "telegram.json"
STAMP = Path.home() / ".claude" / "agent-os" / "tell-last"
GAP = 30
LIMIT = 4000  # Telegram's cap is 4096


def config(path: Path = CONFIG) -> tuple[str, int] | None:
    try:
        c = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    token, chat = c.get("token", ""), c.get("chat_id", 0)
    if ":" not in token or not isinstance(chat, int) or chat == 0:
        return None
    return token, chat


def too_soon(now: float, stamp: Path = STAMP) -> float:
    """Seconds left to wait, 0 when a send is allowed."""
    try:
        last = float(stamp.read_text())
    except (OSError, ValueError):
        return 0.0
    return max(0.0, GAP - (now - last))


def clip(text: str) -> str:
    text = text.strip()
    return text if len(text) <= LIMIT else text[: LIMIT - 12] + " [...] (cut)"


def send(text: str) -> int:
    cfg = config()
    if cfg is None:
        print("tell: Telegram isn't set up (~/.claude/agent-os/telegram.json)", file=sys.stderr)
        return 1
    wait = too_soon(time.time())
    if wait:
        print(f"tell: sent one under {GAP} s ago; try again in {wait:.0f} s", file=sys.stderr)
        return 2
    token, chat = cfg
    data = urllib.parse.urlencode({"chat_id": chat, "text": clip(text)}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=10) as r:
            ok = json.load(r).get("ok")
    except Exception as e:  # never echo the URL: it holds the token
        print(f"tell: send failed ({type(e).__name__})", file=sys.stderr)
        return 1
    if not ok:
        print("tell: Telegram refused the message", file=sys.stderr)
        return 1
    STAMP.write_text(str(time.time()))
    print("tell: sent")
    return 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 1
    text = sys.stdin.read() if argv == ["-"] else " ".join(argv)
    if not text.strip():
        print("tell: nothing to send", file=sys.stderr)
        return 1
    return send(text)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
