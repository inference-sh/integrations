package integrations

import (
	"encoding/json"
	"io/fs"
	"net/url"
	"strings"
	"testing"
)

var decisions = map[string]bool{"oauth": true, "client_credentials": true, "api_key": true, "leave_out": true, "covered_by": true, "not_a_vendor": true}

func TestAll_parsesEveryFile(t *testing.T) {
	all, err := All()
	if err != nil {
		t.Fatal(err)
	}
	if len(all) == 0 {
		t.Fatal("no records")
	}
}

// A file is named for its record, and no two records share a key.
func TestRecords_namedAndUnique(t *testing.T) {
	names, _ := fs.Glob(files, "providers/*.json")
	keys := map[string]string{}
	for _, n := range names {
		b, _ := files.ReadFile(n)
		var p Provider
		if err := json.Unmarshal(b, &p); err != nil {
			t.Fatalf("%s: %v", n, err)
		}
		if fileID(n) != p.ID() {
			t.Errorf("%s holds record %q", n, p.ID())
		}
		if other, ok := keys[p.Key]; ok {
			t.Errorf("key %q in %s and %s", p.Key, other, n)
		}
		keys[p.Key] = n
	}
}

// A ready record can be shipped: a known decision, vendor sources, https
// sign-in endpoints when it signs in by oauth, and hosts (or a self-hosted URL field).
func TestReady_shippable(t *testing.T) {
	ready, err := Ready()
	if err != nil {
		t.Fatal(err)
	}
	for _, p := range ready {
		id := p.ID()
		if !decisions[p.Decision] {
			t.Errorf("%s: decision %q", id, p.Decision)
		}
		switch p.Decision {
		case "oauth", "client_credentials", "api_key":
		default:
			t.Errorf("%s: ready with decision %q", id, p.Decision)
			continue
		}
		if len(p.Sources) == 0 {
			t.Errorf("%s: no sources", id)
		}
		selfHosted := p.APIKey != nil && p.APIKey.SelfHosted && p.APIKey.URLField != ""
		if len(p.APIHosts) == 0 && !selfHosted {
			t.Errorf("%s: no api hosts", id)
		}
		// The catalogue ships oauth endpoints only for oauth and
		// client_credentials records; an api_key record's oauth block is
		// research notes and may hold a self-hosted "{instance_url}/..." form.
		if p.OAuth != nil && p.Decision != "api_key" {
			for _, u := range []string{p.OAuth.AuthorizationEndpoint, p.OAuth.TokenEndpoint, p.OAuth.UserInfoURL} {
				if u != "" && !strings.HasPrefix(u, "https://") {
					t.Errorf("%s: endpoint %q is not https", id, u)
				}
			}
		}
	}
}

// Commercial labels use the brief's values, and a stated price has its
// vendor page.
func TestCommercial_values(t *testing.T) {
	allowed := map[string]map[string]bool{
		"data_scope":   {"personal": true, "organization": true, "public": true, "mixed": true, "": true},
		"api_access":   {"free": true, "free_tier": true, "paid_only": true, "plan_gated": true, "unknown": true, "": true},
		"billed_party": {"key_or_app_owner": true, "connected_account": true, "none": true, "unknown": true, "": true},
	}
	all, _ := All()
	for _, p := range all {
		c := p.Commercial
		if c == nil {
			continue
		}
		for f, v := range map[string]string{"data_scope": c.DataScope, "api_access": c.APIAccess, "billed_party": c.BilledParty} {
			if !allowed[f][v] {
				t.Errorf("%s: %s %q", p.ID(), f, v)
			}
		}
		if c.PriceNote != "" && c.PricingURL == "" {
			t.Errorf("%s: price note without a pricing page", p.ID())
		}
		if c.PricingURL != "" {
			if u, err := url.Parse(c.PricingURL); err != nil || u.Scheme != "https" {
				t.Errorf("%s: pricing url %q", p.ID(), c.PricingURL)
			}
		}
	}
}

// catalogue.yaml is there and names entries.
func TestCatalogue_present(t *testing.T) {
	if !strings.Contains(string(Catalogue), "\n  auth:\n") {
		t.Fatal("catalogue.yaml has no entries")
	}
}
