package worker

import (
 "context"
 "encoding/json"
 "net/http"
 "net/http/httptest"
 "os"
 "strconv"
 "strings"
 "sync/atomic"
 "testing"
 "time"

 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/secretbox"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/metrapi"
 "gorm.io/driver/mysql"
 "gorm.io/gorm"
)

func testDB(t *testing.T)*gorm.DB{
 t.Helper()
 // Integration tests should exercise paging quickly. The production worker
 // remains capped by the much lower environment budget (500/day by default).
 t.Setenv("METRAPI_DAILY_REQUEST_BUDGET",strconv.Itoa(MaxMetrapiDailyRequestBudget))
 dsn:=os.Getenv("MYSQL_TEST_DSN")
 if dsn==""{t.Skip("MYSQL_TEST_DSN is not configured")}
 db,err:=gorm.Open(mysql.Open(dsn),&gorm.Config{})
 if err!=nil{t.Fatalf("open MySQL test database: %v",err)}
 sqlDB,err:=db.DB();if err!=nil{t.Fatal(err)}
 t.Cleanup(func(){_ = sqlDB.Close()})
 _ = db.Exec("SET FOREIGN_KEY_CHECKS=0")
 tables:=[]string{"telegram_deliveries","telegram_user_delivery_states","telegram_link_tokens","telegram_links","realty_worker_states","integration_settings","email_action_tokens","payout_requests","balance_ledger_entries","referral_events","referral_profiles","support_messages","support_tickets","favorites","saved_search_feed_states","saved_searches","listing_price_histories","source_listings","property_objects","subscriptions","user_sessions","users"}
 for _,table:=range tables{if err:=db.Exec("DROP TABLE IF EXISTS "+table).Error;err!=nil{t.Fatalf("drop %s: %v",table,err)}}
 if err:=models.AutoMigrate(db);err!=nil{t.Fatalf("migrate test schema: %v",err)}
 return db
}
func setIntegrationSecret(t *testing.T,db *gorm.DB,name,value string){
 t.Helper()
 t.Setenv("INTEGRATION_ENCRYPTION_KEY",strings.Repeat("a",64))
 key,err:=secretbox.KeyFromEnv();if err!=nil{t.Fatal(err)}
 encrypted,err:=secretbox.Encrypt(key,[]byte(value));if err!=nil{t.Fatal(err)}
 row:=models.IntegrationSetting{Name:name,Ciphertext:encrypted,UpdatedAt:time.Now().UTC()}
 if err:=db.Save(&row).Error;err!=nil{t.Fatal(err)}
}
func addActiveUser(t *testing.T,db *gorm.DB)(models.User,models.SavedSearch){
 t.Helper()
 now:=time.Now().UTC().Truncate(time.Microsecond)
 user:=models.User{Email:"worker-test@example.invalid",Name:"Worker Test",PasswordHash:"unused",IsActive:true,Theme:"system"}
 if err:=db.Create(&user).Error;err!=nil{t.Fatal(err)}
 expires:=now.Add(24*time.Hour)
 if err:=db.Create(&models.Subscription{UserID:user.ID,Status:"active",ExpiresAt:&expires}).Error;err!=nil{t.Fatal(err)}
 if err:=db.Create(&models.TelegramLink{UserID:user.ID,ChatID:"1234567",Enabled:true,NotificationsEnabled:true,LinkedAt:now}).Error;err!=nil{t.Fatal(err)}
 enabled:=now.Add(-time.Hour)
 filters:=json.RawMessage(`{"city":"Салават","property_type":"apartment","deal_type":"sale"}`)
 search:=models.SavedSearch{UserID:user.ID,Name:"Однокомнатные в Салавате",Filters:filters,NotificationsEnabled:true,NotificationsEnabledAt:&enabled,CreatedAt:now.Add(-2*time.Hour),UpdatedAt:now}
 if err:=db.Create(&search).Error;err!=nil{t.Fatal(err)}
 return user,search
}

