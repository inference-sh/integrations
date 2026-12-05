#!/usr/bin/env python3
"""Export ready directory records into go/api.

  oauth / client_credentials -> rows in internal/authmethods/builtin_providers_catalog_directory.go
                                (directoryCatalogRows), hosts in recipes.yaml
  api_key                    -> keys in internal/models/provider_catalog.go
                                (secretKeyProviders) + a recipe: KeyCatalogue seeds the row
  every exported slug        -> websites, and apiDomains for hosts off the website's domain

Only records with status "ready", confidence medium or high, and a slug go/api
does not define yet. Everything else is listed in export-report.md with why.

usage: export.py <records_dir> <go/api dir> [--min-confidence medium]
"""
import glob
import json
import re
import sys
from pathlib import Path

recs_dir, api = Path(sys.argv[1]), Path(sys.argv[2])
AM = api / "internal/authmethods"
CONF = ["low", "medium", "high"]
minconf = sys.argv[sys.argv.index("--min-confidence") + 1] if "--min-confidence" in sys.argv else "medium"


def q(s):
    return json.dumps(s if s is not None else "", ensure_ascii=False)


def qs(xs):
    return "[]string{" + ", ".join(q(x) for x in xs) + "}"


def registrable(host):
    parts = host.lstrip(".").split(".")
    two = {"co.uk", "com.au", "co.jp", "com.br", "co.in", "co.nz", "com.mx"}
    return ".".join(parts[-3:]) if ".".join(parts[-2:]) in two else ".".join(parts[-2:])


def site(rec):
    w = re.sub(r"^https?://", "", (rec.get("website") or "").lower()).split("/")[0]
    return w[4:] if w.startswith("www.") else w


def tmpl(s, var):
    """Single-brace vendor placeholders ({shop}) become our {{shop}}."""
    if not s:
        return s
    s = re.sub(r"(?<!\{)\{([a-zA-Z_][a-zA-Z0-9_.]*)\}(?!\})", r"{{\1}}", s)
    return s


# what go/api already defines
cat = (AM / "builtin_providers_catalog.go").read_text()
have = set(re.findall(r'^\s+"([a-z0-9-]+)":', cat[cat.index("var websites"):cat.index("var apiDomains")], re.M))
have |= set(re.findall(r"^([a-z0-9][a-z0-9-]*):", (AM / "recipes.yaml").read_text(), re.M))
for f in AM.glob("builtin_providers*.go"):
    have |= set(re.findall(r'\b(?:oauth|app)\("([a-z0-9-]+)"', f.read_text()))
pc = (api / "internal/models/provider_catalog.go").read_text()
have_keys = {k.upper() for k in re.findall(r'Key: "([^"]+)"', pc)}

