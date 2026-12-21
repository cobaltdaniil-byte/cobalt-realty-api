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
