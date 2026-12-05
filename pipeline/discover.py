#!/usr/bin/env python3
"""Discover: candidate services from open feeds, minus what the directory has.

Feeds (names, domains and pointers only; never their descriptions):
  integrations.sh  https://integrations.sh/api.json            MIT, attribution kept
  APIs.guru        https://api.apis.guru/v2/list.json          CC0
  MCP registry     https://registry.modelcontextprotocol.io/v0/servers
  extra            feeds/*.json  [{key,name,domain?,weight?}]  (our demand export,
                   competitor name lists, customer asks)
Ranks by how many feeds name a service (+ weight) and writes the top N not in
records/ to queue.json, for research.py.

usage: discover.py <records_dir> <queue.json> [--limit N]
"""
import glob
import json
import re
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path

UA = {"User-Agent": "infsh-directory-discover/0.1 (+https://inference.sh)"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return json.load(r)


def norm(s):
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return re.sub(r"-(api|io|com|app|mcp|cloud)$", "", s)


def base(domain):
    parts = (domain or "").lower().split(".")
    return parts[-2] if len(parts) >= 2 else (domain or "")


def feeds():
    out = []
    try:
        for r in get("https://integrations.sh/api.json")["data"]:
            out.append(("integrations.sh", norm(base(r.get("domain")) or r.get("slug", "")), r.get("name"), r.get("domain"),
                        {"kind": r.get("kind"), "url": r.get("connectUrl"), "auth": r.get("auth")}))
    except Exception as e:
        print("integrations.sh:", e, file=sys.stderr)
    try:
        for k, v in get("https://api.apis.guru/v2/list.json").items():
            dom = k.split(":")[0]
            out.append(("apis.guru", norm(base(dom)), (v.get("versions", {}).get(v.get("preferred"), {}).get("info") or {}).get("title"), dom,
                        {"kind": "openapi", "url": (v.get("versions", {}).get(v.get("preferred"), {}) or {}).get("swaggerUrl")}))
    except Exception as e:
        print("apis.guru:", e, file=sys.stderr)
    try:
        cursor = None
        for _ in range(50):
            page = get("https://registry.modelcontextprotocol.io/v0/servers" + (f"?cursor={cursor}" if cursor else ""))
            for s in page.get("servers", []):
                s = s.get("server", s)
                for rem in s.get("remotes") or []:
                    dom = re.sub(r"^https?://([^/]+).*", r"\1", rem.get("url", ""))
                    out.append(("mcp-registry", norm(base(dom)), s.get("title") or s.get("name"), dom, {"kind": "mcp", "url": rem.get("url")}))
            cursor = (page.get("metadata") or {}).get("nextCursor")
            if not cursor:
                break
    except Exception as e:
        print("mcp registry:", e, file=sys.stderr)
    for f in glob.glob(str(Path(__file__).parent / "feeds" / "*.json")):
        for r in json.load(open(f)):
            out.append((Path(f).stem, norm(r["key"]), r.get("name"), r.get("domain"), {"weight": r.get("weight", 0)}))
    return out


def main():
    records_dir, queue = sys.argv[1], sys.argv[2]
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 40
    have = {norm(Path(p).stem) for p in glob.glob(f"{records_dir}/*.json")}
    cand = defaultdict(lambda: {"feeds": set(), "names": set(), "domains": set(), "hints": [], "weight": 0})
    for feed, key, name, dom, hint in feeds():
        if not key or key in have:
            continue
        c = cand[key]
        c["feeds"].add(feed)
        if name:
            c["names"].add(name)
        if dom:
            c["domains"].add(dom)
        if hint.get("url") and len(c["hints"]) < 6:
            c["hints"].append(hint)
        c["weight"] += hint.get("weight", 0)
    ranked = sorted(cand.items(), key=lambda kv: (-(len(kv[1]["feeds"]) * 10 + kv[1]["weight"]), kv[0]))
    items = [{"key": k, "name": sorted(v["names"], key=len)[0] if v["names"] else k, "domains": sorted(v["domains"])[:4],
              "feeds": sorted(v["feeds"]), "hints": v["hints"]} for k, v in ranked[:limit]]
    json.dump(items, open(queue, "w"), indent=1)
    print(f"{len(cand)} candidates, {len(items)} queued")


if __name__ == "__main__":
    main()
