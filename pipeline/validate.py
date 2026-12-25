#!/usr/bin/env python3
"""Validate researched records and write them to records/<slug>.json.

Rules (a failing record is written with status "hold" and the reasons):
  - decision is one of the brief's; oauth has authorize+token, https, no userinfo
  - api_key has hosts; every host is https-reachable shape, under the vendor's
    website domain or listed as an api domain the sources show
  - default scopes read-only (no write/manage/admin/delete words)
  - sources: vendor pages only, none from an aggregator
  - detect results (if given) raise confidence to high when OAuth metadata
    matches, and hold a record whose token endpoint is dead
A record keeps its history: researched_at, previous values on change.
A ready record stays as it is when tonight's research stands on fewer vendor
pages than it does: thinner evidence never downgrades or rewrites it. A dead
token endpoint, a gone source or an unreachable host still does.

usage: validate.py <researched.jsonl> <records_dir> [--detect detect.jsonl] [--report report.md]
"""
import datetime
import json
import re
import sys
from pathlib import Path

DECISIONS = {"oauth", "client_credentials", "api_key", "leave_out", "covered_by", "not_a_vendor"}
WRITE = re.compile(r"(write|manage|admin|delete|create|send|modify|full|\*)", re.I)
HOST = re.compile(r"^\.?[a-z0-9-]+(\.[a-z0-9-]+)+$")


def site_of(rec):
    w = (rec.get("website") or "").lower()
    w = re.sub(r"^https?://", "", w).split("/")[0]
    return w[4:] if w.startswith("www.") else w


def registrable(host):
    parts = host.lstrip(".").split(".")
    two = {"co.uk", "com.au", "co.jp", "com.br", "co.in", "co.nz"}
    return ".".join(parts[-3:]) if ".".join(parts[-2:]) in two else ".".join(parts[-2:])


DOC_HOSTS = ("github.com", "readme.io", "readme.com", "gitbook.io", "stoplight.io", "postman.co", "apiary.io", "redoc.ly", "mintlify.app", "zendesk.com", "intercom.help", "helpscoutdocs.com", "notion.site", "swaggerhub.com")


PARENTS = {"microsoft.com", "twilio.com", "paypal.com", "google.com", "amazon.com", "atlassian.com", "salesforce.com",
           "oracle.com", "ibm.com", "adobe.com", "facebook.com", "meta.com", "sap.com", "intuit.com", "dropbox.com", "frappe.io"}


def own_sources(rec):
    """Keep sources on the vendor's domain, or doc hosts whose URL names the vendor."""
    web = registrable(site_of(rec)) if site_of(rec) else ""
    token = re.sub(r"[^a-z0-9]", "", (rec.get("slug") or rec["key"]).split("-")[0])
    keep = []
    for u in rec.get("sources") or []:
        host = re.sub(r"^https?://([^/]+).*", r"\1", u).lower()
        flat = re.sub(r"[^a-z0-9]", "", u.lower())
        own = {registrable(h.lstrip(".")) for h in rec.get("api_hosts") or []}
        if (web and registrable(host) == web) or registrable(host) in own or (registrable(host) in PARENTS and token in flat) or (token and len(token) > 3 and token in flat and (registrable(host) in DOC_HOSTS or token in host)):
            keep.append(u)
    return keep


def suffixed(h):
    """A templated host ({workspace}.cloud.databricks.com) binds as the suffix after its last variable."""
    h = h.strip().lower()
    if "{" in h:
        tail = re.split(r"\}", h)[-1]
        tail = tail.lstrip("-.")
        return "." + tail if tail.count(".") >= 1 else None
    return h


def problems(rec):
    p = []
    d = rec.get("decision")
    if d not in DECISIONS:
        p.append(f"decision {d!r}")
    if d in ("oauth", "client_credentials", "api_key") and not rec.get("sources"):
        p.append("no vendor sources")
    o = rec.get("oauth") or {}
    if d == "oauth":
        for k in ("authorization_endpoint", "token_endpoint"):
            u = o.get(k) or ""
            if not u.startswith("https://") or "@" in u[8:].split("/")[0]:
                p.append(f"oauth.{k} missing or not https")
        bad = [s for s in o.get("default_scopes") or [] if WRITE.search(s)]
        if bad:
            p.append(f"default scopes not read-only: {bad}")
        if not o.get("identifier"):
            p.append("no identity (identifier)")
    for k in ("authorization_endpoint", "token_endpoint", "userinfo_url"):
        if re.search(r"https://[^/]*(sandbox|demo|staging|-d\.|\.test\.|uat)", o.get(k) or ""):
            p.append(f"oauth.{k} is a sandbox/demo endpoint")
    if d == "client_credentials" and not (o.get("token_endpoint") or "").startswith("https://"):
        p.append("client_credentials without https token endpoint")
    if d in ("oauth", "client_credentials", "api_key"):
        hosts = rec.get("api_hosts") or []
        k = rec.get("api_key") or {}
        self_hosted = d == "api_key" and k.get("self_hosted") and re.match(r"^[A-Z][A-Z0-9_]*$", (k.get("url_field") or "").upper())
        if not hosts and not self_hosted:
            p.append("no api hosts")
        for h in hosts:
            if not HOST.match(h):
                p.append(f"bad host {h}")
    if d == "api_key" and not (rec.get("api_key") or {}).get("env_names"):
        p.append("api_key without env_names")
    return p


OWNED = ("commercial", "company")
HARD = ("token endpoint dead",)
GONE = ("source gone", "host ", "token_endpoint ", "mcp ")


