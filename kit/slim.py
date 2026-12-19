"""slim: what every Claude session loads before you type, what it costs, and what nobody uses.

    slim               list what loads at start, its cost, its use in the last 30 days, and flags
    slim --days N      look back N days for use instead of 30
    slim off <id>      remove a flagged item (reversible); only after Ben said yes
    slim on <id>       put it back
    slim keep <id>     Ben wants it: stop flagging it (slim unkeep <id> to flag again)

Reads Claude Code transcripts in ~/.claude/projects. Costs are estimates (characters / 4).
Only local things can be switched off here (your own skills, local plugins). Connectors and
claude.ai plugins are switched off by Ben in the Claude app; slim says where.
"""
from __future__ import annotations

import calendar
import json
import os
import re
import shutil
import sys
import time
from collections import defaultdict
from pathlib import Path

HOME = Path.home()
PROJECTS = Path(os.environ.get("SLIM_PROJECTS") or HOME / ".claude" / "projects")
SKILLS = Path(os.environ.get("SLIM_SKILLS") or HOME / ".claude" / "skills")
SETTINGS = Path(os.environ.get("SLIM_SETTINGS") or HOME / ".claude" / "settings.json")
STATE = Path(os.environ.get("SLIM_STATE") or HOME / ".claude" / "slim")
FLAG_TOKENS = 300  # below this an unused item isn't worth a question
LONG_TOKENS = 2000  # an always-loaded file or hook text longer than this gets a look
BUILT_IN = ("ccd_",)  # the desktop app's own connectors; they can't be switched off
FAMILY_MIN = 3     # this many skills sharing a prefix (td-, better-) count as one family


def tokens(text: str) -> int:
    return len(text) // 4


def _records(path: Path):
    try:
        with open(path, errors="replace") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    yield r
    except OSError:
        return


def _plugin_of(name: str) -> str | None:
    """'small-business:x', 'plugin_small-business_shopify:x', 'plugin:small-business:gmail' -> small-business."""
    if name.startswith("plugin:"):
        return name.split(":")[1]
    if name.startswith("plugin_"):
        return name.split("_")[1]
    return name.split(":")[0] if ":" in name else None


def _server_key(name: str) -> str:
    """MCP server name as it appears inside tool names (mcp__<key>__tool)."""
    return name.replace(":", "_")


class Load:
    """What one session loaded at start, grouped into items a person can switch off."""

    def __init__(self):
        self.items: dict[str, dict] = {}

    def add(self, key: str, label: str, kind: str, text: str):
        it = self.items.setdefault(key, {"id": key, "label": label, "kind": kind, "tokens": 0, "uses": 0})
        it["tokens"] += tokens(text)


