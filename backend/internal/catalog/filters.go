package catalog

import (
 "crypto/sha256"
 "encoding/hex"
 "encoding/json"
 "strconv"
 "strings"
 "time"

 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/domain";"github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/metrapi"
)

var selectedCities=map[string]string{"салават":"Салават","ишимбай":"Ишимбай","стерлитамак":"Стерлитамак"}
var supportedSources=map[string]bool{"avito":true,"cian":true,"domclick":true,"yandex":true,"farpost":true,"move":true,"sob":true,"youla":true}
var supportedTypes=map[string]bool{"flat":true,"house":true,"land":true,"commercial":true}

func CanonicalCity(value string)string{
 normalized:=strings.ToLower(strings.TrimSpace(strings.ReplaceAll(value,"ё","е")))
 normalized=strings.TrimSpace(strings.TrimPrefix(normalized,"г."))
 normalized=strings.TrimSpace(strings.TrimPrefix(normalized,"город"))
 return selectedCities[strings.TrimSpace(normalized)]
}
func IsNationwideFilters(filters map[string]any)bool {
 isWholeCountry:=func(value string)bool {
  switch strings.ToLower(strings.TrimSpace(value)) {
  case "россия","рф","вся россия","вся рф","вся страна","russia","ru","all","all russia","all country":
   return true
  }
  return false
 }
 city:=metrapi.String(filters["city"])
 locality:=metrapi.String(filters["locality"])
 if isWholeCountry(city)||isWholeCountry(locality) { return true }
 if city!=""||locality!="" { return false }
 region:=metrapi.String(filters["region"])
 if isWholeCountry(region)||strings.TrimSpace(region)=="" { return true }
 country:=strings.ToLower(strings.TrimSpace(metrapi.String(filters["country"])))
 return country=="ru"||country=="russia"||country=="россия"
}
func GovernmentEligible(propertyType,dealType string,rooms,yearBuilt *int,sellerType string,currentYear int)bool{
 return domain.GovernmentEligible(propertyType,dealType,rooms,yearBuilt,sellerType,currentYear)
}
func NormalizeSeller(item map[string]any)string{
 aliases:=map[string]string{
  "private_owner":"private_owner","private owner":"private_owner","private":"private_owner","owner":"private_owner","individual":"private_owner","person":"private_owner","private person":"private_owner",
  "собственник":"private_owner","частник":"private_owner","частное лицо":"private_owner","частный продавец":"private_owner","частный собственник":"private_owner","владелец":"private_owner","от собственника":"private_owner",
  "agent":"agency","realtor":"agency","real estate agent":"agency","риелтор":"agency","риэлтор":"agency","агент":"agency","маклер":"agency",
  "agency":"agency","realty agency":"agency","real estate agency":"agency","агентство":"agency","агентство недвижимости":"agency",
  "developer":"developer","builder":"developer","застройщик":"developer","девелопер":"developer",
 }
 for _,key:=range []string{"seller_type","seller_type_name","seller_type_title","seller_role","seller_category"}{
  raw:=metrapi.String(item[key]);normalized:=strings.ToLower(strings.TrimSpace(strings.ReplaceAll(strings.ReplaceAll(raw,"_"," "),"-"," ")))
  if value,ok:=aliases[normalized];ok{return value}
 }
 return "unknown"
}
func normalizeSellerFilter(value string)string{
 switch strings.ToLower(strings.TrimSpace(value)){
 case "private","private_owner","owner","individual":return "private_owner"
 case "agent","agency","realtor":return "agency"
 case "developer":return "developer"
 default:return strings.ToLower(strings.TrimSpace(value))
 }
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
 wantedType:=filters["property_type"];if wantedType==nil||wantedType==""{wantedType=filters["realty_type"]}
 if wantedType!=nil&&wantedType!=""{
  typeMap:=map[string]string{"apartment":"flat","flat":"flat","house":"house","land":"land","commercial":"commercial"}
  if !matchesMappedValue(wantedType,metrapi.String(item["realty_type"]),typeMap){return false}
 }
 if wanted:=filters["deal_type"];wanted!=nil&&wanted!=""&&!matchesValue(wanted,metrapi.String(item["deal_type"])){return false}
 seller:=NormalizeSeller(item);sellerFilter:=normalizeSellerFilter(metrapi.String(filters["seller_type"]))
 if sellerFilter!=""&&sellerFilter!=seller{return false}
 if truthy(filters["private_owner_only"])&&seller!="private_owner"{return false}
 if truthy(filters["government"]){
  rooms,roomsOK:=metrapi.Int(item["rooms"]);year,yearOK:=metrapi.Int(item["build_year"])
  if metrapi.String(item["realty_type"])!="flat"||metrapi.String(item["deal_type"])!="sale"||!roomsOK||!yearOK||
   !GovernmentEligible("apartment","sale",&rooms,&year,seller,time.Now().Year()){return false}
 }
 priceMin:=firstPresent(filters["min_price"],filters["price_min"]);priceMax:=firstPresent(filters["max_price"],filters["price_max"])
 if (priceMin!=nil||priceMax!=nil)&&(metrapi.String(item["price_unit"])!=""||metrapi.String(item["price_period"])=="в год"){return false}
 numeric:=[]struct{bounds []any;field string;cmp func(float64,float64)bool}{
  {[]any{priceMin},"price",func(v,b float64)bool{return v>=b}},
  {[]any{priceMax},"price",func(v,b float64)bool{return v<=b}},
  {[]any{filters["min_area"],filters["area_min"]},"area_total",func(v,b float64)bool{return v>=b}},
  {[]any{filters["max_area"],filters["area_max"]},"area_total",func(v,b float64)bool{return v<=b}},
  {[]any{filters["year_from"],filters["build_year_min"]},"build_year",func(v,b float64)bool{return v>=b}},
  {[]any{filters["year_to"],filters["build_year_max"]},"build_year",func(v,b float64)bool{return v<=b}},
  {[]any{filters["floor_min"]},"floor",func(v,b float64)bool{return v>=b}},
  {[]any{filters["floor_max"]},"floor",func(v,b float64)bool{return v<=b}},
  {[]any{filters["floors_min"]},"floors_total",func(v,b float64)bool{return v>=b}},
  {[]any{filters["floors_max"]},"floors_total",func(v,b float64)bool{return v<=b}},
  {[]any{filters["land_area_min"]},"land_area",func(v,b float64)bool{return v>=b}},
  {[]any{filters["land_area_max"]},"land_area",func(v,b float64)bool{return v<=b}},
  {[]any{filters["area_living_min"]},"area_living",func(v,b float64)bool{return v>=b}},
  {[]any{filters["area_living_max"]},"area_living",func(v,b float64)bool{return v<=b}},
  {[]any{filters["area_kitchen_min"]},"area_kitchen",func(v,b float64)bool{return v>=b}},
  {[]any{filters["area_kitchen_max"]},"area_kitchen",func(v,b float64)bool{return v<=b}},
 }
 for _,check:=range numeric{
  var bound float64;found:=false
  for _,candidate:=range check.bounds{if value,ok:=metrapi.Float(candidate);ok{bound=value;found=true;break}}
  if !found{continue};value,ok:=metrapi.Float(item[check.field]);if !ok||!check.cmp(value,bound){return false}
 }
 if wanted:=filters["rooms"];wanted!=nil&&wanted!=""&&!matchesNumericValue(wanted,item["rooms"]){return false}
 for _,field:=range []string{"district","metro","microdistrict","land_status","rent_period","build_status","house_type","renovation","bathroom","balcony","sale_type","metro_kind","settlement"}{
  wanted:=filters[field];if wanted!=nil&&wanted!=""&&!matchesValue(wanted,metrapi.String(item[field])){return false}
 }
 if wanted:=filters["commercial_type"];wanted!=nil&&wanted!=""&&!matchesAnyString(wanted,stringsFrom(item["commercial_types"])){return false}
 if source:=filters["source"];source!=nil&&source!=""&&!matchesValue(source,metrapi.String(item["source"])){return false}
 if truthy(filters["with_photo"])&&len(stringsFrom(item["photos"]))==0{return false}
 if days,ok:=metrapi.Int(filters["published_days"]);ok&&days>0{published:=PublishedAt(item);if published==nil||published.Before(time.Now().UTC().Add(-time.Duration(days)*24*time.Hour)){return false}}
 if rawDate:=metrapi.String(filters["date_from"]);rawDate!=""{lower:=parseDateBound(rawDate,false);published:=PublishedAt(item);if lower==nil||published==nil||published.Before(*lower){return false}}
 if rawDate:=metrapi.String(filters["date_to"]);rawDate!=""{upper:=parseDateBound(rawDate,true);published:=PublishedAt(item);if upper==nil||published==nil||published.After(*upper){return false}}
 return true
}
func firstPresent(values ...any)any{for _,value:=range values{if value!=nil&&value!=""{return value}};return nil}
func matchesMappedValue(wanted any,actual string,mapping map[string]string)bool{
 switch values:=wanted.(type){
 case []any:for _,value:=range values{if mapping[metrapi.String(value)]==actual{return true}};return false
 case []string:for _,value:=range values{if mapping[value]==actual{return true}};return false
 default:return mapping[metrapi.String(wanted)]==actual
 }
}
func matchesValue(wanted any,actual string)bool{
 switch values:=wanted.(type){
 case []any:for _,value:=range values{if strings.EqualFold(metrapi.String(value),actual){return true}};return false
 case []string:for _,value:=range values{if strings.EqualFold(value,actual){return true}};return false
 default:return strings.EqualFold(metrapi.String(wanted),actual)
 }
}
func matchesNumericValue(wanted,actual any)bool{
 actualValue,ok:=metrapi.Int(actual);if !ok{return false}
 switch values:=wanted.(type){
 case []any:for _,value:=range values{if n,ok:=metrapi.Int(value);ok&&n==actualValue{return true}};return false
 case []string:for _,value:=range values{if n,err:=strconv.Atoi(value);err==nil&&n==actualValue{return true}};return false
 default:n,valid:=metrapi.Int(wanted);return valid&&n==actualValue
 }
}
func matchesAnyString(wanted any,values []string)bool{
 switch requested:=wanted.(type){
 case []any:for _,x:=range requested{for _,value:=range values{if strings.EqualFold(metrapi.String(x),value){return true}}};return false
 case []string:for _,x:=range requested{for _,value:=range values{if strings.EqualFold(x,value){return true}}};return false
 default:for _,value:=range values{if strings.EqualFold(metrapi.String(wanted),value){return true}};return false
 }
}
func PublishedAt(item map[string]any)*time.Time{
 raw:=metrapi.String(item["published_at"]);if raw==""{return nil}
 for _,layout:=range []string{time.RFC3339Nano,"2006-01-02 15:04:05","2006-01-02"}{if parsed,err:=time.Parse(layout,raw);err==nil{value:=parsed.UTC();return &value}}
 return nil
}
func parseDateBound(raw string,endOfDay bool)*time.Time{
 for _,layout:=range []string{time.RFC3339Nano,"2006-01-02"}{if parsed,err:=time.Parse(layout,raw);err==nil{if endOfDay&&layout=="2006-01-02"{parsed=parsed.Add(24*time.Hour-time.Nanosecond)};value:=parsed.UTC();return &value}}
 return nil
}
func DedupKey(item map[string]any)string{
 if group:=metrapi.String(item["group_id"]);group!=""{return "group:"+truncate(group,180)}
 source:=strings.ToLower(metrapi.String(item["source"]));id:=metrapi.String(item["source_id"])
 if source==""||id==""{return ""};value:="source:"+source+":"+id;if len(value)>190{return "key:"+hashString(value)};return value
}
func hashString(value string)string{sum:=sha256.Sum256([]byte(value));return hex.EncodeToString(sum[:])}
func truncate(value string,n int)string{r:=[]rune(value);if len(r)<=n{return value};return string(r[:n])}
func truthy(value any)bool{switch v:=value.(type){case bool:return v;case string:return v=="true"||v=="1";case float64:return v!=0;case int:return v!=0};return false}
func stringsFrom(value any)[]string{if list,ok:=value.([]string);ok{return list};raw,ok:=value.([]any);if !ok{return nil};out:=make([]string,0,len(raw));for _,item:=range raw{if text,ok:=item.(string);ok{out=append(out,text)}};return out}
