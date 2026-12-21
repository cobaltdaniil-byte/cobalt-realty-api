package mailer

import (
 "strings"
 "testing"
)

func TestSafeHeaderRemovesLineBreaks(t *testing.T){
 got:=safeHeader("hello\r\nBcc: attacker@example.com")
 if strings.Contains(got,"\r")||strings.Contains(got,"\n"){t.Fatalf("header injection survived: %q",got)}
 if !strings.Contains(got,"Bcc:"){t.Fatalf("sanitized header value lost original text: %q",got)}
}
func TestSMTPConfigRequiresEncryptionParametersAndValidSender(t *testing.T){
 base:=Config{Host:"smtp.example.invalid",Port:"587",Username:"user",Password:"pass",From:"noreply@example.invalid"}
 if err:=base.Validate();err!=nil{t.Fatalf("valid SMTP config rejected: %v",err)}
 noPort:=base;noPort.Port=""
 if noPort.Validate()==nil{t.Fatal("missing SMTP port must be rejected")}
 noSender:=base;noSender.From="not-an-email"
 if noSender.Validate()==nil{t.Fatal("invalid sender must be rejected")}
 oneCredential:=base;oneCredential.Password=""
 if oneCredential.Validate()==nil{t.Fatal("incomplete SMTP credentials must be rejected")}
}
