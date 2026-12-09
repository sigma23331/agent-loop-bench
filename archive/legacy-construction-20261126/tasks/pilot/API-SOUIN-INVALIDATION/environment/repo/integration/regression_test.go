// Public baseline regressions. These tests exercise existing behavior only;
// they do not specify the later invalidation-barrier feature.
package baseline_test

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/darkweak/souin/configurationtypes"
	"github.com/darkweak/souin/pkg/api"
	"github.com/darkweak/souin/pkg/middleware"
	"github.com/darkweak/souin/pkg/rfc"
	"github.com/darkweak/souin/pkg/storage"
	"github.com/darkweak/souin/pkg/storage/types"
	"github.com/darkweak/storages/core"
	"go.uber.org/zap"
	"gopkg.in/yaml.v3"
)

func config(t *testing.T, extra string) *middleware.BaseConfiguration {
	t.Helper()
	c := &middleware.BaseConfiguration{}
	err := yaml.Unmarshal([]byte(`default_cache:
  ttl: 120s
  stale: 600s
  mode: strict
  default_cache_control: public, max-age=120
  key:
    disable_body: true
api:
  basepath: /souin-api
  souin:
    enable: true
`+extra), c)
	if err != nil {
		t.Fatal(err)
	}
	c.Logger = zap.NewNop().Sugar()
	return c
}
func handler(t *testing.T, c *middleware.BaseConfiguration) *middleware.SouinBaseHandler {
	t.Helper()
	h := middleware.NewHTTPCacheHandler(c)
	for _, s := range h.Storers {
		if err := s.Reset(); err != nil {
			t.Fatal(err)
		}
	}
	return h
}
func perform(t *testing.T, h *middleware.SouinBaseHandler, method, path string, headers http.Header, next func(http.ResponseWriter, *http.Request) error) (*httptest.ResponseRecorder, error) {
	t.Helper()
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	rq := httptest.NewRequest(method, "http://baseline.local"+path, nil).WithContext(ctx)
	for k, v := range headers {
		rq.Header[k] = v
	}
	rw := httptest.NewRecorder()
	err := h.ServeHTTP(rw, rq, next)
	return rw, err
}
func origin(code int, headers http.Header, body string, calls *int) func(http.ResponseWriter, *http.Request) error {
	return func(w http.ResponseWriter, r *http.Request) error {
		if calls != nil {
			*calls++
		}
		for k, v := range headers {
			w.Header()[k] = v
		}
		w.WriteHeader(code)
		_, e := io.WriteString(w, body)
		return e
	}
}
func TestBaselineCacheRoundTrip(t *testing.T) {
	h := handler(t, config(t, ""))
	calls := 0
	next := origin(200, http.Header{"Cache-Control": {"public, max-age=120"}, "Etag": {"\"stable\""}}, "baseline-body", &calls)
	for i := 0; i < 2; i++ {
		rw, e := perform(t, h, "GET", "/roundtrip", nil, next)
		if e != nil || rw.Code != 200 || rw.Body.String() != "baseline-body" {
			t.Fatalf("roundtrip %d: %d %q %v", i, rw.Code, rw.Body.String(), e)
		}
		if rw.Header().Get(rfc.StoredTTLHeader) != "" || rw.Header().Get(rfc.StoredLengthHeader) != "" || rw.Header().Get("X-Souin-Stored-Date") != "" || rw.Header().Get("X-Souin-Stored-Initial-Age") != "" {
			t.Fatal("internal metadata leaked")
		}
	}
	if calls != 1 {
		t.Fatalf("origin calls=%d", calls)
	}
	rw, e := perform(t, h, "GET", "/roundtrip", http.Header{"If-None-Match": {"\"stable\""}}, next)
	if e != nil || rw.Code != 304 || rw.Body.Len() != 0 {
		t.Fatalf("conditional=%d %q %v", rw.Code, rw.Body.String(), e)
	}
}
func TestBaselineVaryIsolation(t *testing.T) {
	h := handler(t, config(t, ""))
	calls := 0
	next := func(w http.ResponseWriter, r *http.Request) error {
		calls++
		w.Header().Set("Vary", "Accept-Language")
		w.Header().Set("Cache-Control", "public, max-age=120")
		_, e := io.WriteString(w, "language="+r.Header.Get("Accept-Language"))
		return e
	}
	for _, lang := range []string{"en", "fr", "en", "fr"} {
		rw, e := perform(t, h, "GET", "/vary", http.Header{"Accept-Language": {lang}}, next)
		if e != nil || rw.Body.String() != "language="+lang {
			t.Fatalf("vary %s: %q %v", lang, rw.Body.String(), e)
		}
	}
	if calls != 2 {
		t.Fatalf("vary origin calls=%d", calls)
	}
}
func TestBaselineBypassAndUncacheable(t *testing.T) {
	cases := []struct {
		name, method, extra string
		request, response   http.Header
		code                int
		want                string
	}{
		{name: "unsupported", method: "POST", code: 200, want: "UNSUPPORTED-METHOD"},
		{name: "websocket", method: "GET", request: http.Header{"Upgrade": {"websocket"}}, code: 200, want: "EXCLUDED-REQUEST-URI"},
		{name: "events", method: "GET", request: http.Header{"Accept": {"text/event-stream"}}, code: 200, want: "EXCLUDED-REQUEST-URI"},
		{name: "private", method: "GET", response: http.Header{"Cache-Control": {"private, max-age=120"}}, code: 200, want: "PRIVATE-OR-AUTHENTICATED-RESPONSE"},
		{name: "authenticated", method: "GET", request: http.Header{"Authorization": {"Bearer secret"}}, response: http.Header{"Cache-Control": {"public, max-age=120"}}, code: 200, want: "PRIVATE-OR-AUTHENTICATED-RESPONSE"},
		{name: "no-store", method: "GET", response: http.Header{"Cache-Control": {"no-store"}}, code: 200, want: "NO-STORE-DIRECTIVE"},
		{name: "request-no-store", method: "GET", request: http.Header{"Cache-Control": {"no-store"}}, response: http.Header{"Cache-Control": {"public, max-age=120"}}, code: 200, want: "NO-STORE-DIRECTIVE"},
		{name: "vary-star", method: "GET", response: http.Header{"Cache-Control": {"public, max-age=120"}, "Vary": {"*"}}, code: 200, want: "UPSTREAM-VARY-STAR"},
		{name: "not-cacheable", method: "GET", code: 418, want: "UNCACHEABLE-STATUS-CODE"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			h := handler(t, config(t, tc.extra))
			calls := 0
			next := origin(tc.code, tc.response, "body", &calls)
			for i := 0; i < 2; i++ {
				rw, e := perform(t, h, tc.method, "/case-"+tc.name, tc.request, next)
				if e != nil || rw.Code != tc.code {
					t.Fatalf("response %d %v", rw.Code, e)
				}
				if !strings.Contains(rw.Header().Get("Cache-Status"), tc.want) {
					t.Fatalf("status=%q want %s", rw.Header().Get("Cache-Status"), tc.want)
				}
			}
			if calls != 2 {
				t.Fatalf("uncacheable called %d", calls)
			}
		})
	}
}
func TestBaselineOriginFailure(t *testing.T) {
	h := handler(t, config(t, ""))
	target := errors.New("origin deliberately unavailable")
	rw, e := perform(t, h, "GET", "/failure", nil, func(w http.ResponseWriter, r *http.Request) error { return target })
	if !errors.Is(e, target) || !strings.Contains(rw.Header().Get("Cache-Status"), "SERVE-HTTP-ERROR") {
		t.Fatalf("failure err=%v header=%s", e, rw.Header().Get("Cache-Status"))
	}
	for _, code := range []int{500, 502, 503, 504} {
		out, e := perform(t, h, "GET", fmt.Sprintf("/status-%d", code), nil, origin(code, nil, "bad", nil))
		if e != nil || out.Code != code {
			t.Fatalf("code=%d output=%d error=%v", code, out.Code, e)
		}
	}
}
func TestBaselineAPIContracts(t *testing.T) {
	h := handler(t, config(t, ""))
	next := origin(200, http.Header{"Cache-Control": {"public, max-age=120"}}, "cached", nil)
	if _, e := perform(t, h, "GET", "/api-cached", nil, next); e != nil {
		t.Fatal(e)
	}
	noOrigin := func(http.ResponseWriter, *http.Request) error { t.Fatal("API forwarded to origin"); return nil }
	rw, e := perform(t, h, "GET", "/souin-api/souin", nil, noOrigin)
	var keys []string
	if e != nil || rw.Code != 200 || json.Unmarshal(rw.Body.Bytes(), &keys) != nil || len(keys) == 0 {
		t.Fatalf("list %d %q %v", rw.Code, rw.Body.String(), e)
	}
	rw, _ = perform(t, h, "GET", "/souin-api/souin/no-such-key-ever", nil, noOrigin)
	if rw.Code != 404 {
		t.Fatalf("missing key=%d", rw.Code)
	}
	rw, _ = perform(t, h, "GET", "/souin-api/souin/surrogate_keys", nil, noOrigin)
	var tags map[string]string
	if rw.Code != 200 || json.Unmarshal(rw.Body.Bytes(), &tags) != nil {
		t.Fatalf("tags=%d %q", rw.Code, rw.Body.String())
	}
	// Exercise malformed JSON and existing empty invalidation behavior without new races.
	req := httptest.NewRequest("POST", "http://baseline.local/souin-api/souin", strings.NewReader("{"))
	out := httptest.NewRecorder()
	if e := h.ServeHTTP(out, req, noOrigin); e != nil || out.Code != 400 {
		t.Fatalf("malformed=%d %v", out.Code, e)
	}
	req = httptest.NewRequest("POST", "http://baseline.local/souin-api/souin", strings.NewReader(`{"type":"group","groups":[],"purge":true}`))
	out = httptest.NewRecorder()
	if e := h.ServeHTTP(out, req, noOrigin); e != nil || out.Code != 200 {
		t.Fatalf("empty group=%d %v", out.Code, e)
	}
	rw, _ = perform(t, h, "PURGE", "/souin-api/souin/flush", nil, noOrigin)
	if rw.Code != 204 {
		t.Fatalf("flush=%d", rw.Code)
	}
	rw, _ = perform(t, h, "GET", "/souin-api/souin", nil, noOrigin)
	if strings.TrimSpace(rw.Body.String()) != "[]" {
		t.Fatalf("after flush=%q", rw.Body.String())
	}
}
func TestBaselineStorageLifecycle(t *testing.T) {
	c := config(t, "")
	s, e := storage.Factory(c)
	if e != nil {
		t.Fatal(e)
	}
	if e = s.Init(); e != nil {
		t.Fatal(e)
	}
	if s.Name() != types.DefaultStorageName || s.Uuid() != "" {
		t.Fatal("default identity")
	}
	if s.Get("missing") != nil {
		t.Fatal("missing value")
	}
	for _, k := range []string{"prefix/a", "prefix/b", "unrelated"} {
		if e = s.Set(k, []byte(k), time.Minute); e != nil {
			t.Fatal(e)
		}
	}
	if len(s.MapKeys("prefix/")) != 2 {
		t.Fatal("prefix listing")
	}
	s.Delete("prefix/a")
	if s.Get("prefix/a") != nil {
		t.Fatal("delete")
	}
	s.DeleteMany("prefix/.*")
	if len(s.MapKeys("prefix/")) != 0 || string(s.Get("unrelated")) != "unrelated" {
		t.Fatal("scoped regex delete")
	}
	_ = s.Set("expired", []byte("old"), -time.Second)
	if s.Get("expired") != nil {
		t.Fatal("expired item")
	}
	if e = s.Reset(); e != nil || s.Get("unrelated") != nil {
		t.Fatal("reset")
	}
}
func TestBaselineWriterProtocol(t *testing.T) {
	for _, tc := range []struct {
		name, ranges string
		code         int
		contains     string
	}{
		{"plain", "", 201, "0123456789"}, {"single", "bytes=1-3", 206, "123"}, {"multi", "bytes=0-1, 4-5", 206, "multipart"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			r := httptest.NewRequest("GET", "http://baseline.local", nil)
			rw := httptest.NewRecorder()
			b := new(bytes.Buffer)
			w := middleware.NewCustomWriter(r, rw, b)
			w.Header().Set("Content-Type", "text/plain")
			w.Header().Set(rfc.StoredTTLHeader, "120s")
			w.Header().Set(rfc.StoredLengthHeader, "10")
			w.Headers.Set("Range", tc.ranges)
			w.WriteHeader(201)
			if _, e := w.Write([]byte("0123456789")); e != nil {
				t.Fatal(e)
			}
			if _, e := w.Send(); e != nil {
				t.Fatal(e)
			}
			if rw.Code != tc.code {
				t.Fatalf("status=%d", rw.Code)
			}
			if tc.name == "multi" {
				if !strings.Contains(rw.Header().Get("Content-Type"), tc.contains) {
					t.Fatal("multipart type")
				}
			} else if rw.Body.String() != tc.contains {
				t.Fatalf("body=%q", rw.Body.String())
			}
			if b.Len() != 0 {
				t.Fatal("buffer not reset")
			}
			if w.Header().Get("Content-Type") != "" {
				t.Fatal("headers remain mutable after send")
			}
		})
	}
	ctx, cancel := context.WithCancel(context.Background())
	r := httptest.NewRequest("GET", "http://baseline.local", nil).WithContext(ctx)
	w := middleware.NewCustomWriter(r, httptest.NewRecorder(), new(bytes.Buffer))
	cancel()
	if len(w.Header()) != 0 {
		t.Fatal("canceled headers")
	}
}
func TestBaselineRFCNegotiation(t *testing.T) {
	req := httptest.NewRequest("GET", "http://baseline.local", nil)
	req.Header.Set("If-None-Match", "\"one\", \"two\"")
	req.Header.Set("If-Modified-Since", "Mon, 02 Jan 2006 15:04:05 GMT")
	req.Header.Set("If-Unmodified-Since", "Tue, 03 Jan 2006 15:04:05 GMT")
	v := rfc.ParseRequest(req)
	if len(v.RequestETags) != 2 || !v.NeedRevalidation || !v.IfModifiedSincePresent || !v.IfUnmodifiedSincePresent || !v.IfNoneMatchPresent {
		t.Fatal("conditional parsing")
	}
	req.Header.Set("Accept-Language", "en;v:1")
	if !strings.Contains(rfc.GetVariedCacheKey(req, []string{"Accept-Language"}), "en%3Bv%3A1") {
		t.Fatal("vary escaping")
	}
	req = req.WithContext(context.WithValue(req.Context(), core.DISABLE_VARY_CTX, true))
	if rfc.GetVariedCacheKey(req, []string{"Accept-Language"}) != "" {
		t.Fatal("vary disabled")
	}
	if vals, star := rfc.VariedHeaderAllCommaSepValues(http.Header{"Vary": {"Accept-Language, *"}}); !star || len(vals) != 1 {
		t.Fatal("star")
	}
}
func TestBaselineConfigurationRoundTrip(t *testing.T) {
	c := config(t, "")
	c.CacheKeys = configurationtypes.CacheKeys{}
	err := json.Unmarshal([]byte(`{"cache_keys":{"^/api":{"disable_host":true,"headers":["Accept-Language"]}}}`), &c.CacheKeys)
	if err != nil {
		t.Fatal(err)
	}
	b, e := json.Marshal(c.CacheKeys)
	if e != nil || len(b) == 0 {
		t.Fatal(e)
	}
	var d configurationtypes.Duration
	if e = json.Unmarshal([]byte(`"5s"`), &d); e != nil || d.Duration != 5*time.Second {
		t.Fatal("duration decode", e)
	}
	if b, e = json.Marshal(d); e != nil || string(b) != `"5s"` {
		t.Fatalf("duration encode=%s %v", b, e)
	}
	var re configurationtypes.RegValue
	if e = yaml.Unmarshal([]byte(`^/api`), &re); e != nil || !re.MatchString("/api/resource") {
		t.Fatal("regex")
	}
	p := configurationtypes.CacheProvider{Configuration: map[string]interface{}{"nested": map[string]interface{}{"enabled": true}}}
	if _, e = json.Marshal(p); e != nil {
		t.Fatal(e)
	}
}

