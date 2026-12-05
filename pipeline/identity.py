#!/usr/bin/env python3
"""Identity pass: an OAuth record with no identifier gets its "who am I" call.

Searches the vendor's docs for the current-user / current-account endpoint and
asks the model for only userinfo_url, identifier, account_id, name_template and
required_scopes, from the fetched text; the URL must appear on a page.

usage: identity.py <in.jsonl> <out.jsonl> [--workers N]
"""
import concurrent.futures as cf
import json
import re
import sys

from research import belt, search, parse_obj, AGGREGATORS

PROMPT = """You are given one SaaS vendor's API doc pages. Find the endpoint that returns the
CURRENT authenticated user or account for an OAuth access token (e.g. GET /me, /v1/users/me,
/oauth/userinfo, /account). Reply with ONE JSON object only:
{"userinfo_url": "https://...", "identifier": "{{user.<field>}}", "account_id": "{{user.<field>}}",
 "name_template": "{{user.<field>}}", "required_scopes": [], "source": "<page url>"}
Templates read the response JSON as user.<path> (arrays as .0). identifier is the most human
field (email, then login/username, then account name). If the pages don't show such an endpoint
and its response fields, reply {"userinfo_url": null}. Use only the pages."""


def fix(rec):
    o = rec.get("oauth") or {}
    if rec.get("decision") != "oauth" or o.get("identifier"):
        return rec
    name = rec.get("name") or rec["key"]
    doms = sorted({re.sub(r"^https?://([^/]+).*", r"\1", u) for u in rec.get("sources") or []} | ({rec["website"]} if rec.get("website") else set()))
    doms = sorted({".".join(d.split(".")[-2:]) for d in doms if d})
    pages, seen = [], set()
    for qq in (f"{name} REST API get current user /me endpoint response", f"{name} API reference authenticated user account endpoint example response"):
        for u, t in search(qq, 4, doms or None):
            if u not in seen:
                seen.add(u)
                pages.append((u, t))
    body = "\n\n".join(f"=== PAGE {u}\n{t}" for u, t in pages)[:40000]
    if not pages:
        return rec
    out = belt("anthropic/claude-sonnet-5-5", {"system_prompt": PROMPT, "text": f"VENDOR: {name} ({rec.get('website')})\n\n{body}",
                                               "stream": False, "temperature": 0, "reasoning_effort": "low", "max_tokens": 1500})
    got = parse_obj(out.get("response") or "")
    url = got.get("userinfo_url")
    corpus = "\n".join(t for _, t in pages).lower()
    path = re.sub(r"^https://[^/]+", "", url or "").lower()
    host = re.sub(r"^https://([^/]+).*", r"\1", url or "").lower()
    own = {".".join(h.lstrip(".").split(".")[-2:]) for h in (rec.get("api_hosts") or []) + [re.sub(r"^https://([^/]+).*", r"\1", o.get("token_endpoint") or "")] if h}
    if len(re.sub(r"^https://[^/]+", "", url or "").strip("/")) < 2 or re.search(r"(sandbox|demo|staging|-d\.|test)", host) or "graphql" in (url or "").lower() or ".".join(host.split(".")[-2:]) not in own:
        url = None
    if url and url.startswith("https://") and (url.lower() in corpus or (len(path) > 3 and path in corpus)) and got.get("identifier"):
        o.update({k: got.get(k) for k in ("userinfo_url", "identifier", "account_id", "name_template")})
        if got.get("required_scopes"):
            o["required_scopes"] = sorted(set((o.get("required_scopes") or []) + got["required_scopes"]))
        src = got.get("source")
        if src in [u for u, _ in pages] and not any(a in src for a in AGGREGATORS):
            rec["sources"] = (rec.get("sources") or []) + [src]
        rec["oauth"] = o
        rec.setdefault("identity_pass", url)
    return rec


def main():
    recs = [json.loads(l) for l in open(sys.argv[1])]
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 8

    def safe(r):
        try:
            return fix(r)
        except Exception as e:
            r["identity_error"] = str(e)[:200]
            return r
    with cf.ThreadPoolExecutor(workers) as ex, open(sys.argv[2], "w") as fh:
        for r in ex.map(safe, recs):
            fh.write(json.dumps(r) + "\n")
    print(sum(1 for r in recs if r.get("identity_pass")), "identities found")


if __name__ == "__main__":
    main()
