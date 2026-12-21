package authz

import (
	"encoding/json"
	"strings"
	"testing"

	"github.com/Sefaria/Sefaria-Project/auth-service/internal/registry"
)

type fakeLookup map[string]registry.Key

func (f fakeLookup) Lookup(k string) (registry.Key, bool) { v, ok := f[k]; return v, ok }

const (
	alpha   = "sfr_alpha000000000000000000000000001"
	beta    = "sfr_beta0000000000000000000000000001"
	revoked = "sfr_revoked00000000000000000000001"
	unknown = "sfr_unknown00000000000000000000001"
)

var reg = fakeLookup{
	alpha:   {ID: "11111111-1111-1111-1111-111111111111", Key: alpha, ProjectID: "proj_alpha", Tier: "developer"},
	beta:    {ID: "22222222-2222-2222-2222-222222222222", Key: beta, ProjectID: "proj_beta", Tier: "partner", AllowedOrigins: []string{"beta.example.org"}},
	revoked: {ID: "33333333-3333-3333-3333-333333333333", Key: revoked, ProjectID: "proj_alpha", Tier: "developer", Revoked: true},
}

var enforce = Config{Mode: ModeEnforce, GatedPaths: []string{"/api/knn-search"}, HelpURL: "https://developers.sefaria.org/help/"}
var observe = Config{Mode: ModeObserve, GatedPaths: []string{"/api/knn-search"}, HelpURL: "https://developers.sefaria.org/help/"}

func TestDecideEnforce(t *testing.T) {
	cases := []struct {
		name                        string
		r                           Request
		allow                       bool
		status                      int
		code, project, tier, result string
	}{
		{"valid key", Request{Path: "/api/texts/Genesis.1", APIKey: alpha}, true, 200, "", "proj_alpha", "developer", "ok"},
		{"valid key, any origin when none registered", Request{Path: "/x", APIKey: alpha, Origin: "https://x.org"}, true, 200, "", "proj_alpha", "developer", "ok"},
		{"unknown key on gated path", Request{Path: "/api/knn-search", Method: "POST", APIKey: unknown}, false, 401, "api_key_invalid", "", "", "api_key_invalid"},
		{"revoked key on gated path", Request{Path: "/api/knn-search", Method: "POST", APIKey: revoked}, false, 401, "api_key_invalid", "", "", "api_key_invalid"},
		{"unknown key on ungated path is anonymous", Request{Path: "/x", APIKey: unknown}, true, 200, "", "", "anonymous", "api_key_invalid"},
		{"revoked key on ungated path is anonymous", Request{Path: "/x", APIKey: revoked}, true, 200, "", "", "anonymous", "api_key_invalid"},
		{"registered origin ok", Request{Path: "/x", APIKey: beta, Origin: "https://beta.example.org"}, true, 200, "", "proj_beta", "partner", "ok"},
		{"registered domain, www subdomain ok", Request{Path: "/x", APIKey: beta, Origin: "https://www.beta.example.org"}, true, 200, "", "proj_beta", "partner", "ok"},
		{"registered origin mismatch", Request{Path: "/x", APIKey: beta, Origin: "https://evil.example.org"}, false, 403, "origin_not_allowed", "", "", "origin_not_allowed"},
		{"registered origin, call without Origin refused", Request{Path: "/x", APIKey: beta}, false, 403, "origin_not_allowed", "", "", "origin_not_allowed"},
		{"anonymous", Request{Path: "/api/texts/Genesis.1"}, true, 200, "", "", "anonymous", "anonymous"},
		{"embed by Origin", Request{Path: "/api/texts/Genesis.1", Origin: "https://embed-one.example.org"}, true, 200, "", "", "embed", "embed"},
		{"bearer without key defers to Envoy", Request{Path: "/x", Authorization: "Bearer abc.def.ghi"}, true, 200, "", "", "anonymous", "jwt_pending"},
		{"gated path without key", Request{Path: "/api/knn-search", Method: "POST"}, false, 401, "api_key_required", "", "", "api_key_required"},
		{"gated preflight without key", Request{Path: "/api/knn-search", Method: "OPTIONS", Origin: "https://embed.example.org"}, true, 200, "", "", "embed", "preflight"},
		{"OPTIONS without Origin on gated path", Request{Path: "/api/knn-search", Method: "OPTIONS"}, false, 401, "api_key_required", "", "", "api_key_required"},
		{"gated path with key", Request{Path: "/api/knn-search", Method: "POST", APIKey: alpha}, true, 200, "", "proj_alpha", "developer", "ok"},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			d := Decide(reg, enforce, c.r)
			if d.Allow != c.allow || d.Status != c.status || d.Code != c.code || d.Project != c.project || d.Tier != c.tier || d.Result != c.result {
				t.Fatalf("got %+v", d)
			}
		})
	}
}

