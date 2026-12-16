"""pcjob: run a heavy job's workers on the PC in parallel and bring the results back to the Mac.

  pcjob pc-jobs/<job>                       one headless Claude worker per briefs/*.md (not _*.md or verify*.md)
  pcjob pc-jobs/<job> --model haiku --effort high --timeout 1500
  pcjob pc-jobs/<job> --only a,c            just those briefs

What it does, in order (Ben, 15 Dec 2026: "put heavy tasks onto the PC and then transfer back over with SyncThing"):
1. checks the PC answers over SSH; if it is off, says so and stops (the job waits for the Mac or a later try)
2. waits until Syncthing has carried every brief to the PC (pc-jobs is its own two-way folder)
3. starts every worker at once: claude -p with the model and effort set, no shell tool, edits allowed only as the
   brief says, each under a watcher on the PC that ends it at --timeout or if the Mac's connection drops; each writes logs/<name>.json (its usage) and logs/<name>.err
4. asks the PC's Syncthing to rescan (it does not notice files its own headless workers write, seen 15 Dec 2026)
   and waits until the logs are back on the Mac (the Mac's is nudged the same way when the briefs go out)
5. prints one line per worker (seconds, tokens, cost, ok or not) and adds each to runs.jsonl for the waste report

It reads and runs only inside pc-jobs/<job>. It never deletes, never pushes, never touches the PC's other folders.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HOST = os.environ.get("PC_HOST", "benjc@bencpc")
ROOT = Path.home() / "Documents" / "claude"          # the workspace on the Mac; on the PC it is %USERPROFILE%\Documents\claude
NAME = re.compile(r"[\w.-]{1,60}")
MODEL = re.compile(r"[a-z0-9.-]{1,40}")
EFFORTS = ("low", "medium", "high", "xhigh", "max")


def ssh(cmd: str, timeout: float = 30) -> subprocess.CompletedProcess:
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", HOST, cmd],
                          capture_output=True, text=True, timeout=timeout)


def briefs(job: Path, only: list[str] | None = None) -> list[str]:
    """The worker briefs: briefs/<name>.md, skipping shared parts (_*.md) and checker briefs (verify*.md)."""
    names = sorted(p.stem for p in (job / "briefs").glob("*.md")
                   if not p.name.startswith("_") and not p.name.startswith("verify"))
    if only:
        names = [n for n in names if n in only]
    bad = [n for n in names if not NAME.fullmatch(n)]
    if bad:
        raise SystemExit(f"pcjob: brief names may only use letters, digits, dot, dash, underscore: {bad}")
    return names


def pc_dir(job: Path, pc_root: str) -> str:
    """The job's folder on the PC, from its place under the workspace on the Mac."""
    rel = job.resolve().relative_to(ROOT.resolve())
    if rel.parts[:1] != ("pc-jobs",) or len(rel.parts) != 2:
        raise SystemExit("pcjob: the job must be a folder directly inside pc-jobs/ (the two-way Syncthing folder)")
    if not NAME.fullmatch(rel.parts[1]):
        raise SystemExit("pcjob: the job folder's name may only use letters, digits, dot, dash, underscore")
    return pc_root + "\\" + "\\".join(rel.parts)


def worker_command(pc_root: str, where: str, name: str, model: str, effort: str) -> str:
    """One worker, run by cmd.exe on the PC: the brief goes in on stdin, usage JSON and errors to separate files."""
    return (f'set "ENABLE_CLAUDEAI_MCP_SERVERS=false" && cd /d "{pc_root}" && type "{where}\\briefs\\{name}.md" | claude -p --model {model} --effort {effort} '
            f'--output-format json --permission-mode acceptEdits --disallowedTools Bash '
            f'> "{where}\\logs\\{name}.json" 2> "{where}\\logs\\{name}.err"')


