package config

import (
 "fmt"
 "os"
 "strings"
)

type Config struct {
 Addr, MySQLDSN, SessionDomain string
 AdminBootstrapToken string
 AllowedOrigins []string
 SessionSecure bool
 MetrapiBaseURL, PublicBaseURL string
}
func Load()(Config,error){
 c:=Config{
  Addr:env("API_ADDR",":8080"),
  MySQLDSN:os.Getenv("MYSQL_DSN"),
  AdminBootstrapToken:strings.TrimSpace(os.Getenv("ADMIN_BOOTSTRAP_TOKEN")),
  SessionDomain:strings.TrimSpace(os.Getenv("SESSION_DOMAIN")),
  AllowedOrigins:split(os.Getenv("ALLOWED_ORIGINS")),
  SessionSecure:strings.EqualFold(env("SESSION_SECURE","true"),"true"),
  MetrapiBaseURL:env("METRAPI_BASE_URL","https://api.metrapi.ru"),
  PublicBaseURL:strings.TrimRight(env("PUBLIC_BASE_URL",""),"/"),
 }
 if c.MySQLDSN==""{return c,fmt.Errorf("MYSQL_DSN is required")}
 if len(c.AllowedOrigins)==0{return c,fmt.Errorf("ALLOWED_ORIGINS is required")}
 if c.PublicBaseURL==""{return c,fmt.Errorf("PUBLIC_BASE_URL is required")}
 return c,nil
}
func env(k,d string)string{if v:=strings.TrimSpace(os.Getenv(k));v!=""{return v};return d}
func split(v string)[]string{var out []string;for _,p:=range strings.Split(v,","){if p=strings.TrimSpace(p);p!=""{out=append(out,strings.TrimRight(p,"/"))}};return out}
