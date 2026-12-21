package worker

import (
 "encoding/json"
 "testing"
 "time"

 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models"
)

func TestSearchStartIsLaterOfCreatedAndEnabled(t *testing.T){
 created:=time.Date(2026,1,1,0,0,0,0,time.UTC)
 enabled:=created.Add(2*time.Hour)
 search:=models.SavedSearch{CreatedAt:created,NotificationsEnabledAt:&enabled}
 if !searchStart(search).Equal(enabled){t.Fatal("enabled timestamp should be the starting point")}
 earlier:=created.Add(-time.Hour);search.NotificationsEnabledAt=&earlier
 if !searchStart(search).Equal(created){t.Fatal("created timestamp should win when it is later")}
}
func TestFilterSnapshotIgnoresJSONKeyOrder(t *testing.T){
 a:=json.RawMessage(`{"city":"Ишимбай","rooms":1}`)
 b:=json.RawMessage(`{"rooms":1,"city":"Ишимбай"}`)
 if !sameJSON(a,b){t.Fatal("JSON key order should not change snapshot equality")}
}
func TestFilterSnapshotDetectsChangedFilters(t *testing.T){
 a:=json.RawMessage(`{"city":"Ишимбай","rooms":1}`)
 b:=json.RawMessage(`{"city":"Салават","rooms":1}`)
 if sameJSON(a,b){t.Fatal("filter changes must invalidate queued notification")}
}

func TestDatabaseTimeComparesMySQLMillisecondPrecision(t *testing.T) {
 base:=time.Date(2026,12,21,10,0,0,123000000,time.UTC)
 same:=base.Add(400*time.Microsecond)
 different:=base.Add(2*time.Millisecond)
 if !sameDatabaseTime(base,same) {t.Fatal("sub-millisecond MySQL representation should compare equal")}
 if sameDatabaseTime(base,different) {t.Fatal("millisecond timestamp change must be detected")}
}

func TestQueueSnapshotIgnoresLocalSortAndPagination(t *testing.T) {
 a:=json.RawMessage(`{"city":"Ишимбай","property_type":"apartment","sort":"price","page":1,"limit":24}`)
 b:=json.RawMessage(`{"city":"Ишимбай","property_type":"apartment","sort":"created","page":3,"limit":100}`)
 if !sameJSON(cleanFilterJSON(a),cleanFilterJSON(b)) {t.Fatal("sorting and pagination must not invalidate notification snapshot")}
 c:=json.RawMessage(`{"city":"Салават","property_type":"apartment","sort":"price","page":1}`)
 if sameJSON(cleanFilterJSON(a),cleanFilterJSON(c)) {t.Fatal("real filter changes must invalidate notification snapshot")}
}


func TestFeedPollingUsesCalmPerSearchCadence(t *testing.T) {
 if FeedFullPageDelay < 20*time.Second {
  t.Fatalf("full pages must not trigger rapid provider polling: %s", FeedFullPageDelay)
 }
 if FeedNormalPageDelay < 20*time.Second {
  t.Fatalf("normal pages must not trigger rapid provider polling: %s", FeedNormalPageDelay)
 }
 if FeedSchedulerInterval < time.Second {
  t.Fatalf("database scheduler should not spin faster than once per second: %s", FeedSchedulerInterval)
 }
}


func TestMetrapiPacingIntervalRespectsDailyBudget(t *testing.T) {
 if got:=MetrapiPacingInterval(500);got!=172800*time.Millisecond{
  t.Fatalf("500 requests per rolling 24 hours should require 172.8s between requests, got %s",got)
 }
 if got:=MetrapiPacingInterval(100);got!=864*time.Second{
  t.Fatalf("100 requests per rolling 24 hours should require 14.4m between requests, got %s",got)
 }
 if got:=MetrapiPacingInterval(100000);got!=MetrapiInterval{
  t.Fatalf("provider two-second minimum must still be respected, got %s",got)
 }
 if got:=MetrapiPacingInterval(0);got!=172800*time.Millisecond{
  t.Fatalf("invalid/zero budget should fall back to the conservative default, got %s",got)
 }
}

func TestWorkerLoadsConservativeDailyRequestBudget(t *testing.T) {
 t.Setenv("METRAPI_DAILY_REQUEST_BUDGET","")
 if got:=configuredMetrapiDailyRequestBudget();got!=DefaultMetrapiDailyRequestBudget{
  t.Fatalf("expected default daily request budget %d, got %d",DefaultMetrapiDailyRequestBudget,got)
 }
 t.Setenv("METRAPI_DAILY_REQUEST_BUDGET","100")
 if got:=configuredMetrapiDailyRequestBudget();got!=100{
  t.Fatalf("expected configured daily request budget 100, got %d",got)
 }
 t.Setenv("METRAPI_DAILY_REQUEST_BUDGET","not-a-number")
 if got:=configuredMetrapiDailyRequestBudget();got!=DefaultMetrapiDailyRequestBudget{
  t.Fatalf("invalid budget must fall back to the safe default, got %d",got)
 }
}