rows, recipes, websites, apidomains, keys, required, report = [], [], [], [], [], [], []
seen_slugs = set()
for p in sorted(recs_dir.glob("*.json")):
    r = json.load(open(p))
    slug = (r.get("slug") or r["key"]).lower()
    why = None
    if r.get("status") != "ready":
        why = r.get("status") + ": " + "; ".join(r.get("problems") or [r.get("leave_out_reason") or r.get("covered_by") or ""])
    elif CONF.index(r.get("confidence", "low")) < CONF.index(minconf):
        why = f"confidence {r.get('confidence')}"
    elif not re.match(r"^[a-z][a-z0-9-]*$", slug):
        why = "bad slug"
    elif slug in have or slug in seen_slugs:
        why = "slug already defined"
    o = r.get("oauth") or {}
    pt = o.get("per_tenant") or None
    if not why and pt and pt.get("where") == "callback":
        why = "tenant host comes from the redirect: needs a placed-endpoint row by hand"
    if why:
        report.append((slug, r.get("decision"), why))
        continue
    seen_slugs.add(slug)
    hosts = [h.lower() for h in r.get("api_hosts") or []]
    web = site(r)
    d = r["decision"]
    var = (pt or {}).get("var")

    if d in ("oauth", "client_credentials") and r.get("hand_row"):
        # A row written by hand (a flow the generator can't express: Meta's
        # token exchange, Auth0's audience); the record keeps its hosts.
        rows.append("\t\t" + Path(r["hand_row"]).read_text().strip() + "\n")
        if (o.get("required_scopes")):
            required.append(f'\t\t"{slug}": {qs(o["required_scopes"])},')
        recipes.append(f"# {slug}: {r.get('name')} API ({(r.get('sources') or [''])[0]}).\n{slug}:\n  hosts: [{', '.join(hosts)}]")
    elif d in ("oauth", "client_credentials"):
        f = []
        if d == "oauth":
            f.append(f"AuthorizationEndpoint: {q(tmpl(o['authorization_endpoint'], var))},")
        if o.get("scope_param_omitted"):
            f.append("OmitScopeParam: true,")
        else:
            defaults = list(dict.fromkeys((o.get("default_scopes") or []) + (o.get("required_scopes") or [])))
            if defaults:
                f.append(f"Scopes: {qs(defaults)},")
            if o.get("required_scopes"):
                f.append(f"RequiredScopes: {qs(o['required_scopes'])},")
                required.append(f'\t\t"{slug}": {qs(o["required_scopes"])},')
            if (o.get("scope_separator") or " ") != " ":
                f.append(f"ScopeSeparator: {q(o['scope_separator'])},")
        if o.get("pkce"):
            f.append("PKCE: true,")
        if o.get("extra_authorize_params"):
            f.append("ExtraAuthorizeParams: map[string]string{" + ", ".join(f"{q(k)}: {q(v)}" for k, v in sorted(o["extra_authorize_params"].items())) + "},")
        f.append(f"TokenEndpoint: {q(tmpl(o['token_endpoint'], var))},")
        if o.get("client_auth") == "body":
            f.append("ClientAuth: shared.AuthMethodClientAuthBody,")
        if o.get("token_request") == "json":
            f.append("TokenRequest: shared.AuthMethodTokenRequestJSON,")
        if (o.get("revocation_endpoint") or "").startswith("https://"):
            f.append(f"RevocationEndpoint: {q(tmpl(o['revocation_endpoint'], var))},")
        if d == "oauth":
            if (o.get("userinfo_url") or "").startswith("https://"):
                f.append(f"UserInfoURL: {q(tmpl(o['userinfo_url'], var))},")
            f.append(f"Identifier: {q(o['identifier'])},")
            if o.get("account_id"):
                f.append(f"AccountID: {q(o['account_id'])},")
            if o.get("name_template"):
                f.append(f"Name: {q(o['name_template'])},")
        if pt:
            f.append("AppKeys: []shared.AuthMethodAppKey{{Name: %s, Label: %s, Placeholder: %s}}," % (q(var), q(pt.get("label") or var), q(pt.get("placeholder") or "")))
            f.append('VarsHook: "app_fields",')
        caps = [c for c in (o.get("write_capabilities") or [])[:4] if c.get("scopes")]
        if caps and not o.get("scope_param_omitted"):
            f.append("Capabilities: []shared.AuthMethodCapability{")
            for c in caps:
                key = c["key"] if c["key"].startswith(slug + ".") else f"{slug}.{c['key'].split('.')[-1]}"
                f.append(f"\tcap({q(key)}, {qs(c['scopes'])}, {q(c.get('name') or key)}, {q(c.get('description') or '')}),")
            f.append("},")
        note = (r.get("registration_note") or "").replace("\n", " ")
        extra = (r.get("notes") or "").replace("\n", " ")
        comment = f"// {r.get('name') or slug}: {r.get('registration') or ''}. {note}".rstrip()
        comment += f"\n\t\t// confidence {r.get('confidence')}; sources: {', '.join(r.get('sources') or [])}"
        if extra:
            comment += f"\n\t\t// {extra[:400]}"
        body = "\n".join("\t\t\t" + x for x in f)
        helper = "oauth" if d == "oauth" else "app"
        rows.append(f"\t\t{comment}\n\t\t{helper}({q(slug)}, {q(r.get('name') or slug)}, {q(r.get('description'))}, {q(r.get('docs_url'))}, shared.AuthMethod{{\n{body}\n\t\t}}),\n")
        recipes.append(f"# {slug}: {r.get('name')} API ({(r.get('sources') or [''])[0]}).\n{slug}:\n  hosts: [{', '.join(hosts)}]")
    else:  # api_key
        k = r.get("api_key") or {}
        PLAIN = re.compile(r"(_ID|_HASH|SUBDOMAIN|DOMAIN|REGION|_URL|_HOST|ACCOUNT|WORKSPACE|_ORG|ORGANIZATION|_SITE|_INSTANCE|_ENV|ENVIRONMENT|_DC|DATACENTER)$")
        names = [e.upper() for e in k.get("env_names") or [] if re.match(r"^[A-Z][A-Z0-9_]*$", e.upper())]
        if k.get("self_hosted") and re.match(r"^[A-Z][A-Z0-9_]*$", (k.get("url_field") or "").upper()):
            names.append(k["url_field"].upper())
        plain = [e for e in names if PLAIN.search(e) and not re.search(r"(KEY|TOKEN|SECRET|PASS)", e)]
        plain += [f["key"].upper() for f in k.get("extra_fields") or [] if not f.get("sensitive") and re.match(r"^[A-Z][A-Z0-9_]*$", f.get("key", "").upper())]
        plain = [e for e in plain if not re.search(r"(KEY|TOKEN|SECRET|PASS|PASSWORD|CREDENTIAL|PRIVATE)", e)]
        plain = list(dict.fromkeys(plain))
        envs = [e for e in names if e not in plain and e not in have_keys]
        if not envs:
            report.append((slug, d, "no env name free"))
            seen_slugs.discard(slug)
            continue
        have_keys |= set(envs)
        for e in envs:
            keys.append(f'\t{{Key: "{e}", Provider: "{slug}"}},')
        lines = [f"# {slug}: {r.get('name')} API ({(r.get('sources') or [''])[0]}).", f"{slug}:"]
        if hosts:
            lines.append(f"  hosts: [{', '.join(hosts)}]")
        else:
            lines[0] += " Self-hosted: the key binds to the hosts its owner's vault names."

        pn = k.get("param_name")
        if hosts and k.get("placement") == "header" and pn and pn.lower() != "authorization":
            lines.append(f"  param_name: {pn}")
        if hosts and k.get("placement") == "body":
            lines.append("  in_body: true")
        if plain:
            lines.append("  fields:")
            labels = {f.get("key", "").upper(): f.get("label") for f in k.get("extra_fields") or []}
            for e in plain:
                lines += [f"    - key: {e}", f"      label: {json.dumps(labels.get(e) or e.replace('_', ' ').lower())}", "      plain: true"]
        recipes.append("\n".join(lines))
    websites.append(f'\t"{slug}": "{web}",')
    def under(h, d):
        h = h.lstrip(".")
        return h == d or h.endswith("." + d)
    off = sorted({(registrable(h) if registrable(h) != registrable(web) else h.lstrip(".")) for h in hosts if not under(h, web)})
    if off:
        apidomains.append(f'\t"{slug}": {{{", ".join(q(x) for x in off)}}},')
    report.append((slug, d, "exported"))

