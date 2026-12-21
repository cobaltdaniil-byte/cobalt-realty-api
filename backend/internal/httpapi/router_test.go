package httpapi

import (
 "testing"
)

func TestPasswordHash(t *testing.T){h,e:=passwordHash("test-password-with-sufficient-length");if e!=nil{t.Fatal(e)};if !passwordMatches("test-password-with-sufficient-length",h){t.Fatal("password rejected")};if passwordMatches("wrong-password",h){t.Fatal("wrong password accepted")}}
func TestTokenHash(t *testing.T){if len(tokenHash("test-token"))!=64{t.Fatal("unexpected hash length")};if tokenHash("test-token")=="test-token"{t.Fatal("raw token stored")}}
func TestNormalizeEmail(t *testing.T){
 got,err:=normalizeEmail("  User.Name+tag@Example.COM  ")
 if err!=nil{t.Fatal(err)}
 if got!="user.name+tag@example.com"{t.Fatalf("email was not normalized: %q",got)}
 if _,err:=normalizeEmail("not-an-email");err==nil{t.Fatal("invalid email was accepted")}
 if _,err:=normalizeEmail("User <user@example.com>");err==nil{t.Fatal("display-name format should not be accepted as account identifier")}
}