func withKeyed(d Decision) Decision {
	d.Keyed = true
	return d
}

func withMeter(d Decision, meter string) Decision {
	d.Meter = meter
	return d
}

func TestDecidePreflight(t *testing.T) {
	for _, tc := range []struct {
		name string
		r    Request
		want Decision
	}{
		{"preflight", Request{Method: "OPTIONS", Path: "/x", Origin: "https://embed.example.org"}, withMeter(allow("", TierEmbed, "preflight"), MeterNone)},
		{"key takes precedence", Request{Method: "OPTIONS", Path: "/api/knn-search", Origin: "https://embed.example.org", APIKey: alpha}, withKeyed(withMeter(allow("proj_alpha", "developer", "ok"), MeterNone))},
		{"other method is not preflight", Request{Method: "GET", Path: "/api/knn-search", Origin: "https://embed.example.org"}, withMeter(deny(enforce, 401, CodeKeyRequired, msgKeyRequired), MeterNone)},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if got := Decide(reg, enforce, tc.r); got != tc.want {
				t.Fatalf("got %+v want %+v", got, tc.want)
			}
		})
	}
}

func TestDecideObserveNeverDenies(t *testing.T) {
	for name, r := range map[string]Request{
		"unknown": {Path: "/api/knn-search", APIKey: unknown}, "revoked": {Path: "/api/knn-search", APIKey: revoked},
		"origin": {Path: "/x", APIKey: beta, Origin: "https://evil.example.org"}, "gated": {Path: "/api/knn-search"},
	} {
		d := Decide(reg, observe, r)
		if !d.Allow || d.Status != 200 || d.Tier != "anonymous" || d.Project != "" || !strings.HasPrefix(d.Result, "observed:") {
			t.Fatalf("%s: %+v", name, d)
		}
	}
	if d := Decide(reg, observe, Request{Path: "/x", APIKey: alpha}); d.Result != "ok" || d.Tier != "developer" {
		t.Fatalf("observe must not alter allows: %+v", d)
	}
}

func TestBodyShapeAndNoLeak(t *testing.T) {
	d := Decide(reg, enforce, Request{Path: "/api/knn-search", Method: "POST", APIKey: unknown})
	var m map[string]string
	if err := json.Unmarshal(d.Body(enforce.HelpURL), &m); err != nil {
		t.Fatal(err)
	}
	if m["code"] != "api_key_invalid" || m["error"] == "" || m["help"] != "https://developers.sefaria.org/help/api_key_invalid" {
		t.Fatalf("body=%s", d.Body(enforce.HelpURL))
	}
	if strings.Contains(string(d.Body(enforce.HelpURL)), unknown) {
		t.Fatal("body leaks the key")
	}
	same := Decide(reg, enforce, Request{Path: "/api/knn-search", Method: "POST", APIKey: revoked})
	if string(same.Body(enforce.HelpURL)) != string(d.Body(enforce.HelpURL)) {
		t.Fatal("unknown and revoked must produce the same body (product spec: no hint which)")
	}
	o := Decide(reg, enforce, Request{Path: "/x", APIKey: beta, Origin: "https://evil.example.org"})
	if !strings.Contains(o.Message, "https://evil.example.org") {
		t.Fatalf("origin_not_allowed must name the origin seen: %q", o.Message)
	}
}

