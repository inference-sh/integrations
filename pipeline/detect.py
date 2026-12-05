#!/usr/bin/env python3
"""Detect: re-check each record's machine signals, no LLM. Nightly and free.

Per record:
  oauth_metadata  GET https://<auth host>/.well-known/oauth-authorization-server
                  and /.well-known/openid-configuration: do authorize/token match?
  token_endpoint  POST with no credentials: a live OAuth endpoint answers 400/401
                  (invalid_request/invalid_client), a dead one 404/5xx/DNS error
  api_hosts       HTTPS to each exact host: answers at all (any status) or not
  mcp             POST initialize to the MCP URL: 401 with WWW-Authenticate or 200
  sources         HEAD/GET each source URL: still 200? body hash for drift
Writes <out.jsonl>: {key, checks:{...}, drift:[...]} — drift is what the research
step re-reads tonight.

usage: detect.py <records.jsonl> <out.jsonl> [--prev prev.jsonl]
"""
import concurrent.futures as cf
import hashlib
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

UA = "infsh-directory-detect/0.1 (+https://inference.sh)"


def req(url, method="GET", data=None, headers=None, timeout=15):
    h = {"User-Agent": UA, **(headers or {})}
    r = urllib.request.Request(url, method=method, data=data, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read(400_000)
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read(20_000) if e.fp else b""
    except Exception as e:
        return None, {}, str(e).encode()


def concrete(url):
    return url and "{" not in url


def check(rec):
    c, drift = {}, []
    o = rec.get("oauth") or {}
    auth, tok = o.get("authorization_endpoint"), o.get("token_endpoint")
    if concrete(tok):
        st, _, _ = req(tok, "POST", b"grant_type=authorization_code&code=x", {"Content-Type": "application/x-www-form-urlencoded"})
        c["token_endpoint"] = st
        if st is None or st == 404 or st >= 500:
            drift.append(f"token_endpoint {tok} -> {st}")
    if concrete(auth):
        base = "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(auth))
        for wk in ("/.well-known/oauth-authorization-server", "/.well-known/openid-configuration"):
            st, _, body = req(base + wk)
            if st == 200:
                try:
                    md = json.loads(body)
                    c["oauth_metadata"] = {k: md.get(k) for k in ("authorization_endpoint", "token_endpoint", "revocation_endpoint", "userinfo_endpoint", "scopes_supported")}
                    if md.get("token_endpoint") and tok and md["token_endpoint"].rstrip("/") != tok.rstrip("/"):
                        drift.append(f"metadata token_endpoint {md['token_endpoint']} != {tok}")
                except json.JSONDecodeError:
                    pass
                break
    hosts = {}
    for h in rec.get("api_hosts") or []:
        if h.startswith("."):
            continue
        st, _, _ = req(f"https://{h}/", timeout=10)
        hosts[h] = st
        if st is None:
            drift.append(f"host {h} unreachable")
    c["api_hosts"] = hosts
    m = rec.get("mcp") or {}
    if concrete(m.get("url")):
        init = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "infsh-detect", "version": "0.1"}}}).encode()
        st, hd, _ = req(m["url"], "POST", init, {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        c["mcp"] = {"status": st, "www_authenticate": hd.get("WWW-Authenticate") or hd.get("www-authenticate")}
        if st is None or st == 404:
            drift.append(f"mcp {m['url']} -> {st}")
    src = {}
    for u in rec.get("sources") or []:
        st, _, body = req(u)
        src[u] = {"status": st, "sha": hashlib.sha256(body).hexdigest()[:16] if st == 200 else None}
        if st in (404, 410):
            drift.append(f"source gone {u}")
    c["sources"] = src
    return {"key": rec["key"], "checks": c, "drift": drift}


def main():
    recs = [json.loads(l) for l in open(sys.argv[1]) if l.strip()]
    recs = [r for r in recs if "error" not in r and r.get("decision") in ("oauth", "client_credentials", "api_key")]
    prev = {}
    if "--prev" in sys.argv:
        for l in open(sys.argv[sys.argv.index("--prev") + 1]):
            p = json.loads(l)
            prev[p["key"]] = p
    with open(sys.argv[2], "w") as out, cf.ThreadPoolExecutor(16) as ex:
        for res in ex.map(check, recs):
            old = prev.get(res["key"], {}).get("checks", {}).get("sources", {})
            for u, s in res["checks"].get("sources", {}).items():
                if old.get(u, {}).get("sha") and s.get("sha") and old[u]["sha"] != s["sha"]:
                    res["drift"].append(f"source changed {u}")
            out.write(json.dumps(res) + "\n")
    print(f"{len(recs)} checked")


if __name__ == "__main__":
    main()