def startup_load(transcript: Path) -> Load | None:
    load, skill_names, families, servers = Load(), [], defaultdict(list), {}
    seen = False
    atts = [r["attachment"] for r in _records(transcript) if isinstance(r.get("attachment"), dict)]
    # connector names come in their own message; read them first so tool names can be matched to them
    atts.sort(key=lambda a: a.get("type") != "mcp_instructions_delta")
    done, names_seen = set(), set()  # after a compaction the same listings are sent again; count each once
    for a in atts:
        t = a.get("type")
        if a.get("isInitial"):
            if t in done:
                continue
            done.add(t)
        if t == "deferred_tools_delta":
            a = {**a, "addedNames": [n for n in a.get("addedNames", []) if (t, n) not in names_seen],
                 "needsAuthMcpServers": [n for n in a.get("needsAuthMcpServers") or [] if ("auth", n) not in names_seen]}
            names_seen.update((t, n) for n in a["addedNames"])
            names_seen.update(("auth", n) for n in a["needsAuthMcpServers"])
        elif t == "mcp_instructions_delta":
            pairs = [(n, b) for n, b in zip(a.get("addedNames", []), a.get("addedBlocks", [])) if (t, n) not in names_seen]
            names_seen.update((t, n) for n, _ in pairs)
            a = {**a, "addedNames": [n for n, _ in pairs], "addedBlocks": [b for _, b in pairs]}
        if t == "skill_listing" and a.get("isInitial"):
            seen = True
            for line in (a.get("content") or "").splitlines():
                m = re.match(r"- ([^\s:]+(?::[^\s:]+)*): ", line)
                if m:
                    skill_names.append((m[1], line))
        elif t == "mcp_instructions_delta":
            for name, block in zip(a.get("addedNames", []), a.get("addedBlocks", [])):
                m = re.search(r'named "([^"]+)"', block)
                servers[name] = m[1] if m else name
                p = _plugin_of(name)
                key = f"plugin:{p}" if p else f"connector:{servers[name]}"
                load.add(key, f"{p} plugin" if p else f"{servers[name]} connector", "plugin" if p else "connector", block)
                load.items[key].setdefault("keys", set()).add(_server_key(name))
        elif t == "deferred_tools_delta":
            for n in a.get("addedNames", []):
                if n.startswith("mcp__"):
                    skey = n.split("__")[1]
                    p = _plugin_of(skey) if skey.startswith("plugin_") else None
                    name = next((s for s in servers if _server_key(s) == skey), skey)
                    label = servers.get(name, name)
                    key = f"plugin:{p}" if p else f"connector:{label}"
                    load.add(key, f"{p} plugin" if p else f"{label} connector", "plugin" if p else "connector", n + "\n")
                    if not p:  # a server with no instructions block is matched to its tool calls through this key
                        load.items[key].setdefault("keys", set()).add(skey)
            for s in a.get("needsAuthMcpServers") or []:
                p = _plugin_of(s)
                if p:
                    load.add(f"plugin:{p}", f"{p} plugin", "plugin", s + ", ")
        elif t == "agent_listing_delta" and a.get("isInitial"):
            for line in a.get("addedLines", []):
                m = re.match(r"- ([^\s:]+(?::[^\s:]+)*): ", line)
                p = _plugin_of(m[1]) if m else None
                if p:
                    load.add(f"plugin:{p}", f"{p} plugin", "plugin", line)
                else:
                    load.add("agents", "agent list (yours and built-in)", "fixed", line)
        elif t == "hook_additional_context" and a.get("isStartup"):
            text = "\n".join(a.get("content") or [])
            first = next((ln.strip("#*<> ") for ln in text.splitlines() if ln.strip("#*<> ")), "hook")
            load.add(f"hook:{first[:40]}", f"start-up hook text ({a.get('hookName', 'hook')}): {first[:50]}", "hook", text)
    if not seen:
        return None
    for name, _ in skill_names:
        if not _plugin_of(name):
            families[name.split("-")[0]].append(name)
    for name, line in skill_names:
        p = _plugin_of(name)
        if p:
            load.add(f"plugin:{p}", f"{p} plugin", "plugin", line)
        elif len(families[name.split("-")[0]]) >= FAMILY_MIN:
            fam = name.split("-")[0]
            load.add(f"skills:{fam}-*", f"{fam}-* skills ({len(families[fam])})", "skills", line)
        else:
            load.add(f"skill:{name}", f"{name} skill", "skill", line)
    for p in (HOME / "Documents/claude/.claude/CLAUDE.md", HOME / ".claude/CLAUDE.md",
              PROJECTS / "-Users-ben-Documents-claude/memory/MEMORY.md"):
        if p.is_file():
            load.add(f"file:{str(p).replace(str(HOME), '~')}", str(p).replace(str(HOME), "~"), "file", p.read_text(errors="replace"))
    return load


def item_for_use(load: Load, kind: str, name: str) -> str | None:
    """Which loaded item a use of a skill, tool or agent belongs to."""
    if kind == "tool" and name.startswith("mcp__"):
        skey = name.split("__")[1]
        if skey.startswith("plugin_"):
            return f"plugin:{_plugin_of(skey)}"
        for key, it in load.items.items():
            if key.startswith("connector:") and skey in it.get("keys", ()):
                return key
        return None
    p = _plugin_of(name)
    if p:
        return f"plugin:{p}"
    fam = f"skills:{name.split('-')[0]}-*"
    return fam if fam in load.items else f"skill:{name}"