func TestDeliveryDeduplicatesAcrossSearchesForOneUser(t *testing.T){
 db:=testDB(t);w:=New(db,"","")
 filters:=json.RawMessage(`{"city":"Салават"}`)
 a:=models.SavedSearch{UserID:17,Name:"Поиск А",Filters:filters,NotificationsEnabled:true}
 b:=models.SavedSearch{UserID:17,Name:"Поиск Б",Filters:json.RawMessage(`{"city":"Салават","rooms":1}`),NotificationsEnabled:true}
 _=db.Create(&a).Error;_=db.Create(&b).Error
 item:=map[string]any{"source":"avito","source_id":"listing-42","group_id":"duplicate-group-7","title":"Квартира","price":5000000,"locality":"Салават","realty_type":"flat","deal_type":"sale"}
 if err:=w.enqueueDelivery(a,item,"new");err!=nil{t.Fatal(err)}
 if err:=w.enqueueDelivery(b,item,"new");err!=nil{t.Fatal(err)}
 var count int64
 if err:=db.Model(&models.TelegramDelivery{}).Where("user_id = ?",17).Count(&count).Error;err!=nil{t.Fatal(err)}
 if count!=1{t.Fatalf("expected a single per-user delivery, got %d",count)}
}

func TestDeliveryIsCancelledWhenFiltersOrSubscriptionChange(t *testing.T){
 db:=testDB(t);user,search:=addActiveUser(t,db);w:=New(db,"","")
 row:=models.TelegramDelivery{UserID:user.ID,DedupKey:"group:delivery-check",SavedSearchID:search.ID,SearchName:search.Name,FiltersSnapshot:search.Filters,NotificationsEnabledAt:*search.NotificationsEnabledAt,ListingSnapshot:json.RawMessage(`{"title":"Test","photos":[]}`),Status:"pending",NextAttemptAt:time.Now().UTC(),LeaseOwner:w.OwnerID}
 if err:=db.Create(&row).Error;err!=nil{t.Fatal(err)}
 _,_,valid:=w.deliveryStillValid(row);if !valid{t.Fatalf("valid pending delivery was rejected: %s",w.deliveryValidationReason(row))}
 search.Filters=json.RawMessage(`{"city":"Ишимбай","property_type":"apartment"}`)
 if err:=db.Save(&search).Error;err!=nil{t.Fatal(err)}
 _,_,valid=w.deliveryStillValid(row);if valid{t.Fatal("delivery with stale filter snapshot must be rejected")}
 search.Filters=json.RawMessage(`{"city":"Салават","property_type":"apartment","deal_type":"sale"}`)
 if err:=db.Save(&search).Error;err!=nil{t.Fatal(err)}
 past:=time.Now().UTC().Add(-time.Minute)
 if err:=db.Model(&models.Subscription{}).Where("user_id = ?",user.ID).Update("expires_at",past).Error;err!=nil{t.Fatal(err)}
 _,_,valid=w.deliveryStillValid(row);if valid{t.Fatal("expired subscription must cancel delivery")}
}

func TestMetrapiFailureDoesNotAdvanceFeedCursor(t *testing.T){
 db:=testDB(t);user,search:=addActiveUser(t,db)
 setIntegrationSecret(t,db,"metrapi_api_key","test-metrapi-key")
 state:=models.SavedSearchFeedState{SavedSearchID:search.ID,FilterSnapshot:search.Filters,SinceAt:searchStart(search),Cursor:"cursor-before-error",NextPollAt:time.Now().UTC().Add(-time.Second)}
 if err:=db.Create(&state).Error;err!=nil{t.Fatal(err)}
 _=user
 server:=httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){if r.URL.Path!="/v1/feed"{t.Errorf("unexpected path %s",r.URL.Path)};http.Error(w,`{"detail":"temporary"}`,http.StatusServiceUnavailable)}))
 defer server.Close()
 worker:=New(db,server.URL,"")
 err:=worker.PollNextFeed(context.Background());if err==nil{t.Fatal("expected provider error")}
 var got models.SavedSearchFeedState
 if err:=db.First(&got,search.ID).Error;err!=nil{t.Fatal(err)}
 if got.Cursor!="cursor-before-error"{t.Fatalf("cursor advanced after a failed page: %q",got.Cursor)}
 if got.LastError==""{t.Fatal("last error was not saved")}
 if !got.NextPollAt.After(time.Now().UTC()){t.Fatal("retry time was not scheduled in the future")}
}

