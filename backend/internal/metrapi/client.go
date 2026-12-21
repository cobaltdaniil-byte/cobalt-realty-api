package metrapi
import("context";"encoding/json";"errors";"fmt";"io";"net/http";"net/url";"strconv";"strings";"time")
const DefaultBaseURL="https://api.metrapi.ru"
type Error struct{StatusCode int;RetryAfter time.Duration;Message string}
func(e *Error)Error()string{return e.Message}
type Client struct{APIKey,BaseURL string;HTTP *http.Client}
func New(apiKey,baseURL string)*Client{if strings.TrimSpace(baseURL)==""{baseURL=DefaultBaseURL};return &Client{APIKey:strings.TrimSpace(apiKey),BaseURL:strings.TrimRight(baseURL,"/"),HTTP:&http.Client{Timeout:25*time.Second,Transport:&http.Transport{Proxy:nil,ForceAttemptHTTP2:true}}}}
func(c *Client)Get(ctx context.Context,path string,params url.Values)(map[string]any,error){if c.APIKey==""{return nil,errors.New("Metrapi API key is not configured")};endpoint,err:=url.Parse(c.BaseURL+"/"+strings.TrimLeft(path,"/"));if err!=nil{return nil,err};if params!=nil{endpoint.RawQuery=params.Encode()};req,err:=http.NewRequestWithContext(ctx,http.MethodGet,endpoint.String(),nil);if err!=nil{return nil,err};req.Header.Set("X-Api-Key",c.APIKey);req.Header.Set("Accept","application/json");response,err:=c.HTTP.Do(req);if err!=nil{return nil,&Error{RetryAfter:15*time.Second,Message:"Metrapi connection failed"}};defer response.Body.Close();body,err:=io.ReadAll(io.LimitReader(response.Body,8<<20));if err!=nil{return nil,&Error{RetryAfter:15*time.Second,Message:"Metrapi response read failed"}}
if response.StatusCode==429{delay:=retryAfter(response.Header.Get("Retry-After"),time.Now());var data struct{Detail struct{RetryAfter any `json:"retry_after"`;Reason string `json:"reason"`}`json:"detail"`};_=json.Unmarshal(body,&data);if data.Detail.RetryAfter!=nil{switch v:=data.Detail.RetryAfter.(type){case float64:if v>0{delay=time.Duration(v*float64(time.Second))};case string:if n,e:=strconv.Atoi(v);e==nil&&n>0{delay=time.Duration(n)*time.Second}}};if delay<=0{delay=60*time.Second};return nil,&Error{StatusCode:429,RetryAfter:delay,Message:"Metrapi rate limit (429)"}}
if response.StatusCode==401||response.StatusCode==403{return nil,&Error{StatusCode:response.StatusCode,RetryAfter:5*time.Minute,Message:"Metrapi rejected the API key or account permissions"}}
if response.StatusCode==410{return nil,&Error{StatusCode:410,Message:"Metrapi cursor expired"}}
if response.StatusCode>=500{return nil,&Error{StatusCode:response.StatusCode,RetryAfter:20*time.Second,Message:fmt.Sprintf("Metrapi server error HTTP %d",response.StatusCode)}}
if response.StatusCode>=400{return nil,&Error{StatusCode:response.StatusCode,Message:fmt.Sprintf("Metrapi request rejected HTTP %d",response.StatusCode)}}
var result map[string]any;if err:=json.Unmarshal(body,&result);err!=nil||result==nil{return nil,&Error{Message:"Metrapi returned invalid JSON"}};return result,nil}
func retryAfter(raw string,now time.Time)time.Duration{raw=strings.TrimSpace(raw);if raw==""{return 0};if n,e:=strconv.Atoi(raw);e==nil{if n<1{return time.Second};return time.Duration(n)*time.Second};if at,e:=http.ParseTime(raw);e==nil{d:=at.Sub(now);if d<time.Second{return time.Second};return d};return 0}

