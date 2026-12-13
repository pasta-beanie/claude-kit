"""reddit: read Reddit from the terminal through its official API (read-only).

Reddit refuses plain fetches (403), so this uses an app-only OAuth token.
Credentials live outside the repo, in ~/.config/claude-kit/reddit.json:
    {"client_id": "...", "client_secret": "...", "username": "your_reddit_name"}
(make a "script" app at https://www.reddit.com/prefs/apps). Or set
REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET / REDDIT_USERNAME.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import textwrap
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

CONFIG = Path.home() / ".config" / "claude-kit" / "reddit.json"
API = "https://oauth.reddit.com"


def creds() -> dict:
    c = json.loads(CONFIG.read_text()) if CONFIG.exists() else {}
    for k in ("client_id", "client_secret", "username"):
        c[k] = os.environ.get(f"REDDIT_{k.upper()}") or c.get(k, "")
    if not (c["client_id"] and c["client_secret"]):
        sys.exit(f"reddit: no credentials. Make a 'script' app at https://www.reddit.com/prefs/apps, "
                 f"then put client_id, client_secret and username in {CONFIG}")
    return c


def user_agent(c: dict) -> str:
    # Reddit's API rules ask for a unique, descriptive UA naming the account.
    return f"macos:claude-kit-reddit:0.1 (by /u/{c['username'] or 'unknown'})"


def token(c: dict) -> str:
    auth = base64.b64encode(f"{c['client_id']}:{c['client_secret']}".encode()).decode()
    req = urllib.request.Request(
        "https://www.reddit.com/api/v1/access_token",
        data=b"grant_type=client_credentials",
        headers={"Authorization": f"Basic {auth}", "User-Agent": user_agent(c)},
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)["access_token"]


def get(path: str, **params) -> dict | list:
    c = creds()
    q = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None} | {"raw_json": 1})
    req = urllib.request.Request(f"{API}{path}?{q}",
                                 headers={"Authorization": f"Bearer {token(c)}", "User-Agent": user_agent(c)})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"reddit: {e.code} {e.reason} for {path}")


def post_id(s: str) -> str:
    """A post id from a full URL, a redd.it link or a bare id."""
    m = re.search(r"/comments/([a-z0-9]+)", s) or re.search(r"redd\.it/([a-z0-9]+)", s)
    return m.group(1) if m else s.removeprefix("t3_")


def when(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")


def show_listing(data: dict) -> None:
    for ch in data["data"]["children"]:
        p = ch["data"]
        print(f"[{p['score']:>5}] {p['title']}")
        print(f"        r/{p['subreddit']} · u/{p['author']} · {p['num_comments']} comments · {when(p['created_utc'])}")
        print(f"        https://reddit.com{p['permalink']}")


def walk(children: list, depth: int, left: list[int]) -> None:
    for ch in children:
        if ch["kind"] != "t1" or left[0] <= 0:
            continue
        left[0] -= 1
        c = ch["data"]
        pad = "  " * depth
        print(f"{pad}- u/{c['author']} [{c['score']}]")
        print(textwrap.indent(textwrap.fill(c["body"], 100), pad + "  "))
        if c.get("replies"):
            walk(c["replies"]["data"]["children"], depth + 1, left)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="reddit", description="Read Reddit (read-only, official API).")
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("sub", help="list posts in a subreddit")
    s.add_argument("name"); s.add_argument("--sort", default="hot", choices=["hot", "new", "top", "rising"])
    s.add_argument("--time", default="week", choices=["hour", "day", "week", "month", "year", "all"])
    s.add_argument("-n", "--limit", type=int, default=15)
    p = sp.add_parser("post", help="a post and its comments (URL or id)")
    p.add_argument("url"); p.add_argument("-n", "--comments", type=int, default=40)
    q = sp.add_parser("search", help="search posts")
    q.add_argument("query"); q.add_argument("--sub"); q.add_argument("-n", "--limit", type=int, default=15)
    q.add_argument("--sort", default="relevance", choices=["relevance", "new", "top", "comments"])
    r = sp.add_parser("rules", help="a subreddit's rules and sidebar")
    r.add_argument("name")
    a = ap.parse_args(argv)

    if a.cmd == "sub":
        show_listing(get(f"/r/{a.name}/{a.sort}", limit=a.limit, t=a.time if a.sort == "top" else None))
    elif a.cmd == "search":
        path = f"/r/{a.sub}/search" if a.sub else "/search"
        show_listing(get(path, q=a.query, limit=a.limit, sort=a.sort, restrict_sr=1 if a.sub else None))
    elif a.cmd == "post":
        post, comments = get(f"/comments/{post_id(a.url)}", limit=a.comments)
        d = post["data"]["children"][0]["data"]
        print(f"{d['title']}\nr/{d['subreddit']} · u/{d['author']} · {d['score']} points · {when(d['created_utc'])}")
        if d.get("url") and not d.get("is_self"):
            print(f"link: {d['url']}")
        if d.get("selftext"):
            print("\n" + textwrap.fill(d["selftext"], 100, replace_whitespace=False))
        print(f"\n--- comments (up to {a.comments}) ---")
        walk(comments["data"]["children"], 0, [a.comments])
    elif a.cmd == "rules":
        for i, rule in enumerate(get(f"/r/{a.name}/about/rules")["rules"], 1):
            print(f"{i}. {rule['short_name']}")
            if rule.get("description"):
                print(textwrap.indent(rule["description"].strip(), "   "))
        about = get(f"/r/{a.name}/about")["data"]
        print(f"\n--- sidebar ({about.get('subscribers', '?')} members) ---\n{about.get('description', '').strip()}")


if __name__ == "__main__":
    main()
