package metrapi

import (
 "context"
 "encoding/json"
 "errors"
 "fmt"
 "io"
 "net/http"
 "net/url"
 "strconv"
 "strings"
 "time"
)

const DefaultBaseURL = "https://api.metrapi.ru"

type Error struct {
 StatusCode int
 RetryAfter time.Duration
 Message string
}
func (e *Error) Error() string { return e.Message }

type Client struct {
 APIKey string
 BaseURL string
 HTTP *http.Client
}
func New(apiKey, baseURL string) *Client {
 if strings.TrimSpace(baseURL)=="" { baseURL=DefaultBaseURL }
 transport:=&http.Transport{Proxy:nil,ForceAttemptHTTP2:true}
 return &Client{APIKey:strings.TrimSpace(apiKey),BaseURL:strings.TrimRight(baseURL,"/"),HTTP:&http.Client{Timeout:25*time.Second,Transport:transport}}
}
func (c *Client) Get(ctx context.Context,path string,params url.Values)(map[string]any,error) {
 if c.APIKey=="" { return nil,errors.New("Metrapi API key is not configured") }
 endpoint,err:=url.Parse(c.BaseURL+"/"+strings.TrimLeft(path,"/"))
 if err!=nil { return nil,err }
 if params!=nil { endpoint.RawQuery=params.Encode() }
 req,err:=http.NewRequestWithContext(ctx,http.MethodGet,endpoint.String(),nil)
 if err!=nil { return nil,err }
 req.Header.Set("X-Api-Key",c.APIKey)
 req.Header.Set("Accept","application/json")
 response,err:=c.HTTP.Do(req)
 if err!=nil { return nil,&Error{RetryAfter:20*time.Second,Message:"Metrapi connection failed"} }
 defer response.Body.Close()
 body,err:=io.ReadAll(io.LimitReader(response.Body,8<<20))
 if err!=nil { return nil,&Error{RetryAfter:20*time.Second,Message:"Metrapi response read failed"} }
 if response.StatusCode==429 {
  delay:=retryAfter(response.Header.Get("Retry-After"),time.Now())
  var data struct { Detail struct { RetryAfter any `json:"retry_after"`; Reason string `json:"reason"` } `json:"detail"` }
  _=json.Unmarshal(body,&data)
  if data.Detail.RetryAfter!=nil {
   switch value:=data.Detail.RetryAfter.(type) {
   case float64:
    if value>0 { delay=time.Duration(value*float64(time.Second)) }
   case string:
    if seconds,parseErr:=strconv.Atoi(value);parseErr==nil&&seconds>0 { delay=time.Duration(seconds)*time.Second }
   }
  }
  if delay<=0 { delay=60*time.Second }
  return nil,&Error{StatusCode:429,RetryAfter:delay,Message:"Metrapi rate limit (429)"}
 }
 if response.StatusCode==401||response.StatusCode==403 {
  return nil,&Error{StatusCode:response.StatusCode,RetryAfter:5*time.Minute,Message:"Metrapi rejected the API key or account permissions"}
 }
 if response.StatusCode==410 { return nil,&Error{StatusCode:410,Message:"Metrapi cursor expired"} }
 if response.StatusCode>=500 {
  return nil,&Error{StatusCode:response.StatusCode,RetryAfter:20*time.Second,Message:fmt.Sprintf("Metrapi server error HTTP %d",response.StatusCode)}
 }
 if response.StatusCode>=400 {
  return nil,&Error{StatusCode:response.StatusCode,Message:fmt.Sprintf("Metrapi request rejected HTTP %d",response.StatusCode)}
 }
 var result map[string]any
 if err:=json.Unmarshal(body,&result);err!=nil||result==nil { return nil,&Error{Message:"Metrapi returned invalid JSON"} }
 return result,nil
}
func retryAfter(raw string,now time.Time)time.Duration {
 raw=strings.TrimSpace(raw)
 if raw=="" { return 0 }
 if seconds,err:=strconv.Atoi(raw);err==nil {
  if seconds<1 { return time.Second }
  return time.Duration(seconds)*time.Second
 }
 if at,err:=http.ParseTime(raw);err==nil {
  delay:=at.Sub(now)
  if delay<time.Second { return time.Second }
  return delay
 }
 return 0
}

