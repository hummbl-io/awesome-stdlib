// Package httpjson shows how to serve a small JSON endpoint with net/http.
package httpjson

import (
	"encoding/json"
	"errors"
	"io"
	"mime"
	"net/http"
)

const maxBodyBytes = 4096

// Handler echoes a single JSON object sent by POST.
func Handler(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		w.Header().Set("Allow", http.MethodPost)
		http.Error(w, "expected POST", http.StatusMethodNotAllowed)
		return
	}

	mediaType, _, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
	if err != nil || mediaType != "application/json" {
		http.Error(w, "expected application/json", http.StatusUnsupportedMediaType)
		return
	}

	body := http.MaxBytesReader(w, r.Body, maxBodyBytes)
	defer body.Close()
	decoder := json.NewDecoder(body)
	decoder.UseNumber() // Preserve integers above the exact range of float64.

	var payload map[string]any
	err = decoder.Decode(&payload)
	if err == nil && payload != nil {
		var extra any
		err = decoder.Decode(&extra)
		if err == io.EOF {
			w.Header().Set("Content-Type", "application/json")
			// A write error means the response may already be committed.
			_ = json.NewEncoder(w).Encode(payload)
			return
		}
	}

	var sizeError *http.MaxBytesError
	if errors.As(err, &sizeError) {
		http.Error(w, "JSON body exceeds limit", http.StatusRequestEntityTooLarge)
		return
	}
	http.Error(w, "expected a single JSON object", http.StatusBadRequest)
}
