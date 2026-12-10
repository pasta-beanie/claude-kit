"""Where Ears keeps its sessions and comparisons.

Default: the kit's own var/ears (git-ignored), so listening never drops files into a project repo.
Set EARS_DIR to put them somewhere else.
"""
from __future__ import annotations

import os
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
EARS_DIR = Path(os.environ.get("EARS_DIR") or KIT / "var" / "ears")
