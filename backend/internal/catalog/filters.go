package catalog

import (
 "crypto/sha256"
 "encoding/hex"
 "encoding/json"
 "strings"
 "time"

 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/metrapi"
)

var selectedCities=map[string]string{"салават":"Салават","ишимбай":"Ишимбай","стерлитамак":"Стерлитамак"}
var supportedSources=map[string]bool{"avito":true,"youla":true,"yula":true,"cian":true,"domclick":true,"yandex":true,"yandex_realty":true}
var supportedTypes=map[string]bool{"flat":true,"house":true,"land":true,"commercial":true}

func CanonicalCity(value string)string{
 normalized:=strings.ToLower(strings.TrimSpace(strings.ReplaceAll(value,"ё","е")))
 normalized=strings.TrimSpace(strings.TrimPrefix(normalized,"г."))
 normalized=strings.TrimSpace(strings.TrimPrefix(normalized,"город"))
 return selectedCities[strings.TrimSpace(normalized)]
}
func GovernmentEligible(propertyType,dealType string,rooms,yearBuilt *int,sellerType string,currentYear int)bool{
 return propertyType=="apartment"&&dealType=="sale"&&rooms!=nil&&*rooms==1&&yearBuilt!=nil&&*yearBuilt>=2000&&*yearBuilt<=currentYear&&sellerType=="private_owner"
}
func NormalizeSeller(item map[string]any)string{
 aliases:=map[string]string{
  "private_owner":"private_owner","private owner":"private_owner","private":"private_owner","owner":"private_owner","individual":"private_owner","person":"private_owner","private person":"private_owner",
  "собственник":"private_owner","частник":"private_owner","частное лицо":"private_owner","частный продавец":"private_owner","частный собственник":"private_owner","владелец":"private_owner","от собственника":"private_owner",
  "agent":"agent","realtor":"agent","real estate agent":"agent","риелтор":"agent","риэлтор":"agent","агент":"agent","маклер":"agent",
  "agency":"agency","realty agency":"agency","real estate agency":"agency","агентство":"agency","агентство недвижимости":"agency",
  "developer":"developer","builder":"developer","застройщик":"developer","девелопер":"developer",
 }
 for _,key:=range []string{"seller_type","seller_type_name","seller_type_title","seller_role","seller_category"}{
  raw:=metrapi.String(item[key]);normalized:=strings.ToLower(strings.TrimSpace(strings.ReplaceAll(strings.ReplaceAll(raw,"_"," "),"-"," ")))
  if value,ok:=aliases[normalized];ok{return value}
 }
 return "unknown"
}
func SupportedItem(item map[string]any)bool{
 source:=strings.ToLower(metrapi.String(item["source"]));typ:=strings.ToLower(metrapi.String(item["realty_type"]))
 return supportedSources[source]&&supportedTypes[typ]
}
func MatchSavedSearch(raw json.RawMessage,item map[string]any)bool{
 var filters map[string]any
 if len(raw)==0||json.Unmarshal(raw,&filters)!=nil{return false}
 city:=metrapi.String(filters["city"]);if city==""{city=metrapi.String(filters["locality"])}
 if city!=""&&CanonicalCity(metrapi.String(item["locality"]))!=CanonicalCity(city){return false}
 if region:=metrapi.String(filters["region"]);region!=""&&!strings.EqualFold(region,metrapi.String(item["region"])){return false}
 if address:=metrapi.String(filters["address"]);address!=""&&!strings.Contains(strings.ToLower(metrapi.String(item["address"])),strings.ToLower(address)){return false}
 typeMap:=map[string]string{"apartment":"flat","house":"house","land":"land","commercial":"commercial"}
 if typ:=metrapi.String(filters["property_type"]);typ!=""&&typeMap[typ]!=metrapi.String(item["realty_type"]){return false}
 if deal:=metrapi.String(filters["deal_type"]);deal!=""&&deal!=metrapi.String(item["deal_type"]){return false}
 seller:=NormalizeSeller(item);sellerFilter:=metrapi.String(filters["seller_type"]);if sellerFilter=="private"{sellerFilter="private_owner"}
 if sellerFilter!=""&&sellerFilter!=seller{return false}
 if truthy(filters["private_owner_only"])&&seller!="private_owner"{return false}
 if truthy(filters["government"]){
  rooms,roomsOK:=metrapi.Int(item["rooms"]);year,yearOK:=metrapi.Int(item["build_year"])
  if !roomsOK||!yearOK||!GovernmentEligible("apartment","sale",&rooms,&year,seller,time.Now().Year()){return false}
 }
 if (filters["min_price"]!=nil||filters["max_price"]!=nil)&&(metrapi.String(item["price_unit"])!=""||metrapi.String(item["price_period"])=="в год"){return false}
 numeric:=[]struct{keys []string;field string;cmp func(float64,float64)bool}{
  {[]string{"min_price"},"price",func(v,b float64)bool{return v>=b}},
  {[]string{"max_price"},"price",func(v,b float64)bool{return v<=b}},
  {[]string{"min_area"},"area_total",func(v,b float64)bool{return v>=b}},
  {[]string{"max_area"},"area_total",func(v,b float64)bool{return v<=b}},
  {[]string{"year_from","build_year_min"},"build_year",func(v,b float64)bool{return v>=b}},
  {[]string{"year_to","build_year_max"},"build_year",func(v,b float64)bool{return v<=b}},
  {[]string{"floor_min"},"floor",func(v,b float64)bool{return v>=b}},
  {[]string{"floor_max"},"floor",func(v,b float64)bool{return v<=b}},
  {[]string{"floors_min"},"floors_total",func(v,b float64)bool{return v>=b}},
  {[]string{"floors_max"},"floors_total",func(v,b float64)bool{return v<=b}},
  {[]string{"land_area_min"},"land_area",func(v,b float64)bool{return v>=b}},
  {[]string{"land_area_max"},"land_area",func(v,b float64)bool{return v<=b}},
 }
 for _,check:=range numeric{
  var bound float64;found:=false
  for _,key:=range check.keys{if value,ok:=metrapi.Float(filters[key]);ok{bound=value;found=true;break}}
  if !found{continue};value,ok:=metrapi.Float(item[check.field]);if !ok||!check.cmp(value,bound){return false}
 }
 if rooms,exists:=filters["rooms"];exists&&rooms!=""{want,ok:=metrapi.Int(rooms);got,gotOK:=metrapi.Int(item["rooms"]);if !ok||!gotOK||want!=got{return false}}
 for _,field:=range []string{"district","metro","microdistrict","land_status","rent_period"}{
  wanted:=metrapi.String(filters[field]);if wanted!=""&&!strings.EqualFold(wanted,metrapi.String(item[field])){return false}
 }
 if wanted:=filters["commercial_type"];wanted!=nil&&metrapi.String(wanted)!=""{
  itemTypes:=stringsFrom(item["commercial_types"]);if len(itemTypes)==0{return false}
  matched:=false;for _,typ:=range itemTypes{if strings.EqualFold(typ,metrapi.String(wanted)){matched=true}}
  if !matched{return false}
 }
 if source:=metrapi.String(filters["source"]);source!=""&&!strings.EqualFold(source,metrapi.String(item["source"])){return false}
 if truthy(filters["with_photo"])&&len(stringsFrom(item["photos"]))==0{return false}
 if days,ok:=metrapi.Int(filters["published_days"]);ok&&days>0{published:=PublishedAt(item);if published==nil||published.Before(time.Now().UTC().Add(-time.Duration(days)*24*time.Hour)){return false}}
 return true
}
func PublishedAt(item map[string]any)*time.Time{
 raw:=metrapi.String(item["published_at"]);if raw==""{return nil}
 for _,layout:=range []string{time.RFC3339Nano,"2006-01-02 15:04:05","2006-01-02"}{
  if parsed,err:=time.Parse(layout,raw);err==nil{value:=parsed.UTC();return &value}
 }
 return nil
}
func DedupKey(item map[string]any)string{
 if group:=metrapi.String(item["group_id"]);group!=""{return "group:"+truncate(group,180)}
 source:=strings.ToLower(metrapi.String(item["source"]));id:=metrapi.String(item["source_id"])
 if source==""||id==""{return ""}
 value:="source:"+source+":"+id
 if len(value)>190{return "key:"+hashString(value)}
 return value
}
func hashString(value string)string{sum:=sha256.Sum256([]byte(value));return hex.EncodeToString(sum[:])}
func truncate(value string,n int)string{r:=[]rune(value);if len(r)<=n{return value};return string(r[:n])}
func truthy(value any)bool{switch v:=value.(type){case bool:return v;case string:return v=="true"||v=="1";case float64:return v!=0};return false}
func stringsFrom(value any)[]string{if list,ok:=value.([]string);ok{return list};raw,ok:=value.([]any);if !ok{return nil};out:=make([]string,0,len(raw));for _,item:=range raw{if text,ok:=item.(string);ok{out=append(out,text)}};return out}
