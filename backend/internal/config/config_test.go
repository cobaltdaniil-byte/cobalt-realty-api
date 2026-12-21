package config

import (
 "strings"
 "testing"
)

func TestLoadRequiresExplicitPublicBaseURL(t *testing.T) {
 t.Setenv("MYSQL_DSN", "user:password@tcp(127.0.0.1:3306)/cobalt")
 t.Setenv("ALLOWED_ORIGINS", "https://realty.example.com")
 t.Setenv("PUBLIC_BASE_URL", "")
 if _, err := Load(); err == nil || !strings.Contains(err.Error(), "PUBLIC_BASE_URL") {
  t.Fatalf("expected PUBLIC_BASE_URL validation error, got %v", err)
 }
}

func TestLoadTrimsPublicBaseURL(t *testing.T) {
 t.Setenv("MYSQL_DSN", "user:password@tcp(127.0.0.1:3306)/cobalt")
 t.Setenv("ALLOWED_ORIGINS", "https://realty.example.com/")
 t.Setenv("PUBLIC_BASE_URL", "https://realty.example.com/")
 cfg, err := Load()
 if err != nil {
  t.Fatal(err)
 }
 if cfg.PublicBaseURL != "https://realty.example.com" {
  t.Fatalf("unexpected public URL: %q", cfg.PublicBaseURL)
 }
 if len(cfg.AllowedOrigins) != 1 || cfg.AllowedOrigins[0] != "https://realty.example.com" {
  t.Fatalf("unexpected allowed origins: %#v", cfg.AllowedOrigins)
 }
}
