#!/usr/bin/env python3
"""Plan tonight's research: drifted records, new candidates, the stalest.

Drifted records take at most half the budget, longest-unresearched first, so
new services and stale records always get slots; slots any group leaves free
go to the rest. Each queued record carries what the directory holds now
(current), which research re-fetches and starts from.

usage: plan.py <records_dir> <detect.jsonl> <queue-new.json> <budget>  > queue.json
"""
import datetime
import glob
import json
import sys

KEEP = ("decision", "website", "docs_url", "api_hosts", "api_key", "oauth", "mcp", "sources")


def item(r, why):
    cur = {k: r[k] for k in KEEP if r.get(k)}
    return {"key": r["key"], "name": r.get("name") or r["key"], "why": why, "current": cur}


def main():
    records_dir, detect, new, budget = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
    recs = {}
    for p in glob.glob(f"{records_dir}/*.json"):
        r = json.load(open(p))
        recs[r["key"]] = r
    age = lambda r: r.get("researched_at") or ""
    drifted = []
    for line in open(detect):
        d = json.loads(line)
        if d["drift"] and d["key"] in recs:
            drifted.append((recs[d["key"]], d["drift"]))
    drifted.sort(key=lambda x: age(x[0]))
    drifted = [item(r, why) for r, why in drifted]
    fresh = json.load(open(new))
    cutoff = (datetime.date.today() - datetime.timedelta(days=90)).isoformat()
    stale = [item(r, ["stale"]) for r in sorted(recs.values(), key=age) if age(r) < cutoff]

    half = budget // 2
    queue = drifted[:half] + fresh + stale + drifted[half:]
    seen, out = set(), []
    for q in queue:
        if q["key"] not in seen:
            seen.add(q["key"])
            out.append(q)
    json.dump(out[:budget], sys.stdout, indent=1)


if __name__ == "__main__":
    main()
