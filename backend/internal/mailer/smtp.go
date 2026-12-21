package mailer

import (
 "context"
 "crypto/tls"
 "errors"
 "fmt"
 "io"
 "mime"
 "net"
 "net/mail"
 "net/smtp"
 "strings"
 "time"
)

type Config struct {
 Host string
 Port string
 Username string
 Password string
 From string
 ImplicitTLS bool
 Timeout time.Duration
}

func (c Config) Validate() error {
 if strings.TrimSpace(c.Host)=="" { return errors.New("SMTP host is not configured") }
 if strings.TrimSpace(c.Port)=="" { return errors.New("SMTP port is not configured") }
 port,err:=net.LookupPort("tcp",c.Port)
 if err!=nil||port<1||port>65535 { return errors.New("SMTP port is invalid") }
 if _,err:=mail.ParseAddress(c.From);err!=nil { return errors.New("SMTP sender address is invalid") }
 if (c.Username=="")!=(c.Password=="") { return errors.New("SMTP username and password must be configured together") }
 return nil
}

// Send requires encryption: implicit TLS is used on SMTPS (normally port 465),
// otherwise the server must advertise STARTTLS before credentials or message data
// are transmitted.
func Send(ctx context.Context,c Config,to,subject,body string)error{
 if err:=c.Validate();err!=nil{return err}
 recipient,err:=mail.ParseAddress(strings.TrimSpace(to));if err!=nil{return errors.New("recipient email address is invalid")}
 from,err:=mail.ParseAddress(strings.TrimSpace(c.From));if err!=nil{return errors.New("SMTP sender address is invalid")}
 timeout:=c.Timeout;if timeout<=0{timeout=25*time.Second}
 dialer:=net.Dialer{Timeout:timeout}
 address:=net.JoinHostPort(c.Host,c.Port)
 var conn net.Conn
 if c.ImplicitTLS {
  conn,err=tls.DialWithDialer(&dialer,"tcp",address,&tls.Config{ServerName:c.Host,MinVersion:tls.VersionTLS12})
 } else {
  conn,err=dialer.DialContext(ctx,"tcp",address)
 }
 if err!=nil{return fmt.Errorf("connect SMTP server: %w",err)}
 defer conn.Close()
 deadline:=time.Now().Add(timeout)
 if d,ok:=ctx.Deadline();ok&&d.Before(deadline){deadline=d}
 _=conn.SetDeadline(deadline)
 if err:=ctx.Err();err!=nil{return err}
 client,err:=smtp.NewClient(conn,c.Host);if err!=nil{return fmt.Errorf("initialize SMTP session: %w",err)}
 defer client.Close()
 if !c.ImplicitTLS {
  if ok,_:=client.Extension("STARTTLS");!ok{return errors.New("SMTP server does not support required STARTTLS encryption")}
  if err:=client.StartTLS(&tls.Config{ServerName:c.Host,MinVersion:tls.VersionTLS12});err!=nil{return fmt.Errorf("start SMTP TLS: %w",err)}
 }
 if c.Username!="" {
  if err:=client.Auth(smtp.PlainAuth("",c.Username,c.Password,c.Host));err!=nil{return fmt.Errorf("SMTP authentication failed: %w",err)}
 }
 if err:=client.Mail(from.Address);err!=nil{return fmt.Errorf("SMTP MAIL FROM failed: %w",err)}
 if err:=client.Rcpt(recipient.Address);err!=nil{return fmt.Errorf("SMTP RCPT TO failed: %w",err)}
 writer,err:=client.Data();if err!=nil{return fmt.Errorf("SMTP DATA failed: %w",err)}
 encodedSubject:=mime.QEncoding.Encode("UTF-8",safeHeader(subject))
 encodedFrom:=mime.QEncoding.Encode("UTF-8","Cobalt Realty")
 normalizedBody:=strings.ReplaceAll(strings.ReplaceAll(body,"\r\n","\n"),"\r","\n")
 normalizedBody=strings.ReplaceAll(normalizedBody,"\n","\r\n")
 message:=strings.Join([]string{
  "From: "+encodedFrom+" <"+from.Address+">",
  "To: "+recipient.Address,
  "Subject: "+encodedSubject,
  "MIME-Version: 1.0",
  "Content-Type: text/plain; charset=UTF-8",
  "Content-Transfer-Encoding: 8bit",
  "",
  normalizedBody,
 }, "\r\n")
 if _,err:=io.WriteString(writer,message+"\r\n");err!=nil{_ = writer.Close();return fmt.Errorf("write SMTP message: %w",err)}
 if err:=writer.Close();err!=nil{return fmt.Errorf("finish SMTP message: %w",err)}
 if err:=client.Quit();err!=nil{return fmt.Errorf("close SMTP session: %w",err)}
 return nil
}

func safeHeader(value string)string{
 value=strings.ReplaceAll(value,"\r"," ")
 value=strings.ReplaceAll(value,"\n"," ")
 return strings.TrimSpace(value)
}