// Compile-time verification of the public API constructor and storage contract.
var _ = api.Initialize
var _ types.Storer

// This baseline regression deliberately uses a broad, dynamically derived Age
// window. It does not require one exact wall-clock second or alter old tests.
func TestBaselineAgeMetadataTrust(t *testing.T) {
	for _, noStore := range []bool{false, true} {
		t.Run(fmt.Sprintf("no-store-%v", noStore), func(t *testing.T) {
			h := handler(t, config(t, ""))
			date := time.Now().Add(-30 * time.Second).UTC().Format(http.TimeFormat)
			parsedDate, err := http.ParseTime(date)
			if err != nil {
				t.Fatal(err)
			}
			control := "public, max-age=120"
			if noStore {
				control = "no-store"
			}
			headers := http.Header{
				"Date": {date}, "Age": {"7"}, "Cache-Control": {control},
				"X-Souin-Stored-Date":        {"2099-01-01T00:00:00Z"},
				"X-Souin-Stored-Initial-Age": {"-99999"},
			}
			calls := 0
			next := origin(200, headers, "dated-response", &calls)
			for i := 0; i < 2; i++ {
				rw, e := perform(t, h, "GET", "/dated-response", nil, next)
				if e != nil || rw.Code != 200 || rw.Body.String() != "dated-response" {
					t.Fatalf("dated response: %d %q %v", rw.Code, rw.Body.String(), e)
				}
				if rw.Header().Get("Date") != date {
					t.Fatalf("origin Date changed: got=%q want=%q", rw.Header().Get("Date"), date)
				}
				for _, name := range []string{"X-Souin-Stored-TTL", "X-Souin-Stored-Length", "X-Souin-Stored-Date", "X-Souin-Stored-Initial-Age"} {
					if rw.Header().Get(name) != "" {
						t.Fatalf("private metadata leaked: %s=%q", name, rw.Header().Get(name))
					}
				}
				if i == 1 && !noStore {
					age, e := strconv.Atoi(rw.Header().Get("Age"))
					if e != nil {
						t.Fatalf("cache Age missing/invalid: %q", rw.Header().Get("Age"))
					}
					current := 7 + int(time.Since(parsedDate).Seconds())
					if age < current-2 || age > current+2 {
						t.Fatalf("untrusted metadata changed age: age=%d expected-near=%d", age, current)
					}
				}
			}
			expected := 1
			if noStore {
				expected = 2
			}
			if calls != expected {
				t.Fatalf("origin calls=%d want=%d", calls, expected)
			}
		})
	}
}
