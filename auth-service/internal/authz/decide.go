package authz

import (
	"encoding/json"
	"fmt"
	"net"
	"net/url"
	pathpkg "path"
	"regexp"
	"strings"

	"github.com/Sefaria/Sefaria-Project/auth-service/internal/registry"
)

type Mode string

const (
	ModeEnforce Mode = "enforce"
	ModeObserve Mode = "observe"
)

const (
	TierAnonymous = "anonymous"
	TierEmbed     = "embed"

	CodeKeyRequired      = "api_key_required"
	CodeKeyInvalid       = "api_key_invalid"
	CodeOriginNotAllowed = "origin_not_allowed"

	msgKeyInvalid    = "This API key is not valid. It may have been deleted; create a new one in Developer Settings."
	msgKeyRepeated   = "Send exactly one x-api-key header."
	msgKeyNotSfr     = "This API key is not valid. Sefaria API keys start with sfr_; create one in Developer Settings."
	msgKeyRequired   = "This route requires an x-api-key header."
	msgKeyNotInAuthz = " Send your key in the x-api-key header, not Authorization."

	// KeyStatusHeader carries KeyNotAccepted upstream; nginx echoes it to the client as x-sefaria-key-status.
	KeyStatusHeader      = "x-sefaria-key-status"
	KeyStatusNotAccepted = "not_accepted"
)

// sfrPrefix marks keys this service checks. A key without it is a legacy Mongo key, which Django checks.
const sfrPrefix = "sfr_"

type Lookup interface {
	Lookup(key string) (registry.Key, bool)
}

type Request struct {
	Method, Path, APIKey, Authorization, Origin string
}

type Decision struct {
	Allow   bool
	Status  int
	Code    string
	Project string
	Tier    string
	// Meter is the metered product the request counts against, MeterNone off every metered path.
	Meter string
	// Keyed is true when an active key was allowed; only then do PerMinute, MonthlyLimit and GeneralMonthlyLimit
	// carry the tier's numbers. MonthlyLimit is the request's meter; GeneralMonthlyLimit counts every keyed request.
	Keyed               bool
	PerMinute           int
	MonthlyLimit        *int64
	GeneralMonthlyLimit *int64
	Result              string
	Message             string
	// KeyNotAccepted is true when the request carried an sfr_ key that failed the gate (unknown, revoked or
	// comma-joined). Survives observe mode. Surfaced to the caller as x-sefaria-key-status: not_accepted.
	KeyNotAccepted bool
}

type Config struct {
	Mode       Mode
	GatedPaths []string
	HelpURL    string
	Meters     []Meter
}

func allow(project, tier, result string) Decision {
	return Decision{Allow: true, Status: 200, Project: project, Tier: tier, Result: result}
}

// notAccepted flags a bad sfr_ key on a decision. It is set after deny, so observe mode keeps it too.
func notAccepted(d Decision) Decision {
	d.KeyNotAccepted = true
	return d
}

func deny(cfg Config, status int, code, message string) Decision {
	if cfg.Mode == ModeObserve {
		return Decision{Allow: true, Status: 200, Tier: TierAnonymous, Result: "observed:" + code}
	}
	return Decision{Status: status, Code: code, Result: code, Message: message}
}

// cleanPath decodes and cleans a request path so /api/%6bnn-search or //api/knn-search cannot
// slip past a prefix that the upstream router would still resolve (security review, finding H).
func cleanPath(raw string) string {
	path := raw
	if u, err := url.PathUnescape(raw); err == nil {
		path = u
	}
	return pathpkg.Clean("/" + path)
}

func hasPrefix(raw, path, p string) bool {
	return p != "" && (strings.HasPrefix(path, p) || strings.HasPrefix(raw, p))
}

// gated matches on the decoded, cleaned path.
func gated(cfg Config, raw string) bool {
	path := cleanPath(raw)
	for _, p := range cfg.GatedPaths {
		if hasPrefix(raw, path, p) {
			return true
		}
	}
	return false
}

