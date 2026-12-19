"""checkup: the state of this machine (Mac or Windows PC) in one screen, before starting or after finishing heavy work.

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

from .common import WORKSPACE, human, inside_workspace, run, short

WINDOWS = os.name == "nt"

# One PowerShell call gathers everything Windows needs (each extra call costs about a second).
_WIN_PS = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$now = Get-Date
$p = Get-CimInstance Win32_Process | ForEach-Object { @{ pid = $_.ProcessId; name = $_.Name; args = $_.CommandLine;
     rss = $_.WorkingSetSize; up = $(if ($_.CreationDate) { [int]($now - $_.CreationDate).TotalSeconds } else { 0 }) } }
$c = Get-CimInstance Win32_PerfFormattedData_PerfProc_Process | ForEach-Object { @{ pid = $_.IDProcess; cpu = $_.PercentProcessorTime } }
$l = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | ForEach-Object { @{ port = $_.LocalPort; pid = $_.OwningProcess } }
$cpu = (Get-CimInstance Win32_Processor | Measure-Object LoadPercentage -Average).Average
$pf = (Get-CimInstance Win32_PageFileUsage | Measure-Object CurrentUsage -Sum).Sum
$b = Get-CimInstance Win32_Battery | ForEach-Object { @{ pct = $_.EstimatedChargeRemaining; status = $_.BatteryStatus } }
@{ procs = @($p); cpu = @($c); listen = @($l); cpu_pct = $cpu; pagefile_mb = $pf; battery = @($b) } | ConvertTo-Json -Depth 3 -Compress
"""
_win_cache = None


def _win() -> dict:
    global _win_cache
    if _win_cache is None:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _WIN_PS],
                           capture_output=True, timeout=60)
        try:
            _win_cache = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
        except ValueError:
            _win_cache = {}
    return _win_cache


def _etime(seconds: int) -> str:
    d, rest = divmod(int(seconds), 86400)
    h, rest = divmod(rest, 3600)
    m, sec = divmod(rest, 60)
    return (f"{d}-" if d else "") + f"{h:02d}:{m:02d}:{sec:02d}"


def _win_memory() -> dict:
    import ctypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("ullTotalPhys", "ullAvailPhys", "ullTotalPageFile", "ullAvailPageFile",
                                              "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")]
    m = MEMORYSTATUSEX()
    m.dwLength = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return {"free_pct": round(100 * m.ullAvailPhys / m.ullTotalPhys), "total_gb": m.ullTotalPhys / 2**30,
            "swap_used_gb": (_win().get("pagefile_mb") or 0) / 1024}


def gpu() -> dict | None:
    """NVIDIA card, if there is one: how busy, memory, temperature."""
    if not shutil.which("nvidia-smi"):
        return None
    out = run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
               "--format=csv,noheader,nounits"]).strip().splitlines()
    try:
        name, util, used, total, temp = [x.strip() for x in out[0].split(",")]
        return {"name": name, "util_pct": int(util), "mem_used_gb": int(used) / 1024, "mem_total_gb": int(total) / 1024,
                "temp_c": int(temp)}
    except (IndexError, ValueError):
        return None


def disk() -> dict:
    u = shutil.disk_usage(Path.home())
    return {"free_gb": u.free / 1e9, "total_gb": u.total / 1e9, "used_pct": 100 * u.used / u.total}


def memory() -> dict:
    if WINDOWS:
        return _win_memory()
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
    if WINDOWS:  # no load average on Windows: one reading of how busy the CPU is right now
        return {"cpu_pct": float(_win().get("cpu_pct") or 0), "cpus": os.cpu_count()}
    one, five, fifteen = os.getloadavg()
    return {"load_1m": one, "load_5m": five, "cpus": os.cpu_count()}


def power() -> dict:
    out = {}
    if WINDOWS:
        bats = [b for b in _win().get("battery") or [] if b]
        if bats:
            out["battery_pct"] = int(bats[0].get("pct") or 0)
            on_ac = bats[0].get("status") != 1  # 1 = discharging
            out["battery_state"] = "charging or full" if on_ac else "discharging"
        out["on_ac"] = not bats or on_ac
        out["cpu_speed_limit"] = 100
        out["thermal_warning"] = False
        return out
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
    if WINDOWS:
        cpu = {c["pid"]: c["cpu"] for c in _win().get("cpu") or [] if c}
        for p in _win().get("procs") or []:
            if not p or not p.get("pid"):
                continue  # pid 0 is the idle process
            rows.append({"pid": int(p["pid"]), "cpu": float(cpu.get(p["pid"]) or 0), "mem_mb": (p.get("rss") or 0) / 2**20,
                         "running": _etime(p.get("up") or 0), "args": p.get("args") or p.get("name") or "",
                         "name": p.get("name") or "?"})
        return rows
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


