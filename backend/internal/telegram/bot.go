package telegram

import (
 "context"
 "encoding/json"
 "errors"
 "fmt"
 "net"
 "net/http"
 "net/url"
 "strings"
 "time"

 "golang.org/x/net/proxy"
)

type Error struct { RetryAfter time.Duration; Message string }
func(e *Error)Error()string{return e.Message}
type Bot struct { Token string; HTTP *http.Client; BaseURL string }
func New(token,proxyURL string)(*Bot,error){
 token=strings.TrimSpace(token);if token==""{return nil,errors.New("Telegram bot token is not configured")}
 transport:=&http.Transport{Proxy:nil,ForceAttemptHTTP2:true}
 if strings.TrimSpace(proxyURL)!=""{
  u,err:=url.Parse(strings.TrimSpace(proxyURL));if err!=nil{return nil,errors.New("invalid Telegram proxy URL")}
  switch u.Scheme{
  case "socks5","socks5h":
   dialer,err:=proxy.FromURL(u,proxy.Direct);if err!=nil{return nil,errors.New("invalid SOCKS5 proxy settings")}
   transport.DialContext=func(ctx context.Context,network,address string)(net.Conn,error){return dialer.Dial(network,address)}
  case "http","https": transport.Proxy=http.ProxyURL(u)
  default:return nil,errors.New("Telegram proxy must use socks5, http or https")
  }
 }
 return &Bot{Token:token,HTTP:&http.Client{Timeout:30*time.Second,Transport:transport},BaseURL:"https://api.telegram.org"},nil
}
func(b *Bot)Call(ctx context.Context,method string,payload any)(map[string]any,error){
 raw,err:=json.Marshal(payload);if err!=nil{return nil,err}
 endpoint:=strings.TrimRight(b.BaseURL,"/")+"/bot"+b.Token+"/"+method
 req,err:=http.NewRequestWithContext(ctx,http.MethodPost,endpoint,strings.NewReader(string(raw)));if err!=nil{return nil,err}
 req.Header.Set("Content-Type","application/json")
 response,err:=b.HTTP.Do(req);if err!=nil{return nil,&Error{RetryAfter:15*time.Second,Message:"Telegram connection failed"}}
 defer response.Body.Close()
 var result map[string]any
 if err:=json.NewDecoder(response.Body).Decode(&result);err!=nil{return nil,&Error{RetryAfter:15*time.Second,Message:"Telegram returned invalid JSON"}}
 if response.StatusCode>=500{return nil,&Error{RetryAfter:20*time.Second,Message:fmt.Sprintf("Telegram HTTP %d",response.StatusCode)}}
 if response.StatusCode>=400||result["ok"]!=true{
  retry:=time.Duration(0);if p,ok:=result["parameters"].(map[string]any);ok{if v,ok:=p["retry_after"].(float64);ok&&v>0{retry=time.Duration(v)*time.Second}}
  description,_:=result["description"].(string);if description==""{description="Telegram Bot API rejected the request"};if retry==0{retry=15*time.Second}
  return nil,&Error{RetryAfter:retry,Message:description}
 }
 return result,nil
}
func(b *Bot)GetMe(ctx context.Context)(map[string]any,error){r,e:=b.Call(ctx,"getMe",map[string]any{});if e!=nil{return nil,e};v,_:=r["result"].(map[string]any);if v==nil{return nil,errors.New("Telegram getMe returned no bot")};return v,nil}
func(b *Bot)GetUpdates(ctx context.Context,offset *int64)([]map[string]any,error){
 p:=map[string]any{"timeout":0,"allowed_updates":[]string{"message"}};if offset!=nil{p["offset"]=*offset}
 r,e:=b.Call(ctx,"getUpdates",p);if e!=nil{return nil,e};raw,_:=r["result"].([]any);out:=make([]map[string]any,0,len(raw));for _,v:=range raw{if m,ok:=v.(map[string]any);ok{out=append(out,m)}};return out,nil
}
func(b *Bot)SendMessage(ctx context.Context,chatID,text,originalURL,siteURL string)error{
 keyboard:=map[string]any{"inline_keyboard":[][]map[string]string{}}
 row:=[]map[string]string{}
 if originalURL!=""{row=append(row,map[string]string{"text":"Открыть объявление","url":originalURL})}
 if siteURL!=""{row=append(row,map[string]string{"text":"Карточка объекта","url":siteURL})}
 if len(row)>0{keyboard["inline_keyboard"]=[][]map[string]string{row}}
 p:=map[string]any{"chat_id":chatID,"text":truncate(text,3900),"parse_mode":"HTML","disable_web_page_preview":false}
 if len(row)>0{p["reply_markup"]=keyboard}
 _,e:=b.Call(ctx,"sendMessage",p);return e
}
func(b *Bot)SendPhotos(ctx context.Context,chatID string,photos []string)error{
 if len(photos)==0{return nil};if len(photos)>10{photos=photos[:10]}
 media:=make([]map[string]any,0,len(photos))
 for i,p:=range photos{if !strings.HasPrefix(p,"https://")&&!strings.HasPrefix(p,"http://"){continue};row:=map[string]any{"type":"photo","media":p};if i==0{row["caption"]="Фотографии объявления"};media=append(media,row)}
 if len(media)==0{return errors.New("no valid photo URLs")}
 _,e:=b.Call(ctx,"sendMediaGroup",map[string]any{"chat_id":chatID,"media":media});return e
}
func truncate(s string,n int)string{r:=[]rune(s);if len(r)<=n{return s};return string(r[:n])}