def count_uses(load: Load, since: float) -> int:
    """Adds use counts from every transcript touched since `since`. Returns how many were read."""
    # connectors are named by label; remember which tool-name keys belong to each
    for key, it in load.items.items():
        it.setdefault("keys", set())
    read = 0
    for path in PROJECTS.rglob("*.jsonl"):
        try:
            if path.stat().st_mtime < since:
                continue
        except OSError:
            continue
        read += 1
        for r in _records(path):
            a = r.get("attachment")
            if isinstance(a, dict) and a.get("type") == "mcp_instructions_delta":
                for name, block in zip(a.get("addedNames", []), a.get("addedBlocks", [])):
                    m = re.search(r'named "([^"]+)"', block)
                    key = f"connector:{m[1] if m else name}"
                    if key in load.items:
                        load.items[key]["keys"].add(_server_key(name))
            ts = r.get("timestamp")
            try:
                if ts and calendar.timegm(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")) < since:  # stamps are UTC (Z)
                    continue
            except ValueError:
                pass
            msg = r.get("message")
            content = msg.get("content") if isinstance(msg, dict) else None
            if isinstance(content, str):
                for cmd in re.findall(r"<command-name>/?([^<]+)</command-name>", content):
                    _bump(load, item_for_use(load, "skill", cmd.strip()))
                continue
            for c in content if isinstance(content, list) else []:
                if not isinstance(c, dict) or c.get("type") != "tool_use":
                    continue
                inp = c.get("input") or {}
                if c.get("name") == "Skill":
                    _bump(load, item_for_use(load, "skill", str(inp.get("skill", ""))))
                elif c.get("name") == "Agent" and _plugin_of(str(inp.get("subagent_type", ""))):
                    _bump(load, item_for_use(load, "agent", inp["subagent_type"]))
                else:
                    _bump(load, item_for_use(load, "tool", str(c.get("name", ""))))
    return read


def _bump(load: Load, key: str | None):
    if key in load.items:
        load.items[key]["uses"] += 1


def how_to_remove(it: dict) -> tuple[str, str]:
    """('auto', what slim does) or ('ben', where Ben clicks) or ('edit', what to change)."""
    kind, key = it["kind"], it["id"]
    if kind == "skill" and (SKILLS / key.split(":", 1)[1]).is_dir():
        return "auto", f"move ~/.claude/skills/{key.split(':', 1)[1]} to {STATE}/off/"
    if kind == "skills":
        fam = key.split(":", 1)[1][:-2]
        if any(SKILLS.glob(f"{fam}-*")):
            return "auto", f"move ~/.claude/skills/{fam}-* to {STATE}/off/"
    if kind == "plugin":
        p = key.split(":", 1)[1]
        if any(k.startswith(p + "@") for k in _settings().get("enabledPlugins", {})):
            return "auto", f"set {p} to off in ~/.claude/settings.json (backup kept)"
        return "ben", f"Claude app: Customize > Plugins > turn off {p}"
    if kind == "connector":
        return "ben", f"Claude app: Customize > Connectors > turn off {it['label'].removesuffix(' connector')}"
    if kind == "file":
        return "edit", "move rarely needed sections into a file that is read on demand, leaving a pointer"
    if kind == "hook":
        return "edit", "the plugin or hook that prints this; turn it off or shorten what it prints"
    return "none", ""


def _settings() -> dict:
    try:
        return json.loads(SETTINGS.read_text())
    except (OSError, ValueError):
        return {}


def kept() -> set[str]:
    try:
        return set(json.loads((STATE / "keep.json").read_text()))
    except (OSError, ValueError, TypeError):
        return set()


def keep(item_id: str, yes: bool) -> int:
    path = STATE / "keep.json"
    try:
        current = set(json.loads(path.read_text())) if path.exists() else set()
    except (OSError, ValueError, TypeError):  # damaged: writing now would wipe the whole kept list
        print(f"slim: {path} can't be read, so nothing was changed. Move it aside and try again.", file=sys.stderr)
        return 1
    ids = current | {item_id} if yes else current - {item_id}
    STATE.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(sorted(ids), indent=1) + "\n")
    os.replace(tmp, path)
    _log({"id": item_id, "keep": yes})
    print(f"{item_id} {'kept: no longer flagged' if yes else 'will be flagged again if it qualifies'}.")
    return 0


def flags(load: Load) -> list[dict]:
    out, skip = [], kept()
    for it in load.items.values():
        how, what = how_to_remove(it)
        if it["id"] in skip or how == "none" or it["tokens"] < FLAG_TOKENS or it["label"].startswith(BUILT_IN):
            continue
        if it["kind"] in ("file", "hook"):
            if it["tokens"] >= LONG_TOKENS:
                out.append({**it, "how": how, "what": what, "why": "loaded every session; long"})
        elif it["uses"] == 0:
            out.append({**it, "how": how, "what": what, "why": "not used in the look-back window"})
    return sorted(out, key=lambda f: -f["tokens"])


def latest_transcript() -> Path | None:
    def mtime(p):
        try:
            return p.stat().st_mtime
        except OSError:
            return 0
    paths = sorted(PROJECTS.rglob("*.jsonl"), key=mtime, reverse=True)
    for p in paths[:40]:
        if startup_load(p):
            return p
    return None


def _log(entry: dict):
    STATE.mkdir(parents=True, exist_ok=True)
    with open(STATE / "log.jsonl", "a") as f:
        f.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), **entry}) + "\n")


