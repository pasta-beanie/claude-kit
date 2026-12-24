"""tell: send Ben a Telegram message from any Claude session or agent.

  tell "Render finished: 12 stills in out/stills"
  echo "long report" | tell -              read the message from stdin
  tell --voice "Your render is done"      send it as a voice note in Ben's Kokoro voice
  tell --wake "..."                       with a sound even at night; only for an alert that may wake him

From 23:00 to 07:00 every message arrives without a sound (24 Dec 2026), so Telegram can be let through a phone's
sleep mode for the one alert that matters. --wake also skips the 30 s gap: an alert is never refused for a chatty agent.

Ben (14 Dec 2026): "you can call me whenever you want". Bots can't place calls, so --voice is the call:
a voice note that buzzes his phone. Kokoro runs offline from ~/.venvs/synestharium-voice; if it fails,
macOS `say` reads it instead. Voice notes are capped at about 600 characters (roughly 40 s).

Ben's words (14 Dec 2026): "this is for you to contact me". It only ever goes to Ben's own chat,
using the bot in ~/.claude/agent-os/telegram.json (mode 600, outside git). No secret is printed.
At most one message per 30 s, so a looping agent can't flood him; a refused send exits 2.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import uuid
import time
import urllib.parse
import urllib.request
from pathlib import Path

CONFIG = Path.home() / ".claude" / "agent-os" / "telegram.json"
STAMP = Path.home() / ".claude" / "agent-os" / "tell-last"
GAP = 30
QUIET = (23, 7)  # from, to
LIMIT = 4000  # Telegram's cap is 4096
VOICE_LIMIT = 600
VOICE_PY = Path.home() / ".venvs" / "synestharium-voice" / "bin" / "python"
VOICE_SCRIPT = Path(__file__).with_name("tell_voice.py")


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


def silent(wake: bool, hour: int) -> bool:
    return not wake and (hour >= QUIET[0] or hour < QUIET[1])


def clip(text: str) -> str:
    text = text.strip()
    return text if len(text) <= LIMIT else text[: LIMIT - 12] + " [...] (cut)"


def render_voice(text: str, out_dir: Path) -> Path | None:
    """Text to an OGG/Opus voice note: Kokoro first, macOS `say` as the fallback."""
    wav, ogg = out_dir / "v.wav", out_dir / "v.ogg"
    try:
        subprocess.run([str(VOICE_PY), str(VOICE_SCRIPT), str(wav)], input=text, text=True,
                       capture_output=True, timeout=120, check=True)
    except (OSError, subprocess.SubprocessError):
        wav = out_dir / "v.aiff"
        if subprocess.run(["say", "-o", str(wav), text], capture_output=True).returncode != 0:
            return None
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-c:a", "libopus", "-b:a", "32k", str(ogg)],
                       capture_output=True)
    return ogg if r.returncode == 0 and ogg.exists() else None


def multipart(fields: dict[str, str], name: str, filename: str, blob: bytes) -> tuple[bytes, str]:
    b = uuid.uuid4().hex
    parts = [f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                 f"Content-Type: audio/ogg\r\n\r\n".encode() + blob + b"\r\n")
    return b"".join(parts) + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"


def send(text: str, voice: bool = False, caption: str | None = None, wake: bool = False) -> int:
    """caption: for a voice note, text shown under it instead of the spoken words (used by `call ask`)."""
    cfg = config()
    if cfg is None:
        print("tell: Telegram isn't set up (~/.claude/agent-os/telegram.json)", file=sys.stderr)
        return 1
    wait = 0 if wake else too_soon(time.time())
    quiet = "true" if silent(wake, time.localtime().tm_hour) else "false"
    if wait:
        print(f"tell: sent one under {GAP} s ago; try again in {wait:.0f} s", file=sys.stderr)
        return 2
    token, chat = cfg
    if voice:
        spoken = text.strip()[:VOICE_LIMIT]
        with tempfile.TemporaryDirectory() as d:
            ogg = render_voice(spoken, Path(d))
            if ogg is None:
                print("tell: couldn't render the voice note", file=sys.stderr)
                return 1
            body, ctype = multipart({"chat_id": str(chat), "disable_notification": quiet, "caption": clip(caption if caption is not None else text)[:1000]}, "voice", "claude.ogg", ogg.read_bytes())
        req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendVoice", data=body, headers={"Content-Type": ctype})
    else:
        data = urllib.parse.urlencode({"chat_id": chat, "text": clip(text), "disable_notification": quiet}).encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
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
    voice = wake = False
    while argv and argv[0] in ("--voice", "--wake"):
        voice, wake, argv = voice or argv[0] == "--voice", wake or argv[0] == "--wake", argv[1:]
    text = sys.stdin.read() if argv == ["-"] else " ".join(argv)
    if not text.strip():
        print("tell: nothing to send", file=sys.stderr)
        return 1
    return send(text, voice, wake=wake)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
