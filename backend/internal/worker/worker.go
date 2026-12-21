package worker

import (
 "context"
 "crypto/rand"
 "encoding/hex"
 "encoding/json"
 "errors"
 "fmt"
 "log"
 "math"
 "net/url"
 "os"
 "strconv"
 "strings"
 "time"

 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/catalog"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/metrapi"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/secretbox"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/telegram"
 "gorm.io/gorm"
 "gorm.io/gorm/clause"
)

const (
 MetrapiInterval = 2200*time.Millisecond
 DefaultMetrapiDailyRequestBudget = 500
 MaxMetrapiDailyRequestBudget = 100000
 FeedRetryDelay = 5*time.Minute
 FeedFullPageDelay = 20*time.Second
 FeedNormalPageDelay = 20*time.Second
 FeedLeaseDuration = 60*time.Second
 FeedSchedulerInterval = time.Second
 FeedLimit = 5
 ReconcileInterval = 6*time.Hour
 ReconcilePageLimit = 100
 ReconcileMaxPages = 4
 ReconcileLeaseDuration = 3*time.Minute
 TelegramRetryDelay = 20*time.Second
 TelegramUserDelay = 5*time.Second
 TelegramLeaseDuration = 60*time.Second
)
var cities=[]string{"Салават","Ишимбай","Стерлитамак"}