// TranslateFilters maps customer-facing saved-search fields to the exact Metrapi
// query names. Browser sorting and paging never reach the provider.
func TranslateFilters(filters map[string]any)map[string]any {
 source:=CleanFilters(filters)
 result:=map[string]any{}

 locality:=String(source["locality"])
 city:=String(source["city"])
 if locality!="" { result["locality"]=locality
 } else if city!="" {
  if containsCyrillic(city) { result["locality"]=city } else { result["city"]=city }
 }
 if region:=String(source["region"]);region!="" { result["region"]=region }

 typeMap:=map[string]string{
  "apartment":"flat","flat":"flat","house":"house","land":"land","commercial":"commercial",
 }
 if raw,exists:=source["property_type"];exists&&raw!=nil&&raw!="" {
  if values,ok:=raw.([]any);ok {
   mapped:=make([]string,0,len(values))
   for _,value:=range values { if v,found:=typeMap[String(value)];found { mapped=append(mapped,v) } }
   if len(mapped)>0 { result["realty_type"]=mapped }
  } else if value,ok:=typeMap[String(raw)];ok { result["realty_type"]=value }
 } else if raw,exists:=source["realty_type"];exists&&raw!=nil&&raw!="" {
  result["realty_type"]=raw
 } else {
  result["realty_type"]=[]string{"flat","house","land","commercial"}
 }
 if deal:=String(source["deal_type"]);deal=="sale"||deal=="rent" { result["deal_type"]=deal }

 aliases:=map[string]string{
  "min_price":"price_min","max_price":"price_max",
  "min_area":"area_min","max_area":"area_max",
  "year_from":"build_year_min","year_to":"build_year_max",
  "min_year":"build_year_min","max_year":"build_year_max",
  "latitude":"lat","longitude":"lon","radius":"radius_km",
  "address":"q",
 }
 // Parameters accepted by the current Metrapi /v1/items and /v1/feed filters.
 allowed:=map[string]bool{}
 for _,key:=range []string{
  "rooms","district","metro","metro_kind","mcd","metro_max","metro_mode_f","microdistrict","settlement",
  "published_days","date_from","date_to","source","floor_min","floor_max","floors_min","floors_max",
  "floor_not_first","floor_not_last","floor_brackets","land_area_min","land_area_max","land_status",
  "commercial_type","rent_period","with_photo","price_changed","apart_f","sale_type","build_status",
  "exclude_build_status","house_type","renovation","bathroom","balcony","area_living_min","area_living_max",
  "area_kitchen_min","area_kitchen_max","comm_f","commercial_building_type","building_class","entrance_type",
  "tax_form","lease_type","sqm_price_min","sqm_price_max","house_wc","sewerage","water_supply","gas",
  "electricity","heating","poly","lat","lon","radius_km","q","archived","dedupe",
 } { allowed[key]=true }
 for key,value:=range source {
  if value==nil||value=="" { continue }
  if providerKey,ok:=aliases[key];ok { result[providerKey]=value;continue }
  if allowed[key] { result[key]=value }
 }
 if source["build_year_min"]!=nil { result["build_year_min"]=source["build_year_min"] }
 if source["build_year_max"]!=nil { result["build_year_max"]=source["build_year_max"] }

 seller:=String(source["seller_type"])
 switch seller {
 case "private_owner","owner","private": seller="private"
 case "agent","realty_agent","agency": seller="agency"
 case "developer": seller="developer"
 }
 if seller!="" { result["seller_type"]=seller }
 if truthy(source["private_owner_only"]) { result["seller_type"]="private" }
 if truthy(source["government"]) {
  result["realty_type"]="flat"
  result["deal_type"]="sale"
  result["rooms"]=1
  result["build_year_min"]=2000
  result["build_year_max"]=time.Now().Year()
  result["seller_type"]="private"
 }
 if radius,ok:=result["radius_km"];ok {
  if value,valid:=Float(radius);!valid||value<0.1||value>10 { delete(result,"radius_km") }
 }
 return result
}
func containsCyrillic(value string)bool {
 for _,r:=range value { if (r>='А'&&r<='я')||r=='Ё'||r=='ё' { return true } }
 return false
}
func truthy(value any)bool {
 switch v:=value.(type) {
 case bool: return v
 case string: return v=="true"||v=="1"
 case float64: return v!=0
 case int: return v!=0
 }
 return false
}
func Query(filters map[string]any,cursor string,limit int)url.Values {
 result:=url.Values{}
 for key,value:=range filters {
  switch key {
  case "sort","sort_by","sort_order","order","page","offset","limit","cursor","page_size","per_page":
   continue
  }
  switch v:=value.(type) {
  case []string:
   for _,item:=range v { result.Add(key,item) }
  case []any:
   for _,item:=range v { result.Add(key,fmt.Sprint(item)) }
  case nil:
  case bool:
   if v { result.Set(key,"1") } else { result.Set(key,"0") }
  default:
   result.Set(key,fmt.Sprint(v))
  }
 }
 if cursor!="" { result.Set("cursor",cursor) }
 if limit>0 { result.Set("limit",strconv.Itoa(limit)) }
 return result
}
func CleanFilters(filters map[string]any)map[string]any {
 clean:=map[string]any{}
 for key,value:=range filters {
  switch key {
  case "sort","sort_by","sort_order","order","page","offset","limit","cursor","page_size","per_page":
   continue
  }
  clean[key]=value
 }
 return clean
}
func String(value any)string {
 switch v:=value.(type) {
 case string: return strings.TrimSpace(v)
 case json.Number: return v.String()
 case float64: return strconv.FormatFloat(v,'f',-1,64)
 case int: return strconv.Itoa(v)
 case int64: return strconv.FormatInt(v,10)
 default: return ""
 }
}
func Float(value any)(float64,bool) {
 switch v:=value.(type) {
 case float64: return v,true
 case int: return float64(v),true
 case int64: return float64(v),true
 case json.Number: n,err:=v.Float64();return n,err==nil
 case string: n,err:=strconv.ParseFloat(strings.TrimSpace(v),64);return n,err==nil
 default: return 0,false
 }
}
func Int(value any)(int,bool) { n,ok:=Float(value);return int(n),ok&&n==float64(int(n)) }
func Map(value any)map[string]any { if result,ok:=value.(map[string]any);ok { return result };return map[string]any{} }
func Items(payload map[string]any)[]map[string]any {
 raw,ok:=payload["items"].([]any);if !ok{return nil}
 result:=make([]map[string]any,0,len(raw))
 for _,item:=range raw { if object,ok:=item.(map[string]any);ok { result=append(result,object) } }
 return result
}
func Cursor(payload map[string]any)string { return String(payload["next_cursor"]) }
