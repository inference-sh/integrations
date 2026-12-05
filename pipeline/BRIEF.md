# Research brief: connection records from vendor docs

You research a batch of SaaS/API vendors and write one JSON file. The records become provider definitions in our platform (inference.sh): an OAuth sign-in row, or an API-key entry that binds a pasted key to the vendor's API hosts.

## Sourcing rules (strict)
- Use ONLY the vendor's own docs, developer portal, official SDK repos, or official OpenAPI specs. Search the web and fetch the pages.
- NEVER use or open integration-aggregator catalogues as sources: withone.ai / Pica, Nango, Composio, Merge, Paragon, Pipedream, Zapier, Make, n8n, Unified.to, Apideck, Rollout, General Input. Don't copy their descriptions.
- Write descriptions yourself: 3–6 lowercase words of what an agent can do (e.g. "orders, products, customers").
- Every record carries the vendor URLs you used in "sources".
- Don't guess endpoints. If a URL isn't on a vendor page, leave it null and lower confidence.
- Budget: spend at most ~4 page fetches per vendor. Fast and accurate beats exhaustive.

## Our existing provider slugs (don't redo these)
addressfinder, aikido, airtable, amazon-ads, amazon-selling-partner, anthropic, apify, apollo, asana, atlassian, attio, autodesk, bamboohr, basecamp, bitbucket, bitquery, black-forest-labs, box, brex, bria, bytedance, calendly, canva, canvas, capsule, captions, cartesia, ceramic, civitai, claude-code, clickup, clio, close, clover, cohere, constant-contact, contentstack, context-dev, convex, dashscope, deel, deepseek, deliveroo, digitalocean, discord, dropbox, eachlabs, egnyte, elevenlabs, eventbrite, exa, fal, fastly, figma, fireworks, fish-audio, freeagent, freshbooks, front, gcp, github, gitlab, gong, google, google-cloud, google-gemini, google-sa, google-vertex, gorgias, grafana, groq, hailuo, hedra, heygen, highlevel, hubspot, huggingface, hyper3d, ideogram, intercom, inworld, klaviyo, kling, kommo, krea, kroger, lightspeed-retail, linear, linkedin, luma, mailchimp, melious, meshy, meta-ai, microsoft, minimax, miro, mistral, momence, monday, moneybird, mural, netsuite, notion, nusii, openai, openai-daybreak, openrouter, opper, pagerduty, paypal, phota, piapi, pika, pipedrive, pixverse, procore, pruna, quickbooks, recraft, reddit, replicate, resemble, reve, ringcentral, runway, sage, salesforce, salesloft, salla, seedance, sevenshifts, sharefile, shipbob, slack, soundcloud, splitwise, spotify, square, stability, stackexchange, stripe, suno, supabase, tavily, tencent-cloud, tiktok, timely, todoist, together, topaz, tripo, twitch, typeform, typesafe, uber-eats, vidu, webflow, whoop, wikimedia, wordpress, wrike, x, xai, xero, you, zendesk, zoho, zoom
If a batch item is really one of these (a product of a provider we have, e.g. "google-ads" is Google's OAuth), set decision "covered_by" and covered_by to our slug.

## Record (one per batch item, same order; JSON array, no comments)
{
  "key": "<batch key as given>",
  "slug": "<our slug: company/product name as one lowercase word or hyphenated if needed: shopify, docusign, better-stack>",
  "name": "<product name>",
  "website": "<home domain, e.g. shopify.com>",
  "category": "<crm|support|commerce|payments|finance|hr|recruiting|marketing|sales|analytics|devtools|cloud|data|ai|communication|productivity|storage|security|other>",
  "description": "<your own 3-6 words>",
  "docs_url": "<auth docs page>",
  "sources": ["<vendor urls>"],
  "decision": "oauth | client_credentials | api_key | leave_out | covered_by | not_a_vendor",
  "covered_by": null,
  "leave_out_reason": null,
  "auth_options": ["oauth_user","client_credentials","api_key","basic","signed_jwt","key_exchange","none"],
  "registration": "self_serve | review | partner | per_customer | none",
  "registration_note": "<one line: where/how an OAuth app is created, approval needed?>",
  "oauth": null | {
    "authorization_endpoint": "https://...", "token_endpoint": "https://...", "revocation_endpoint": null,
    "pkce": false, "client_auth": "basic|body", "token_request": "form|json",
    "scope_separator": " ", "scope_param_omitted": false,
    "default_scopes": ["<read-only scopes an agent needs>"],
    "required_scopes": ["<scopes the identity lookup needs, e.g. openid>"],
    "write_capabilities": [{"key":"<slug>.<area>","scopes":["..."],"name":"<Title>","description":"<what it allows>"}],
    "extra_authorize_params": {}, 
    "per_tenant": null | {"var":"subdomain","label":"Shop subdomain","placeholder":"acme","where":"app_key|callback"},
    "refresh": "<rotating refresh token? expiry? offline param?>",
    "userinfo_url": "https://...", "identifier": "{{user.email}}", "account_id": "{{user.id}}", "name_template": "{{user.name}}",
    "callback_params": ["<extra params the redirect carries, e.g. shop, realmId>"]
  },
  "api_key": null | {
    "env_names": ["ACME_API_KEY"],
    "placement": "bearer | header | query | basic_user | basic_password | body",
    "param_name": "<header or query name, e.g. X-Api-Key; null for bearer>",
    "value_prefix": "<e.g. 'Token ' if not 'Bearer '; else null>",
    "key_prefix": "<literal prefix keys start with, e.g. sk_live_; null if none documented>",
    "issued_at": "<URL or settings path where a user creates the key>",
    "extra_fields": [{"key":"ACME_SUBDOMAIN","label":"Subdomain","sensitive":false}]
  },
  "api_hosts": ["api.acme.com", ".acme.com for per-tenant subdomains"],
  "mcp": null | {"url":"https://mcp.acme.com/mcp","auth":"oauth|api_key|none","official":true},
  "test_endpoint": null | {"method":"GET","url":"https://api.acme.com/v1/me"},
  "rate_limits": "<short or null>",
  "confidence": "high|medium|low",
  "notes": "<anything odd: non-standard token request, two tokens per call, regional hosts, deprecated, acquired>"
}

## Deciding
- "oauth": a public authorization-code flow that a customer can register its own app for (self_serve or per_customer; "review" is fine if dev/test apps work before review). Use this when the API is mainly used per-user/per-account and OAuth gives real API access.
- "client_credentials": the vendor's API auth is client id+secret → token with no user consent.
- "api_key": a fixed, long-lived key/token sent on each call (any placement). Prefer this when OAuth is partner-only or the key is the normal way devs use the API. Fill api_key and api_hosts.
- If OAuth AND a key both exist, pick per the above but fill BOTH oauth and api_key blocks when you found them.
- "leave_out": key_exchange only (a password/key traded for a short-lived token each time), two credentials per call, no public API, partner-only with no key, product discontinued, or docs closed. Say why.
- "not_a_vendor": the name is generic or not a real API product (e.g. a feature, a protocol, an MCP-only wrapper with no API). Say what it is.
- api_hosts: exact API hosts the credential is sent to (api.x.com), never the marketing site unless the API lives there. Per-tenant: ".x.com". Regional hosts: list them all.
- default_scopes must be read-only. Writes go in write_capabilities (max 4).
- identifier must come from a real userinfo/me endpoint response field, or a callback param as {{callback.x}}; for client_credentials use null.

## Output
Write the JSON array to OUT_PATH (given in your task) with the Write tool. Then reply with one line: how many records, and counts by decision. Nothing else.

## Hints
Some batch items carry "hints": pointers from integrations.sh (MIT-licensed open registry). They are leads only (a spec URL, an MCP URL, an auth kind). Open the vendor page they point to and confirm; never cite integrations.sh as the source of a fact. If a hint is wrong, ignore it.

## Per-tenant and self-hosted (read this)
- Per-tenant URLs are fine for EVERY decision, not just oauth. If the token URL, API host or base URL contains a customer part (workspace, subdomain, region, account id, cluster), write it templated with single braces, exactly as the vendor docs show it: "https://{workspace}.cloud.databricks.com/oidc/v1/token", api_hosts ["{workspace}.cloud.databricks.com"]. Fill oauth.per_tenant {"var","label","placeholder","where":"app_key"} (also for client_credentials), or api_key.extra_fields for the customer part of an api_key vendor.
- Self-hosted products (the customer runs their own instance at their own URL: Metabase, Elasticsearch, WooCommerce stores, n8n self-host): set api_key.self_hosted true and api_key.url_field to the env name of the instance URL (e.g. "METABASE_URL"); api_hosts may then be empty. If the vendor ALSO has a cloud with a fixed host, list that host.
- If a decision is leave_out, make sure the reason is real: a vendor with a documented REST API and a key/token is not "no public API". AWS-style SigV4 signing is "two credentials / signing", not "no public API".

## Commercial facts (record.commercial, filled by commercial.py; COMMERCIAL.md is its brief)
- data_scope: personal | organization | public | mixed (whose data the API reaches)
- api_access: free | free_tier | paid_only | plan_gated | unknown (what calling it costs)
- billed_party: key_or_app_owner | connected_account | none | unknown (whom the charges land on)
- pricing_model, free_tier, price_note, pricing_url (vendor's own page), confidence

## Company facts (record.company, filled by company.py; no model)
- domains: registrable domains of the website, API hosts and docs (shared hosting suffixes left out)
- terms_url, privacy_url: links on the vendor's own domain, read off its home page (or /legal, or a
  search restricted to its domain), kept only if they answer 200 there; help-centre articles are not policies
