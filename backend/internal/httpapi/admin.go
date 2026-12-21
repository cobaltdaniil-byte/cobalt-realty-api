package httpapi

import (
 "context"
 "errors"
 "encoding/json"
  "net/http"
 "net/url"
 "strconv"
 "strings"
 "time"

 "github.com/gin-gonic/gin"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/metrapi"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/secretbox"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/telegram"
 "gorm.io/gorm"
 "gorm.io/gorm/clause"
)

func(s *Server)requireAdmin()gin.HandlerFunc{return func(c *gin.Context){u:=currentUser(c);if !u.IsAdmin{c.AbortWithStatusJSON(http.StatusForbidden,gin.H{"error":"Недостаточно прав."});return};c.Next()}}
func(s *Server)adminIntegrations(c *gin.Context){
 names:=[]string{"metrapi_api_key","telegram_bot_token","telegram_proxy","telegram_bot_username","smtp_host","smtp_port","smtp_username","smtp_password","smtp_from"}
 var rows []models.IntegrationSetting;if err:=s.db.Where("name IN ?",names).Find(&rows).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось загрузить интеграции."});return}
 result:=map[string]any{};for _,name:=range names{result[name]=gin.H{"configured":false}}
 for _,row:=range rows{configured:=row.PublicValue!="";if row.Name!="telegram_bot_username"{configured=len(row.Ciphertext)>0};result[row.Name]=gin.H{"configured":configured,"updated_at":row.UpdatedAt};if row.Name=="telegram_bot_username"{result[row.Name]=gin.H{"configured":configured,"username":row.PublicValue,"updated_at":row.UpdatedAt}}}
 c.JSON(200,gin.H{"integrations":result})
}
func(s *Server)updateAdminIntegrations(c *gin.Context){
 var body map[string]json.RawMessage;if c.ShouldBindJSON(&body)!=nil{c.JSON(400,gin.H{"error":"Некорректные настройки интеграций."});return}
 key,err:=secretbox.KeyFromEnv();if err!=nil{c.JSON(503,gin.H{"error":"На сервере не настроен ключ шифрования интеграций."});return}
 allowed:=map[string]string{"metrapi_api_key":"secret","telegram_bot_token":"secret","telegram_proxy":"secret","telegram_bot_username":"public","smtp_host":"secret","smtp_port":"secret","smtp_username":"secret","smtp_password":"secret","smtp_from":"secret"}
 for name,raw:=range body{
  kind,ok:=allowed[name];if !ok{continue}
  var value string;if err:=json.Unmarshal(raw,&value);err!=nil{c.JSON(400,gin.H{"error":"Значение настройки должно быть строкой."});return}
  var row models.IntegrationSetting
  _=s.db.Where("name = ?",name).First(&row).Error
  row.Name=name;row.UpdatedAt=time.Now().UTC()
  if kind=="public"{row.PublicValue=strings.TrimSpace(strings.TrimPrefix(value,"@"));row.Ciphertext=nil
  }else if strings.TrimSpace(value)==""{row.Ciphertext=nil
  }else{encrypted,err:=secretbox.Encrypt(key,[]byte(strings.TrimSpace(value)));if err!=nil{c.JSON(500,gin.H{"error":"Не удалось зашифровать секрет."});return};row.Ciphertext=encrypted}
  if err:=s.db.Save(&row).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось сохранить настройку интеграции."});return}
 }
 c.JSON(200,gin.H{"ok":true,"message":"Настройки сохранены. Секреты не возвращаются браузеру."})
}
func(s *Server)readAdminSecret(name string)(string,error){
 var row models.IntegrationSetting;if err:=s.db.Where("name = ?",name).First(&row).Error;err!=nil{return "",err}
 key,err:=secretbox.KeyFromEnv();if err!=nil{return "",err}
 value,err:=secretbox.Decrypt(key,row.Ciphertext);if err!=nil{return "",err};return string(value),nil
}
func(s *Server)adminDiagnosticsTelegram(c *gin.Context){
 token,err:=s.readAdminSecret("telegram_bot_token");if err!=nil||token==""{c.JSON(503,gin.H{"ok":false,"error":"Telegram Bot Token не настроен."});return}
 proxyURL:="";if value,e:=s.readAdminSecret("telegram_proxy");e==nil{proxyURL=value}
 bot,err:=telegram.New(token,proxyURL);if err!=nil{c.JSON(400,gin.H{"ok":false,"error":err.Error()});return}
 ctx,cancel:=context.WithTimeout(c.Request.Context(),30*time.Second);defer cancel()
 me,err:=bot.GetMe(ctx);if err!=nil{c.JSON(502,gin.H{"ok":false,"error":err.Error()});return}
 c.JSON(200,gin.H{"ok":true,"username":me["username"],"first_name":me["first_name"],"id":me["id"]})
}
func(s *Server)reserveDiagnosticMetrapiSlot(ctx context.Context)error{
 var slot time.Time
 err:=s.db.Transaction(func(tx *gorm.DB)error{
  var state models.RealtyWorkerState
  if err:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).FirstOrCreate(&state,models.RealtyWorkerState{ID:1}).Error;err!=nil{return err}
  now:=time.Now().UTC();slot=now;if state.LastMetrapiRequestAt!=nil&&state.LastMetrapiRequestAt.Add(2200*time.Millisecond).After(slot){slot=state.LastMetrapiRequestAt.Add(2200*time.Millisecond)}
  if state.CooldownUntil!=nil&&state.CooldownUntil.After(slot){slot=*state.CooldownUntil}
  state.LastMetrapiRequestAt=&slot;return tx.Save(&state).Error
 });if err!=nil{return err}
 if wait:=time.Until(slot);wait>0{timer:=time.NewTimer(wait);defer timer.Stop();select{case<-ctx.Done():return ctx.Err();case<-timer.C:}}
 return nil
}
func(s *Server)adminDiagnosticsMetrapi(c *gin.Context){
 key,err:=s.readAdminSecret("metrapi_api_key");if err!=nil||key==""{c.JSON(503,gin.H{"ok":false,"error":"Metrapi API key не настроен."});return}
 ctx,cancel:=context.WithTimeout(c.Request.Context(),90*time.Second);defer cancel()
 if err:=s.reserveDiagnosticMetrapiSlot(ctx);err!=nil{c.JSON(429,gin.H{"ok":false,"error":"Запрос ожидает общего интервала Metrapi."});return}
 client:=metrapi.New(key,"")
 response,err:=client.Get(ctx,"/v1/feed",urlValues5())
 if err!=nil{
  var providerErr *metrapi.Error
  if errors.As(err,&providerErr){
   state,_:=s.workerStateForDiagnostics()
   if providerErr.RetryAfter>0{until:=time.Now().UTC().Add(providerErr.RetryAfter);state.CooldownUntil=&until}
   state.LastError=providerErr.Error()
   _=s.db.Save(&state).Error
  }
  c.JSON(502,gin.H{"ok":false,"error":err.Error()});return
 }
 items:=metrapi.Items(response);var last string
 for _,item:=range items{for _,field:=range []string{"event_at","published_at","created_at"}{if value:=metrapi.String(item[field]);value!=""{if last==""||value>last{last=value};break}}}
 c.JSON(200,gin.H{"ok":true,"event_count":len(items),"last_event_at":last,"has_next_cursor":metrapi.Cursor(response)!=""})
}
func urlValues5()url.Values{return url.Values{"limit":[]string{"5"}}}
func(s *Server)adminNotificationSearches(c *gin.Context){
 var searches []models.SavedSearch
 if err:=s.db.Order("created_at DESC").Limit(500).Find(&searches).Error;err!=nil{
  c.JSON(500,gin.H{"error":"Не удалось получить список поисков."})
  return
 }
 type item struct{
  ID uint64 `json:"id"`
  UserID uint64 `json:"user_id"`
  Name string `json:"name"`
  Filters any `json:"filters"`
  Enabled bool `json:"notifications_enabled"`
  EnabledAt *time.Time `json:"notifications_enabled_at"`
  SinceAt *time.Time `json:"since_at"`
  Cursor string `json:"cursor"`
  NextPollAt *time.Time `json:"next_poll_at"`
  LastSuccessfulPollAt *time.Time `json:"last_successful_poll_at"`
  FeedLeaseUntil *time.Time `json:"feed_lease_until"`
  ReconcileLeaseUntil *time.Time `json:"reconcile_lease_until"`
  LastError string `json:"last_error"`
  LastReconcileAt *time.Time `json:"last_reconcile_at"`
  LastReconcileCount int `json:"last_reconcile_count"`
  LastReconcileError string `json:"last_reconcile_error"`
  LastEventAt *time.Time `json:"last_event_at"`
  LastEventCount int `json:"last_event_count"`
 }
 items:=make([]item,0,len(searches))
 for _,search:=range searches{
  row:=item{ID:search.ID,UserID:search.UserID,Name:search.Name,Filters:decodeRawJSON(search.Filters),Enabled:search.NotificationsEnabled,EnabledAt:search.NotificationsEnabledAt}
  var state models.SavedSearchFeedState
  if s.db.First(&state,search.ID).Error==nil{
   row.SinceAt=&state.SinceAt
   row.Cursor=state.Cursor
   row.NextPollAt=&state.NextPollAt
   row.LastSuccessfulPollAt=state.LastSuccessfulPollAt
   row.FeedLeaseUntil=state.LeaseUntil
   row.ReconcileLeaseUntil=state.ReconcileLeaseUntil
   row.LastError=state.LastError
   row.LastReconcileAt=state.LastReconcileAt
   row.LastReconcileCount=state.LastReconcileCount
   row.LastReconcileError=state.LastReconcileError
   row.LastEventAt=state.LastEventAt
   row.LastEventCount=state.LastEventCount
  }
  items=append(items,row)
 }
 c.JSON(200,gin.H{"items":items})
}