func TestTelegramTransientFailureIsRetriedAndThenMarkedSent(t *testing.T){
 db:=testDB(t);user,search:=addActiveUser(t,db)
 setIntegrationSecret(t,db,"telegram_bot_token","fake-bot-token")
 var calls atomic.Int32
 server:=httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){
  if !strings.HasSuffix(r.URL.Path,"/sendMessage"){t.Errorf("unexpected Telegram method %s",r.URL.Path)}
  n:=calls.Add(1)
  w.Header().Set("Content-Type","application/json")
  if n==1{w.WriteHeader(http.StatusInternalServerError);_,_=w.Write([]byte(`{"ok":false,"description":"temporary"}`));return}
  _,_=w.Write([]byte(`{"ok":true,"result":{"message_id":9}}`))
 }))
 defer server.Close()
 worker:=New(db,"","https://example.invalid");worker.TelegramBaseURL=server.URL
 snapshot,_:=json.Marshal(map[string]any{"title":"Квартира","price":5400000.0,"address":"Салават","area":38.2,"floor":3,"year_built":2010,"seller_type":"private_owner","published_at":time.Now().UTC().Format(time.RFC3339),"photos":[]string{},"original_url":"https://example.invalid/source","source":"avito","property_id":12})
 row:=models.TelegramDelivery{UserID:user.ID,DedupKey:"source:avito:42",SavedSearchID:search.ID,SearchName:search.Name,FiltersSnapshot:search.Filters,NotificationsEnabledAt:*search.NotificationsEnabledAt,ListingSnapshot:snapshot,EventType:"new",Status:"pending",NextAttemptAt:time.Now().UTC()}
 if err:=db.Create(&row).Error;err!=nil{t.Fatal(err)}
 if err:=worker.DispatchTelegram(context.Background(),1);err!=nil{t.Fatal(err)}
 if err:=db.First(&row,row.ID).Error;err!=nil{t.Fatal(err)}
 if row.Status!="pending"||row.Attempts!=1{t.Fatalf("after transient failure expected pending attempt=1, got status=%s attempts=%d",row.Status,row.Attempts)}
 if row.NextAttemptAt.Before(time.Now().UTC().Add(19*time.Second)){t.Fatalf("retry was scheduled too early: %s",row.NextAttemptAt)}
 if err:=db.Model(&models.TelegramDelivery{}).Where("id = ?",row.ID).Update("next_attempt_at",time.Now().UTC().Add(-time.Second)).Error;err!=nil{t.Fatal(err)}
 if err:=db.Model(&models.TelegramUserDeliveryState{}).Where("user_id = ?",user.ID).Update("next_allowed_at",time.Now().UTC().Add(-time.Second)).Error;err!=nil{t.Fatal(err)}
 if err:=worker.DispatchTelegram(context.Background(),1);err!=nil{t.Fatal(err)}
 if err:=db.First(&row,row.ID).Error;err!=nil{t.Fatal(err)}
 if row.Status!="sent"||row.SentAt==nil{t.Fatalf("successful retry was not marked sent: %+v",row)}
 if calls.Load()!=2{t.Fatalf("expected exactly two Telegram calls, got %d",calls.Load())}
}

