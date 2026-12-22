#!/usr/bin/env python3
"""Research connection records from vendor docs, on inference.sh (belt).

For each item: the pages the record already cites, fetched again (Tavily
extract), then Tavily search (aggregators excluded) for more of the vendor's
auth docs, with page text; a model turns only that text into a record (BRIEF.md); then a
mechanical check: every URL and host the record states must appear in the
fetched text, or it is dropped and confidence lowered. No session tools, no
memory: a fact with no page behind it does not survive.

usage: research.py <items.json> <out.jsonl> [--workers N] [--model M]
Resumable: items already in out.jsonl are skipped.
"""
import concurrent.futures as cf
import json
import re
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
BRIEF = (HERE / "BRIEF.md").read_text()
AGGREGATORS = ["withone.ai", "picaos.com", "nango.dev", "composio.dev", "merge.dev", "useparagon.com",
               "pipedream.com", "zapier.com", "make.com", "n8n.io", "unified.to", "apideck.com",
               "rollout.com", "generalinput.com", "integrations.sh", "rapidapi.com", "postman.com",
               "apitracker.io", "publicapis.io", "apilayer.com/marketplace", "g2.com", "capterra.com"]
PAGE_CHARS, TOTAL_CHARS = 9000, 42000


def belt(app, inp, function=None, timeout=240):
    cmd = ["belt", "app", "run", app, "--no-input", "-j", "--input", json.dumps(inp)]
    if function:
        cmd += ["--function", function]
    for attempt in range(3):
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        try:
            d = json.loads(p.stdout)
            if d.get("status") in (9, "completed") or d.get("output"):
                return d["output"]
        except (json.JSONDecodeError, KeyError):
            pass
    raise RuntimeError(f"{app}: {p.stderr[-300:] or p.stdout[-300:]}")


def search(q, n=5, domains=None):
    inp = {"query": q, "max_results": n, "search_depth": "advanced", "chunks_per_source": 3,
           "include_raw_content": "markdown", "exclude_domains": AGGREGATORS}
    if domains:
        inp["include_domains"] = domains
        inp.pop("exclude_domains")
    out = belt("tavily/api", inp, "search")
    res = (out.get("raw") or {}).get("results") or out.get("results") or []
    # the relevant chunks first (Tavily picks them for the query), then the page
    return [(r["url"], ((r.get("content") or "") + "\n---\n" + (r.get("raw_content") or ""))[:PAGE_CHARS])
            for r in res if r.get("url")]


def extract(urls):
    """The pages at urls, fetched again: what a record already cites."""
    urls = [u for u in urls if u.startswith("https://") and not any(a in u for a in AGGREGATORS)][:6]
    if not urls:
        return []
    try:
        out = belt("tavily/api", {"urls": urls, "format": "markdown"}, "extract")
    except RuntimeError:  # search still runs; check() holds what it can't see
        return []
    res = (out.get("raw") or {}).get("results") or out.get("results") or []
    return [(r["url"], (r.get("raw_content") or "")[:PAGE_CHARS]) for r in res if r.get("url")]


def gather(item):
    name = re.sub(r"\s*\((legacy|mcp)\)\s*", "", item["name"], flags=re.I) or item["key"]
    pages, seen = [], set()
    # What the record stands on comes first, so a search that happens to
    # return other pages tonight cannot take its evidence away.
    cur = item.get("current") or {}
    for url, text in extract(list(dict.fromkeys((cur.get("sources") or []) + [cur.get("docs_url") or ""]))):
        if url not in seen and text.strip():
            seen.add(url)
            pages.append((url, text))
    doms = item.get("domains") or []
    queries = [(f"{name} API authentication API key OAuth developer docs", doms or None),
               (f"{name} OAuth 2.0 authorize token endpoint scopes developer", doms or None)]
    for q in item.get("queries") or []:  # targeted: what the last attempt lacked
        queries.insert(0, (q.format(name=name), doms or None))
    if doms:  # the vendor's own domains first; the open web once, as a fallback
        queries.append((f"{name} API authentication developer docs", None))
    for q, d in queries:
        for url, text in search(q, 5, d):
            if url not in seen and text.strip():
                seen.add(url)
                pages.append((url, text))
    for h in item.get("hints") or []:
        if h.get("url") and h["url"] not in seen and h["url"].startswith("https://") and len(pages) < 12:
            pages.append((h["url"], f"(pointer only, not fetched: {h.get('kind')} {json.dumps(h.get('auth'))})"))
    body, total = [], 0
    for url, text in pages:
        if total > TOTAL_CHARS:
            break
        body.append(f"=== PAGE {url}\n{text}")
        total += len(text)
    return name, pages, "\n\n".join(body)


