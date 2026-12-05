# integrations

The connections directory: one record per vendor, researched from the
vendor's own pages, with how to connect to it, the hosts its API answers
on, whose data it holds and who pays for its calls.

```
providers/<slug>.json   one record per vendor (618 on 2026-12-05)
catalogue.yaml          the ready records as inference.sh catalogue entries (pipeline/catalogue.py)
providers.go            Go package: embeds providers/ (All(), Ready()) and catalogue.yaml (Catalogue)
providers_test.go       the records' rules, run in CI and by the nightly
pipeline/               research, validate, detect, discover, commercial, export
state/detect.jsonl      last machine-check results, for drift
.github/workflows/      ci.yml (every push), nightly.yml (02:30 UTC)
```

## A record

| Field | Meaning |
|---|---|
| `status` | `ready` (may ship), `hold` (a fact is missing: see `problems`), `excluded` (left out: see `leave_out_reason` / `covered_by`) |
| `decision` | `oauth`, `client_credentials`, `api_key`, `leave_out`, `covered_by`, `not_a_vendor` |
| `oauth`, `api_key`, `api_hosts` | How to connect, and where the credential may be sent |
| `sources` | The vendor pages the facts come from; only the vendor's own domains |
| `confidence` | `high` when live OAuth metadata matched; `low` when a fact could not be checked |
| `commercial` | Whose data and who pays (below) |
| `company` | The vendor's domains, and its terms and privacy pages |
| `history`, `commercial_history` | Earlier values, kept when research changes a record |

The full schema and the sourcing rules are `pipeline/BRIEF.md`; the
commercial labels are `pipeline/COMMERCIAL.md`.

## Commercial labels

| Field | Values |
|---|---|
| `data_scope` | `personal` (one person's account), `organization` (a company's account), `public` (no account's data), `mixed` |
| `api_access` | `free`, `free_tier`, `paid_only`, `plan_gated` (API only on certain paid plans), `unknown` |
| `billed_party` | `key_or_app_owner` (whoever owns the key or OAuth app pays per call), `connected_account` (rides the customer's own plan), `none`, `unknown` |

Every label stands on a vendor page: `pricing_url` for prices, and after the
recheck a verbatim quote (`api_access_quote`, `billed_party_quote`) that must
appear in the fetched page text. A label without one is `unknown`.

## How facts are checked

- **research.py**: Tavily search (via belt, on inference.sh) restricted to
  the vendor's domains first; a model writes the record from the fetched
  pages only; every URL and host it states must appear in the page text,
  or it is dropped and confidence lowered.
- **validate.py**: https endpoints, no sandbox or demo hosts, read-only
  default scopes, an identity endpoint for OAuth, vendor-owned sources.
- **detect.py**: no model. OAuth `.well-known` metadata, token endpoint
  alive, hosts answer, MCP initialize, source page hashes. Drift re-queues
  a record.
- **commercial.py / recheck.py / judge.py**: the commercial labels, an
  adversarial recheck with quotes, and a judge for "free plan or trial?".

## Running

The pipeline uses the `belt` CLI with `INFERENCE_API_KEY` set.

```sh
python3 pipeline/research.py queue.json researched.jsonl --workers 8
python3 pipeline/validate.py researched.jsonl providers --report report.md
python3 pipeline/commercial.py providers commercial.jsonl && python3 pipeline/commercial.py --merge commercial.jsonl providers
go test ./...
```

The nightly does this for new, drifted and stale (> 90 days) records, up
to a budget, and pushes the result to `nightly/<run>` for a person to merge.
It needs the repo secret `INFERENCE_API_KEY`.

## Using the records

Go: `import "github.com/inference-sh/integrations"`, then `integrations.Ready()`,
or `integrations.Catalogue` for the catalogue. Anything else: read
`providers/*.json` or `catalogue.yaml`.

`catalogue.yaml` holds each ready record as the `credentials:` entry of an
inference.sh `inf.yml`, keyed by slug: the keys a person pastes (`secrets`),
the company (`provider`: name, website, terms, privacy) and how the
credential is used (`auth`: an api_key method with its hosts, or an oauth2
method). inference.sh's API imports this module and seeds a platform
provider from each entry whose slug it doesn't define, once; it never
rewrites a provider from here. Rows the generator can't express (Meta's token
exchange, Auth0's audience) are hand-written in `pipeline/hand/<slug>.yaml`
and named by the record's `hand_row`.

## Attribution

Candidate vendors are discovered partly from the integrations.sh index
(https://github.com/UsefulSoftwareCo/integrations, MIT), APIs.guru and the MCP
registry. Those are leads only: every fact in a record comes from the vendor's
own pages.

## License

See LICENSE. Vendor names and the facts they publish belong to the vendors.