func TranslateFilters(filters map[string]any) map[string]any {
 source:=CleanFilters(filters)
 result:=map[string]any{}
 locality:=String(source["city"]);if locality==""{locality=String(source["locality"])}
 if locality!=""{result["locality"]=locality}else if region:=String(source["region"]);region!=""{result["region"]=region}
 typeMap:=map[string]string{"apartment":"flat","house":"house","land":"land","commercial":"commercial"}
 if typ:=String(source["property_type"]);typ!=""{if mapped,ok:=typeMap[typ];ok{result["realty_type"]=mapped}}else{result["realty_type"]=[]string{"flat","house","land","commercial"}}
 if deal:=String(source["deal_type"]);deal=="sale"||deal=="rent"{result["deal_type"]=deal}
 mappings:=map[string]string{
  "min_price":"price_min","max_price":"price_max","min_area":"area_min","max_area":"area_max",
  "rooms":"rooms","district":"district","metro":"metro","microdistrict":"microdistrict",
  "published_days":"published_days","source":"source","floor_min":"floor_min","floor_max":"floor_max",
  "floors_min":"floors_min","floors_max":"floors_max","land_area_min":"land_area_min","land_area_max":"land_area_max",
  "land_status":"land_status","commercial_type":"commercial_type","rent_period":"rent_period",
 }
 if source["build_year_min"]!=nil{result["build_year_min"]=source["build_year_min"]}else if source["year_from"]!=nil{result["build_year_min"]=source["year_from"]}
 if source["build_year_max"]!=nil{result["build_year_max"]=source["build_year_max"]}else if source["year_to"]!=nil{result["build_year_max"]=source["year_to"]}
 for from,to:=range mappings{if value,ok:=source[from];ok&&value!=nil&&value!=""{result[to]=value}}
 seller:=String(source["seller_type"]);if seller=="private"{seller="private_owner"}
 if seller!=""{result["seller_type"]=seller}
 if truthy(source["private_owner_only"]){result["seller_type"]="private_owner"}
 if truthy(source["with_photo"]){result["with_photo"]=1}
 if truthy(source["government"]){
  result["realty_type"]="flat";result["deal_type"]="sale";result["rooms"]=1
  result["build_year_min"]=2000;result["build_year_max"]=time.Now().Year();result["seller_type"]="private_owner"
 }
 // Optional geographic radius is passed only when coordinates and a positive radius are supplied.
 if lat,ok:=source["latitude"];ok{result["lat"]=lat}
 if lon,ok:=source["longitude"];ok{result["lon"]=lon}
 if radius,ok:=source["radius"];ok{if n,valid:=Float(radius);valid&&n>0{result["radius"]=radius}}
 return result
}
func truthy(value any)bool{switch v:=value.(type){case bool:return v;case string:return v=="true"||v=="1";case float64:return v!=0;case int:return v!=0};return false}

func Query(filters map[string]any,cursor string,limit int)url.Values{result:=url.Values{};for key,value:=range filters{switch key{case "sort","sort_by","sort_order","order","page","offset","limit","cursor","page_size","per_page":continue};switch v:=value.(type){case []string:for _,item:=range v{result.Add(key,item)};case []any:for _,item:=range v{result.Add(key,fmt.Sprint(item))};case nil:case bool:if v{result.Set(key,"1")}else{result.Set(key,"0")};default:result.Set(key,fmt.Sprint(v))}};if cursor!=""{result.Set("cursor",cursor)};if limit>0{result.Set("limit",strconv.Itoa(limit))};return result}
func CleanFilters(filters map[string]any)map[string]any{clean:=map[string]any{};for k,v:=range filters{switch k{case "sort","sort_by","sort_order","order","page","offset","limit","cursor","page_size","per_page":continue};clean[k]=v};return clean}
func String(v any)string{switch x:=v.(type){case string:return strings.TrimSpace(x);case json.Number:return x.String();case float64:return strconv.FormatFloat(x,'f',-1,64);case int:return strconv.Itoa(x);case int64:return strconv.FormatInt(x,10);default:return ""}}
func Float(v any)(float64,bool){switch x:=v.(type){case float64:return x,true;case int:return float64(x),true;case int64:return float64(x),true;case json.Number:n,e:=x.Float64();return n,e==nil;case string:n,e:=strconv.ParseFloat(strings.TrimSpace(x),64);return n,e==nil;default:return 0,false}}
func Int(v any)(int,bool){n,ok:=Float(v);return int(n),ok&&n==float64(int(n))}
func Map(v any)map[string]any{if m,ok:=v.(map[string]any);ok{return m};return map[string]any{}}
func Items(payload map[string]any)[]map[string]any{raw,ok:=payload["items"].([]any);if !ok{return nil};out:=make([]map[string]any,0,len(raw));for _,x:=range raw{if m,ok:=x.(map[string]any);ok{out=append(out,m)}};return out}
func Cursor(payload map[string]any)string{return String(payload["next_cursor"])}
