package httpapi

import (
 "crypto/sha256"
 "encoding/hex"
 "encoding/json"
 "net/http"
 "net/url"
 "strconv"
 "strings"
 "time"

 "github.com/gin-gonic/gin"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/catalog"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models"
 "gorm.io/gorm"
)

func(s *Server)updateSavedSearch(c *gin.Context){
 u:=currentUser(c);id,err:=strconv.ParseUint(c.Param("id"),10,64);if err!=nil{c.JSON(400,gin.H{"error":"Некорректный идентификатор поиска."});return}
 var body struct{Name string `json:"name"`;Filters json.RawMessage `json:"filters"`}
 if c.ShouldBindJSON(&body)!=nil||strings.TrimSpace(body.Name)==""||len(body.Name)>120||len(body.Filters)==0||!json.Valid(body.Filters){c.JSON(400,gin.H{"error":"Укажите название и корректные фильтры."});return}
 var search models.SavedSearch
 if err:=s.db.Where("id = ? AND user_id = ?",id,u.ID).First(&search).Error;err!=nil{c.JSON(404,gin.H{"error":"Сохранённый поиск не найден."});return}
 var filters map[string]any;_=json.Unmarshal(body.Filters,&filters)
 if search.NotificationsEnabled&&(!hasSearchGeography(filters)||catalog.IsNationwideFilters(filters)){c.JSON(400,gin.H{"error":"Для включённых Telegram-уведомлений укажите конкретный город или регион."});return}
 search.Name=strings.TrimSpace(body.Name);search.Filters=body.Filters
 if err:=s.db.Save(&search).Error;err!=nil{c.JSON(409,gin.H{"error":"Не удалось обновить поиск."});return}
 var state models.SavedSearchFeedState
 if s.db.First(&state,search.ID).Error==nil{
  clean, _:=json.Marshal(filters)
  state.FilterSnapshot=clean;state.Cursor="";state.SinceAt=searchStartForAPI(search);state.NextPollAt=time.Now().UTC();state.LastError="";state.LeaseOwner="";state.LeaseUntil=nil
  _=s.db.Save(&state).Error
 }
 c.JSON(200,gin.H{"item":gin.H{"id":search.ID,"name":search.Name,"filters":filters,"notifications_enabled":search.NotificationsEnabled,"notifications_enabled_at":search.NotificationsEnabledAt}})
}
func(s *Server)toggleSavedSearchNotifications(c *gin.Context){
 u:=currentUser(c);id,err:=strconv.ParseUint(c.Param("id"),10,64);if err!=nil{c.JSON(400,gin.H{"error":"Некорректный идентификатор поиска."});return}
 var body struct{Enabled bool `json:"enabled"`};if c.ShouldBindJSON(&body)!=nil{c.JSON(400,gin.H{"error":"Не указано состояние уведомлений."});return}
 var search models.SavedSearch
 if err:=s.db.Where("id = ? AND user_id = ?",id,u.ID).First(&search).Error;err!=nil{c.JSON(404,gin.H{"error":"Сохранённый поиск не найден."});return}
 if body.Enabled{
  var filters map[string]any;_=json.Unmarshal(search.Filters,&filters)
  if !hasSearchGeography(filters)||catalog.IsNationwideFilters(filters){c.JSON(400,gin.H{"error":"Для Telegram-мониторинга укажите конкретный город или регион. Поиск по всей России не поддерживается."});return}
  if !apiHasActiveSubscription(s.db,u.ID){c.JSON(403,gin.H{"error":"Для уведомлений требуется активная подписка."});return}
  var link models.TelegramLink
  if s.db.Where("user_id = ? AND enabled = ? AND notifications_enabled = ?",u.ID,true,true).First(&link).Error!=nil{c.JSON(403,gin.H{"error":"Сначала подключите Telegram и включите уведомления."});return}
  now:=time.Now().UTC();search.NotificationsEnabled=true;search.NotificationsEnabledAt=&now
 }else{search.NotificationsEnabled=false;search.NotificationsEnabledAt=nil}
 if err:=s.db.Transaction(func(tx *gorm.DB)error{
  if err:=tx.Save(&search).Error;err!=nil{return err}
  var state models.SavedSearchFeedState
  if err:=tx.First(&state,search.ID).Error;err==nil{
   state.FilterSnapshot=search.Filters;state.Cursor="";state.SinceAt=searchStartForAPI(search);state.NextPollAt=time.Now().UTC();state.LastError="";state.LeaseOwner="";state.LeaseUntil=nil
   return tx.Save(&state).Error
  }else if err!=gorm.ErrRecordNotFound{return err}
  if search.NotificationsEnabled{
   state=models.SavedSearchFeedState{SavedSearchID:search.ID,FilterSnapshot:search.Filters,SinceAt:searchStartForAPI(search),NextPollAt:time.Now().UTC()}
   return tx.Create(&state).Error
  }
  return nil
 });err!=nil{c.JSON(500,gin.H{"error":"Не удалось изменить настройки уведомлений."});return}
 c.JSON(200,gin.H{"id":search.ID,"notifications_enabled":search.NotificationsEnabled,"notifications_enabled_at":search.NotificationsEnabledAt})
}
func(s *Server)telegramStatus(c *gin.Context){
 u:=currentUser(c);var link models.TelegramLink
 if s.db.First(&link,u.ID).Error!=nil{c.JSON(200,gin.H{"connected":false,"notifications_enabled":false});return}
 var setting models.IntegrationSetting;_ = s.db.Where("name = ?","telegram_bot_username").First(&setting).Error
 c.JSON(200,gin.H{"connected":link.Enabled,"username":link.Username,"first_name":link.FirstName,"notifications_enabled":link.NotificationsEnabled,"bot_username":setting.PublicValue,"linked_at":link.LinkedAt})
}
func(s *Server)createTelegramLinkCode(c *gin.Context){
 u:=currentUser(c);var botSetting models.IntegrationSetting
 if s.db.Where("name = ?","telegram_bot_username").First(&botSetting).Error!=nil||strings.TrimSpace(botSetting.PublicValue)==""{c.JSON(503,gin.H{"error":"Telegram-бот ещё не настроен администратором."});return}
 token,err:=randomToken(24);if err!=nil{c.JSON(500,gin.H{"error":"Не удалось создать код привязки."});return}
 hash:=sha256.Sum256([]byte(token));now:=time.Now().UTC();row:=models.TelegramLinkToken{TokenHash:hex.EncodeToString(hash[:]),UserID:u.ID,ExpiresAt:now.Add(10*time.Minute),CreatedAt:now}
 if err:=s.db.Create(&row).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось сохранить код привязки."});return}
 username:=strings.TrimPrefix(botSetting.PublicValue,"@")
 link:="https://t.me/"+url.PathEscape(username)+"?start="+url.QueryEscape(token)
 c.JSON(201,gin.H{"url":link,"expires_at":row.ExpiresAt})
}
func(s *Server)toggleTelegramNotifications(c *gin.Context){
 u:=currentUser(c);var body struct{Enabled bool `json:"enabled"`};if c.ShouldBindJSON(&body)!=nil{c.JSON(400,gin.H{"error":"Не указано состояние уведомлений."});return}
 var link models.TelegramLink;if err:=s.db.First(&link,u.ID).Error;err!=nil{c.JSON(404,gin.H{"error":"Telegram не подключён."});return}
 if body.Enabled&&!apiHasActiveSubscription(s.db,u.ID){c.JSON(403,gin.H{"error":"Для уведомлений требуется активная подписка."});return}
 if err:=s.db.Transaction(func(tx *gorm.DB)error{
  link.NotificationsEnabled=body.Enabled
  if err:=tx.Save(&link).Error;err!=nil{return err}
  if body.Enabled{
   now:=time.Now().UTC()
   if err:=tx.Model(&models.SavedSearch{}).Where("user_id = ? AND notifications_enabled = ?",u.ID,true).Update("notifications_enabled_at",&now).Error;err!=nil{return err}
   var searches []models.SavedSearch
   if err:=tx.Where("user_id = ? AND notifications_enabled = ?",u.ID,true).Find(&searches).Error;err!=nil{return err}
   for _,search:=range searches{
    searchFilters:=decodeRawJSON(search.Filters)
    filterMap,_:=searchFilters.(map[string]any)
    if !hasSearchGeography(filterMap)||catalog.IsNationwideFilters(filterMap){continue}
    var state models.SavedSearchFeedState
    if err:=tx.First(&state,search.ID).Error;err==nil{
     state.Cursor="";state.SinceAt=now;state.FilterSnapshot=search.Filters;state.NextPollAt=now;state.LastError="";state.LeaseOwner="";state.LeaseUntil=nil
     if err:=tx.Save(&state).Error;err!=nil{return err}
    }else if err==gorm.ErrRecordNotFound{
     if err:=tx.Create(&models.SavedSearchFeedState{SavedSearchID:search.ID,FilterSnapshot:search.Filters,SinceAt:now,NextPollAt:now}).Error;err!=nil{return err}
    }else{return err}
   }
  }
  return nil
 });err!=nil{c.JSON(500,gin.H{"error":"Не удалось изменить уведомления Telegram."});return}
 c.JSON(200,gin.H{"connected":true,"notifications_enabled":link.NotificationsEnabled})
}
func(s *Server)unlinkTelegram(c *gin.Context){
 u:=currentUser(c)
 err:=s.db.Transaction(func(tx *gorm.DB)error{
  if err:=tx.Where("user_id = ?",u.ID).Delete(&models.TelegramLink{}).Error;err!=nil{return err}
  return tx.Model(&models.SavedSearch{}).Where("user_id = ?",u.ID).Update("notifications_enabled",false).Error
 })
 if err!=nil{c.JSON(500,gin.H{"error":"Не удалось отключить Telegram."});return};c.Status(http.StatusNoContent)
}
func hasSearchGeography(f map[string]any)bool{return strings.TrimSpace(stringField(f["city"]))!=""||strings.TrimSpace(stringField(f["locality"]))!=""||strings.TrimSpace(stringField(f["region"]))!=""}
func stringField(v any)string{if x,ok:=v.(string);ok{return x};return ""}
func apiHasActiveSubscription(db *gorm.DB,userID uint64)bool{var count int64;return db.Model(&models.Subscription{}).Where("user_id = ? AND status = ? AND (expires_at IS NULL OR expires_at > ?)",userID,"active",time.Now().UTC()).Count(&count).Error==nil&&count>0}
func searchStartForAPI(search models.SavedSearch)time.Time{start:=search.CreatedAt.UTC();if search.NotificationsEnabledAt!=nil&&search.NotificationsEnabledAt.After(start){start=search.NotificationsEnabledAt.UTC()};return start}
func(s *Server)ticketMessages(c *gin.Context){
 u:=currentUser(c);id,err:=strconv.ParseUint(c.Param("id"),10,64);if err!=nil{c.JSON(400,gin.H{"error":"Некорректное обращение."});return}
 var ticket models.SupportTicket;if s.db.Where("id = ? AND user_id = ?",id,u.ID).First(&ticket).Error!=nil{c.JSON(404,gin.H{"error":"Обращение не найдено."});return}
 var rows []models.SupportMessage;if err:=s.db.Where("ticket_id = ?",id).Order("created_at ASC").Find(&rows).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось загрузить переписку."});return};c.JSON(200,gin.H{"items":rows})
}
func(s *Server)replyTicket(c *gin.Context){
 u:=currentUser(c);id,err:=strconv.ParseUint(c.Param("id"),10,64);if err!=nil{c.JSON(400,gin.H{"error":"Некорректное обращение."});return}
 var body struct{Message string `json:"message"`};if c.ShouldBindJSON(&body)!=nil||strings.TrimSpace(body.Message)==""||len(body.Message)>10000{c.JSON(400,gin.H{"error":"Введите сообщение."});return}
 var ticket models.SupportTicket;if s.db.Where("id = ? AND user_id = ?",id,u.ID).First(&ticket).Error!=nil{c.JSON(404,gin.H{"error":"Обращение не найдено."});return}
 if ticket.Status=="closed"{c.JSON(409,gin.H{"error":"Обращение закрыто."});return}
 row:=models.SupportMessage{TicketID:id,AuthorID:u.ID,Body:strings.TrimSpace(body.Message)}
 if err:=s.db.Transaction(func(tx *gorm.DB)error{if err:=tx.Create(&row).Error;err!=nil{return err};return tx.Model(&ticket).Updates(map[string]any{"status":"open","updated_at":time.Now().UTC()}).Error});err!=nil{c.JSON(500,gin.H{"error":"Не удалось отправить сообщение."});return}
 c.JSON(201,row)
}
