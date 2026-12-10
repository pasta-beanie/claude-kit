"""osc: listen to and send OSC, for TouchDesigner, sonic-bin, the EEG bridges and anything else.

  osc listen 7000                       print every message arriving on UDP port 7000
  osc listen 7000 --filter /eeg --seconds 10
  osc listen 7000 --rates               a table of addresses, their rate and last values, every second
  osc send 127.0.0.1:7000 /test 1 2.5 hello      ints, floats and strings by how they look
  osc send :7000 /fader f:1 s:42        force a type with i: f: s: (and T F N for true, false, nil)
  osc ping 7000                         send to yourself and listen: proves the code path works

Plain Python (no python-osc): messages and bundles; types i f s b h d T F N.
If the port is taken (TouchDesigner owns it), listening fails: stop that receiver, or listen on
another port and point the sender there.
"""
from __future__ import annotations

import argparse
import socket
import struct
import sys
import threading
import time


def _pad(b: bytes) -> bytes:
    return b + b"\0" * (4 - len(b) % 4)


def _pad_blob(b: bytes) -> bytes:
    return b + b"\0" * (-len(b) % 4)


def encode(address: str, args: list) -> bytes:
    tags, data = ",", b""
    for v in args:
        if v is True:
            tags += "T"
        elif v is False:
            tags += "F"
        elif v is None:
            tags += "N"
        elif isinstance(v, int):
            if -2**31 <= v < 2**31:
                tags += "i"
                data += struct.pack(">i", v)
            else:
                tags += "h"
                data += struct.pack(">q", v)
        elif isinstance(v, float):
            tags += "f"
            data += struct.pack(">f", v)
        elif isinstance(v, bytes):
            tags += "b"
            data += struct.pack(">i", len(v)) + _pad_blob(v)
        else:
            tags += "s"
            data += _pad(str(v).encode())
    return _pad(address.encode()) + _pad(tags.encode()) + data