def switch(item_id: str, on: bool) -> int:
    off_dir = STATE / "off"
    if item_id.startswith(("skill:", "skills:")):
        kind, pattern = item_id.split(":", 1)
        # only a plain name, or a family "<prefix>-*": never a path or another glob
        ok = re.fullmatch(r"[a-z0-9][a-z0-9_.-]*" + (r"-\*" if kind == "skills" else ""), pattern)
        if not ok or ".." in pattern:
            print(f"slim: {item_id!r} is not a skill id `slim` printed", file=sys.stderr)
            return 2
        src, dst = (off_dir, SKILLS) if on else (SKILLS, off_dir)
        moved = [p for p in src.glob(pattern) if p.is_dir() and p.parent == src]
        if not moved:
            print(f"slim: nothing called {pattern} in {src}", file=sys.stderr)
            return 1
        clash = [p.name for p in moved if (dst / p.name).exists()]
        if clash:
            print(f"slim: {', '.join(clash)} already in {dst}; nothing moved", file=sys.stderr)
            return 1
        dst.mkdir(parents=True, exist_ok=True)
        for p in moved:
            shutil.move(str(p), str(dst / p.name))
        _log({"id": item_id, "on": on, "moved": [p.name for p in moved]})
        print(f"{'Restored' if on else 'Switched off'}: {', '.join(p.name for p in moved)}. Takes effect in new sessions.")
        return 0
    if item_id.startswith("plugin:"):
        p = item_id.split(":", 1)[1]
        s = _settings()
        keys = [k for k in s.get("enabledPlugins", {}) if k.startswith(p + "@")]
        if not keys:
            print(f"slim: {p} is not a local plugin. Switch it {'on' if on else 'off'} in the Claude app "
                  "(Customize > Plugins).", file=sys.stderr)
            return 1
        backup = SETTINGS.with_name(SETTINGS.name + ".bak-slim")
        if not backup.exists():  # keep the first backup: it is the state before slim ever touched it
            shutil.copy2(SETTINGS, backup)
        s = _settings()  # re-read right before writing, in case the app just changed it
        for k in keys:
            s["enabledPlugins"][k] = on
        tmp = SETTINGS.with_suffix(".tmp-slim")
        tmp.write_text(json.dumps(s, indent=2) + "\n")
        shutil.copymode(SETTINGS, tmp)
        tmp.replace(SETTINGS)
        _log({"id": item_id, "on": on, "plugins": keys})
        print(f"{p} switched {'on' if on else 'off'}. Takes effect in new sessions.")
        return 0
    print(f"slim: {item_id} can't be switched here; `slim` says where to change it.", file=sys.stderr)
    return 1


def main(argv: list[str]) -> int:
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__.strip())
        return 0
    if argv[:1] in (["keep"], ["unkeep"]):
        if len(argv) != 2:
            print(f"usage: slim {argv[0]} <id>", file=sys.stderr)
            return 2
        return keep(argv[1], argv[0] == "keep")
    if argv[:1] in (["off"], ["on"]):
        if len(argv) != 2:
            print(f"usage: slim {argv[0]} <id>", file=sys.stderr)
            return 2
        return switch(argv[1], argv[0] == "on")
    days = 30
    if argv[:1] == ["--days"] and len(argv) == 2 and argv[1].isdigit():
        days = int(argv[1])
    elif argv:
        print("usage: slim [--days N] | slim off|on|keep|unkeep <id>", file=sys.stderr)
        return 2
    t = latest_transcript()
    if not t:
        print("slim: no recent transcript records what loads at start.", file=sys.stderr)
        return 1
    load = startup_load(t)
    read = count_uses(load, time.time() - days * 86400)
    items = sorted(load.items.values(), key=lambda i: -i["tokens"])
    total = sum(i["tokens"] for i in items)
    print(f"Loaded at the start of every session: about {total:,} tokens you can see and change "
          f"(plus Claude Code's own fixed instructions).\nUse counted over {read} sessions in the last {days} days.\n")
    for i in items[:15]:
        uses = f"{i['uses']:>4} uses" if i["kind"] not in ("file", "hook", "fixed") else "  always "
        print(f"  {i['tokens']:>6,}  {uses}  {i['label']}")
    fl = flags(load)
    print(f"\nFlags ({len(fl)}): ask Ben, then `slim off <id>` or do what it says; `slim keep <id>` if he wants it")
    for f in fl:
        print(f"  [{f['id']}]  ~{f['tokens']:,} tokens, {f['why']}\n      -> {f['what']}")
    if not fl:
        print("  none")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