// MeterNone is the x-sefaria-meter value of a request that belongs to no metered product.
const MeterNone = "none"

// meterGeneral is the api_tier_meter_limit meter of the monthly limit on every keyed request. It is not a product
// meter: a request carries it next to its own meter, so no path may be mapped to it.
const meterGeneral = "general"

// Meter maps a path prefix to the metered product whose monthly quota the request counts against.
type Meter struct{ Name, Prefix string }

var meterName = regexp.MustCompile(`^[a-z][a-z0-9_-]*$`)

// ParseMeters parses METERED_PATHS, comma-separated meter=prefix entries such as semantic=/api/knn-search. A meter
// may list several prefixes. Empty input is no meters; a malformed entry is an error, so a typo cannot silently
// leave a product unmetered. The names none and general are reserved.
func ParseMeters(spec string) ([]Meter, error) {
	if strings.TrimSpace(spec) == "" {
		return nil, nil
	}
	var out []Meter
	for _, entry := range strings.Split(spec, ",") {
		name, prefix, ok := strings.Cut(strings.TrimSpace(entry), "=")
		name, prefix = strings.TrimSpace(name), strings.TrimSpace(prefix)
		switch {
		case !ok:
			return nil, fmt.Errorf("METERED_PATHS entry %q is not meter=prefix", entry)
		case !meterName.MatchString(name) || name == MeterNone:
			return nil, fmt.Errorf("METERED_PATHS meter name %q must match %s and not be %q", name, meterName, MeterNone)
		case name == meterGeneral:
			return nil, fmt.Errorf("METERED_PATHS meter name %q is reserved for the monthly limit on every keyed request", name)
		case !strings.HasPrefix(prefix, "/"):
			return nil, fmt.Errorf("METERED_PATHS prefix %q for %s must start with /", prefix, name)
		}
		out = append(out, Meter{Name: name, Prefix: prefix})
	}
	return out, nil
}

// meterFor matches on the same decoded, cleaned path as gated. The longest matching prefix wins; off every
// metered path the meter is MeterNone.
func meterFor(cfg Config, raw string) string {
	path := cleanPath(raw)
	best, name := -1, MeterNone
	for _, m := range cfg.Meters {
		if hasPrefix(raw, path, m.Prefix) && len(m.Prefix) > best {
			best, name = len(m.Prefix), m.Name
		}
	}
	return name
}

// Decide returns the decision for one request. Meter is set on every decision, denied ones included.
func Decide(l Lookup, cfg Config, r Request) Decision {
	meter := meterFor(cfg, r.Path)
	d := decide(l, cfg, r, meter)
	d.Meter = meter
	return d
}

// lookupSfr finds an sfr_ key. Envoy joins repeated x-api-key headers with a comma; such a value is never a key.
func lookupSfr(l Lookup, key string) (registry.Key, bool) {
	if strings.Contains(key, ",") {
		return registry.Key{}, false
	}
	return l.Lookup(key)
}