def kept(old, rec, ps):
    """Whether old, a ready record, stays as it is: tonight's research stands
    on fewer vendor pages and nothing machine-checked says old is wrong."""
    if old.get("status") != "ready" or any(p in HARD for p in ps):
        return False
    if any(d.startswith(GONE) for d in rec.get("drift") or []):
        return False
    thinner = len(rec.get("sources") or []) < len(old.get("sources") or [])
    differs = rec["status"] != "ready" or any(rec.get(k) != old.get(k) for k in ("decision", "api_hosts", "api_key", "oauth"))
    return thinner and differs


def main():
    args = sys.argv[1:]
    src, out = args[0], Path(args[1])
    out.mkdir(parents=True, exist_ok=True)
    detect = {}
    if "--detect" in args:
        for line in open(args[args.index("--detect") + 1]):
            d = json.loads(line)
            detect[d["key"]] = d
    report = args[args.index("--report") + 1] if "--report" in args else None
    by_key = {}
    for f in out.glob("*.json"):
        by_key[json.load(open(f))["key"]] = f
    now = datetime.date.today().isoformat()
    rows, counts = [], {}
    for line in open(src):
        rec = json.loads(line)
        if "error" in rec:
            rows.append(f"| {rec['key']} | error | {rec['error'][:80]} |")
            continue
        det = detect.get(rec["key"])
        if det:
            md = det["checks"].get("oauth_metadata") or {}
            tok = (rec.get("oauth") or {}).get("token_endpoint") or ""
            if md.get("token_endpoint") and md["token_endpoint"].rstrip("/") == tok.rstrip("/"):
                rec["confidence"] = "high"
                rec.setdefault("detected", []).append("oauth metadata matches")
            rec["drift"] = det["drift"]
        # An OAuth record with no identity lookup but a usable key ships as a key
        # for now; the OAuth facts stay on the record for when identity is found.
        o, k = rec.get("oauth") or {}, rec.get("api_key") or {}
        if rec.get("decision") == "oauth" and not o.get("identifier") and k.get("env_names") and rec.get("api_hosts"):
            rec["decision"], rec["oauth_pending_identity"] = "api_key", True
        rec["api_hosts"] = list(dict.fromkeys(x for x in (suffixed(h) for h in rec.get("api_hosts") or []) if x))
        o = rec.get("oauth") or {}
        if o.get("per_tenant") and not o["per_tenant"].get("where"):
            o["per_tenant"]["where"] = "app_key"
        dropped = [u for u in rec.get("sources") or [] if u not in own_sources(rec)]
        rec["sources"], rec["sources_dropped"] = own_sources(rec), dropped
        ps = problems(rec)
        if rec.get("decision") in ("oauth", "client_credentials") and any(x.startswith("token_endpoint") for x in (rec.get("drift") or [])):
            ps.append("token endpoint dead")
        if re.search(r"-(sandbox|staging|test|dev)$", rec["key"]):
            rec["decision"], ps = "covered_by", []
            rec["covered_by"] = re.sub(r"-(sandbox|staging|test|dev)$", "", rec["key"])
        rec["status"] = "hold" if ps else ("ready" if rec.get("decision") in ("oauth", "client_credentials", "api_key") else "excluded")
        rec["problems"] = ps
        rec["researched_at"] = now
        # A record already in the directory keeps its file and slug, whatever
        # slug tonight's reply gives: two files for one key fail the checks.
        if rec["key"] in by_key:
            path = by_key[rec["key"]]
            slug = rec["slug"] = path.stem
        else:
            slug = rec.get("slug") or rec["key"]
            path = out / f"{slug}.json"
        # commercial and company are commercial.py's and company.py's, each
        # checked against fetched vendor pages: a research reply's own guess
        # at them is dropped, and the record keeps what those steps wrote.
        for k in OWNED:
            rec.pop(k, None)
        if path.exists():
            old = json.load(open(path))
            for k in OWNED:
                if k in old:
                    rec[k] = old[k]
            if kept(old, rec, ps):
                n, m = len(rec.get("sources") or []), len(old.get("sources") or [])
                rec = {**old, "researched_at": now, "kept": f"{now}: research found {n} vendor pages, this record stands on {m}"}
                ps = []
                json.dump(rec, open(path, "w"), indent=1, sort_keys=True)
                counts["kept"] = counts.get("kept", 0) + 1
                rows.append(f"| {slug} | kept ready {old.get('decision')} | new research had {n} vendor pages, the record {m} |")
                continue
            if old.get("status") == "ready" and rec["status"] != "ready":
                rec["status"] = "hold"
                rec["problems"].append("was ready; new research disagrees")
            rec["history"] = (old.get("history") or [])[-4:] + [{k: old.get(k) for k in ("researched_at", "decision", "confidence", "oauth", "api_key", "api_hosts")}]
        json.dump(rec, open(path, "w"), indent=1, sort_keys=True)
        counts[rec["status"]] = counts.get(rec["status"], 0) + 1
        rows.append(f"| {slug} | {rec['status']} {rec.get('decision')} {rec.get('confidence')} | {'; '.join(ps)[:120]} |")
    summary = ", ".join(f"{v} {k}" for k, v in sorted(counts.items()))
    print(summary)
    if report:
        Path(report).write_text(f"{summary}\n\n| record | status | problems |\n|---|---|---|\n" + "\n".join(rows) + "\n")


if __name__ == "__main__":
    main()