func TestPrefixAndBearer(t *testing.T) {
	if got := Prefix(alpha); got != "sfr_alpha0" {
		t.Fatalf("got %q", got)
	}
	if got := Prefix("short"); got != "" {
		t.Fatalf("got %q", got)
	}
	if tok, ok := BearerToken("Bearer abc"); !ok || tok != "abc" {
		t.Fatal("bearer parse")
	}
	if _, ok := BearerToken("Basic abc"); ok {
		t.Fatal("non-bearer accepted")
	}
}

func TestGatedPathEncodedAndDoubleSlash(t *testing.T) {
	cfg := Config{GatedPaths: []string{"/api/knn-search"}}
	for _, p := range []string{"/api/knn-search", "/api/%6bnn-search", "//api/knn-search", "/api/./knn-search", "/api/knn-search%2Fx"} {
		if !gated(cfg, p) {
			t.Errorf("gated(%q) = false, want true", p)
		}
	}
	if gated(cfg, "/api/texts/Genesis.1") {
		t.Error("ungated path reported gated")
	}
}

// A bad sfr_ key on an ungated path is answered as anonymous, flagged so the caller learns the key was not accepted.
func TestBadKeyUngatedIsAnonymousNotAccepted(t *testing.T) {
	for name, k := range map[string]string{"unknown": unknown, "revoked": revoked, "comma-joined unknown": alpha + "," + unknown, "comma-joined same key": alpha + "," + alpha} {
		for _, p := range []string{"/api/texts/Genesis.1", "/", "/static/js/app.js"} {
			t.Run(name+" "+p, func(t *testing.T) {
				d := Decide(reg, enforce, Request{Method: "GET", Path: p, APIKey: k})
				if !d.Allow || d.Status != 200 || d.Tier != TierAnonymous || d.Project != "" || d.Keyed || d.Result != CodeKeyInvalid || !d.KeyNotAccepted {
					t.Fatalf("got %+v", d)
				}
			})
		}
	}
}

// A legacy (Mongo, non-sfr_) key is not checked here. A gated route takes only sfr_ keys, so there it is an invalid
// key, not a missing one, and is not flagged as not accepted; elsewhere it counts as no key and Django checks it.
func TestLegacyKey(t *testing.T) {
	for _, legacy := range []string{"0123456789abcdef0123456789abcdef", "hello"} {
		d := Decide(reg, enforce, Request{Method: "POST", Path: "/api/knn-search", APIKey: legacy})
		if d.Allow || d.Status != 401 || d.Code != CodeKeyInvalid || d.Message != msgKeyNotSfr || d.KeyNotAccepted {
			t.Fatalf("gated legacy key %q: got %+v", legacy, d)
		}
		d = Decide(reg, enforce, Request{Method: "GET", Path: "/api/texts/Genesis.1", APIKey: legacy})
		if !d.Allow || d.Tier != TierAnonymous || d.Result != TierAnonymous || d.KeyNotAccepted || d.Keyed {
			t.Fatalf("ungated legacy key %q: got %+v", legacy, d)
		}
		d = Decide(reg, observe, Request{Method: "POST", Path: "/api/knn-search", APIKey: legacy})
		if !d.Allow || d.Result != "observed:"+CodeKeyInvalid || d.KeyNotAccepted {
			t.Fatalf("observed gated legacy key %q: got %+v", legacy, d)
		}
	}
	d := Decide(reg, enforce, Request{Method: "OPTIONS", Path: "/api/knn-search", Origin: "https://embed.example.org", APIKey: "hello"})
	if !d.Allow || d.Result != "preflight" {
		t.Fatalf("gated preflight with legacy key: got %+v", d)
	}
}