func TestReconciliationUsesPublicationDateAndQueuesOnlyMatchingDay(t *testing.T){
 db:=testDB(t);user,search:=addActiveUser(t,db)
 now:=time.Now().UTC()
 var requests atomic.Int32
 server:=httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){
  if r.URL.Path!="/v1/items"{t.Errorf("unexpected endpoint %s",r.URL.Path)}
  if r.URL.Query().Get("limit")!="100"{t.Errorf("expected 100 rows per page, got %s",r.URL.Query().Get("limit"))}
  page:=requests.Add(1)
  w.Header().Set("Content-Type","application/json")
  if page==1{
   item:=map[string]any{"source":"avito","source_id":"new-1","group_id":"g-new","realty_type":"flat","deal_type":"sale","price":5200000,"locality":"Салават","address":"ул. Ленина, 1","rooms":1,"area_total":38.5,"build_year":2012,"seller_type":"собственник","published_at":now.Add(-10*time.Minute).Format(time.RFC3339),"photos":[]string{},"url":"https://example.invalid/new"}
   _=json.NewEncoder(w).Encode(map[string]any{"items":[]any{item},"next_cursor":"page-2"});return
  }
  item:=map[string]any{"source":"avito","source_id":"old-1","group_id":"g-old","realty_type":"flat","deal_type":"sale","price":4800000,"locality":"Салават","address":"ул. Ленина, 2","rooms":1,"area_total":37.0,"build_year":2010,"seller_type":"собственник","published_at":now.Add(-30*time.Hour).Format(time.RFC3339),"photos":[]string{},"url":"https://example.invalid/old"}
  _=json.NewEncoder(w).Encode(map[string]any{"items":[]any{item}})
 }))
 defer server.Close()
 worker:=New(db,server.URL,"")
 state:=models.SavedSearchFeedState{SavedSearchID:search.ID,FilterSnapshot:search.Filters,SinceAt:searchStart(search),NextPollAt:now}
 if err:=db.Create(&state).Error;err!=nil{t.Fatal(err)}
 matched,err:=worker.ReconcileSearch(context.Background(),metrapi.New("test-key",server.URL),search)
 if err!=nil{t.Fatal(err)}
 if matched!=1{t.Fatalf("expected only the recent published listing to match, got %d",matched)}
 var count int64
 if err:=db.Model(&models.TelegramDelivery{}).Where("user_id = ?",user.ID).Count(&count).Error;err!=nil{t.Fatal(err)}
 if count!=1{t.Fatalf("expected one queued notification, got %d",count)}
 if requests.Load()!=2{t.Fatalf("expected two pages, got %d",requests.Load())}
 var updated models.SavedSearchFeedState
 if err:=db.First(&updated,search.ID).Error;err!=nil{t.Fatal(err)}
 if updated.LastReconcileAt==nil||updated.LastReconcileCount!=1{t.Fatalf("reconciliation diagnostics not persisted: %+v",updated)}
}

func TestLiveFeedQueuesNewEventEvenWhenOriginalPublicationIsOld(t *testing.T) {
 db:=testDB(t);_,search:=addActiveUser(t,db)
 setIntegrationSecret(t,db,"metrapi_api_key","test-metrapi-key")
 state:=models.SavedSearchFeedState{SavedSearchID:search.ID,FilterSnapshot:search.Filters,SinceAt:searchStart(search),NextPollAt:time.Now().UTC().Add(-time.Second)}
 if err:=db.Create(&state).Error;err!=nil{t.Fatal(err)}
 published:=time.Now().UTC().Add(-60*24*time.Hour)
 eventAt:=time.Now().UTC()
 var gotSince string
 server:=httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){
  if r.URL.Path!="/v1/feed" {t.Errorf("unexpected path %s",r.URL.Path)}
  gotSince=r.URL.Query().Get("since")
  if r.URL.Query().Get("limit")!="5" {t.Errorf("feed limit must be 5")}
  if r.URL.Query().Get("cursor")!="" {t.Errorf("first request must use since, not cursor")}
  item:=map[string]any{
   "event":"new","event_at":eventAt.Format(time.RFC3339Nano),"source":"avito","source_id":"detected-today",
   "group_id":"detected-today-group","realty_type":"flat","deal_type":"sale","price":5300000,
   "locality":"Салават","address":"улица Ленина, 10","rooms":1,"area_total":38.0,"build_year":2008,
   "seller_type":"private","published_at":published.Format(time.RFC3339Nano),"photos":[]string{},
   "url":"https://example.invalid/listing/1",
  }
  w.Header().Set("Content-Type","application/json")
  _=json.NewEncoder(w).Encode(map[string]any{"items":[]any{item},"next_cursor":"feed-cursor-2"})
 }))
 defer server.Close()
 service:=New(db,server.URL,"https://example.invalid")
 if err:=service.PollNextFeed(context.Background());err!=nil{t.Fatal(err)}
 var updated models.SavedSearchFeedState
 if err:=db.First(&updated,search.ID).Error;err!=nil{t.Fatal(err)}
 if updated.Cursor!="feed-cursor-2" {t.Fatalf("cursor not committed after successful item processing: %q",updated.Cursor)}
 if gotSince=="" {t.Fatal("first feed request must include the saved search since date")}
 var queued models.TelegramDelivery
 if err:=db.Where("user_id = ? AND dedup_key = ? ",search.UserID,"group:detected-today-group").First(&queued).Error;err!=nil{t.Fatalf("recent feed event was not enqueued although published_at is old: %v",err)}
}
func TestExpiredFeedCursorResetsOnlyTheClaimedSearch(t *testing.T) {
 db:=testDB(t);service:=New(db,"","")
 leaseUntil:=time.Now().UTC().Add(time.Minute)
 first:=models.SavedSearchFeedState{SavedSearchID:101,FilterSnapshot:json.RawMessage(`{}`),SinceAt:time.Now().UTC().Add(-time.Hour),Cursor:"cursor-101",NextPollAt:time.Now().UTC(),LeaseOwner:service.OwnerID,LeaseUntil:&leaseUntil}
 second:=models.SavedSearchFeedState{SavedSearchID:202,FilterSnapshot:json.RawMessage(`{}`),SinceAt:time.Now().UTC().Add(-time.Hour),Cursor:"cursor-202",NextPollAt:time.Now().UTC()}
 if err:=db.Create(&first).Error;err!=nil{t.Fatal(err)}
 if err:=db.Create(&second).Error;err!=nil{t.Fatal(err)}
 service.releaseFeedError(first,&metrapi.Error{StatusCode:410,Message:"Metrapi cursor expired"})
 var gotFirst,gotSecond models.SavedSearchFeedState
 if err:=db.First(&gotFirst,101).Error;err!=nil{t.Fatal(err)}
 if err:=db.First(&gotSecond,202).Error;err!=nil{t.Fatal(err)}
 if gotFirst.Cursor!="" {t.Fatalf("expired cursor was not reset: %s",gotFirst.Cursor)}
 if gotSecond.Cursor!="cursor-202" {t.Fatalf("unrelated search cursor changed: %s",gotSecond.Cursor)}
}