head = '''package authmethods

import (
	"inference.sh/api/internal/models"
	"inference.sh/api/internal/models/shared"
)

// directoryCatalogRows are providers from the connections directory: each
// researched by the directory's pipeline from the vendor's own pages (the
// sources in each row's comment), checked so every URL and host it states
// appears on those pages, and validated (https, read-only default scopes,
// an identity). Like saasCatalogRows, a team connects through its own OAuth
// app; the first connect through one is its test, and a wrong path is a row
// edit. API-key providers from the directory are keys in the key catalog
// (models.secretKeyProviders) with a recipe, seeded by KeyCatalogue.
func directoryCatalogRows() []*models.AuthProvider {
	oauth := func(slug, name, description, docs string, spec shared.AuthMethod) *models.AuthProvider {
		spec.Kind = shared.AuthMethodOAuth2
		spec.Flow = shared.AuthMethodFlowAuthorizationCode
		return &models.AuthProvider{
			Scope:       shared.CredentialScopePlatform,
			Slug:        slug,
			DisplayName: name,
			Description: description,
			DocsURL:     docs,
			Website:     websites[slug],
			Specs:       []shared.AuthMethod{spec},
		}
	}
	app := func(slug, name, description, docs string, spec shared.AuthMethod) *models.AuthProvider {
		row := oauth(slug, name, description, docs, spec)
		row.Specs[0].Flow = shared.AuthMethodFlowClientCredentials
		return row
	}
	cap := func(key string, scopes []string, name, description string, satisfies ...string) shared.AuthMethodCapability {
		return shared.AuthMethodCapability{Key: key, Scopes: scopes, Satisfies: satisfies, DisplayName: name, Description: description}
	}
	_ = app
	_ = cap

	return []*models.AuthProvider{
'''
(AM / "builtin_providers_catalog_directory.go").write_text(head + "\n".join(rows) + "\t}\n}\n")


def insert_before_close(path, anchor, lines):
    s = path.read_text()
    i = s.index(anchor)
    j = s.index("\n}\n", i)
    path.write_text(s[:j] + "\n" + "\n".join(lines) + s[j:])


insert_before_close(AM / "builtin_providers_catalog.go", "var websites", ["\n\t// From the connections directory."] + websites)
if apidomains:
    insert_before_close(AM / "builtin_providers_catalog.go", "var apiDomains", ["\n\t// From the connections directory."] + apidomains)
if keys:
    insert_before_close(api / "internal/models/provider_catalog.go", "var secretKeyProviders", ["\n\t// From the connections directory: API-key providers bound by their recipe."] + keys)
