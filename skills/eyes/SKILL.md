---
name: eyes
description: Look at a video or image file before describing, judging or shipping it. Use after rendering any video, animation, generative visual, screen recording or still, and whenever the user asks whether a render looks right, loops cleanly, has black or frozen frames, cuts or flashing. Produces a contact sheet and measured facts.
---

# Eyes

You cannot judge a render from the code that made it. Run this, then open the pictures it writes.

## Set up once

The tools live in the claude-kit repo and run from their own virtual environment. They need a recent Python (tested on 3.14; the pinned numpy, scipy and matplotlib will not install on old ones) and `ffmpeg` on the PATH. Nothing is installed outside the folder.

```bash
[ -d ~/.claude-kit ] || git clone https://github.com/pasta-beanie/claude-kit ~/.claude-kit
[ -x ~/.claude-kit/.venv/bin/python ] || (cd ~/.claude-kit && python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt)
```

Do not run the repo's `install.sh`: it links a dozen other personal commands onto the PATH.

## Look

```bash
~/.claude-kit/bin/eyes render.mp4                      # 12-frame contact sheet, timeline, summary
~/.claude-kit/bin/eyes render.mov --frames 24 --start 10 --seconds 30
~/.claude-kit/bin/eyes still.png                       # size, brightness, contrast, clipping, main colours
```

It prints a summary and the folder it wrote (`~/.claude-kit/var/eyes/<time>_<name>/`, or `$EYES_DIR`): `summary.md`, `sheet.png`, and `timeline.png` for video or `palette.png` for an image.

Then read `sheet.png` and `timeline.png` with your image tool. The numbers tell you where to look; the pictures tell you what is there.

## What the summary gives

Brightness, contrast, motion and colourfulness over time; a steady brightness pulse if there is one; cuts; black stretches; frozen stretches of a second or more; and a rough flash check.

## Limits

- The flash check is rough and is not a certified photosensitivity test.
- "Frozen" means very little motion across the whole frame. A small moving detail on a still background can be reported as frozen, so check the sheet.
- Tested on macOS. Linux should work; Windows is untested.