def cwds_of(pids: list[int]) -> dict[int, str]:
    """The working folder of each pid, from one lsof call. lsof exits 1 when one pid cannot be read, so its exit
    status is ignored: the pids it could read still come back, and the others get no folder."""
    if not pids:
        return {}
    try:
        out = subprocess.run(["lsof", "-a", "-d", "cwd", "-Fpn", "-p", ",".join(map(str, pids))], capture_output=True,
                             text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return {}
    cwds, pid = {}, None
    for line in out.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("n") and pid is not None:
            cwds.setdefault(pid, line[1:])
    return cwds


def listening(procs: dict[int, dict]) -> list[dict]:
    seen, rows = set(), []
    if WINDOWS:  # a process's working folder can't be read on Windows without debug rights, so cwd stays unknown
        for c in _win().get("listen") or []:
            if not c or (c["pid"], c["port"]) in seen:
                continue
            seen.add((c["pid"], c["port"]))
            pr = procs.get(c["pid"], {})
            rows.append({"port": int(c["port"]), "pid": c["pid"], "command": pr.get("name", "?"), "cwd": None,
                         "running": pr.get("running")})
        return sorted(rows, key=lambda r: r["port"])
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
                         "cwd": None, "running": procs.get(pid, {}).get("running")})
    cwds = cwds_of(sorted({r["pid"] for r in rows}))
    for r in rows:
        r["cwd"] = cwds.get(r["pid"])
    return sorted(rows, key=lambda r: (r["port"] if isinstance(r["port"], int) else 1 << 20))


def _names_folder(folder: str, text: str) -> bool:
    """True when text names the folder or something inside it. A plain substring also matches a sibling like claude-old."""
    return re.search(re.escape(folder) + r"(?![A-Za-z0-9_.-])", text) is not None


def workspace_procs(procs: list[dict]) -> list[dict]:
    ws = str(WORKSPACE)
    me = os.getpid()
    out = []
    for p in procs:
        if p["pid"] == me or "checkup" in p["args"]:
            continue
        args = p["args"]
        if WINDOWS:  # paths turn up with either slash and any case
            hit = _names_folder(ws.replace("\\", "/").lower(), args.replace("\\", "/").lower())
            shell = p["name"].lower() in ("bash.exe", "sh.exe", "powershell.exe", "pwsh.exe", "cmd.exe", "conhost.exe")
        else:
            hit = _names_folder(ws, args)
            shell = args.startswith(("/bin/zsh", "zsh", "/bin/bash", "bash", "-zsh"))
        if hit and not shell:
            out.append(p)
    return out


SKIP_DIRS = {"node_modules", ".venv", "venv", "__pycache__", "build", "dist", ".mypy_cache", ".pytest_cache"}


def newest_mtime(top: Path) -> float:
    """Newest change under a folder: a folder's own mtime only moves when its direct entries change.
    Generated folders (dependencies, virtualenvs, build output) are not walked: they are big and not work."""
    newest = top.stat().st_mtime
    for root, dirs, files in os.walk(top):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in dirs + files:
            try:
                newest = max(newest, os.lstat(os.path.join(root, name)).st_mtime)
            except OSError:
                pass
    return newest


def worktrees() -> list[dict]:
    out = []
    for wt in WORKSPACE.glob("**/.claude/worktrees/*"):
        if "_archive" in wt.parts or not wt.is_dir():
            continue
        age_days = (time.time() - newest_mtime(wt)) / 86400
        out.append({"path": str(wt.relative_to(WORKSPACE)), "age_days": age_days})
    return sorted(out, key=lambda r: -r["age_days"])


def gather() -> dict:
    procs = processes()
    by_pid = {p["pid"]: p for p in procs}
    return {
        "disk": disk(), "memory": memory(), "load": load(), "power": power(), "gpu": gpu(),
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
    if "cpu_pct" in l:
        L.append(f"CPU      {l['cpu_pct']:.0f}% busy right now, on {l['cpus']} threads")
        if l["cpu_pct"] > 95:
            warn.append("the CPU is saturated right now")
    else:
        L.append(f"Load     {l['load_1m']:.1f} now, {l['load_5m']:.1f} over 5 min, on {l['cpus']} cores")
        if l["load_5m"] > l["cpus"]:
            warn.append("the CPU has been saturated for 5 minutes")
    g = S.get("gpu")
    if g:
        L.append(f"GPU      {g['name']}: {g['util_pct']}% busy, {g['mem_used_gb']:.1f} of {g['mem_total_gb']:.0f} GB, {g['temp_c']} C")
        if g["mem_used_gb"] > 0.9 * g["mem_total_gb"]:
            warn.append("GPU memory is nearly full")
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
        if inside_workspace(where):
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
