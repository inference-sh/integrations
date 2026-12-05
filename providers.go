// Package integrations is the connections directory: one record per
// vendor, researched from the vendor's own pages by the pipeline
// (pipeline/), each fact checked against the page text it came from.
//
// A record says how to connect to the vendor (Decision: OAuth, client
// credentials, an API key, or why it is left out), the hosts its API
// answers on, and what reaching it costs and whose data it holds
// (Commercial). Status "ready" records are the ones a product may ship;
// "hold" records are missing a fact; "excluded" ones are left out with a
// reason.
package integrations

import (
	"embed"
	"encoding/json"
	"fmt"
	"io/fs"
	"sort"
	"strings"
)

//go:embed providers/*.json
var files embed.FS

// Catalogue is catalogue.yaml: the ready records as inference.sh catalogue
// entries (the credentials: entries of an inf.yml, by slug), written by
// pipeline/catalogue.py. inference.sh seeds a platform provider from an
// entry whose slug it has no row for.
//
//go:embed catalogue.yaml
var Catalogue []byte

// Statuses a record may have.
const (
	StatusReady    = "ready"
	StatusHold     = "hold"
	StatusExcluded = "excluded"
)

// Provider is one vendor's record. Fields the pipeline adds and this
// type does not name stay in the file; they are not read here.
type Provider struct {
	Key          string      `json:"key"`
	Slug         string      `json:"slug,omitempty"`
	Name         string      `json:"name,omitempty"`
	Website      string      `json:"website,omitempty"`
	Category     string      `json:"category,omitempty"`
	Description  string      `json:"description,omitempty"`
	DocsURL      string      `json:"docs_url,omitempty"`
	Status       string      `json:"status"`
	Decision     string      `json:"decision"`
	Confidence   string      `json:"confidence,omitempty"`
	Sources      []string    `json:"sources,omitempty"`
	APIHosts     []string    `json:"api_hosts,omitempty"`
	OAuth        *OAuth      `json:"oauth,omitempty"`
	APIKey       *APIKey     `json:"api_key,omitempty"`
	Commercial   *Commercial `json:"commercial,omitempty"`
	Company      *Company    `json:"company,omitempty"`
	CoveredBy    string      `json:"covered_by,omitempty"`
	Problems     []string    `json:"problems,omitempty"`
	ResearchedAt string      `json:"researched_at,omitempty"`
}

// OAuth holds the sign-in facts of an oauth or client_credentials record.
type OAuth struct {
	AuthorizationEndpoint string   `json:"authorization_endpoint,omitempty"`
	TokenEndpoint         string   `json:"token_endpoint,omitempty"`
	UserInfoURL           string   `json:"userinfo_url,omitempty"`
	DefaultScopes         []string `json:"default_scopes,omitempty"`
	RequiredScopes        []string `json:"required_scopes,omitempty"`
	Identifier            string   `json:"identifier,omitempty"`
	PKCE                  bool     `json:"pkce,omitempty"`
}

// APIKey holds how an api_key record's key is sent.
type APIKey struct {
	EnvNames    []string `json:"env_names,omitempty"`
	Placement   string   `json:"placement,omitempty"`
	ParamName   string   `json:"param_name,omitempty"`
	ValuePrefix string   `json:"value_prefix,omitempty"`
	SelfHosted  bool     `json:"self_hosted,omitempty"`
	URLField    string   `json:"url_field,omitempty"`
}

// Commercial is whose data the API reaches and who pays for its calls
// (pipeline/COMMERCIAL.md).
type Commercial struct {
	DataScope    string `json:"data_scope,omitempty"`   // personal, organization, public, mixed
	APIAccess    string `json:"api_access,omitempty"`   // free, free_tier, paid_only, plan_gated, unknown
	BilledParty  string `json:"billed_party,omitempty"` // key_or_app_owner, connected_account, none, unknown
	PricingModel string `json:"pricing_model,omitempty"`
	FreeTier     string `json:"free_tier,omitempty"`
	PriceNote    string `json:"price_note,omitempty"`
	PricingURL   string `json:"pricing_url,omitempty"`
	Confidence   string `json:"confidence,omitempty"`
}

// Company is the vendor as a company: its domains, and the terms and
// privacy pages a person accepts by connecting (pipeline/company.py: links
// on the vendor's own domain that answered 200).
type Company struct {
	Domains    []string `json:"domains,omitempty"`
	TermsURL   string   `json:"terms_url,omitempty"`
	PrivacyURL string   `json:"privacy_url,omitempty"`
	CheckedAt  string   `json:"checked_at,omitempty"`
}

// ID is the record's slug, or its key when it has none.
func (p *Provider) ID() string {
	if p.Slug != "" {
		return p.Slug
	}
	return p.Key
}

// All returns every record, sorted by ID.
func All() ([]*Provider, error) {
	names, err := fs.Glob(files, "providers/*.json")
	if err != nil {
		return nil, err
	}
	out := make([]*Provider, 0, len(names))
	for _, n := range names {
		b, err := files.ReadFile(n)
		if err != nil {
			return nil, err
		}
		var p Provider
		if err := json.Unmarshal(b, &p); err != nil {
			return nil, fmt.Errorf("%s: %w", n, err)
		}
		out = append(out, &p)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].ID() < out[j].ID() })
	return out, nil
}

// Ready returns the records with status ready.
func Ready() ([]*Provider, error) {
	all, err := All()
	if err != nil {
		return nil, err
	}
	var out []*Provider
	for _, p := range all {
		if p.Status == StatusReady {
			out = append(out, p)
		}
	}
	return out, nil
}

// fileID is the record ID a providers/ file name gives.
func fileID(name string) string {
	return strings.TrimSuffix(strings.TrimPrefix(name, "providers/"), ".json")
}
