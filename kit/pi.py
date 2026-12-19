"""pi: the Raspberry Pi 5 at a glance, over one SSH call. Reads only.

  pi                 heat, throttling, load, memory, disk, sonic-bin's services, failed units,
                     the tunnel, whether the Pi's sonic-bin is behind the Mac's, the nursery's
                     last log lines, and whether the public radio answers
  pi --logs NAME     the last 40 journal lines of one user service (e.g. sonic-nursery)
  pi --json

Never starts, stops, restarts or pulls anything (CLAUDE.md: never stop services on the Pi
without asking). Settings: PI_HOST (bencpi@raspberrypi.local), PI_REPO (~/sonic-bin),
RADIO_URL (https://radio.bnsh.io/radio.json).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time

from .common import WORKSPACE, run

HOST = os.environ.get("PI_HOST", "bencpi@raspberrypi.local")
REPO = os.environ.get("PI_REPO", "~/sonic-bin")
RADIO = os.environ.get("RADIO_URL", "https://radio.bnsh.io/radio.json")
MAC_REPO = WORKSPACE / "sound" / "python-music"
SERVICES = ["sonic-nursery", "sonic-radio", "sonic-clip-page", "brain-search", "brain-embed.timer", "score-gateway"]
THROTTLE_BITS = {0: "under-voltage now", 1: "frequency capped now", 2: "throttled now", 3: "soft temperature limit now",
                 16: "under-voltage has happened", 17: "frequency capping has happened", 18: "throttling has happened",
                 19: "soft temperature limit has happened"}

SCRIPT = r"""
echo "@@uptime"; cat /proc/uptime; cat /proc/loadavg; nproc
echo "@@temp"; vcgencmd measure_temp 2>/dev/null
echo "@@throttled"; vcgencmd get_throttled 2>/dev/null
echo "@@mem"; free -m | awk '/Mem:/ {print $2, $7}'
echo "@@disk"; df -Pk / | tail -1
echo "@@services"
for s in %(services)s; do
  u=--user; [ -e "/etc/systemd/system/$s.service" ] && u=  # a system service (score-gateway runs as scoregw since 14 Dec 2026)
  echo "$s $(systemctl $u show $s -p ActiveState --value) $(systemctl $u show $s -p NRestarts --value) $(systemctl $u show $s -p ActiveEnterTimestamp --value)"
