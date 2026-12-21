package httpapi
import "testing"
func TestPasswordHash(t *testing.T){h,e:=passwordHash("test-password-with-sufficient-length");if e!=nil{t.Fatal(e)};if !passwordMatches("test-password-with-sufficient-length",h){t.Fatal("password rejected")};if passwordMatches("wrong-password",h){t.Fatal("wrong password accepted")}}
func TestTokenHash(t *testing.T){if len(tokenHash("test-token"))!=64{t.Fatal("unexpected hash length")};if tokenHash("test-token")=="test-token"{t.Fatal("raw token stored")}}