func TestGatedMessages(t *testing.T) {
	for _, c := range []struct {
		name string
		r    Request
		code string
		msg  string
	}{
		{"no key", Request{}, CodeKeyRequired, msgKeyRequired},
		{"sfr_ key as Bearer", Request{Authorization: "Bearer " + alpha}, CodeKeyRequired, msgKeyRequired + msgKeyNotInAuthz},
		{"bare sfr_ key in Authorization", Request{Authorization: alpha}, CodeKeyRequired, msgKeyRequired + msgKeyNotInAuthz},
		{"other Bearer token", Request{Authorization: "Bearer abc.def.ghi"}, CodeKeyRequired, msgKeyRequired},
		{"unknown key", Request{APIKey: unknown}, CodeKeyInvalid, msgKeyInvalid},
		{"revoked key", Request{APIKey: revoked}, CodeKeyInvalid, msgKeyInvalid},
		{"legacy key", Request{APIKey: "hello"}, CodeKeyInvalid, msgKeyNotSfr},
		{"repeated key", Request{APIKey: alpha + "," + alpha}, CodeKeyInvalid, msgKeyRepeated},
		{"repeated legacy key", Request{APIKey: "hello,hello"}, CodeKeyInvalid, msgKeyRepeated},
	} {
		t.Run(c.name, func(t *testing.T) {
			c.r.Method, c.r.Path = "POST", "/api/knn-search"
			d := Decide(reg, enforce, c.r)
			if d.Allow || d.Status != 401 || d.Code != c.code || d.Message != c.msg {
				t.Fatalf("got %+v", d)
			}
		})
	}
}

// Keys that fail the gate are 401 on a gated path, as before.
func TestInvalidSfrKeyGatedStill401(t *testing.T) {
	for name, k := range map[string]string{"unknown": unknown, "revoked": revoked, "comma-joined": alpha + "," + unknown} {
		t.Run(name, func(t *testing.T) {
			d := Decide(reg, enforce, Request{Method: "POST", Path: "/api/knn-search", APIKey: k})
			if d.Allow || d.Status != 401 || d.Code != CodeKeyInvalid || d.Result != CodeKeyInvalid {
				t.Fatalf("got %+v", d)
			}
		})
	}
}

// Observe mode never denies, but the bad key stays visible in the result and in the not-accepted flag.
func TestObserveModeInvalidKeyGated(t *testing.T) {
	d := Decide(reg, observe, Request{Method: "POST", Path: "/api/knn-search", APIKey: unknown})
	if !d.Allow || d.Status != 200 || d.Result != "observed:api_key_invalid" || !d.KeyNotAccepted {
		t.Fatalf("got %+v", d)
	}
}

// Envoy joins repeated headers with a comma: such a value is never a keyed allow, on any path.
func TestCommaJoinedKeyNeverKeyed(t *testing.T) {
	for _, v := range []string{alpha + "," + alpha, alpha + "," + unknown, alpha + ", " + alpha} {
		for _, p := range []string{"/api/knn-search", "/api/texts/Genesis.1"} {
			d := Decide(reg, enforce, Request{Method: "POST", Path: p, APIKey: v})
			if d.Keyed || d.Project != "" || d.Tier == "developer" {
				t.Fatalf("%s %q: keyed allow %+v", p, v, d)
			}
		}
	}
}

func TestPrefixCapsAtSfrPlus6(t *testing.T) {
	if got := Prefix("sfr_abcdefghij"); got != "sfr_abcdef" {
		t.Fatalf("got %q", got)
	}
	if got := Prefix("sfr_abc"); got != "sfr_abc" {
		t.Fatalf("got %q", got)
	}
	if got := Prefix("0123456789abcdef0123456789abcdef"); got != "" {
		t.Fatalf("legacy key logs a prefix: %q", got)
	}
}

