# Commercial facts: whose data, who pays

Two questions, answered separately for each vendor's API (the API we reach,
not the vendor's app). Reply with ONE JSON object:

{
  "data_scope": "personal" | "organization" | "public" | "mixed",
  "data_scope_why": "one line",
  "api_access": "free" | "free_tier" | "paid_only" | "plan_gated" | "unknown",
  "billed_party": "key_or_app_owner" | "connected_account" | "none" | "unknown",
  "pricing_model": "per_request" | "per_unit" | "subscription" | "seat" | "credits" | "free" | "unknown",
  "free_tier": "what is free, in the vendor's words, or null",
  "price_note": "one line: entry price or unit price as the page states it, or null",
  "pricing_url": "the vendor page these facts come from, or null",
  "confidence": "high" | "medium" | "low"
}

## data_scope: whose data the API reads and acts on
- personal: one person's own account (their mailbox, their X posts, their
  fitness data). Signing in is signing in as that person.
- organization: a company's workspace or account (CRM, payments, helpdesk,
  cloud project). People sign in, but the data is the org's.
- public: no account's data; anyone's key gets the same answers (weather,
  search, maps, market data, LLMs, image generation).
- mixed: the API does both in a way that matters (Google: personal Gmail
  and Workspace orgs; X: public search and a person's own posts).

## api_access: what reaching the API costs
- free: no charge for API use.
- free_tier: some usage is free, more is paid.
- paid_only: every API call is paid (prepaid credits, pay per call, a paid
  API plan with no free tier).
- plan_gated: the API is free to call but only accounts on certain paid
  product plans may use it (HubSpot custom objects, Zoom some APIs, Slack
  Enterprise Grid APIs).
- unknown: the pages don't say.

## billed_party: who the API's charges land on
- key_or_app_owner: whoever owns the API key or the OAuth app pays for the
  calls, whoever signed in (X API: the developer app's plan pays; OpenAI:
  the key's org pays). On a platform's shared key or OAuth app, the
  platform pays for its users' calls.
- connected_account: the account signed in or whose key it is pays through
  its own subscription (Notion, Salesforce, Shopify: the API rides the
  customer's plan). The integrator pays nothing; the customer needs the
  right plan.
- none: nobody pays (free API).
- unknown.

Use only the pages given. A pricing fact with no page behind it is null.
"pricing_url" must be one of the PAGE urls and on the vendor's own domain.
Reply with the JSON object only.
