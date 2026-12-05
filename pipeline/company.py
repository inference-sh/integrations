#!/usr/bin/env python3
"""Company facts: the vendor's domains and its terms and privacy pages.

No model. For each record: fetch the vendor's home page (and /legal when the
home page names neither), take the links whose path reads as terms or
privacy, keep those on the vendor's own domain (or a parent company's named
in PARENTS), and keep a link only if it answers 200 on a host of that domain
after redirects. When the home page can't be fetched (a bot wall), a search
restricted to the vendor's domain proposes the pages, checked the same way.

domains: the registrable domains of the website, the API hosts and the docs.

usage: company.py <providers_dir> [--workers N] [--only k1,k2]
Writes record.company = {domains, terms_url, privacy_url, checked_at}.
"""
import concurrent.futures as cf
import datetime
import html.parser
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from validate import registrable, site_of

UA = "Mozilla/5.0 (compatible; integrations-directory/1.0; +https://github.com/inference-sh/integrations)"
TERMS = re.compile(r"(terms|\btos\b|/legal/?$|user-agreement|conditions|eula|/legal/terms|subscription-agreement)", re.I)
PRIVACY = re.compile(r"privacy", re.I)
# Hosting suffixes many parties share: a record's host there names no company.
SHARED = {"vercel.app", "herokuapp.com", "github.io", "netlify.app", "pages.dev", "workers.dev", "azurewebsites.net",
          "cloudfront.net", "amazonaws.com", "appspot.com", "web.app", "firebaseapp.com", "onrender.com", "fly.dev",
          "readme.io", "gitbook.io", "mintlify.app", "stoplight.io", "zendesk.com", "intercom.help", "notion.site"}
# Help centres and docs explain privacy settings; they aren't the policy.
HELP = re.compile(r"^(support|help|learn|docs|community|developer|developers|kb|knowledge)\.", re.I)
SKIP = re.compile(r"(cookie|\.pdf$|/blog/|/news/|/careers|#)", re.I)


class Links(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            h = dict(attrs).get("href")
            if h:
                self.links.append(h)


def fetch(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.geturl(), r.status, r.read(600_000).decode("utf-8", "replace")


def owned(url, doms):
    host = urllib.parse.urlparse(url).hostname or ""
    reg = registrable(host)
    return url.startswith("https://") and reg in doms


def alive(url, doms):
    """The final URL after redirects, if it answers 200 on an owned host;
    without its query when the page answers without one."""
    if "?" in url:
        bare = alive(url.split("?")[0], doms)
        if bare:
            return bare
    try:
        final, status, _ = fetch(url, 12)
        if status == 200 and owned(final, doms):
            return final.split("#")[0]
    except Exception:
        pass
    return None


def pick(links, base, doms):
    terms, privacy = [], []
    for h in links:
        u = urllib.parse.urljoin(base, h.strip())
        u = u.split("#")[0]
        pu = urllib.parse.urlparse(u)
        if not owned(u, doms) or SKIP.search(pu.path) or HELP.search(pu.hostname or "") or "/article" in pu.path:
            continue
        path = urllib.parse.urlparse(u).path
        if PRIVACY.search(path):
            privacy.append(u)
        elif TERMS.search(path):
            terms.append(u)
    # the shortest path is the general one (/terms over /terms/api-addendum)
    key = lambda u: (len(urllib.parse.urlparse(u).path), u)
    # a page that says terms beats a legal index (/legal/terms over /legal)
    tkey = lambda u: (0 if re.search(r"terms|\btos\b", urllib.parse.urlparse(u).path, re.I) else 1,) + key(u)
    return sorted(set(terms), key=tkey), sorted(set(privacy), key=key)


def domains_of(r):
    hosts = [site_of(r)] + [h.lstrip(".") for h in r.get("api_hosts") or []]
    if r.get("docs_url"):
        hosts.append(urllib.parse.urlparse(r["docs_url"]).hostname or "")
    out = []
    for h in hosts:
        if h and "{" not in h:
            d = registrable(h.lower())
            if d not in out and d not in SHARED:
                out.append(d)
    return out


def search_fallback(name, doms):
    from research import search
    found = []
    for q in (f"{name} terms of service", f"{name} privacy policy"):
        try:
            found += [u for u, _ in search(q, 3, doms)]
        except Exception:
            pass
    return found


def run(path):
    r = json.load(open(path))
    doms = domains_of(r)
    site = site_of(r)
    terms = privacy = None
    how = None
    if site and doms:
        links, base = [], f"https://{site}/"
        try:
            base, _, body = fetch(base)
            p = Links()
            p.feed(body)
            links = p.links
            how = "home page"
        except Exception:
            pass
        t, pv = pick(links, base, set(doms))
        if not (t and pv):
            try:
                b2, _, body = fetch(f"https://{site}/legal")
                p = Links()
                p.feed(body)
                t2, p2 = pick(p.links, b2, set(doms))
                t, pv = t or t2, pv or p2
            except Exception:
                pass
        if not (t and pv):
            cand = search_fallback(r.get("name") or r["key"], doms)
            t3, p3 = pick(cand, f"https://{site}/", set(doms))
            if (t3 and not t) or (p3 and not pv):
                how = (how + " + search") if how else "search"
            t, pv = t or t3, pv or p3
        terms = next((x for x in (alive(u, set(doms)) for u in t[:3]) if x), None)
        privacy = next((x for x in (alive(u, set(doms)) for u in pv[:3]) if x), None)
    r["company"] = {"domains": doms, "terms_url": terms, "privacy_url": privacy,
                    "found_by": how, "checked_at": datetime.date.today().isoformat()}
    json.dump(r, open(path, "w"), indent=1, sort_keys=True)
    return r["key"], doms, terms, privacy


def main():
    a = sys.argv[1:]
    d = Path(a[0])
    workers = int(a[a.index("--workers") + 1]) if "--workers" in a else 16
    only = set(a[a.index("--only") + 1].split(",")) if "--only" in a else None
    todo = []
    for p in sorted(d.glob("*.json")):
        r = json.load(open(p))
        if r.get("status") in ("ready", "hold") and (not only or r["key"] in only):
            todo.append(p)
    print(f"{len(todo)} records", flush=True)
    with cf.ThreadPoolExecutor(workers) as ex:
        for n, (k, doms, t, pv) in enumerate(ex.map(run, todo), 1):
            print(f"[{n}/{len(todo)}] {k}: {doms} terms={'y' if t else '-'} privacy={'y' if pv else '-'}", flush=True)


if __name__ == "__main__":
    main()