type Worker struct {
 DB *gorm.DB
 MetrapiBaseURL string
 TelegramBaseURL string
 PublicBaseURL string
 OwnerID string
 MetrapiDailyRequestBudget int
 lastTelegramPoll time.Time
}
type Credentials struct { MetrapiKey,TelegramToken,TelegramProxy,TelegramUsername string }
type ListingCard struct {
 PropertyID uint64 `json:"property_id"`
 Title string `json:"title"`
 Price int64 `json:"price"`
 Address string `json:"address"`
 Area float64 `json:"area"`
 Floor int `json:"floor"`
 YearBuilt int `json:"year_built"`
 SellerType string `json:"seller_type"`
 SellerLabel string `json:"seller_label"`
 PublishedAt *time.Time `json:"published_at"`
 Photos []string `json:"photos"`
 OriginalURL string `json:"original_url"`
 Source string `json:"source"`
 Rooms int `json:"rooms"`
}
func New(db *gorm.DB,baseURL,publicURL string)*Worker{
 ownerBytes:=make([]byte,12);_,_=rand.Read(ownerBytes)
 return &Worker{DB:db,MetrapiBaseURL:baseURL,TelegramBaseURL:"https://api.telegram.org",PublicBaseURL:strings.TrimRight(publicURL,"/"),OwnerID:hex.EncodeToString(ownerBytes),MetrapiDailyRequestBudget:configuredMetrapiDailyRequestBudget()}
}
func(w *Worker)Run(ctx context.Context){
 log.Printf("Cobalt Realty background services started (feed, Telegram delivery, reconciliation)")
 go w.RunFeedReader(ctx)
 go w.RunTelegramDispatcher(ctx)
 go w.RunReconciler(ctx)
 <-ctx.Done()
}
func(w *Worker)RunFeedReader(ctx context.Context){
 ticker:=time.NewTicker(FeedSchedulerInterval);defer ticker.Stop()
 for{select{case<-ctx.Done():return;case<-ticker.C:tickCtx,cancel:=context.WithTimeout(ctx,w.feedOperationTimeout());if err:=w.PollNextFeed(tickCtx);err!=nil&&!errors.Is(err,gorm.ErrRecordNotFound)&&!errors.Is(err,context.Canceled)&&!errors.Is(err,context.DeadlineExceeded){log.Printf("feed reader: %v",err)};cancel()}}
}
func(w *Worker)RunTelegramDispatcher(ctx context.Context){
 ticker:=time.NewTicker(time.Second);defer ticker.Stop()
 for{select{case<-ctx.Done():return;case<-ticker.C:tickCtx,cancel:=context.WithTimeout(ctx,60*time.Second);if err:=w.DispatchTelegram(tickCtx,20);err!=nil&&!errors.Is(err,context.Canceled){log.Printf("Telegram dispatcher: %v",err)};w.PollTelegramUpdates(tickCtx);cancel()}}
}
func(w *Worker)RunReconciler(ctx context.Context){
 for{passCtx,cancel:=context.WithTimeout(ctx,24*time.Hour);err:=w.ReconcileAll(passCtx);cancel();if err!=nil&&!errors.Is(err,context.Canceled)&&!errors.Is(err,context.DeadlineExceeded){log.Printf("reconciliation pass: %v",err)}
  timer:=time.NewTimer(ReconcileInterval);select{case<-ctx.Done():timer.Stop();return;case<-timer.C:}
 }
}
func(w *Worker)LoadCredentials()(Credentials,error){
 var result Credentials
 var settings []models.IntegrationSetting
 if err:=w.DB.Where("name IN ?",[]string{"metrapi_api_key","telegram_bot_token","telegram_proxy","telegram_bot_username"}).Find(&settings).Error;err!=nil{return result,err}
 var key []byte
 for _,setting:=range settings{
  if setting.Name=="telegram_bot_username"{result.TelegramUsername=setting.PublicValue;continue}
  if len(setting.Ciphertext)==0{continue}
  if key==nil{var err error;key,err=secretbox.KeyFromEnv();if err!=nil{return result,err}}
  plain,err:=secretbox.Decrypt(key,setting.Ciphertext);if err!=nil{return result,fmt.Errorf("decrypt %s setting: %w",setting.Name,err)}
  switch setting.Name{case "metrapi_api_key":result.MetrapiKey=string(plain);case "telegram_bot_token":result.TelegramToken=string(plain);case "telegram_proxy":result.TelegramProxy=string(plain)}
 }
 return result,nil
}
func(w *Worker)telegramBot()(Credentials,*telegram.Bot,error){
 creds,err:=w.LoadCredentials();if err!=nil{return creds,nil,err}
 if creds.TelegramToken==""{return creds,nil,nil}
 bot,err:=telegram.New(creds.TelegramToken,creds.TelegramProxy);if err==nil&&w.TelegramBaseURL!=""{bot.BaseURL=w.TelegramBaseURL};return creds,bot,err
}
func(w *Worker)metrapiClient()(Credentials,*metrapi.Client,error){
 creds,err:=w.LoadCredentials();if err!=nil{return creds,nil,err}
 if creds.MetrapiKey==""{return creds,nil,errors.New("Metrapi API key is not configured")}
 return creds,metrapi.New(creds.MetrapiKey,w.MetrapiBaseURL),nil
}
func configuredMetrapiDailyRequestBudget()int{
 raw:=strings.TrimSpace(os.Getenv("METRAPI_DAILY_REQUEST_BUDGET"))
 if raw==""{return DefaultMetrapiDailyRequestBudget}
 value,err:=strconv.Atoi(raw)
 if err!=nil||value<1||value>MaxMetrapiDailyRequestBudget{return DefaultMetrapiDailyRequestBudget}
 return value
}
func MetrapiPacingInterval(dailyBudget int)time.Duration{
 if dailyBudget<1||dailyBudget>MaxMetrapiDailyRequestBudget{dailyBudget=DefaultMetrapiDailyRequestBudget}
 interval:=(24*time.Hour)/time.Duration(dailyBudget)
 if interval<MetrapiInterval{return MetrapiInterval}
 return interval
}
func(w *Worker)metrapiPacingInterval()time.Duration{return MetrapiPacingInterval(w.MetrapiDailyRequestBudget)}
func(w *Worker)feedOperationTimeout()time.Duration{return 4*w.metrapiPacingInterval()+time.Minute}
func(w *Worker)feedLeaseDuration()time.Duration{
 duration:=4*w.metrapiPacingInterval()+time.Minute
 if duration<FeedLeaseDuration{return FeedLeaseDuration}
 return duration
}
func(w *Worker)workerState()(models.RealtyWorkerState,error){
 var state models.RealtyWorkerState
 err:=w.DB.FirstOrCreate(&state,models.RealtyWorkerState{ID:1}).Error
 return state,err
}
func(w *Worker)reserveRequestSlot(ctx context.Context)(time.Time,error){
 var slot time.Time
 err:=w.DB.Transaction(func(tx *gorm.DB)error{
  var state models.RealtyWorkerState
  if err:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).FirstOrCreate(&state,models.RealtyWorkerState{ID:1}).Error;err!=nil{return err}
  now:=time.Now().UTC();slot=now
  if state.LastMetrapiRequestAt!=nil{next:=state.LastMetrapiRequestAt.Add(w.metrapiPacingInterval());if next.After(slot){slot=next}}
  if state.CooldownUntil!=nil&&state.CooldownUntil.After(slot){slot=*state.CooldownUntil}else if state.CooldownUntil!=nil{state.CooldownUntil=nil}
  state.LastMetrapiRequestAt=&slot
  return tx.Save(&state).Error
 })
 if err!=nil{return time.Time{},err}
 delay:=time.Until(slot);if delay>0{timer:=time.NewTimer(delay);defer timer.Stop();select{case<-ctx.Done():return slot,ctx.Err();case<-timer.C:}}
 return slot,nil
}
func(w *Worker)recordMetrapiFailure(providerErr *metrapi.Error)error{
 if providerErr==nil{return nil}
 return w.DB.Transaction(func(tx *gorm.DB)error{
  var state models.RealtyWorkerState
  if err:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).FirstOrCreate(&state,models.RealtyWorkerState{ID:1}).Error;err!=nil{return err}
  if providerErr.RetryAfter>0{
   until:=time.Now().UTC().Add(providerErr.RetryAfter)
   if state.CooldownUntil==nil||until.After(*state.CooldownUntil){state.CooldownUntil=&until}
  }
  state.LastError=truncate(providerErr.Error(),500)
  return tx.Save(&state).Error
 })
}
func(w *Worker)request(ctx context.Context,client *metrapi.Client,path string,params url.Values)(map[string]any,error){
 if _,err:=w.reserveRequestSlot(ctx);err!=nil{return nil,err}
 response,err:=client.Get(ctx,path,params)
 if err==nil{return response,nil}
 var providerErr *metrapi.Error
 if errors.As(err,&providerErr){_=w.recordMetrapiFailure(providerErr)}
 return nil,err
}
func laterOf(values ...time.Time)time.Time{var result time.Time;for _,v:=range values{if v.After(result){result=v}};return result}
func normalizeJSON(raw json.RawMessage)string{var v any;if json.Unmarshal(raw,&v)!=nil{return ""};b,_:=json.Marshal(v);return string(b)}
func sameJSON(a,b json.RawMessage)bool{return normalizeJSON(a)==normalizeJSON(b)&&normalizeJSON(a)!=""}
func sameDatabaseTime(a,b time.Time)bool{delta:=a.UTC().Sub(b.UTC());if delta<0{delta=-delta};return delta<time.Millisecond}
func enabledAt(search models.SavedSearch)time.Time{if search.NotificationsEnabledAt!=nil{return search.NotificationsEnabledAt.UTC()};return search.CreatedAt.UTC()}
func searchStart(search models.SavedSearch)time.Time{return laterOf(search.CreatedAt.UTC(),enabledAt(search))}
func eligibleSearchQuery(db *gorm.DB)*gorm.DB{
 now:=time.Now().UTC()
 return db.Model(&models.SavedSearch{}).
  Joins("JOIN users ON users.id = saved_searches.user_id").
  Joins("JOIN subscriptions ON subscriptions.user_id = saved_searches.user_id").
  Joins("JOIN telegram_links ON telegram_links.user_id = saved_searches.user_id").
  Where("saved_searches.notifications_enabled = ?",true).
  Where("users.is_active = ?",true).
  Where("subscriptions.status = ?","active").
  Where("(subscriptions.expires_at IS NULL OR subscriptions.expires_at > ?)",now).
  Where("telegram_links.enabled = ? AND telegram_links.notifications_enabled = ?",true,true)
}
func searchEligible(db *gorm.DB,search models.SavedSearch)bool{
 var count int64
 if db.Model(&models.User{}).Where("id = ? AND is_active = ?",search.UserID,true).Count(&count).Error!=nil||count==0{return false}
 if db.Model(&models.Subscription{}).Where("user_id = ? AND status = ? AND (expires_at IS NULL OR expires_at > ?)",search.UserID,"active",time.Now().UTC()).Count(&count).Error!=nil||count==0{return false}
 if db.Model(&models.TelegramLink{}).Where("user_id = ? AND enabled = ? AND notifications_enabled = ?",search.UserID,true,true).Count(&count).Error!=nil||count==0{return false}
 return search.NotificationsEnabled&&search.NotificationsEnabledAt!=nil
}
func(w *Worker)syncFeedStates()error{
 var searches []models.SavedSearch
 if err:=eligibleSearchQuery(w.DB).Find(&searches).Error;err!=nil{return err}
 for _,search:=range searches{
  filters:=metrapi.CleanFilters(decodeMap(search.Filters))
  if !hasGeography(filters)||catalog.IsNationwideFilters(filters){continue}
  city:=metrapi.String(filters["city"]);if city==""{city=metrapi.String(filters["locality"])}
  if city!=""&&catalog.CanonicalCity(city)==""{continue}
  raw,err:=json.Marshal(filters);if err!=nil{return err}
  start:=searchStart(search)
  var state models.SavedSearchFeedState
  qerr:=w.DB.First(&state,search.ID).Error
  if errors.Is(qerr,gorm.ErrRecordNotFound){
   state=models.SavedSearchFeedState{SavedSearchID:search.ID,FilterSnapshot:raw,SinceAt:start,NextPollAt:time.Now().UTC()}
   if err:=w.DB.Create(&state).Error;err!=nil{return err}
  }else if qerr!=nil{return qerr
  }else if !sameJSON(state.FilterSnapshot,raw)||!sameDatabaseTime(state.SinceAt,start){
   state.FilterSnapshot=raw;state.SinceAt=start;state.Cursor="";state.NextPollAt=time.Now().UTC();state.LastError="";state.LeaseOwner="";state.LeaseUntil=nil
   if err:=w.DB.Save(&state).Error;err!=nil{return err}
  }
 }
 return nil
}
func cleanFilterJSON(raw json.RawMessage)json.RawMessage{b,_:=json.Marshal(metrapi.CleanFilters(decodeMap(raw)));return b}
func hasGeography(f map[string]any)bool{return strings.TrimSpace(metrapi.String(f["city"]))!=""||strings.TrimSpace(metrapi.String(f["locality"]))!=""||strings.TrimSpace(metrapi.String(f["region"]))!=""}
func decodeMap(raw json.RawMessage)map[string]any{var m map[string]any;_=json.Unmarshal(raw,&m);if m==nil{m=map[string]any{}};return m}
func(w *Worker)claimFeedState()(models.SavedSearchFeedState,error){
 var picked models.SavedSearchFeedState
 now:=time.Now().UTC()
 err:=w.DB.Transaction(func(tx *gorm.DB)error{
  q:=tx.Table("saved_search_feed_states AS fs").Select("fs.*").
   Joins("JOIN saved_searches ss ON ss.id = fs.saved_search_id").
   Joins("JOIN users u ON u.id = ss.user_id").
   Joins("JOIN subscriptions sub ON sub.user_id = ss.user_id").
   Joins("JOIN telegram_links tl ON tl.user_id = ss.user_id").
   Where("ss.notifications_enabled = ? AND u.is_active = ? AND sub.status = ? AND (sub.expires_at IS NULL OR sub.expires_at > ?)",true,true,"active",now).
   Where("tl.enabled = ? AND tl.notifications_enabled = ?",true,true).
   Where("fs.next_poll_at <= ? AND (fs.lease_until IS NULL OR fs.lease_until < ?)",now,now).
   Order("fs.next_poll_at ASC")
  if err:=q.Clauses(clause.Locking{Strength:"UPDATE",Options:"SKIP LOCKED"}).First(&picked).Error;err!=nil{return err}
  lease:=now.Add(w.feedLeaseDuration());picked.LeaseOwner=w.OwnerID;picked.LeaseUntil=&lease
  return tx.Save(&picked).Error
 })
 return picked,err
}
func(w *Worker)releaseFeedError(state models.SavedSearchFeedState,err error){
 now:=time.Now().UTC()
 delay:=FeedRetryDelay
 var apiErr *metrapi.Error
 cursorExpired:=false
 if errors.As(err,&apiErr){
  if apiErr.RetryAfter>delay{delay=apiErr.RetryAfter}
  if apiErr.StatusCode==410{cursorExpired=true}
 }
 updates:=map[string]any{
  "last_error":truncate(err.Error(),500),
  "next_poll_at":now.Add(delay),
  "lease_owner":"",
  "lease_until":nil,
 }
 if cursorExpired{
  updates["cursor"]=""
  updates["last_error"]="Metrapi cursor expired (410); only this saved search will restart from its since date"
 }
 // A worker that lost its lease must not modify a newer worker's state.
 _=w.DB.Model(&models.SavedSearchFeedState{}).
  Where("saved_search_id = ? AND lease_owner = ?",state.SavedSearchID,w.OwnerID).
  Updates(updates).Error
}