done
echo "@@tunnel"; systemctl is-active cloudflared 2>/dev/null
echo "@@failed"; systemctl --user --failed --no-legend --plain 2>/dev/null; systemctl --failed --no-legend --plain 2>/dev/null
echo "@@repo"; cd %(repo)s 2>/dev/null && git rev-parse HEAD && git log -1 --format=%%cr && git status --porcelain | wc -l
echo "@@log"; f=%(repo)s/logs/overnight.log; [ -f $f ] && stat -c %%Y $f && tail -n 4 $f | cut -c1-200
echo "@@end"
"""


def ssh(cmd: str, timeout: float = 25) -> str | None:
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", HOST, cmd],
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return None
    return r.stdout if r.returncode == 0 or r.stdout else None


def sections(out: str) -> dict[str, list[str]]:
    S, cur = {}, None
    for line in out.splitlines():
        if line.startswith("@@"):
            cur = line[2:]
            S[cur] = []
        elif cur:
            S[cur].append(line)
    return S


def radio() -> dict:
    t = time.time()
    body = run(["curl", "-s", "-m", "8", "-w", "\n%{http_code}", RADIO], timeout=12)
    code = body.rsplit("\n", 1)[-1] if body else "no answer"
    out = {"code": code, "seconds": round(time.time() - t, 2)}
    if code == "200":
        try:
            out["on_air"] = len(json.loads(body.rsplit("\n", 1)[0]))
        except ValueError:
            pass
    return out


def gather() -> dict:
    out = ssh(SCRIPT % {"services": " ".join(SERVICES), "repo": REPO})
    if out is None:
        return {"reachable": False, "radio": radio()}
    S = sections(out)
    R = {"reachable": True}
    up = S.get("uptime", [])
    if len(up) >= 3:
        R["up_days"] = float(up[0].split()[0]) / 86400
        R["load"] = [float(x) for x in up[1].split()[:3]]
        R["cpus"] = int(up[2])
    m = re.search(r"([\d.]+)", " ".join(S.get("temp", [])))
    R["temp_c"] = float(m.group(1)) if m else None
    m = re.search(r"0x([0-9a-fA-F]+)", " ".join(S.get("throttled", [])))
    bits = int(m.group(1), 16) if m else 0
    R["throttle"] = [w for b, w in THROTTLE_BITS.items() if bits >> b & 1]
    if S.get("mem"):
        tot, avail = S["mem"][0].split()
        R["mem_total_mb"], R["mem_avail_mb"] = int(tot), int(avail)
    if S.get("disk"):
        p = S["disk"][0].split()
        R["disk_free_gb"], R["disk_used_pct"] = int(p[3]) / 1e6, p[4]
    R["services"] = []
    for line in S.get("services", []):
        name, state, restarts, *since = line.split(" ", 3) + [""]
        R["services"].append({"name": name, "state": state, "restarts": restarts, "since": " ".join(since).strip()})
    R["tunnel"] = (S.get("tunnel") or ["unknown"])[0]
    R["failed"] = [l.split()[0] for l in S.get("failed", []) if l.strip()]
    repo = S.get("repo", [])
    if len(repo) >= 3:
        R["repo_head"], R["repo_age"], R["repo_dirty"] = repo[0], repo[1], int(repo[2])
        mac = run(["git", "-C", str(MAC_REPO), "rev-parse", "origin/main"]).strip()
        if mac and mac != repo[0]:
            n = run(["git", "-C", str(MAC_REPO), "rev-list", "--count", f"{repo[0]}..origin/main"]).strip()
            R["repo_behind"] = int(n) if n.isdigit() else None
            n = run(["git", "-C", str(MAC_REPO), "rev-list", "--count", f"origin/main..{repo[0]}"]).strip()
            R["repo_ahead"] = int(n) if n.isdigit() else None   # 0 behind but not the same commit: the Pi is ahead
        else:
            R["repo_behind"] = 0 if mac else None
            R["repo_ahead"] = 0 if mac else None
    log = S.get("log", [])
    if log:
        R["log_age_min"] = (time.time() - int(log[0])) / 60 if log[0].isdigit() else None
        R["log_tail"] = log[1:]
    R["radio"] = radio()
    return R


def report(R: dict) -> str:
    warn, L = [], []
    if not R["reachable"]:
        return (f"The Pi ({HOST}) doesn't answer over SSH. Is it on, and is this Mac on the home network?\n"
                f"Public radio: {R['radio']['code']}")
    t = R.get("temp_c")
    L.append(f"Pi       up {R.get('up_days', 0):.1f} days, {t:.0f} °C, load {R['load'][1]:.2f} over 5 min on {R['cpus']} cores"
             if t is not None else f"Pi       up {R.get('up_days', 0):.1f} days")
    if t and t > 75:
        warn.append(f"hot ({t:.0f} °C)")
    if R["throttle"]:
        L.append("Power    " + ", ".join(R["throttle"]))
        if any("now" in w for w in R["throttle"]):
            warn.append("throttled right now")
    else:
        L.append("Power    never throttled or under-voltage since boot")
    L.append(f"Memory   {R['mem_avail_mb'] / 1024:.1f} GB available of {R['mem_total_mb'] / 1024:.1f} GB")
    L.append(f"Disk     {R['disk_free_gb']:.0f} GB free ({R['disk_used_pct']} used)")
    if R["disk_free_gb"] < 10:
        warn.append("Pi disk under 10 GB")
    L.append("\nServices")
    for s in R["services"]:
        mark = "ok " if s["state"] == "active" else "!! "
        L.append(f"  {mark}{s['name']:<17} {s['state']:<9} since {s['since'] or '-'}"
                 + (f", restarted {s['restarts']} times" if s["restarts"] not in ("0", "") else ""))
        if s["state"] != "active":
            warn.append(f"{s['name']} is {s['state']}")
    L.append(f"  {'ok ' if R['tunnel'] == 'active' else '!! '}cloudflared       {R['tunnel']}")
    if R["tunnel"] != "active":
        warn.append("the tunnel is down")
    rd = R["radio"]
    L.append(f"  {'ok ' if rd['code'] == '200' else '!! '}public radio      {rd['code']} in {rd['seconds']} s"
             + (f", {rd['on_air']} fours on air" if "on_air" in rd else ""))
    if rd["code"] != "200":
        warn.append("the public radio doesn't answer")
    if R["failed"]:
        L.append("  failed units: " + ", ".join(R["failed"]))
        warn.append(f"{len(R['failed'])} failed unit(s)")
    if "repo_head" in R:
        b, ahead = R.get("repo_behind"), R.get("repo_ahead")
        L.append(f"\nsonic-bin on the Pi: {R['repo_head'][:7]} ({R['repo_age']})"
                 + (", same as the Mac's origin/main" if b == 0 and ahead == 0 else
                    f", {ahead} commit(s) ahead of the Mac's origin/main" if b == 0 and ahead else
                    f", {b} commit(s) behind and {ahead} ahead of the Mac's origin/main (diverged)" if b and ahead else
                    f", {b} commit(s) behind the Mac's origin/main" if b else "")
                 + (f", {R['repo_dirty']} local change(s)" if R["repo_dirty"] else ""))
        if b:
            warn.append(f"the Pi's sonic-bin is {b} behind main (deploying is a separate step)")
    if R.get("log_tail") is not None:
        age = R.get("log_age_min")
        L.append(f"\nNursery log (last written {age:.0f} min ago):" if age is not None else "\nNursery log:")
        L += [f"  {l}" for l in R["log_tail"]]
        if age and age > 120:
            warn.append(f"the nursery log has been quiet for {age / 60:.1f} h")
    L.insert(0, ("Attention: " + "; ".join(warn) + "\n") if warn else "All well on the Pi.\n")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="pi", description=__doc__.split("\n")[0])
    ap.add_argument("--logs", metavar="SERVICE")
    ap.add_argument("--lines", type=int, default=40)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.logs:
        if not re.fullmatch(r"[\w@.-]+", a.logs):
            print("pi: a service name is letters, digits, - _ . @")
            return 1
        out = ssh(f"journalctl --user -u {a.logs} -n {int(a.lines)} --no-pager -o short-iso")
        print(out if out is not None else f"pi: no answer from {HOST}")
        return 0 if out is not None else 1
    R = gather()
    print(json.dumps(R, indent=1) if a.json else report(R))
    return 0 if R["reachable"] else 1


if __name__ == "__main__":
    sys.exit(main())
