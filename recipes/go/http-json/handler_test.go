package httpjson

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestHandlerPreservesExactNumbers(t *testing.T) {
	const body = `{"timestamp_ns":1700000000000000123}`
	req := httptest.NewRequest(http.MethodPost, "/", strings.NewReader(body))
	req.Header.Set("Content-Type", "application/json; charset=utf-8")
	rec := httptest.NewRecorder()

	Handler(rec, req)

	if rec.Code != http.StatusOK || rec.Header().Get("Content-Type") != "application/json" {
		t.Fatalf("status %d, headers %v", rec.Code, rec.Header())
	}
	if got := strings.TrimSpace(rec.Body.String()); got != body {
		t.Fatalf("body = %q, want %q", got, body)
	}
}

func TestHandlerRejectsInvalidRequests(t *testing.T) {
	tests := []struct {
		name, method, contentType, body string
		want                            int
	}{
		{"method", http.MethodGet, "", "", http.StatusMethodNotAllowed},
		{"content type", http.MethodPost, "text/plain", "{}", http.StatusUnsupportedMediaType},
		{"malformed", http.MethodPost, "application/json", `{"a":`, http.StatusBadRequest},
		{"null", http.MethodPost, "application/json", "null", http.StatusBadRequest},
		{"array", http.MethodPost, "application/json", "[]", http.StatusBadRequest},
		{"two objects", http.MethodPost, "application/json", "{} {}", http.StatusBadRequest},
		{"trailing junk", http.MethodPost, "application/json", "{} x", http.StatusBadRequest},
		{"oversize", http.MethodPost, "application/json", `{"a":"` + strings.Repeat("x", maxBodyBytes) + `"}`, http.StatusRequestEntityTooLarge},
		{"oversize trailing space", http.MethodPost, "application/json", "{}" + strings.Repeat(" ", maxBodyBytes), http.StatusRequestEntityTooLarge},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			req := httptest.NewRequest(tt.method, "/", strings.NewReader(tt.body))
			req.Header.Set("Content-Type", tt.contentType)
			rec := httptest.NewRecorder()

			Handler(rec, req)

			if rec.Code != tt.want {
				t.Fatalf("status = %d, want %d; body = %q", rec.Code, tt.want, rec.Body.String())
			}
			if tt.want == http.StatusMethodNotAllowed && rec.Header().Get("Allow") != http.MethodPost {
				t.Fatalf("Allow = %q, want POST", rec.Header().Get("Allow"))
			}
		})
	}
}
