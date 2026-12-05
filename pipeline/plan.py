#!/usr/bin/env python3
"""Plan tonight's research: drifted records, then new candidates, then stalest.

usage: plan.py <records_dir> <detect.jsonl> <queue-new.json> <budget>  > queue.json
"""
import datetime
import glob
import json
import sys

records_dir, detect, new, budget = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
recs = {json.load(open(p))["key"]: json.load(open(p)) for p in glob.glob(f"{records_dir}/*.json")}
drifted = []
for line in open(detect):
    d = json.loads(line)
    if d["drift"] and d["key"] in recs:
        r = recs[d["key"]]
        drifted.append({"key": r["key"], "name": r.get("name") or r["key"], "why": d["drift"]})
queue = drifted + json.load(open(new))
cutoff = (datetime.date.today() - datetime.timedelta(days=90)).isoformat()
stale = sorted((r for r in recs.values() if (r.get("researched_at") or "") < cutoff), key=lambda r: r.get("researched_at") or "")
queue += [{"key": r["key"], "name": r.get("name") or r["key"], "why": ["stale"]} for r in stale]
seen, out = set(), []
for q in queue:
    if q["key"] not in seen:
        seen.add(q["key"])
        out.append(q)
json.dump(out[:budget], sys.stdout, indent=1)