func(w *Worker)commitFeedPage(state models.SavedSearchFeedState,search models.SavedSearch,nextCursor string,pageSize,processed int,latestEvent *time.Time)(bool,error){
 changed:=false
 now:=time.Now().UTC()
 err:=w.DB.Transaction(func(tx *gorm.DB)error{
  var current models.SavedSearchFeedState
  if err:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).First(&current,state.SavedSearchID).Error;err!=nil{return err}
  if current.LeaseOwner!=w.OwnerID||current.LeaseUntil==nil||!current.LeaseUntil.After(now){
   return errors.New("feed lease was lost before cursor commit")
  }
  var fresh models.SavedSearch
  searchErr:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).First(&fresh,search.ID).Error
  if errors.Is(searchErr,gorm.ErrRecordNotFound){
   current.LeaseOwner=""
   current.LeaseUntil=nil
   current.NextPollAt=now.Add(24*time.Hour)
   current.LastError="saved search was deleted during feed read"
   changed=true
   return tx.Save(&current).Error
  }
  if searchErr!=nil{return searchErr}
  valid:=fresh.NotificationsEnabled&&fresh.NotificationsEnabledAt!=nil&&
   searchEligible(tx,fresh)&&
   sameDatabaseTime(*fresh.NotificationsEnabledAt,*search.NotificationsEnabledAt)&&
   sameJSON(cleanFilterJSON(fresh.Filters),cleanFilterJSON(search.Filters))&&
   sameJSON(cleanFilterJSON(fresh.Filters),current.FilterSnapshot)&&
   sameDatabaseTime(searchStart(fresh),current.SinceAt)
  if !valid{
   current.Cursor=""
   current.FilterSnapshot=cleanFilterJSON(fresh.Filters)
   current.SinceAt=searchStart(fresh)
   current.NextPollAt=now
   current.LastError="saved search filters, notification date or delivery eligibility changed during feed read"
   current.LeaseOwner=""
   current.LeaseUntil=nil
   changed=true
   return tx.Save(&current).Error
  }
  current.Cursor=nextCursor
  current.NextPollAt=now.Add(FeedNormalPageDelay)
  if pageSize==FeedLimit{current.NextPollAt=now.Add(FeedFullPageDelay)}
  current.LastSuccessfulPollAt=&now
  current.LastEventAt=latestEvent
  current.LastEventCount=processed
  current.LastError=""
  current.LeaseOwner=""
  current.LeaseUntil=nil
  return tx.Save(&current).Error
 })
 return changed,err
}