SYSTEM = BRIEF + """

## This run
You have NO web access. The vendor pages fetched for you are below the item.
Use only what those pages say. A field the pages don't state is null.
ITEM.current, when given, is the record the directory holds now, built from
an earlier read of the same vendor's pages (its sources are fetched again
below). Start from it: change a field only where a page below says otherwise
or adds to it, and keep a field a page below still supports.
"sources" lists only PAGE urls you used, and only vendor-owned ones.
Reply with ONE JSON object (the record), no prose, no code fence."""


def ask(model, item, name, body):
    meta = {'key': item['key'], 'name': name, 'family': item.get('family')}
    if item.get("previous"):
        meta["previous_attempt"] = item["previous"]
    if item.get("current"):
        meta["current"] = item["current"]
    user = f"ITEM: {json.dumps(meta)}\n\n{body}"
    out = belt(model, {"system_prompt": SYSTEM, "text": user, "stream": False, "temperature": 0,
                       "reasoning_effort": "low", "max_tokens": 6000})
    return parse_obj(out.get("response") or ""), out.get("usage") or {}


def parse_obj(txt):
    """The first JSON object in txt that parses (skipping template braces)."""
    dec = json.JSONDecoder()
    for m in re.finditer(r"\{", txt or ""):
        try:
            obj, _ = dec.raw_decode(txt[m.start():])
            if isinstance(obj, dict) and obj:
                return obj
        except json.JSONDecodeError:
            continue
    raise ValueError("no JSON object in reply")


URLISH = re.compile(r"https://[^\s\"'<>)\]]+")


def check(rec, pages):
    """Every stated URL/host must be in the fetched text; sources must be fetched pages."""
    corpus = "\n".join(t for _, t in pages).lower() + "\n" + "\n".join(u for u, _ in pages).lower()
    fetched = {u for u, _ in pages}
    dropped = []

    def seen(s):
        s = s.lower().rstrip("/")
        core = re.sub(r"\{\{[^}]*\}\}|\{[^}]*\}", "", s)  # templated parts can't be literal
        parts = [p for p in re.split(r"\{\{[^}]*\}\}|\{[^}]*\}", s) if len(p) > 6]
        return s in corpus or core in corpus or (parts and all(p in corpus for p in parts))

    rec["sources"] = [u for u in rec.get("sources") or [] if u in fetched and not any(a in u for a in AGGREGATORS)]
    o = rec.get("oauth") or {}
    for k in ("authorization_endpoint", "token_endpoint", "revocation_endpoint", "userinfo_url"):
        if o.get(k) and not seen(o[k]):
            dropped.append(f"oauth.{k}={o[k]}")
            o[k] = None
    hosts = []
    for h in rec.get("api_hosts") or []:
        if seen(h.lstrip(".")):
            hosts.append(h)
        else:
            dropped.append(f"host={h}")
    rec["api_hosts"] = hosts
    k = rec.get("api_key") or {}
    if k.get("param_name") and k.get("placement") in ("header", "query") and not seen(k["param_name"]):
        dropped.append(f"api_key.param_name={k['param_name']}")
        k["param_name"] = None
    if dropped or not rec["sources"]:
        rec["confidence"] = "low" if (not rec["sources"] or len(dropped) > 1) else min(rec.get("confidence", "medium"), "medium", key=["low", "medium", "high"].index)
    rec["unverified"] = dropped
    return rec


lock = threading.Lock()


def run(item, model, out):
    try:
        name, pages, body = gather(item)
        if not pages:
            rec = {"key": item["key"], "decision": "leave_out", "leave_out_reason": "no vendor pages found", "confidence": "low", "sources": []}
            usage = {}
        else:
            rec, usage = ask(model, item, name, body)
            rec["key"] = item["key"]
            rec = check(rec, pages)
        rec["tier"] = item.get("tier")
        rec["researched_by"] = {"pipeline": "research.py", "model": model, "pages": [u for u, _ in pages], "tokens": usage.get("total_tokens")}
    except Exception as e:  # recorded, retried next run
        rec = {"key": item["key"], "error": str(e)[:300]}
    with lock:
        with open(out, "a") as fh:
            fh.write(json.dumps(rec) + "\n")
    return rec


def main():
    args = sys.argv[1:]
    items = json.load(open(args[0]))
    out = args[1]
    workers = int(args[args.index("--workers") + 1]) if "--workers" in args else 8
    model = args[args.index("--model") + 1] if "--model" in args else "anthropic/claude-sonnet-5-5"
    done = set()
    if Path(out).exists():
        for line in open(out):
            r = json.loads(line)
            if "error" not in r:
                done.add(r["key"])
    todo = [i for i in items if i["key"] not in done]
    print(f"{len(todo)} to research ({len(done)} done), {workers} workers, {model}", flush=True)
    with cf.ThreadPoolExecutor(workers) as ex:
        for n, r in enumerate(ex.map(lambda i: run(i, model, out), todo), 1):
            print(f"[{n}/{len(todo)}] {r['key']}: {r.get('decision') or 'ERROR ' + r.get('error', '')[:80]} {r.get('confidence', '')}", flush=True)


if __name__ == "__main__":
    main()
