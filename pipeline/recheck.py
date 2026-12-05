#!/usr/bin/env python3
"""Recheck commercial labels adversarially, each label backed by a quote.

For each record: fresh vendor-domain pages (API pricing, API terms, plan
comparison), the first pass's answer shown as a claim to test, and a model
asked to confirm or correct each of api_access and billed_party with a
verbatim quote from the pages. A quote not found in the page text (after
whitespace folding) voids that label: it becomes "unknown".

usage: recheck.py <records_dir> <out.jsonl> --only-groups g1,g2 [--workers N]
       recheck.py --merge <out.jsonl> <records_dir>
"""
import concurrent.futures as cf
import json
import re
import sys
import threading
from pathlib import Path

from research import belt, parse_obj, search
from commercial import domains

HERE = Path(__file__).resolve().parent
BRIEF = (HERE / "COMMERCIAL.md").read_text().split("Use only the pages given.")[0]
MODEL = "anthropic/claude-sonnet-5-5"
lock = threading.Lock()

SYSTEM = BRIEF + """
## This run: a recheck
A first pass labelled this vendor (CLAIM below). It is often wrong in these ways:
- "key_or_app_owner" given to a product whose API is free and rides the
  customer's account (Etsy, Dropbox Sign, LiveChat): billed_party is
  key_or_app_owner only when API CALLS THEMSELVES cost money (per request,
  per unit, prepaid credits, a paid API plan).
- "plan_gated" given when only some features or higher rate limits need a
  paid plan, while API access exists on the free plan: that is free_tier.
  plan_gated means: no API access at all without a paid product plan.
- "paid_only" when a free plan or free credits exist: that is free_tier.
Test the claim against the pages. For api_access and billed_party give a
verbatim quote (copied exactly, 5-40 words) from a PAGE that decides it,
and the PAGE url. No quote that decides it: the label is "unknown".

Reply with ONE JSON object:
{"data_scope": ..., "api_access": ..., "api_access_quote": "...", "api_access_url": "...",
 "billed_party": ..., "billed_party_quote": "...", "billed_party_url": "...",
 "pricing_model": ..., "free_tier": ..., "price_note": ..., "pricing_url": ...,
 "changed": ["field: old -> new because ..."], "confidence": "high"|"medium"|"low"}"""


def fold(s):
    return re.sub(r"[^a-z0-9$%.]+", " ", (s or "").lower()).strip()


def gather(rec):
    name = rec.get("name") or rec["key"]
    doms = domains(rec)
    pages, seen = [], set()
    for q, d in [(f"{name} API pricing is the API free which plans include API access", doms or None),
                 (f"{name} pricing plans compare features API", doms or None),
                 (f"{name} developer API terms rate limits cost", doms or None)]:
        for url, text in search(q, 4, d):
            if url not in seen and text.strip():
                seen.add(url)
                pages.append((url, text))
    body, total = [], 0
    for url, text in pages:
        if total > 40000:
            break
        body.append(f"=== PAGE {url}\n{text}")
        total += len(text)
    return pages, "\n\n".join(body)


def run(rec, out):
    try:
        pages, body = gather(rec)
        texts = {u: fold(t) for u, t in pages}
        old = rec.get("commercial") or {}
        claim = {k: old.get(k) for k in ("data_scope", "api_access", "billed_party", "pricing_model", "price_note")}
        ctx = {"key": rec["key"], "name": rec.get("name"), "description": rec.get("description"), "auth": rec.get("decision")}
        txt = belt(MODEL, {"system_prompt": SYSTEM, "text": f"VENDOR: {json.dumps(ctx)}\nCLAIM: {json.dumps(claim)}\n\n{body}",
                           "stream": False, "temperature": 0, "reasoning_effort": "medium", "max_tokens": 2500}).get("response")
        c = parse_obj(txt)
        voided = []
        for f in ("api_access", "billed_party"):
            q, u = fold(c.get(f + "_quote")), c.get(f + "_url")
            ok = q and len(q) > 15 and (texts.get(u, "").find(q) >= 0 or any(t.find(q) >= 0 for t in texts.values()))
            if not ok and c.get(f) not in ("unknown", None):
                voided.append(f"{f}={c.get(f)} (quote not on the pages)")
                c[f] = "unknown"
        pu = c.get("pricing_url")
        if pu and pu.startswith("http://"):
            pu = c["pricing_url"] = "https://" + pu[7:]
        if pu and pu not in texts and pu.replace("https://", "http://", 1) not in texts:
            c["pricing_url"], c["price_note"], c["free_tier"] = None, None, None
        if c.get("price_note") and not c.get("pricing_url"):
            c["price_note"] = c["free_tier"] = None
        c["voided"] = voided
        if voided:
            c["confidence"] = "low"
        c["previous"] = claim
        c["pages"] = [u for u, _ in pages]
    except Exception as e:
        c = {"error": str(e)[:300]}
    c["key"] = rec["key"]
    with lock:
        with open(out, "a") as fh:
            fh.write(json.dumps(c) + "\n")
    return c


def group(c):
    d, b, a = c.get("data_scope"), c.get("billed_party"), c.get("api_access")
    if a == "plan_gated":
        return "plan_gated"
    if d == "public" and b == "key_or_app_owner" and a == "paid_only":
        return "public_paid"
    if d == "public" and (b == "none" or a in ("free", "free_tier")):
        return "public_free"
    if d in ("personal", "organization", "mixed") and b == "key_or_app_owner":
        return "app_owner_pays"
    if d in ("personal", "organization", "mixed") and b == "connected_account":
        return "their_plan"
    return "unknown"


def merge(src, recs):
    got = {}
    for line in open(src):
        c = json.loads(line)
        if "error" not in c:
            got[c["key"]] = c
    n = 0
    for p in Path(recs).glob("*.json"):
        r = json.load(open(p))
        c = got.get(r["key"])
        if not c:
            continue
        keep = {k: v for k, v in c.items() if k not in ("key", "pages", "previous")}
        keep["rechecked"] = "2026-12-05"
        r["commercial_history"] = (r.get("commercial_history") or []) + [r.get("commercial")]
        r["commercial"] = keep
        json.dump(r, open(p, "w"), indent=1, sort_keys=True)
        n += 1
    print(f"merged {n}")


def main():
    a = sys.argv[1:]
    if a[0] == "--merge":
        return merge(a[1], a[2])
    recs, out = Path(a[0]), a[1]
    groups = set(a[a.index("--only-groups") + 1].split(","))
    only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else None
    workers = int(a[a.index("--workers") + 1]) if "--workers" in a else 10
    done = set()
    if Path(out).exists():
        done = {json.loads(l)["key"] for l in open(out) if "error" not in json.loads(l)}
    todo = []
    for p in sorted(recs.glob("*.json")):
        r = json.load(open(p))
        c = r.get("commercial") or {}
        if r.get("status") in ("ready", "hold") and c and r["key"] not in done and \
                (group(c) in groups or ("low" in groups and c.get("confidence") == "low")) and not c.get("set_by") and (not only or r["key"] in only):
            todo.append(r)
    print(f"{len(todo)} to recheck, {len(done)} done", flush=True)
    with cf.ThreadPoolExecutor(workers) as ex:
        for n, c in enumerate(ex.map(lambda r: run(r, out), todo), 1):
            print(f"[{n}/{len(todo)}] {c['key']}: {c.get('previous', {}).get('api_access')}/{c.get('previous', {}).get('billed_party')} -> "
                  f"{c.get('api_access')}/{c.get('billed_party')} {c.get('voided') or ''}{c.get('error', '')[:60]}", flush=True)


if __name__ == "__main__":
    main()