with open(AM / "recipes.yaml", "a") as fh:
    fh.write("\n# From the connections directory.\n" + "\n".join(recipes) + "\n")
bp = AM / "builtin_providers.go"
s = bp.read_text()
if "directoryCatalogRows()" not in s:
    bp.write_text(s.replace("\trows = append(rows, saasCatalogRows()...)\n", "\trows = append(rows, saasCatalogRows()...)\n\trows = append(rows, directoryCatalogRows()...)\n"))
import subprocess
subprocess.run(["gofmt", "-w", str(AM), str(api / "internal/models/provider_catalog.go")], check=True)
Path("required.go.txt").write_text("\n".join(required) + "\n")
with open("export-report.md", "w") as fh:
    ex = [x for x in report if x[2] == "exported"]
    fh.write(f"{len(ex)} exported ({sum(1 for x in ex if x[1] != 'api_key')} sign-in rows, {sum(1 for x in ex if x[1] == 'api_key')} API-key), {len(report) - len(ex)} not\n\n| slug | decision | result |\n|---|---|---|\n")
    for slug, d, why in report:
        fh.write(f"| {slug} | {d} | {why} |\n")
print(f"{len(rows)} rows, {len(keys)} keys, {len(recipes)} recipes; see export-report.md")

# The ratchet tests list every bound OAuth row, every suffix host and every
# named header: extend them with what this export added.
T = AM
oauth_slugs = re.findall(r'^\t\t(?:oauth|app)\("([a-z0-9-]+)"', (AM / "builtin_providers_catalog_directory.go").read_text(), re.M)
added = {x.split(":")[0].strip() for x in recipes for x in [x.split("\n")[1]]}
suffix, named = {}, 0
for block in recipes:
    lines = block.split("\n")
    slug = lines[1].rstrip(":")
    hl = [l for l in lines if l.startswith("  hosts:")]
    hs = [h.strip() for h in hl[0].split("[", 1)[1].rstrip("]").split(",") if h.strip()] if hl else []
    if [h for h in hs if h.startswith(".")]:
        suffix[slug] = [h for h in hs if h.startswith(".")]
    if any(l.startswith("  param_name:") for l in lines):
        named += 1
bt = T / "bound_tokens_test.go"
s = bt.read_text()
i = s.index("assert.Equal(t, []string{", s.index("func TestBuiltinOAuth_allBound"))
j = s.index("}, slugs)", i)
cur = re.findall(r'"([a-z0-9-]+)"', s[i:j])
allslugs = sorted(set(cur) | set(oauth_slugs))
body = "\n".join("\t\t" + ", ".join(q(x) for x in allslugs[k:k + 8]) + "," for k in range(0, len(allslugs), 8))
bt.write_text(s[:i] + "assert.Equal(t, []string{\n" + body + "\n\t" + s[j:])
b = T / "bound_test.go"
s = b.read_text()
j = s.index("}, suffixes)")
b.write_text(s[:j] + "".join(f"\t\t{q(k)}: {{{', '.join(q(h) for h in v)}}},\n" for k, v in sorted(suffix.items())) + "\t" + s[j:].lstrip("\t"))
r = T / "recipes_test.go"
s = r.read_text()
m = re.search(r"assert\.Equal\(t, (\d+), n\)", s[s.index("func TestRecipes_namedHeaderIsTheBoundForm"):])
old = int(m.group(1))
r.write_text(s.replace(f"assert.Equal(t, {old}, n)", f"assert.Equal(t, {old + named}, n)", 1))
headers = {}
for block in recipes:
    lines = block.split("\n")
    for l in lines:
        if l.startswith("  param_name:"):
            headers[lines[1].rstrip(":")] = l.split(":", 1)[1].strip()
ct = api / "internal/domain/credential/recipe_header_authfor_test.go"
s = ct.read_text()
a = s.index("{", s.index("var recipeHeaders")) + 1
ct.write_text(s[:a] + "\n" + "".join(f"\t{q(k)}: {q(v)},\n" for k, v in sorted(headers.items())) + s[a:])
subprocess.run(["gofmt", "-w", str(ct)], check=True)
if required:
    p = T / "builtin_providers_test.go"
    s = p.read_text()
    a = s.index("want := map[string][]string{", s.index("func TestBuiltinSchemes_requiredScopes")) + len("want := map[string][]string{")
    p.write_text(s[:a] + "\n" + "\n".join(required) + s[a:])
subprocess.run(["gofmt", "-w", str(T)], check=True)
print(f"ratchets: +{len(oauth_slugs)} bound rows, +{len(suffix)} suffix providers, +{named} named headers, +{len(required)} required")