# Windows keeps a remote command running after its SSH connection is gone (seen 13 Dec 2026 with Score's followers),
# so killing ssh on the Mac would leave the worker running on the PC. This watcher runs ON the PC: it starts the
# worker, and ends it with everything it started (taskkill /T) when its time is up or the Mac's connection drops.
GUARD = r"""
$shell = (Get-CimInstance Win32_Process -Filter "ProcessId=$PID").ParentProcessId
$ssh = (Get-CimInstance Win32_Process -Filter "ProcessId=$shell").ParentProcessId
$si = New-Object Diagnostics.ProcessStartInfo 'cmd.exe', ('/c ' + [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('CMD')))
$si.UseShellExecute = $false
$p = [Diagnostics.Process]::Start($si)
$end = (Get-Date).AddSeconds(LIMIT)
while (-not $p.WaitForExit(2000)) {
  $gone = -not (Get-Process -Id $ssh -ErrorAction SilentlyContinue)
  if ($gone -or (Get-Date) -gt $end) { taskkill /T /F /PID $p.Id *> $null; if ($gone) { exit 125 } else { exit 124 } }
}
exit $p.ExitCode
"""


def guarded(cmd: str, limit: int) -> str:
    """cmd run under GUARD on the PC, sent as base64 so no shell on the way re-quotes it."""
    script = GUARD.replace("CMD", base64.b64encode(cmd.encode()).decode()).replace("LIMIT", str(int(limit)))
    return "powershell -NoProfile -EncodedCommand " + base64.b64encode(script.encode("utf-16-le")).decode()