func TestFilterMutationDuringPhotoUploadCancelsRemainingMessage(t *testing.T) {
 db:=testDB(t)
 user,search:=addActiveUser(t,db)
 setIntegrationSecret(t,db,"telegram_bot_token","fake-bot-token")
 var photoCalls atomic.Int32
 var messageCalls atomic.Int32
 server:=httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){
  w.Header().Set("Content-Type","application/json")
  switch {
  case strings.HasSuffix(r.URL.Path,"/sendMediaGroup"):
   photoCalls.Add(1)
   changed:=json.RawMessage(`{"city":"Ишимбай","property_type":"apartment","deal_type":"sale"}`)
   if err:=db.Model(&models.SavedSearch{}).Where("id = ?",search.ID).Update("filters",changed).Error;err!=nil{
    t.Errorf("change saved search during Telegram photo send: %v",err)
    http.Error(w,err.Error(),http.StatusInternalServerError);return
   }
   _=json.NewEncoder(w).Encode(map[string]any{"ok":true,"result":[]any{map[string]any{"message_id":41}}})
  case strings.HasSuffix(r.URL.Path,"/sendMessage"):
   messageCalls.Add(1)
   _=json.NewEncoder(w).Encode(map[string]any{"ok":true,"result":map[string]any{"message_id":42}})
  default:
   t.Errorf("unexpected Telegram method %s",r.URL.Path)
   http.Error(w,"unexpected method",http.StatusNotFound)
  }
 }))
 defer server.Close()

 service:=New(db,"","https://example.invalid")
 service.TelegramBaseURL=server.URL
 snapshot,_:=json.Marshal(map[string]any{
  "title":"Однокомнатная квартира",
  "price":5200000,
  "address":"Салават, улица Ленина",
  "area":38.0,
  "floor":3,
  "year_built":2012,
  "seller_type":"private_owner",
  "seller_label":"Собственник",
  "published_at":time.Now().UTC().Format(time.RFC3339),
  "photos":[]string{"https://images.example.invalid/photo.webp"},
  "original_url":"https://avito.example.invalid/item/42",
  "source":"avito",
  "property_id":42,
 })
 row:=models.TelegramDelivery{
  UserID:user.ID,
  DedupKey:"group:race-change",
  SavedSearchID:search.ID,
  SearchName:search.Name,
  FiltersSnapshot:cleanFilterJSON(search.Filters),
  NotificationsEnabledAt:*search.NotificationsEnabledAt,
  ListingSnapshot:snapshot,
  EventType:"new",
  Status:"pending",
  NextAttemptAt:time.Now().UTC(),
 }
 if err:=db.Create(&row).Error;err!=nil{t.Fatal(err)}
 if err:=service.DispatchTelegram(context.Background(),1);err!=nil{t.Fatal(err)}
 if photoCalls.Load()!=1{t.Fatalf("expected one successful photo upload, got %d",photoCalls.Load())}
 if messageCalls.Load()!=0{t.Fatalf("text/card was sent after filters changed during upload: %d",messageCalls.Load())}
 if err:=db.First(&row,row.ID).Error;err!=nil{t.Fatal(err)}
 if row.Status!="cancelled"{t.Fatalf("delivery must be cancelled after filter mutation, got %s",row.Status)}
 if !strings.Contains(row.LastError,"измен"){t.Fatalf("cancellation reason not saved: %q",row.LastError)}
}


