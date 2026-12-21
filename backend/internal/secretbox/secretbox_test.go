package secretbox
import("bytes";"testing")
func TestRoundTripAndTamper(t *testing.T){key:=bytes.Repeat([]byte{7},32);plain:=[]byte("local test credential");enc,e:=Encrypt(key,plain);if e!=nil{t.Fatal(e)};dec,e:=Decrypt(key,enc);if e!=nil{t.Fatal(e)};if !bytes.Equal(dec,plain){t.Fatal("round-trip mismatch")};enc[len(enc)-1]^=1;if _,e=Decrypt(key,enc);e==nil{t.Fatal("tampered ciphertext accepted")}}
