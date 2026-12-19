"""proof: check a Substack draft against Ben's writing rules before it goes out.

  proof draft.md              dashes, references, evidence vs speculation, claims without a
                              citation, long sentences, filler, mixed UK/US spelling, length
  proof draft.md --links      also check every link answers (network)
  proof draft.md --fix-dashes write draft.fixed.md with em dashes replaced (never edits the original)

The rules (workspace CLAUDE.md): no em dashes; Substack-ready markdown with references; clear,
not academic; evidence kept apart from speculation, and labelled. Exit 1 if an em dash or an
undefined reference is found, so it can gate a publish step.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

FILLER = ["very", "really", "basically", "actually", "literally", "just", "quite", "incredibly", "in order to",
          "it is important to note", "it's worth noting", "needless to say", "delve", "tapestry", "unlock"]
ACADEMIC = ["moreover", "furthermore", "thus", "hence", "whereby", "aforementioned", "utilise", "utilize", "notwithstanding",
            "in terms of", "with regard to", "a plethora of"]
HEDGES = re.compile(r"\b(might|may|could|perhaps|possibly|speculat\w*|I suspect|I wonder|my guess|seems? to|suggests?)\b", re.I)
CLAIM = re.compile(r"(\b\d+(\.\d+)?\s?%|\b(studies|study|research|researchers|scientists|evidence|experiments?|"
                   r"data|trial|meta-analysis)\b.{0,40}\b(show|shows|showed|found|suggests?|demonstrat\w*|reveal\w*)\b)", re.I)
CITED = re.compile(r"\[\^?[\w-]+\]|\]\(https?://|\(\w[\w\s.&-]*,?\s\d{4}\w?\)|\bet al\.")
UK_US = [("colour", "color"), ("behaviour", "behavior"), ("centre", "center"), ("organise", "organize"),
         ("realise", "realize"), ("analyse", "analyze"), ("favourite", "favorite"), ("grey", "gray"),
         ("modelling", "modeling"), ("neighbour", "neighbor"), ("programme", "program"), ("travelled", "traveled")]


def strip_code(text: str) -> str:
    text = re.sub(r"\A---\n.*?\n---\n", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)   # front matter
    text = re.sub(r"```.*?```", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return re.sub(r"`[^`\n]*`", "``", text)


def _dashes(part: str, last: bool) -> str:
    # A dash ends a line only when the next character is a newline in the real text. Before a code span
    # (last=False) the segment ends early, so the dash must become a comma, not vanish.
    end = r"(?=\n|\Z)" if last else r"(?=\n)"
    part = re.sub(r"(?<=\n)[ \t]*—[ \t]*", "", part)    # a dash that opens a line just goes (no leading comma)
    part = re.sub(r"[ \t]*—[ \t]*" + end, "", part)     # a dash at a line end just goes
    return re.sub(r"[ \t]*—[ \t]*", ", ", part)


def fix_dashes(text: str) -> str:
    """Em dashes turned into commas, but not inside front matter, code blocks or inline code (as check() sees it)."""
    keep = re.compile(r"\A---\n.*?\n---\n|```.*?```|`[^`\n]*`", re.S)
    out, pos = [], 0
    for m in keep.finditer(text):
        out.append(_dashes(text[pos:m.start()], last=False))
        out.append(m.group(0))
        pos = m.end()
    out.append(_dashes(text[pos:], last=True))
    return "".join(out)


def sentences(par: str) -> list[str]:
    par = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", par)
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'‘“(])", par) if s.strip()]


def check(text: str) -> tuple[list[str], list[str], dict]:
    stop, look = [], []
    body = strip_code(text)
    lines = body.splitlines()
    for n, line in enumerate(lines, 1):
        if "—" in line:
            stop.append(f"line {n}: em dash: {line.strip()[:80]}")
        if re.search(r"\s–\s", line):
            look.append(f"line {n}: en dash used as a dash: {line.strip()[:70]}")
        if re.search(r"\s--\s|\w--\w", line) and not line.strip().startswith(("|", "---")):
            look.append(f"line {n}: double hyphen as a dash: {line.strip()[:70]}")
    # references
    used = set(re.findall(r"\[\^([\w-]+)\](?!:)", body))
    defined = set(re.findall(r"^\[\^([\w-]+)\]:", body, re.M))
    for u in sorted(used - defined):
        stop.append(f"footnote [^{u}] is used but never defined")
    for d in sorted(defined - used):
        look.append(f"footnote [^{d}] is defined but never used")
    num_used = set(re.findall(r"(?<!\])\[(\d{1,3})\](?![(:])", body))
    has_refs = re.search(r"^#{1,6}\s*(references|sources|notes|further reading|bibliography)\b", body, re.I | re.M)
    if num_used and not has_refs:
        stop.append(f"numbered citations {sorted(num_used, key=int)[:8]} but no References section")
    links = re.findall(r"\]\((https?://[^)\s]+)\)|<(https?://[^>]+)>|(?<![(<\[])(https?://[^\s)\]>]+)", body)
    links = [next(x for x in t if x) for t in links]
    if not (has_refs or defined or links):
        stop.append("no references at all (no References section, footnotes or links)")
    elif not has_refs:
        look.append("no References / Sources heading (Substack readers look for one at the end)")
    # evidence vs speculation
    labels = re.findall(r"(?im)^(?:#{1,6}\s*|\*\*|_)?\s*(evidence|what we know|the evidence|speculation|"
                        r"what we don't know|my speculation|open questions?)\b", body)
    labels += [m.lower() for m in re.findall(r"(?i)\((evidence|speculation)\b", body)]     # inline: "(evidence: ...)"
    hedged = sum(len(HEDGES.findall(l)) for l in lines)
    if hedged >= 5 and not any(l.lower().startswith(("speculation", "my speculation", "what we don't", "open question"))
                               for l in labels):
        look.append(f"{hedged} hedged phrases (might, could, perhaps...) but no section labelled as speculation")
    if not labels:
        look.append("no Evidence / Speculation labels anywhere")
    # paragraphs: claims without a citation nearby, long sentences
    text = re.sub(r"(?m)^#{1,6}\s.*$", "\n", body)     # a heading may sit right on top of its paragraph
    paras = [p for p in re.split(r"\n\s*\n", text) if p.strip() and not p.lstrip().startswith(("#", "|", "[^", ">"))]
    words = 0
    long_s = []
    units = []
    for p in paras:                                  # list items are read one by one, not as one sentence
        items = re.split(r"\n(?=\s*(?:[-*+→•]|\d+[.)])\s)", p)
        units += [(i, p) for i in items]
    for u, p in units:
        if re.match(r"\s*(\[\^?\w+\]:|\d+\.\s.*https?://)", u):
            continue
        for s in sentences(re.sub(r"^\s*(?:[-*+→•]|\d+[.)])\s+", "", u)):
            w = len(s.split())
            words += w
            if w > 35:
                long_s.append(s)
            if CLAIM.search(s) and not CITED.search(s) and not CITED.search(p):
                look.append(f"claim without a citation: \"{s[:90]}{'...' if len(s) > 90 else ''}\"")
    for s in long_s[:6]:
        look.append(f"long sentence ({len(s.split())} words): \"{s[:70]}...\"")
    low = body.lower()
    fill = {f: len(re.findall(rf"\b{re.escape(f)}\b", low)) for f in FILLER}
    fill = {k: v for k, v in fill.items() if v}
    if sum(fill.values()) >= 4:
        look.append("filler: " + ", ".join(f"{k} x{v}" for k, v in sorted(fill.items(), key=lambda x: -x[1])))
    acad = [k for k in ACADEMIC if re.search(rf"\b{re.escape(k)}\b", low)]
    if acad:
        look.append("academic register: " + ", ".join(acad))
    uk = [u for u, us in UK_US if re.search(rf"\b{u}(?:s)?\b" if u == "programme" else rf"\b{u}", low)]   # not "programmer"/"programmed"
    us = [us_ for u, us_ in UK_US if re.search(rf"\b{us_}(?!m)", low)]   # "programme", "programming" etc. are not US "program"
    if uk and us:
        look.append(f"mixed spelling: UK ({', '.join(uk)}) and US ({', '.join(us)})")
    stats = {"words": words, "minutes": max(1, round(words / 230)), "links": links,
             "headings": len(re.findall(r"^#{1,6}\s", body, re.M)), "footnotes": len(defined)}
    return stop, look, stats


def check_links(links: list[str]) -> list[str]:
    bad = []
    for u in dict.fromkeys(links):
        r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-L", "-m", "10", "-A", "Mozilla/5.0 (proof link check)",
                            "-w", "%{http_code}", u], capture_output=True, text=True)
        code = r.stdout.strip() or "no answer"
        if not code.startswith(("2", "3")) and code not in ("401", "403", "429"):
            bad.append(f"link {code}: {u}")
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="proof", description=__doc__.split("\n")[0])
    ap.add_argument("file")
    ap.add_argument("--links", action="store_true")
    ap.add_argument("--fix-dashes", action="store_true")
    a = ap.parse_args(argv)
    p = Path(a.file).expanduser()
    text = p.read_text(encoding="utf-8")
    stop, look, st = check(text)
    if a.links:
        look += check_links(st["links"])
    print(f"proof: {p.name}: {st['words']} words (~{st['minutes']} min read), {st['headings']} headings, "
          f"{st['footnotes']} footnotes, {len(st['links'])} links\n")
    if stop:
        print("Must fix:")
        print("\n".join(f"  - {s}" for s in stop))
    if look:
        print(("\n" if stop else "") + "Worth a look:")
        print("\n".join(f"  - {s}" for s in look))
    if not stop and not look:
        print("Clean.")
    if a.fix_dashes:
        fixed = fix_dashes(text)
        out = p.with_suffix(".fixed" + p.suffix)
        out.write_text(fixed, encoding="utf-8")
        print(f"\nWrote {out.name} with each em dash turned into a comma. Read it: a colon, full stop or "
              f"brackets often fit better.")
    return 1 if stop else 0


if __name__ == "__main__":
    sys.exit(main())
