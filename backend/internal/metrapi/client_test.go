package metrapi
import("net/http";"testing";"time")
func TestTranslateFiltersMapsSiteFieldsToProvider(t *testing.T){
 got:=TranslateFilters(map[string]any{"city":"Ишимбай","property_type":"apartment","deal_type":"sale","min_price":1000000.0,"max_area":70.0,"year_from":2000.0,"seller_type":"private","sort_by":"price_asc","page":4,"limit":24})
 if got["locality"]!="Ишимбай"||got["realty_type"]!="flat"||got["deal_type"]!="sale"||got["price_min"]!=1000000.0||got["area_max"]!=70.0||got["build_year_min"]!=2000.0||got["seller_type"]!="private"{t.Fatalf("unexpected translated filters: %#v",got)}
 if _,ok:=got["sort_by"];ok{t.Fatal("sorting must be local only")};if _,ok:=got["page"];ok{t.Fatal("pagination must be local only")}
}
func TestGovernmentTranslateIsStrict(t *testing.T){
 got:=TranslateFilters(map[string]any{"city":"Салават","government":true})
 if got["realty_type"]!="flat"||got["deal_type"]!="sale"||got["rooms"]!=1||got["build_year_min"]!=2000||got["seller_type"]!="private"{t.Fatalf("government filters not translated correctly: %#v",got)}
 if got["build_year_max"]!=time.Now().Year(){t.Fatal("maximum build year should be current year")}
}
func TestQueryRemovesLocalPaginationAndSort(t *testing.T){
 params:=Query(map[string]any{"locality":"Салават","limit":50,"page":3,"sort":"price","price_min":100},"c-1",5)
 if params.Get("limit")!="5"||params.Get("cursor")!="c-1"||params.Get("locality")!="Салават"{t.Fatalf("unexpected provider query: %v",params)}
 for _,key:=range []string{"page","sort"}{if params.Has(key){t.Fatalf("%s leaked to Metrapi",key)}}
}
func TestRetryAfterNumericAndDate(t *testing.T){
 if got:=retryAfter("12",time.Now());got!=12*time.Second{t.Fatalf("numeric retry-after: %v",got)}
 at:=time.Now().Add(25*time.Second).UTC().Format(http.TimeFormat)
 if got:=retryAfter(at,time.Now());got<24*time.Second||got>26*time.Second{t.Fatalf("date retry-after: %v",got)}
}

func TestTranslateFiltersDistinguishesCityFromProviderZoneCode(t *testing.T) {
 got:=TranslateFilters(map[string]any{"city":"Ишимбай","property_type":"apartment"})
 if got["locality"]!="Ишимбай" {t.Fatalf("city must map to locality: %#v",got)}
 if _,ok:=got["city"];ok {t.Fatalf("Russian city must not be sent as provider zone code: %#v",got)}
}
func TestTranslateFiltersMapsSellerTypesToProviderValues(t *testing.T) {
 got:=TranslateFilters(map[string]any{"seller_type":"private_owner"})
 if got["seller_type"]!="private" {t.Fatalf("expected provider seller_type=private, got %#v",got)}
 got=TranslateFilters(map[string]any{"seller_type":"agent"})
 if got["seller_type"]!="agency" {t.Fatalf("expected provider seller_type=agency, got %#v",got)}
}
func TestTranslateFiltersUsesProviderRadiusAndDropsInvalidRadius(t *testing.T) {
 got:=TranslateFilters(map[string]any{"latitude":54.1,"longitude":55.2,"radius":5})
 if got["lat"]!=54.1||got["lon"]!=55.2||got["radius_km"]!=5 {t.Fatalf("unexpected radius mapping %#v",got)}
 got=TranslateFilters(map[string]any{"latitude":54.1,"longitude":55.2,"radius":50})
 if _,ok:=got["radius_km"];ok {t.Fatalf("invalid radius must be removed: %#v",got)}
}