func(w *Worker)PollNextFeed(ctx context.Context)error{
 if err:=w.syncFeedStates();err!=nil{return err}
 state,err:=w.claimFeedState()
 if err!=nil{return err}
 var search models.SavedSearch
 if err:=w.DB.First(&search,state.SavedSearchID).Error;err!=nil{
  _=w.DB.Model(&models.SavedSearchFeedState{}).
   Where("saved_search_id = ? AND lease_owner = ?",state.SavedSearchID,w.OwnerID).
   Updates(map[string]any{"lease_owner":"","lease_until":nil,"next_poll_at":time.Now().UTC().Add(FeedRetryDelay)}).Error
  return nil
 }
 savedFilters:=metrapi.CleanFilters(decodeMap(search.Filters))
 if !hasGeography(savedFilters)||catalog.IsNationwideFilters(savedFilters){
  _=w.DB.Model(&models.SavedSearchFeedState{}).
   Where("saved_search_id = ? AND lease_owner = ?",state.SavedSearchID,w.OwnerID).
   Updates(map[string]any{
    "lease_owner":"","lease_until":nil,"next_poll_at":time.Now().UTC().Add(24*time.Hour),
    "last_error":"Telegram monitoring requires a specific city or region; nationwide searches are disabled",
   }).Error
  return nil
 }
 if !searchEligible(w.DB,search)||!sameJSON(state.FilterSnapshot,cleanFilterJSON(search.Filters)){
  _=w.DB.Model(&models.SavedSearchFeedState{}).
   Where("saved_search_id = ? AND lease_owner = ?",state.SavedSearchID,w.OwnerID).
   Updates(map[string]any{"lease_owner":"","lease_until":nil,"next_poll_at":time.Now().UTC().Add(FeedRetryDelay),"last_error":"search settings or eligibility changed"}).Error
  return nil
 }
 _,client,err:=w.metrapiClient()
 if err!=nil{w.releaseFeedError(state,err);return err}
 filters:=metrapi.TranslateFilters(decodeMap(search.Filters))
 params:=metrapi.Query(filters,state.Cursor,FeedLimit)
 if state.Cursor==""{params.Set("since",state.SinceAt.UTC().Format(time.RFC3339Nano))}
 response,err:=w.request(ctx,client,"/v1/feed",params)
 if err!=nil{w.releaseFeedError(state,err);return err}
 items:=metrapi.Items(response)
 latestEvent:=state.LastEventAt
 processed:=0
 for _,item:=range items{
  if metrapi.String(item["event"])!="new"||!catalog.SupportedItem(item)||!catalog.MatchSavedSearch(search.Filters,item){continue}
  city:=catalog.CanonicalCity(metrapi.String(item["locality"]))
  if city==""{city=catalog.CanonicalCity(metrapi.String(item["city_name"]))}
  if city==""{continue}
  if _,err:=w.persistItem(item);err!=nil{w.releaseFeedError(state,err);return err}
  if err:=w.enqueueDelivery(search,item,"new");err!=nil{w.releaseFeedError(state,err);return err}
  processed++
  if eventAt:=parseItemDate(item,"event_at");eventAt!=nil&&(latestEvent==nil||eventAt.After(*latestEvent)){latestEvent=eventAt}
 }
 // Commit the cursor only while this worker still owns the lease and the current
 // search, notification timestamp, subscription, Telegram link and filters are unchanged.
 changed,err:=w.commitFeedPage(state,search,metrapi.Cursor(response),len(items),processed,latestEvent)
 if err!=nil{return err}
 if changed{return nil}
 return nil
}