func(s *Server)adminUserNotificationQueue(c *gin.Context){
 userID,err:=strconv.ParseUint(c.Param("id"),10,64)
 if err!=nil{c.JSON(400,gin.H{"error":"Некорректный пользователь."});return}
 var rows []models.TelegramDelivery
 if err:=s.db.Where("user_id = ?",userID).
  Order("CASE WHEN status = 'pending' THEN 0 ELSE 1 END ASC").
  Order("next_attempt_at ASC").Limit(500).Find(&rows).Error;err!=nil{
  c.JSON(500,gin.H{"error":"Не удалось загрузить очередь."})
  return
 }
 items:=make([]gin.H,0,len(rows))
 for _,r:=range rows{
  var listing map[string]any
  _=json.Unmarshal(r.ListingSnapshot,&listing)
  photos,_:=listing["photos"].([]any)
  items=append(items,gin.H{
   "id":r.ID,"dedup_key":r.DedupKey,"saved_search_id":r.SavedSearchID,
   "search_name":r.SearchName,"status":r.Status,"attempts":r.Attempts,
   "photo_attempts":r.PhotoAttempts,"photo_count":len(photos),
   "listing_title":listing["title"],"source":listing["source"],
   "original_url":listing["original_url"],"filters_snapshot":decodeRawJSON(r.FiltersSnapshot),
   "notifications_enabled_at":r.NotificationsEnabledAt,"lease_until":r.LeaseUntil,
   "next_attempt_at":r.NextAttemptAt,"sent_at":r.SentAt,
   "last_error":r.LastError,"created_at":r.CreatedAt,
  })
 }
 c.JSON(200,gin.H{"user_id":userID,"items":items})
}