func TestReconciliationLeasePreventsParallelWorkersAndExpires(t *testing.T){
 db:=testDB(t)
 _,search:=addActiveUser(t,db)
 state:=models.SavedSearchFeedState{
  SavedSearchID:search.ID,
  FilterSnapshot:cleanFilterJSON(search.Filters),
  SinceAt:searchStart(search),
  NextPollAt:time.Now().UTC(),
 }
 if err:=db.Create(&state).Error;err!=nil{t.Fatal(err)}
 first:=New(db,"","")
 second:=New(db,"","")
 claimed,err:=first.claimReconcileLease(search)
 if err!=nil||!claimed{t.Fatalf("first worker should acquire lease: claimed=%v err=%v",claimed,err)}
 claimed,err=second.claimReconcileLease(search)
 if err!=nil{t.Fatal(err)}
 if claimed{t.Fatal("second worker must not acquire an active reconciliation lease")}
 expired:=time.Now().UTC().Add(-time.Second)
 if err:=db.Model(&models.SavedSearchFeedState{}).Where("saved_search_id = ?",search.ID).Update("reconcile_lease_until",expired).Error;err!=nil{t.Fatal(err)}
 claimed,err=second.claimReconcileLease(search)
 if err!=nil||!claimed{t.Fatalf("another worker should recover an expired lease: claimed=%v err=%v",claimed,err)}
 second.releaseReconcileLease(search.ID)
}

func TestReconciliationUsesExactLowerBoundAndPreservesConcurrentFeedCursor(t *testing.T){
 db:=testDB(t)
 _,search:=addActiveUser(t,db)
 now:=time.Now().UTC()
 feedCursor:="cursor-written-by-live-reader"
 state:=models.SavedSearchFeedState{
  SavedSearchID:search.ID,
  FilterSnapshot:cleanFilterJSON(search.Filters),
  SinceAt:searchStart(search),
  Cursor:"old-feed-cursor",
  NextPollAt:now,
 }
 if err:=db.Create(&state).Error;err!=nil{t.Fatal(err)}
 var gotDateFrom,gotDateTo string
 server:=httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter,r *http.Request){
  if r.URL.Path!="/v1/items"{t.Errorf("unexpected path %s",r.URL.Path)}
  if r.URL.Query().Get("limit")!="100"{t.Errorf("expected 100 rows per page")}
  gotDateFrom=r.URL.Query().Get("date_from")
  gotDateTo=r.URL.Query().Get("date_to")
  // Simulate the independent feed reader committing its cursor while reconciliation runs.
  if err:=db.Model(&models.SavedSearchFeedState{}).Where("saved_search_id = ?",search.ID).Update("cursor",feedCursor).Error;err!=nil{
   t.Errorf("update live cursor: %v",err)
  }
  w.Header().Set("Content-Type","application/json")
  _=json.NewEncoder(w).Encode(map[string]any{"items":[]any{}})
 }))
 defer server.Close()
 service:=New(db,server.URL,"")
 if _,err:=service.ReconcileSearch(context.Background(),metrapi.New("test-key",server.URL),search);err!=nil{t.Fatal(err)}
 lower,err:=time.Parse(time.RFC3339,gotDateFrom)
 if err!=nil{t.Fatalf("date_from must be an RFC3339 timestamp: %q",gotDateFrom)}
 if !lower.Equal(enabledAt(search)){t.Fatalf("date_from must be the latest of 24h, creation and enabled dates: got %s want %s",lower,enabledAt(search))}
 upper,err:=time.Parse(time.RFC3339,gotDateTo)
 if err!=nil{t.Fatalf("date_to must be an RFC3339 timestamp: %q",gotDateTo)}
 if upper.Before(lower)||time.Since(upper)>10*time.Second{t.Fatalf("invalid reconciliation upper date: %s",upper)}
 var saved models.SavedSearchFeedState
 if err:=db.First(&saved,search.ID).Error;err!=nil{t.Fatal(err)}
 if saved.Cursor!=feedCursor{t.Fatalf("reconciliation overwrote the live feed cursor: got %q want %q",saved.Cursor,feedCursor)}
 if saved.LastReconcileAt==nil||saved.LastReconcileError!=""{t.Fatalf("reconciliation diagnostics were not saved: %+v",saved)}
}