func(w *Worker)persistItem(item map[string]any)(ListingCard,error){
 source:=strings.ToLower(metrapi.String(item["source"]));sourceID:=metrapi.String(item["source_id"])
 typeMap:=map[string]string{"flat":"apartment","house":"house","land":"land","commercial":"commercial"}
 realtyType:=metrapi.String(item["realty_type"]);propertyType:=typeMap[realtyType];deal:=metrapi.String(item["deal_type"])
 city:=catalog.CanonicalCity(metrapi.String(item["locality"]));if city==""{city=catalog.CanonicalCity(metrapi.String(item["city_name"]))}
 price,priceOK:=metrapi.Float(item["price"])
 if source==""||sourceID==""||propertyType==""||(deal!="sale"&&deal!="rent")||!catalog.SupportedItem(item)||city==""||!priceOK||price<=0{return ListingCard{},errors.New("Metrapi item does not meet the normalized listing schema")}
 seller:=catalog.NormalizeSeller(item);now:=time.Now().UTC();published:=catalog.PublishedAt(item)
 rooms,roomsOK:=metrapi.Int(item["rooms"]);year,yearOK:=metrapi.Int(item["build_year"]);floor,floorOK:=metrapi.Int(item["floor"]);floors,floorsOK:=metrapi.Int(item["floors_total"])
 area,areaOK:=metrapi.Float(item["area_total"]);lat,latOK:=metrapi.Float(item["lat"]);lon,lonOK:=metrapi.Float(item["lon"])
 region:=metrapi.String(item["region"]);district:=metrapi.String(item["district"]);address:=metrapi.String(item["address"]);title:=metrapi.String(item["title"]);if title==""{title=propertyType+" в "+city}
 original:=metrapi.String(item["url"]);if !strings.HasPrefix(original,"https://")&&!strings.HasPrefix(original,"http://"){original=""}
 photos:=metrapiPhotoURLs(item["photos"]);photosJSON,_:=json.Marshal(photos);metadata,_:=json.Marshal(safeMetadata(item))
 key:=canonicalKey(item,source,sourceID,propertyType,city);status:="active";if metrapi.String(item["delisted_at"])!=""{status="withdrawn"}
 var card ListingCard
 err:=w.DB.Transaction(func(tx *gorm.DB)error{
  var listing models.SourceListing
  found:=tx.Where("source = ? AND source_listing_id = ?",source,sourceID).First(&listing).Error==nil
  var object models.PropertyObject
  if found{if err:=tx.First(&object,listing.PropertyObjectID).Error;err!=nil{return err}}else{
   object=models.PropertyObject{CanonicalKey:key,City:city,Region:region,District:district,Address:address,PropertyType:propertyType,DealType:deal}
   if roomsOK{object.Rooms=&rooms};if yearOK{object.YearBuilt=&year};if areaOK{object.Area=&area};if floorOK{object.Floor=&floor};if floorsOK{object.FloorsTotal=&floors};if latOK&&lonOK{object.Latitude=&lat;object.Longitude=&lon}
   if err:=tx.Where("canonical_key = ?",key).FirstOrCreate(&object).Error;err!=nil{return err}
  }
  oldPrice:=listing.Price
  if !found{listing=models.SourceListing{PropertyObjectID:object.ID,Source:source,SourceListingID:sourceID,FirstSeenAt:now}}
  listing.OriginalURL=original;listing.Title=title;listing.Description=metrapi.String(item["description"]);listing.Price=int64(math.Round(price));listing.Currency="RUB";listing.SellerType=seller;listing.SellerLabel=sellerLabel(item);listing.Status=status;listing.PhotosJSON=photosJSON;listing.MetadataJSON=metadata;listing.EventSequence=metrapi.String(item["event_seq"]);listing.GroupID=metrapi.String(item["group_id"]);listing.PublishedAt=published;listing.LastSeenAt=now
  if status=="withdrawn"{listing.RemovedAt=parseItemDate(item,"delisted_at")}
  if err:=tx.Save(&listing).Error;err!=nil{return err}
  if !found||oldPrice!=listing.Price{
   observed:=now;if eventAt:=parseItemDate(item,"event_at");eventAt!=nil{observed=*eventAt}else if published!=nil{observed=*published}
   point:=models.ListingPriceHistory{SourceListingID:listing.ID,Price:listing.Price,ObservedAt:observed}
   _=tx.Clauses(clause.OnConflict{DoNothing:true}).Create(&point).Error
  }
  card=ListingCard{PropertyID:object.ID,Title:title,Price:listing.Price,Address:address,Source:source,SellerType:seller,SellerLabel:listing.SellerLabel,Photos:photos,OriginalURL:original,PublishedAt:published}
  if areaOK{card.Area=area};if floorOK{card.Floor=floor};if yearOK{card.YearBuilt=year};if roomsOK{card.Rooms=rooms}
  return nil
 })
 return card,err
}
func canonicalKey(item map[string]any,source,id,propertyType,city string)string{
 norm:=func(v string)string{return strings.ToLower(strings.Join(strings.Fields(strings.TrimSpace(v))," "))}
 street:=norm(metrapi.String(item["street"]));house:=norm(metrapi.String(item["house_number"]));unit:=norm(metrapi.String(item["unit_number"]))
 if propertyType=="land"{cad:=norm(metrapi.String(item["cadastral_number"]));if cad!=""{return "land|"+norm(city)+"|"+cad}}
 if street!=""&&house!=""{if propertyType=="house"{return "house|"+norm(city)+"|"+street+"|"+house};if (propertyType=="apartment"||propertyType=="commercial")&&unit!=""{return propertyType+"|"+norm(city)+"|"+street+"|"+house+"|"+unit}}
 return "source|"+source+"|"+id
}
func metrapiPhotoURLs(value any)[]string{photos:=[]string{};switch raw:=value.(type){case []string:photos=raw;case []any:for _,x:=range raw{if s,ok:=x.(string);ok{photos=append(photos,s)}}};valid:=[]string{};for _,p:=range photos{if strings.HasPrefix(p,"https://")||strings.HasPrefix(p,"http://"){valid=append(valid,p)};if len(valid)>=10{break}};return valid}
func safeMetadata(item map[string]any)map[string]any{allow:=[]string{"realty_type","deal_type","locality","city_name","region","district","area_total","rooms","floor","floors_total","build_year","lat","lon","price_unit","price_period","land_status","commercial_types","rent_period","seller_type_name","seller_type_title","event_at","published_at","group_id"};out:=map[string]any{};for _,k:=range allow{if v,ok:=item[k];ok{out[k]=v}};return out}
func sellerLabel(item map[string]any)string{for _,k:=range []string{"seller_type_name","seller_type_title","seller_category","seller_role","seller_type"}{if value:=metrapi.String(item[k]);value!=""{return truncate(value,160)}};return ""}
func parseItemDate(item map[string]any,key string)*time.Time{v:=metrapi.String(item[key]);if v==""{return nil};for _,layout:=range []string{time.RFC3339Nano,"2006-01-02 15:04:05","2006-01-02"}{if at,e:=time.Parse(layout,v);e==nil{utc:=at.UTC();return &utc}};return nil}
func truncate(value string,max int)string{r:=[]rune(value);if len(r)<=max{return value};return string(r[:max])}
func(w *Worker)enqueueDelivery(search models.SavedSearch,item map[string]any,event string)error{
 dedup:=catalog.DedupKey(item);if dedup==""{return nil}
 current:=time.Now().UTC()
 var propertyID uint64
 var sourceListing models.SourceListing
 if err:=w.DB.Where("source = ? AND source_listing_id = ?",strings.ToLower(metrapi.String(item["source"])),metrapi.String(item["source_id"])).First(&sourceListing).Error;err==nil{
  propertyID=sourceListing.PropertyObjectID
 }
 // One delivery per user and duplicate group/source ID, even when multiple searches match.
 snapshot:=map[string]any{
  "property_id":propertyID,
  "title":metrapi.String(item["title"]),"price":item["price"],"address":metrapi.String(item["address"]),
  "area":item["area_total"],"floor":item["floor"],"year_built":item["build_year"],
  "seller_type":catalog.NormalizeSeller(item),"seller_label":sellerLabel(item),
  "published_at":item["published_at"],"photos":metrapiPhotoURLs(item["photos"]),
  "original_url":item["url"],"source":item["source"],"rooms":item["rooms"],
  "group_id":item["group_id"],"source_id":item["source_id"],"realty_type":item["realty_type"],
 }
 raw,err:=json.Marshal(snapshot);if err!=nil{return err}
 enabled:=enabledAt(search)
 filterSnapshot:=cleanFilterJSON(search.Filters)
 row:=models.TelegramDelivery{UserID:search.UserID,DedupKey:dedup,SavedSearchID:search.ID,SearchName:search.Name,FiltersSnapshot:filterSnapshot,NotificationsEnabledAt:enabled,ListingSnapshot:raw,EventType:event,Status:"pending",NextAttemptAt:current}
 return w.DB.Clauses(clause.OnConflict{Columns:[]clause.Column{{Name:"user_id"},{Name:"dedup_key"}},DoNothing:true}).Create(&row).Error
}