def _string(b: bytes, i: int) -> tuple[str, int]:
    j = b.index(b"\0", i)
    return b[i:j].decode(errors="replace"), (j // 4 + 1) * 4


def decode(b: bytes, t: float | None = None) -> list[tuple[str, list]]:
    """[(address, args)] from a packet (a bundle gives all its messages)."""
    if b.startswith(b"#bundle\0"):
        out, i = [], 16
        while i + 4 <= len(b):
            n = struct.unpack(">i", b[i:i + 4])[0]
            out += decode(b[i + 4:i + 4 + n])
            i += 4 + n
        return out
    addr, i = _string(b, 0)
    if i >= len(b):
        return [(addr, [])]
    tags, i = _string(b, i)
    args = []
    for c in tags[1:]:
        if c == "i":
            args.append(struct.unpack(">i", b[i:i + 4])[0]); i += 4
        elif c == "f":
            args.append(round(struct.unpack(">f", b[i:i + 4])[0], 6)); i += 4
        elif c == "h":
            args.append(struct.unpack(">q", b[i:i + 8])[0]); i += 8
        elif c == "d":
            args.append(struct.unpack(">d", b[i:i + 8])[0]); i += 8
        elif c in "sS":
            s, i = _string(b, i); args.append(s)
        elif c == "b":
            n = struct.unpack(">i", b[i:i + 4])[0]; args.append(f"<blob {n} B>"); i += 4 + n + (-n % 4)
        elif c == "T":
            args.append(True)
        elif c == "F":
            args.append(False)
        elif c == "N":
            args.append(None)
        else:
            args.append(f"<type {c}>")
            break
    return [(addr, args)]


def parse_arg(s: str):
    if ":" in s and s[0] in "ifs" and s[1] == ":":
        k, v = s[0], s[2:]
        return int(v) if k == "i" else float(v) if k == "f" else v
    if s in ("T", "F", "N"):
        return {"T": True, "F": False, "N": None}[s]
    for cast in (int, float):
        try:
            return cast(s)
        except ValueError:
            pass
    return s


def target(s: str) -> tuple[str, int]:
    host, _, port = s.rpartition(":")
    return (host or "127.0.0.1"), int(port)


def listen(port: int, flt: str | None, seconds: float | None, rates: bool, host: str = "0.0.0.0",
           ready: threading.Event | None = None, quiet: bool = False) -> list:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind((host, port))
    except OSError as e:
        raise SystemExit(f"osc: can't listen on {port} ({e.strerror}). Something else owns it: try another port.")
    sock.settimeout(0.25)
    if ready:
        ready.set()
    t0, got, stats, last_table = time.time(), [], {}, time.time()
    if not quiet:
        print(f"osc: listening on UDP {port}" + (f" for {flt}" if flt else "") + " (Ctrl-C to stop)", file=sys.stderr)
    try:
        while seconds is None or time.time() - t0 < seconds:
            try:
                b, src = sock.recvfrom(65536)
            except socket.timeout:
                b = None
            now = time.time()
            if b:
                try:
                    msgs = decode(b)
                except (ValueError, struct.error, IndexError):
                    msgs = [("<not OSC>", [f"{len(b)} bytes from {src[0]}"])]
                for addr, args in msgs:
                    if flt and not addr.startswith(flt):
                        continue
                    got.append((now - t0, addr, args))
                    st = stats.setdefault(addr, {"n": 0, "first": now, "args": None})
                    st["n"] += 1
                    st["args"] = args
                    if not rates and not quiet:
                        print(f"{now - t0:8.3f}  {addr:<32} {' '.join(map(repr, args))}", flush=True)
            if rates and now - last_table >= 1 and stats:
                last_table = now
                print("\033[2J\033[H" + f"osc {port}: {len(stats)} addresses, {now - t0:.0f} s")
                for addr, st in sorted(stats.items()):
                    rate = st["n"] / max(1e-3, now - st["first"])
                    print(f"  {addr:<36} {rate:7.1f}/s  {' '.join(map(repr, st['args']))[:60]}")
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()
    if stats and not quiet:
        print(f"\nosc: {len(got)} message(s), {len(stats)} address(es)", file=sys.stderr)
    return got


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="osc", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    li = sub.add_parser("listen")
    li.add_argument("port", type=int)
    li.add_argument("--filter")
    li.add_argument("--seconds", type=float)
    li.add_argument("--rates", action="store_true")
    se = sub.add_parser("send")
    se.add_argument("to", help="host:port (or :port for this Mac)")
    se.add_argument("address")
    se.add_argument("args", nargs="*")
    se.add_argument("--repeat", type=int, default=1)
    se.add_argument("--every", type=float, default=0.1, help="seconds between repeats")
    pi = sub.add_parser("ping")
    pi.add_argument("port", type=int, nargs="?", default=57199)
    a = ap.parse_args(argv)
    if a.cmd == "listen":
        listen(a.port, a.filter, a.seconds, a.rates)
        return 0
    if a.cmd == "send":
        host, port = target(a.to)
        pkt = encode(a.address, [parse_arg(x) for x in a.args])
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        for k in range(a.repeat):
            s.sendto(pkt, (host, port))
            if k + 1 < a.repeat:
                time.sleep(a.every)
        print(f"osc: sent {a.address} {' '.join(a.args)} to {host}:{port}" + (f" x{a.repeat}" if a.repeat > 1 else ""))
        return 0
    if a.cmd == "ping":
        ready, box = threading.Event(), {}
        th = threading.Thread(target=lambda: box.update(got=listen(a.port, None, 1.5, False, "127.0.0.1", ready, True)))
        th.start()
        ready.wait(2)
        sent = [("/kit/ping", [1, 2.5, "hello", True, None]), ("/kit/big", [2**40, -7])]
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        for addr, args in sent:
            s.sendto(encode(addr, args), ("127.0.0.1", a.port))
        th.join()
        back = [(addr, args) for _, addr, args in box.get("got", [])]
        ok = back == sent
        print(f"osc ping on {a.port}: sent {sent}\n                  heard {back}\n{'ok' if ok else 'MISMATCH'}")
        return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