func TestOldDeliveryIsInvalidAfterNotificationsAreDisabledAndEnabledAgain(t *testing.T){
 db:=testDB(t)
 user,search:=addActiveUser(t,db)
 w:=New(db,"","")
 row:=models.TelegramDelivery{
  UserID:user.ID,
  DedupKey:"group:notification-toggle",
  SavedSearchID:search.ID,
  SearchName:search.Name,
  FiltersSnapshot:cleanFilterJSON(search.Filters),
  NotificationsEnabledAt:*search.NotificationsEnabledAt,
  ListingSnapshot:json.RawMessage(`{"title":"Test","photos":[]}`),
  Status:"pending",
  NextAttemptAt:time.Now().UTC(),
  LeaseOwner:w.OwnerID,
 }
 if err:=db.Create(&row).Error;err!=nil{t.Fatal(err)}
 search.NotificationsEnabled=false
 search.NotificationsEnabledAt=nil
 if err:=db.Save(&search).Error;err!=nil{t.Fatal(err)}
 _,_,valid:=w.deliveryStillValid(row)
 if valid{t.Fatal("delivery must become invalid when notifications are disabled")}
 enabledAgain:=time.Now().UTC().Add(time.Second)
 search.NotificationsEnabled=true
 search.NotificationsEnabledAt=&enabledAgain
 if err:=db.Save(&search).Error;err!=nil{t.Fatal(err)}
 _,_,valid=w.deliveryStillValid(row)
 if valid{t.Fatal("delivery from the previous enable period must stay invalid after re-enabling")}
}

func TestRecordMetrapiFailurePreservesRequestSlot(t *testing.T) {
 db:=testDB(t)
 sentAt:=time.Now().UTC().Truncate(time.Second)
 if err:=db.Model(&models.RealtyWorkerState{}).Where("id = ?",1).Update("last_metrapi_request_at",sentAt).Error;err!=nil{t.Fatal(err)}
 service:=New(db,"","")
 before:=time.Now().UTC()
 providerErr:=&metrapi.Error{StatusCode:429,RetryAfter:7*time.Second,Message:"Metrapi rate limit (429)"}
 if err:=service.recordMetrapiFailure(providerErr);err!=nil{t.Fatal(err)}
 var got models.RealtyWorkerState
 if err:=db.First(&got,1).Error;err!=nil{t.Fatal(err)}
 if got.LastMetrapiRequestAt==nil||!got.LastMetrapiRequestAt.Equal(sentAt){
  t.Fatalf("saving cooldown overwrote the latest shared request slot: got %v want %v",got.LastMetrapiRequestAt,sentAt)
 }
 if got.CooldownUntil==nil||got.CooldownUntil.Before(before.Add(6*time.Second)){
  t.Fatalf("429 cooldown was not persisted for retry_after: %v",got.CooldownUntil)
 }
 if got.LastError!="Metrapi rate limit (429)"{t.Fatalf("provider error was not saved: %q",got.LastError)}
}


func TestAutoMigrateSeedsSharedWorkerState(t *testing.T) {
 db:=testDB(t)
 var rows int64
 if err:=db.Model(&models.RealtyWorkerState{}).Where("id = ?",1).Count(&rows).Error;err!=nil{t.Fatal(err)}
 if rows!=1{t.Fatalf("expected the shared rate-limit state row to be seeded before workers start, got %d",rows)}
}