// Any comma-joined x-api-key value is a bad key, whichever element comes first (legacy or sfr_).
func TestCommaJoinedValueIsBadKeyLegacyOrSfrFirst(t *testing.T) {
	legacy := "0123456789abcdef0123456789abcdef"
	for name, k := range map[string]string{"legacy first": legacy + "," + alpha, "sfr first": alpha + "," + legacy, "legacy twice": legacy + "," + legacy} {
		t.Run(name+" gated enforce", func(t *testing.T) {
			d := Decide(reg, enforce, Request{Method: "POST", Path: "/api/knn-search", APIKey: k})
			if d.Allow || d.Status != 401 || d.Code != CodeKeyInvalid || d.Result != CodeKeyInvalid || !d.KeyNotAccepted {
				t.Fatalf("got %+v", d)
			}
		})
		t.Run(name+" ungated enforce", func(t *testing.T) {
			d := Decide(reg, enforce, Request{Method: "GET", Path: "/api/texts/Genesis.1", APIKey: k})
			if !d.Allow || d.Tier != TierAnonymous || d.Keyed || d.Result != CodeKeyInvalid || !d.KeyNotAccepted {
				t.Fatalf("got %+v", d)
			}
		})
		t.Run(name+" gated observe", func(t *testing.T) {
			d := Decide(reg, observe, Request{Method: "POST", Path: "/api/knn-search", APIKey: k})
			if !d.Allow || d.Status != 200 || d.Keyed || d.Result != "observed:api_key_invalid" || !d.KeyNotAccepted {
				t.Fatalf("got %+v", d)
			}
		})
		t.Run(name+" ungated observe", func(t *testing.T) {
			d := Decide(reg, observe, Request{Method: "GET", Path: "/api/texts/Genesis.1", APIKey: k})
			if !d.Allow || d.Keyed || d.Result != CodeKeyInvalid || !d.KeyNotAccepted {
				t.Fatalf("got %+v", d)
			}
		})
	}
}

func TestOriginAllowed(t *testing.T) {
	cases := []struct {
		name    string
		domains []string
		origin  string
		allow   bool
	}{
		{"typed example.org, site on www", []string{"example.org"}, "https://www.example.org", true},
		{"typed www.example.org, saved without www, site without www", []string{"example.org"}, "https://example.org", true},
		{"subdomain", []string{"example.org"}, "https://app.example.org", true},
		{"http origin", []string{"example.org"}, "http://example.org", true},
		{"non-default port", []string{"example.org"}, "https://example.org:8443", true},
		{"uppercase origin host", []string{"example.org"}, "https://APP.Example.ORG", true},
		{"punycode", []string{"xn--bcher-kva.example"}, "https://xn--bcher-kva.example", true},
		{"punycode subdomain", []string{"xn--bcher-kva.example"}, "https://www.xn--bcher-kva.example", true},
		{"IPv6 exact", []string{"[::1]"}, "http://[::1]:8080", true},
		{"IPv4 exact", []string{"203.0.113.7"}, "http://203.0.113.7", true},
		{"subdomain of a shared host", []string{"myapp.vercel.app"}, "https://preview.myapp.vercel.app", true},
		{"one of several domains", []string{"a.example", "example.org"}, "https://example.org", true},

		{"same suffix, different label", []string{"example.org"}, "https://badexample.org", false},
		{"domain as a prefix of another domain", []string{"example.org"}, "https://example.org.evil.com", false},
		{"userinfo trick", []string{"example.org"}, "https://example.org@evil.com", false},
		{"missing Origin", []string{"example.org"}, "", false},
		{"opaque null Origin", []string{"example.org"}, "null", false},
		{"unparsable Origin", []string{"example.org"}, "https://exa mple.org:x", false},
		{"different domain", []string{"example.org"}, "https://example.com", false},
		{"parent of the saved domain", []string{"app.example.org"}, "https://example.org", false},
		{"sibling on a shared host", []string{"myapp.vercel.app"}, "https://other.vercel.app", false},
		{"IPv4 has no subdomains", []string{"203.0.113.7"}, "http://x.203.0.113.7", false},
		{"different IPv6", []string{"[::1]"}, "http://[::2]", false},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			if got := originAllowed(c.domains, c.origin); got != c.allow {
				t.Fatalf("originAllowed(%q, %q) = %v, want %v", c.domains, c.origin, got, c.allow)
			}
		})
	}
}