func decide(l Lookup, cfg Config, r Request, meter string) Decision {
	// Envoy joins repeated x-api-key headers with a comma. Such a value is a bad key whichever element comes first.
	joined := strings.Contains(r.APIKey, ",")
	// A legacy key (no sfr_ prefix) is not checked here: it takes the no-key path, and Django checks it.
	if joined || strings.HasPrefix(r.APIKey, sfrPrefix) {
		k, ok := lookupSfr(l, r.APIKey)
		if !ok || k.Revoked {
			// Gated: 401. Ungated: anonymous, so the page still loads, and the caller is told the key was not accepted.
			if gated(cfg, r.Path) {
				msg := msgKeyInvalid
				if joined {
					msg = msgKeyRepeated
				}
				return notAccepted(deny(cfg, 401, CodeKeyInvalid, msg))
			}
			return notAccepted(allow("", TierAnonymous, CodeKeyInvalid))
		}
		if len(k.AllowedOrigins) > 0 && !originAllowed(k.AllowedOrigins, r.Origin) {
			origin := r.Origin
			if origin == "" {
				origin = "a request without an Origin header"
			}
			return deny(cfg, 403, CodeOriginNotAllowed, fmt.Sprintf("This key only accepts requests from its registered domain and its subdomains, and %s is not one. Turn the restriction off for keys used from a server, script, app or agent.", origin))
		}
		d := allow(k.ProjectID, k.Tier, "ok")
		d.Keyed = true
		d.PerMinute = k.PerMinute
		if v, ok := k.MonthlyLimits[meter]; ok && meter != MeterNone {
			d.MonthlyLimit = &v
		}
		if v, ok := k.MonthlyLimits[meterGeneral]; ok {
			d.GeneralMonthlyLimit = &v
		}
		return d
	}
	// Browser CORS preflights do not carry application credentials. Let Envoy
	// answer OPTIONS requests with an Origin header before applying path gates.
	if r.Method == "OPTIONS" && r.Origin != "" {
		return allow("", TierEmbed, "preflight")
	}
	if gated(cfg, r.Path) {
		// A gated route takes only sfr_ keys, so a legacy key here is an invalid key, not a missing one.
		if r.APIKey != "" {
			return deny(cfg, 401, CodeKeyInvalid, msgKeyNotSfr)
		}
		if keyInAuthorization(r.Authorization) {
			return deny(cfg, 401, CodeKeyRequired, msgKeyRequired+msgKeyNotInAuthz)
		}
		return deny(cfg, 401, CodeKeyRequired, msgKeyRequired)
	}
	// Phase 1 verifies no tokens: a bearer token rides the anonymous tier, marked for the log.
	if _, ok := BearerToken(r.Authorization); ok {
		return allow("", TierAnonymous, "jwt_pending")
	}
	if r.Origin != "" {
		return allow("", TierEmbed, TierEmbed)
	}
	return allow("", TierAnonymous, TierAnonymous)
}

func (d Decision) Body(helpURL string) []byte {
	b, _ := json.Marshal(map[string]string{"error": d.Message, "code": d.Code, "help": helpURL + d.Code})
	return b
}

// Prefix is the most of a key a log line may keep: sfr_ and six characters. A legacy key logs as "".
func Prefix(key string) string {
	if !strings.HasPrefix(key, sfrPrefix) {
		return ""
	}
	if n := len(sfrPrefix) + 6; len(key) > n {
		return key[:n]
	}
	return key
}

// keyInAuthorization reports whether an sfr_ key was sent in Authorization, bare or as a Bearer token.
func keyInAuthorization(authorization string) bool {
	tok, ok := BearerToken(authorization)
	if !ok {
		tok = strings.TrimSpace(authorization)
	}
	return strings.HasPrefix(tok, sfrPrefix)
}

func BearerToken(authorization string) (string, bool) {
	const p = "Bearer "
	if len(authorization) > len(p) && strings.EqualFold(authorization[:len(p)], p) {
		return strings.TrimSpace(authorization[len(p):]), true
	}
	return "", false
}

// originAllowed reports whether the Origin header's host is one of the saved domains or a subdomain of
// one, matching whole labels. Scheme and port don't matter. An IP address only matches itself, and an
// empty or unparsable Origin matches nothing.
func originAllowed(domains []string, origin string) bool {
	u, err := url.Parse(origin)
	if err != nil || u.Hostname() == "" {
		return false
	}
	host := strings.ToLower(u.Hostname())
	ip := net.ParseIP(host) != nil
	if ip && strings.Contains(host, ":") {
		host = "[" + host + "]" // Django saves IPv6 in brackets
	}
	for _, d := range domains {
		if host == d || (!ip && net.ParseIP(d) == nil && strings.HasSuffix(host, "."+d)) {
			return true
		}
	}
	return false
}