func(s *Server)clearUserNotificationQueue(c *gin.Context){
 userID,err:=strconv.ParseUint(c.Param("id"),10,64);if err!=nil{c.JSON(400,gin.H{"error":"Некорректный пользователь."});return}
 result:=s.db.Where("user_id = ? AND status IN ?",userID,[]string{"pending","failed"}).Delete(&models.TelegramDelivery{})
 if result.Error!=nil{c.JSON(500,gin.H{"error":"Не удалось очистить очередь."});return}
 c.JSON(200,gin.H{"removed":result.RowsAffected})
}
func(s *Server)adminSetSubscription(c *gin.Context){
 userID,err:=strconv.ParseUint(c.Param("id"),10,64);if err!=nil{c.JSON(400,gin.H{"error":"Некорректный пользователь."});return}
 var body struct{Status string `json:"status"`;ExpiresAt *time.Time `json:"expires_at"`}
 if c.ShouldBindJSON(&body)!=nil||(body.Status!="active"&&body.Status!="inactive"&&body.Status!="cancelled"){c.JSON(400,gin.H{"error":"Некорректное состояние подписки."});return}
 var user models.User;if s.db.First(&user,userID).Error!=nil{c.JSON(404,gin.H{"error":"Пользователь не найден."});return}
 row:=models.Subscription{UserID:userID,Status:body.Status,ExpiresAt:body.ExpiresAt,UpdatedAt:time.Now().UTC()}
 if err:=s.db.Where("user_id = ?",userID).Assign(row).FirstOrCreate(&row).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось обновить подписку."});return}
 c.JSON(200,gin.H{"user_id":userID,"status":row.Status,"expires_at":row.ExpiresAt})
}
func decodeRawJSON(raw json.RawMessage)any{var v any;if json.Unmarshal(raw,&v)!=nil{return nil};return v}

func(s *Server)workerStateForDiagnostics()(models.RealtyWorkerState,error){
 var state models.RealtyWorkerState
 err:=s.db.FirstOrCreate(&state,models.RealtyWorkerState{ID:1}).Error
 return state,err
}
