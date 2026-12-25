#!/usr/bin/env python3
"""Commercial pass: whose data a vendor's API reaches and who pays for it.

For each record (ready or hold): search the vendor's own domain for API
pricing and plan pages, a model fills COMMERCIAL.md's object from those
pages only, then a check: pricing_url must be a fetched page on the vendor's
domain, else the price facts are nulled and confidence drops to low.
data_scope needs no page (it follows from what the API is) and is kept.

usage: commercial.py <records_dir> <out.jsonl> [--workers N] [--only slug,slug]
Resumable. merge: commercial.py --merge <out.jsonl> <records_dir>
"""
import concurrent.futures as cf
import json
import re
import sys
import threading
from pathlib import Path

from research import belt, parse_obj, search
from validate import registrable, site_of

HERE = Path(__file__).resolve().parent
BRIEF = (HERE / "COMMERCIAL.md").read_text()
MODEL = "anthropic/claude-sonnet-5-5"
lock = threading.Lock()


def domains(rec):
    d = {registrable(site_of(rec))} if site_of(rec) else set()
    d |= {registrable(h.lstrip(".")) for h in rec.get("api_hosts") or []}
    return sorted(x for x in d if x)


def gather(rec):
    name = rec.get("name") or rec["key"]
    doms = domains(rec)
    pages, seen = [], set()
    for q, d in [(f"{name} API pricing plans rate limits free tier", doms or None),
                 (f"{name} pricing", doms or None),
                 (f"{name} API cost per request billing developer", None)]:
        for url, text in search(q, 4, d):
            if url not in seen and text.strip():
                seen.add(url)
                pages.append((url, text))
    body, total = [], 0
    for url, text in pages:
        if total > 36000:
            break
        body.append(f"=== PAGE {url}\n{text}")
        total += len(text)
    return pages, "\n\n".join(body)


def check(c, rec, pages):
    fetched = {u for u, _ in pages}
    u = c.get("pricing_url")
    host = re.sub(r"^https?://([^/]+).*", r"\1", u or "").lower()
    if u and u.startswith("http://"):
        u = c["pricing_url"] = "https://" + u[7:]
    if not u or u not in fetched and u.replace("https://", "http://", 1) not in fetched or registrable(host) not in domains(rec):
        for k in ("price_note", "free_tier"):
            c[k] = None
        if c.get("api_access") not in (None, "unknown"):
            c["unverified"] = f"api_access={c.get('api_access')} billed_party={c.get('billed_party')}"
        c["pricing_url"] = None
        c["confidence"] = "low"
    return c


def run(rec, out):
    try:
        pages, body = gather(rec)
        ctx = {"key": rec["key"], "name": rec.get("name"), "description": rec.get("description"),
               "auth": rec.get("decision"), "category": rec.get("category")}
        txt = belt(MODEL, {"system_prompt": BRIEF, "text": f"VENDOR: {json.dumps(ctx)}\n\n{body}", "stream": False,
                           "temperature": 0, "reasoning_effort": "low", "max_tokens": 1500}).get("response")
        c = check(parse_obj(txt), rec, pages)
        c["pages"] = [u for u, _ in pages]
    except Exception as e:
        c = {"error": str(e)[:300]}
    c["key"] = rec["key"]
    with lock:
        with open(out, "a") as fh:
            fh.write(json.dumps(c) + "\n")
    return c


def merge(src, recs):
    n = 0
    got = {}
    for line in open(src):
        c = json.loads(line)
        if "error" not in c:
            got[c["key"]] = c
    cleared = 0
    for p in Path(recs).glob("*.json"):
        r = json.load(open(p))
        c = got.get(r["key"])
        if c:
            r["commercial"] = {k: v for k, v in c.items() if k not in ("key", "pages")}
            n += 1
        elif not unsourced(r.get("commercial")):
            continue
        # A price stands on the vendor's pricing page (check); one without
        # it, whatever wrote it, is dropped (recheck.py's rule).
        if unsourced(r.get("commercial")):
            r["commercial"]["price_note"] = r["commercial"]["free_tier"] = None
            cleared += 1
        json.dump(r, open(p, "w"), indent=1, sort_keys=True)
    print(f"merged {n}" + (f"; dropped {cleared} price notes without a pricing page" if cleared else ""))


def unsourced(c):
    return bool(c) and bool(c.get("price_note")) and not c.get("pricing_url")


def main():
    a = sys.argv[1:]
    if a[0] == "--merge":
        return merge(a[1], a[2])
    recs, out = Path(a[0]), a[1]
    workers = int(a[a.index("--workers") + 1]) if "--workers" in a else 8
    only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else None
    done = set()
    if Path(out).exists():
        done = {json.loads(l)["key"] for l in open(out) if "error" not in json.loads(l)}
    todo = []
    for p in sorted(recs.glob("*.json")):
        r = json.load(open(p))
        if r.get("status") in ("ready", "hold") and r["key"] not in done and (not only or r["key"] in only):
            todo.append(r)
    print(f"{len(todo)} to do, {len(done)} done", flush=True)
    with cf.ThreadPoolExecutor(workers) as ex:
        for n, c in enumerate(ex.map(lambda r: run(r, out), todo), 1):
            print(f"[{n}/{len(todo)}] {c['key']}: {c.get('data_scope')} {c.get('api_access')} {c.get('billed_party')} {c.get('confidence') or c.get('error', '')[:60]}", flush=True)


if __name__ == "__main__":
    main()
