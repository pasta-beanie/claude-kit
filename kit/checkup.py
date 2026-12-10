"""checkup: the state of this Mac in one screen, before starting or after finishing heavy work.

  checkup            disk, memory, load, battery and heat, busy processes, servers listening,
                     processes running from the workspace, Claude worktrees
  checkup --json     the same as data

Reads only. It never stops or changes anything.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from .common import WORKSPACE, human, run, short


def disk() -> dict:
    u = shutil.disk_usage(Path.home())
    return {"free_gb": u.free / 1e9, "total_gb": u.total / 1e9, "used_pct": 100 * u.used / u.total}


def memory() -> dict:
    out = {}
    m = re.search(r"free percentage:\s*(\d+)%", run(["memory_pressure", "-Q"]))
    if m:
        out["free_pct"] = int(m.group(1))
    s = re.search(r"used = ([\d.]+)M", run(["sysctl", "vm.swapusage"]))
    if s:
        out["swap_used_gb"] = float(s.group(1)) / 1024
    out["total_gb"] = int(run(["sysctl", "-n", "hw.memsize"]) or 0) / 2**30
    return out


def load() -> dict:
    one, five, fifteen = os.getloadavg()
    return {"load_1m": one, "load_5m": five, "cpus": os.cpu_count()}


def power() -> dict:
    out = {}
    b = run(["pmset", "-g", "batt"])
    m = re.search(r"(\d+)%;\s*([^;]+);", b)
    if m:
        out["battery_pct"] = int(m.group(1))
        out["battery_state"] = m.group(2).strip()
    out["on_ac"] = "AC Power" in b
    t = run(["pmset", "-g", "therm"])
    lim = re.search(r"CPU_Speed_Limit\s*=\s*(\d+)", t)
    out["cpu_speed_limit"] = int(lim.group(1)) if lim else 100
    out["thermal_warning"] = "No thermal warning level has been recorded" not in t and "thermal warning" in t.lower()
    return out


def processes() -> list[dict]:
    rows = []
    names = {}
    for line in run(["ps", "-Ao", "pid=,comm="]).splitlines():
        pid, _, comm = line.strip().partition(" ")
        names[pid] = Path(comm.strip()).name
    for line in run(["ps", "-Ao", "pid=,pcpu=,rss=,etime=,args="]).splitlines():
        parts = line.split(None, 4)
        if len(parts) < 5:
            continue
        pid, cpu, rss, etime, args = parts
        rows.append({"pid": int(pid), "cpu": float(cpu), "mem_mb": int(rss) / 1024, "running": etime, "args": args,
                     "name": names.get(pid, short(args, 30))})
    return rows


def cwd_of(pid: int) -> str | None:
    out = run(["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"])
    for line in out.splitlines():
        if line.startswith("n"):
            return line[1:]
    return None


def listening(procs: dict[int, dict]) -> list[dict]:
    seen, rows = set(), []
    for line in run(["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-Fpcn"]).splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("c"):
            cmd = line[1:]
        elif line.startswith("n"):
            port = line.rsplit(":", 1)[-1]
            if (pid, port) in seen:
                continue
            seen.add((pid, port))
            rows.append({"port": int(port) if port.isdigit() else port, "pid": pid, "command": cmd,
                         "cwd": cwd_of(pid), "running": procs.get(pid, {}).get("running")})
    return sorted(rows, key=lambda r: (r["port"] if isinstance(r["port"], int) else 1 << 20))


def workspace_procs(procs: list[dict]) -> list[dict]:
    ws = str(WORKSPACE)
    me = os.getpid()
    out = []
    for p in procs:
        if p["pid"] == me or "checkup" in p["args"]:
            continue
        if ws in p["args"] and not p["args"].startswith(("/bin/zsh", "zsh", "/bin/bash", "bash", "-zsh")):
            out.append(p)
    return out


def worktrees() -> list[dict]:
    out = []
    for wt in WORKSPACE.glob("**/.claude/worktrees/*"):
        if "_archive" in wt.parts or not wt.is_dir():
            continue
        age_days = (time.time() - wt.stat().st_mtime) / 86400
        out.append({"path": str(wt.relative_to(WORKSPACE)), "age_days": age_days})
    return sorted(out, key=lambda r: -r["age_days"])


def gather() -> dict:
    procs = processes()
    by_pid = {p["pid"]: p for p in procs}
    return {
        "disk": disk(), "memory": memory(), "load": load(), "power": power(),
        "top_cpu": sorted(procs, key=lambda p: -p["cpu"])[:5],
        "top_mem": sorted(procs, key=lambda p: -p["mem_mb"])[:5],
        "listening": listening(by_pid),
        "workspace": workspace_procs(procs),
        "worktrees": worktrees(),
    }


def report(S: dict) -> str:
    d, m, l, p = S["disk"], S["memory"], S["load"], S["power"]
    warn = []
    L = []
    L.append(f"Disk     {d['free_gb']:.0f} GB free of {d['total_gb']:.0f} GB ({d['used_pct']:.0f}% used)")
    if d["free_gb"] < 20:
        warn.append(f"disk is getting full ({d['free_gb']:.0f} GB free): run  space --hogs")
    if "free_pct" in m:
        L.append(f"Memory   {m['free_pct']}% free of {m['total_gb']:.0f} GB, swap used {m.get('swap_used_gb', 0):.1f} GB")
        if m["free_pct"] < 15 or m.get("swap_used_gb", 0) > 4:
            warn.append("memory is tight: close something heavy before a big render or build")
    L.append(f"Load     {l['load_1m']:.1f} now, {l['load_5m']:.1f} over 5 min, on {l['cpus']} cores")
    if l["load_5m"] > l["cpus"]:
        warn.append("the CPU has been saturated for 5 minutes")
    batt = f"{p['battery_pct']}% ({p['battery_state']})" if "battery_pct" in p else "no battery"
    L.append(f"Power    {batt}, {'on charger' if p['on_ac'] else 'on battery'}, CPU speed limit {p['cpu_speed_limit']}%")
    if p["cpu_speed_limit"] < 100:
        warn.append(f"the Mac is hot and throttled to {p['cpu_speed_limit']}%")
    if not p["on_ac"] and p.get("battery_pct", 100) < 25:
        warn.append("battery low and unplugged: avoid long renders")

    L.append("\nBusiest   " + "; ".join(f"{x['name']} {x['cpu']:.0f}%" for x in S["top_cpu"][:3]))
    L.append("Biggest   " + "; ".join(f"{x['name']} {human(x['mem_mb'] * 1.048576e6)}" for x in S["top_mem"][:3]))

    L.append("\nListening on ports")
    for r in S["listening"]:
        where = r["cwd"] or "?"
        if where.startswith(str(WORKSPACE)):
            where = "workspace/" + str(Path(where).relative_to(WORKSPACE))
        L.append(f"  {r['port']:>6}  pid {r['pid']:<6} {r['command'][:14]:<14} up {r['running'] or '?':<11} {where}")
    if not S["listening"]:
        L.append("  none")

    L.append("\nRunning from the workspace")
    for x in S["workspace"]:
        L.append(f"  pid {x['pid']:<6} up {x['running']:<11} {x['cpu']:>4.0f}% {human(x['mem_mb'] * 1.048576e6):>7}  "
                 f"{short(x['args'], 90)}")
    if not S["workspace"]:
        L.append("  none")

    wt = S["worktrees"]
    if wt:
        old = [w for w in wt if w["age_days"] > 7]
        L.append(f"\nClaude worktrees: {len(wt)}" + (f", {len(old)} untouched for over a week" if old else ""))
        for w in wt[:8]:
            L.append(f"  {w['age_days']:>4.0f} d  {w['path']}")
    if warn:
        L.insert(0, "Attention: " + "; ".join(warn) + "\n")
    else:
        L.insert(0, "All clear.\n")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="checkup", description=__doc__.split("\n")[0])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    S = gather()
    print(json.dumps(S, indent=1, default=str) if a.json else report(S))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