def usage(text: str) -> dict:
    """Seconds, tokens and cost from a worker's JSON result (the first line that parses); {} when there is none."""
    for line in text.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict) and "usage" in d:
            u = d["usage"]
            return {"ok": d.get("subtype") == "success" and not d.get("is_error"), "session": d.get("session_id", ""),
                    "secs": round(d.get("duration_ms", 0) / 1000),
                    "tokens_in": sum(u.get(k, 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")),
                    "tokens_out": u.get("output_tokens", 0), "cost": round(d.get("total_cost_usd", 0.0), 3)}
    return {}


def last_session(log: Path) -> str:
    """The session id in a worker's log, "" when it has no result line (or no log)."""
    try:
        return usage(log.read_text(errors="replace")).get("session", "") or ""
    except OSError:
        return ""


def rescan_mac() -> None:
    """Ask the Mac's Syncthing to look at pc-jobs now; its file watcher misses new files while it is busy (15 Dec 2026)."""
    try:
        key = subprocess.run(["syncthing", "cli", "config", "gui", "apikey", "get"], capture_output=True, text=True, timeout=10).stdout.strip()
        if key:
            subprocess.run(["curl", "-s", "-X", "POST", "-H", f"X-API-Key: {key}", "http://127.0.0.1:8384/rest/db/scan?folder=pc-jobs"],
                           capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass


_PC_KEY: list = []


def rescan_pc() -> None:
    if not _PC_KEY:   # looked up once per run: finding the exe searches a folder tree on the PC
        # Syncthing came from winget, whose folder name carries the version: find it rather than fix it
        exe = ssh(r'dir /s /b "%LOCALAPPDATA%\Microsoft\WinGet\Packages\syncthing.exe"').stdout.split("\n")[0].strip()
        _PC_KEY.append(exe and ssh(f'"{exe}" cli config gui apikey get').stdout.strip())
    key = _PC_KEY[0]
    if key:
        ssh(f'curl.exe -s -X POST -H "X-API-Key: {key}" "http://127.0.0.1:8384/rest/db/scan?folder=pc-jobs"')


def wait(check, secs: float, every: float = 3, nudge=None) -> bool:
    end = time.time() + secs
    while time.time() < end:
        if check():
            return True
        if nudge:
            nudge()
        time.sleep(every)
    return check()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="pcjob", description=__doc__.split("\n")[0])
    ap.add_argument("job")
    ap.add_argument("--model", default="haiku")
    ap.add_argument("--effort", default="high", choices=EFFORTS)
    ap.add_argument("--timeout", type=int, default=1500, help="seconds per worker (default 1500)")
    ap.add_argument("--only", help="comma-separated brief names")
    a = ap.parse_args(argv)
    if not MODEL.fullmatch(a.model):
        raise SystemExit("pcjob: odd model name")
    job = Path(a.job).expanduser()
    if not job.is_absolute():
        job = (Path.cwd() / job)
    names = briefs(job, a.only.split(",") if a.only else None)
    if not names:
        print("pcjob: no worker briefs in", job / "briefs")
        return 1
    try:
        home = ssh("echo %USERPROFILE%", timeout=15)
    except subprocess.TimeoutExpired:
        home = None
    if not home or home.returncode or not home.stdout.strip():
        print("pcjob: the PC is off or unreachable; nothing started.")
        return 2
    pc_root = home.stdout.strip() + r"\Documents\claude"
    where = pc_dir(job, pc_root)
    (job / "logs").mkdir(exist_ok=True)
    (job / "out").mkdir(exist_ok=True)

    def on_pc() -> bool:
        r = ssh(f'dir /b "{where}\\briefs"')
        return all(f"{n}.md" in r.stdout.split() for n in names)
    print(f"pcjob: {len(names)} workers ({a.model}, {a.effort}) for {job.name}; waiting for the briefs to reach the PC")
    if not wait(on_pc, 90, every=5, nudge=lambda: (rescan_mac(), rescan_pc())):
        print("pcjob: Syncthing has not carried the briefs to the PC in 90 s; nothing started.")
        return 3
    ssh(f'mkdir "{where}\\logs" "{where}\\out" 2>nul')

    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    # A rerun finds the last run's logs already holding a result: remember whose they were, so only new ones count.
    before = {n: last_session(job / "logs" / f"{n}.json") for n in names}

    def run(name: str) -> int:
        try:
            # the PC ends the worker at --timeout; the Mac waits a minute longer before giving up on the connection
            return ssh(guarded(worker_command(pc_root, where, name, a.model, a.effort), a.timeout), timeout=a.timeout + 60).returncode
        except subprocess.TimeoutExpired:
            return 124
    print("pcjob: running on the PC (watch it on Score: http://127.0.0.1:8765/score)")
    with ThreadPoolExecutor(len(names)) as pool:
        codes = dict(zip(names, pool.map(run, names)))
    ended = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    def finished(n: str) -> bool:
        """The worker's log is back WITH a new result line: Syncthing also copies the empty file made when it starts,
        and a rerun starts from the previous run's log."""
        now = last_session(job / "logs" / f"{n}.json")
        return bool(now) and now != before[n]
    back = lambda: all(finished(n) or codes[n] != 0 for n in names)
    if not wait(back, 120, every=5, nudge=lambda: (rescan_pc(), rescan_mac())):
        print("pcjob: some logs have not come back yet; they are on the PC in", where)

    runs = Path(os.environ.get("FACTORY_RUNS_DIR") or Path.home() / ".claude" / "factory-runs") / "runs.jsonl"
    runs.parent.mkdir(parents=True, exist_ok=True)
    total, failed = 0.0, 0
    for n in names:
        log = job / "logs" / f"{n}.json"
        u = usage(log.read_text(errors="replace")) if log.exists() else {}
        if u and u.get("session") == before[n]:
            u = {}   # still the previous run's log: this run's result never came back
        ok = codes[n] == 0 and u.get("ok", False)
        failed += not ok
        total += u.get("cost", 0)
        print(f"  {n:<12} {'ok ' if ok else 'FAILED'} {u.get('secs', '?'):>5} s  in {u.get('tokens_in', '?')}  "
              f"out {u.get('tokens_out', '?')}  ${u.get('cost', '?')}" + ("" if ok else f"  (exit {codes[n]}, see logs/{n}.err)"))
        with open(runs, "a") as f:
            f.write(json.dumps({"id": f"pc-{job.name}-{n}-{started}", "family": "claude", "model": a.model, "role": "pc-worker",
                                "label": f"pcjob-{job.name}", "start": started, "end": ended, "exit": codes[n], "machine": "pc",
                                "folder": str(job), "tokens": u.get("tokens_in", 0) + u.get("tokens_out", 0),
                                "cost_usd": u.get("cost")}) + "\n")
    print(f"pcjob: {len(names) - failed} of {len(names)} ok, ${total:.2f} in all; outputs in {job / 'out'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
