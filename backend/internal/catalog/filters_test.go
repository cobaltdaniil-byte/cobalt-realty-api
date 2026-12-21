package catalog
import("encoding/json";"testing";"time")
func TestGovernmentEligibilityCitiesAndBoundaries(t *testing.T){currentYear:=time.Now().Year();for _,city:=range []string{"Стерлитамак","Салават","Ишимбай"}{t.Run(city,func(t *testing.T){if CanonicalCity(city)!=city{t.Fatal("city is not in the catalogue")};one,year:=1,2000;if !GovernmentEligible("apartment","sale",&one,&year,"private_owner",currentYear){t.Fatal("year 2000 must match")};year=currentYear;if !GovernmentEligible("apartment","sale",&one,&year,"private_owner",currentYear){t.Fatal("current year must match")}})}}
func TestGovernmentRejectsNonMatches(t *testing.T){one,year,two:=1,2010,2;cases:=[]struct{name,kind,deal,seller string;rooms,year *int}{{"house","house","sale","private_owner",&one,&year},{"rent","apartment","rent","private_owner",&one,&year},{"agent","apartment","sale","agent",&one,&year},{"unknown seller","apartment","sale","unknown",&one,&year},{"two rooms","apartment","sale","private_owner",&two,&year}};for _,tc:=range cases{t.Run(tc.name,func(t *testing.T){if GovernmentEligible(tc.kind,tc.deal,tc.rooms,tc.year,tc.seller,time.Now().Year()){t.Fatal("must not qualify")}})}}
func TestGovernmentSavedSearchStrictSeller(t *testing.T){filter:=json.RawMessage(`{"city":"Ишимбай","government":true}`);good:=map[string]any{"locality":"Ишимбай","realty_type":"flat","deal_type":"sale","rooms":float64(1),"build_year":float64(2008),"seller_type":"собственник","published_at":time.Now().UTC().Format(time.RFC3339)};if !MatchSavedSearch(filter,good){t.Fatal("eligible listing must match")};good["seller_type"]="агент";if MatchSavedSearch(filter,good){t.Fatal("agent must never match")}}
func TestDedupUsesGroupAndFallsBack(t *testing.T){item:=map[string]any{"source":"avito","source_id":"A-1","group_id":"same"};if got:=DedupKey(item);got!="group:same"{t.Fatalf("got %s",got)};delete(item,"group_id");if got:=DedupKey(item);got!="source:avito:A-1"{t.Fatalf("got %s",got)}}

func TestGovernmentSearchRequiresActualFlatSaleAndPrivateOwner(t *testing.T) {
 filter:=json.RawMessage(`{"government":true}`)
 good:=map[string]any{"locality":"Салават","realty_type":"flat","deal_type":"sale","rooms":float64(1),"build_year":float64(2000),"seller_type":"private"}
 if !MatchSavedSearch(filter,good) {t.Fatal("valid one-room 2000 private sale should match")}
 cases:=[]map[string]any{
  {"locality":"Салават","realty_type":"house","deal_type":"sale","rooms":float64(1),"build_year":float64(2010),"seller_type":"private"},
  {"locality":"Салават","realty_type":"flat","deal_type":"rent","rooms":float64(1),"build_year":float64(2010),"seller_type":"private"},
  {"locality":"Салават","realty_type":"flat","deal_type":"sale","rooms":float64(1),"build_year":float64(2010),"seller_type":"agency"},
  {"locality":"Салават","realty_type":"flat","deal_type":"sale","rooms":float64(1),"build_year":float64(1999),"seller_type":"private"},
  {"locality":"Салават","realty_type":"flat","deal_type":"sale","rooms":float64(2),"build_year":float64(2010),"seller_type":"private"},
 }
 for i,item:=range cases { if MatchSavedSearch(filter,item) { t.Fatalf("non-qualifying government listing %d unexpectedly matched",i) } }
}
func TestIsNationwideFiltersRejectsWholeCountryButAllowsSpecificRegion(t *testing.T) {
 for _,filters:=range []map[string]any{{},{"region":"Россия"},{"region":"РФ"},{"country":"ru"}} {
  if !IsNationwideFilters(filters) {t.Fatalf("expected nationwide filters to be rejected: %#v",filters)}
 }
 if IsNationwideFilters(map[string]any{"region":"Башкортостан"}) {t.Fatal("a specific region is valid geography")}
 if IsNationwideFilters(map[string]any{"city":"Ишимбай"}) {t.Fatal("a city is valid geography")}
}
func TestSupportedItemUsesCurrentMetrapiSourceSet(t *testing.T) {
 for _,source:=range []string{"avito","cian","domclick","yandex","farpost","move","sob","youla"} {
  if !SupportedItem(map[string]any{"source":source,"realty_type":"flat"}) {t.Fatalf("source %s should be supported",source)}
 }
 for _,source:=range []string{"yandex_realty","unknown"} {
  if SupportedItem(map[string]any{"source":source,"realty_type":"flat"}) {t.Fatalf("source %s should not be supported",source)}
 }
}

func TestIsNationwideFiltersRejectsCountryNameInCityField(t *testing.T) {
 for _,filters:=range []map[string]any{{"city":"Россия"},{"locality":"Россия"},{"region":"вся РФ"}} {
  if !IsNationwideFilters(filters){t.Fatalf("whole-country filter should be rejected: %#v",filters)}
 }
}
