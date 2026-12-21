package telegram
import "testing"
func TestNewRequiresToken(t *testing.T){if _,e:=New("","");e==nil{t.Fatal("empty token must fail")}}
func TestUnsupportedProxyRejected(t *testing.T){if _,e:=New("test","ftp://localhost:21");e==nil{t.Fatal("unsupported proxy must fail")}}
func TestNewWithoutProxy(t *testing.T){b,e:=New("test-token","");if e!=nil||b==nil{t.Fatalf("expected bot, got %v",e)}}
