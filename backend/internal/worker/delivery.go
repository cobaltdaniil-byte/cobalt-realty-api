package worker

import (
 "context"
 "crypto/sha256"
 "encoding/hex"
 "encoding/json"
 "errors"
 "fmt"
 "html"
 "log"
 "strings"
 "time"

 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/telegram"
 "gorm.io/gorm"
 "gorm.io/gorm/clause"
)

type deliveryCard struct {
 Title string `json:"title"`
 Price any `json:"price"`
 Address string `json:"address"`
 Area any `json:"area"`
 Floor any `json:"floor"`
 YearBuilt any `json:"year_built"`
 SellerType string `json:"seller_type"`
 SellerLabel string `json:"seller_label"`
 PublishedAt string `json:"published_at"`
 Photos []string `json:"photos"`
 OriginalURL string `json:"original_url"`
 Source string `json:"source"`
 PropertyID uint64 `json:"property_id"`
 Rooms any `json:"rooms"`
}
func(w *Worker)claimDelivery()(models.TelegramDelivery,error){
 var row models.TelegramDelivery;now:=time.Now().UTC()
 err:=w.DB.Transaction(func(tx *gorm.DB)error{
  err:=tx.Clauses(clause.Locking{Strength:"UPDATE",Options:"SKIP LOCKED"}).
   Where("status = ? AND next_attempt_at <= ? AND (lease_until IS NULL OR lease_until < ?)","pending",now,now).
   Order("id ASC").First(&row).Error
  if err!=nil{return err}
  until:=now.Add(TelegramLeaseDuration);row.LeaseOwner=w.OwnerID;row.LeaseUntil=&until
  return tx.Save(&row).Error
 })
 return row,err
}
func(w *Worker)deliveryStillValid(row models.TelegramDelivery)(models.SavedSearch,models.TelegramLink,bool){
 var queued models.TelegramDelivery
 if w.DB.First(&queued,row.ID).Error!=nil||queued.Status!="pending"||queued.LeaseOwner!=w.OwnerID{return models.SavedSearch{},models.TelegramLink{},false}
 var search models.SavedSearch
 if w.DB.First(&search,row.SavedSearchID).Error!=nil||search.UserID!=row.UserID{return search,models.TelegramLink{},false}
 if !search.NotificationsEnabled||search.NotificationsEnabledAt==nil||!sameDatabaseTime(*search.NotificationsEnabledAt,row.NotificationsEnabledAt)||!sameJSON(cleanFilterJSON(search.Filters),row.FiltersSnapshot){return search,models.TelegramLink{},false}
 if !searchEligible(w.DB,search){return search,models.TelegramLink{},false}
 var link models.TelegramLink
 if w.DB.Where("user_id = ? AND enabled = ? AND notifications_enabled = ?",row.UserID,true,true).First(&link).Error!=nil{return search,link,false}
 return search,link,true
}
func(w *Worker)releaseDelivery(row *models.TelegramDelivery,delay time.Duration,err error){
 now:=time.Now().UTC();if delay<=0{delay=TelegramRetryDelay};row.NextAttemptAt=now.Add(delay);row.LeaseOwner="";row.LeaseUntil=nil
 if err!=nil{row.LastError=truncate(err.Error(),500)}
 _=w.DB.Save(row).Error
}
func(w *Worker)cancelDelivery(row *models.TelegramDelivery,reason string){
 _=w.DB.Model(&models.TelegramDelivery{}).Where("id = ? AND status = ?",row.ID,"pending").Updates(map[string]any{"status":"cancelled","last_error":truncate(reason,500),"lease_owner":"","lease_until":nil}).Error
}
func telegramDelay(err error)time.Duration{var tgErr *telegram.Error;if errors.As(err,&tgErr)&&tgErr.RetryAfter>0{return tgErr.RetryAfter};return TelegramRetryDelay}
func(w *Worker)DispatchTelegram(ctx context.Context,limit int)error{
 _,bot,err:=w.telegramBot();if err!=nil{return err}
 if bot==nil{return nil}
 if limit<1{limit=1}
 for i:=0;i<limit;i++{
  row,err:=w.claimDelivery();if errors.Is(err,gorm.ErrRecordNotFound){return nil};if err!=nil{return err}
  _,link,valid:=w.deliveryStillValid(row)
  if !valid{w.cancelDelivery(&row,"Условия доставки изменились: поиск, подписка или Telegram отключены.");continue}
  allowedAt,slotErr:=w.reserveTelegramUserSlot(row.UserID)
  if slotErr!=nil{w.releaseDelivery(&row,TelegramRetryDelay,slotErr);continue}
  if allowedAt.After(time.Now().UTC()){
   w.releaseDelivery(&row,allowedAt.Sub(time.Now().UTC()),nil);continue
  }
  var card deliveryCard
  if err:=json.Unmarshal(row.ListingSnapshot,&card);err!=nil{w.cancelDelivery(&row,"Некорректный снимок объявления.");continue}
  if !row.PhotosSent&&len(card.Photos)>0&&row.PhotoAttempts<3{
   _,_,stillValid:=w.deliveryStillValid(row);if !stillValid{w.cancelDelivery(&row,"Поиск изменился до отправки фотографий.");continue}
   if err:=bot.SendPhotos(ctx,link.ChatID,card.Photos);err!=nil{
    row.PhotoAttempts++;row.Attempts++;w.releaseDelivery(&row,telegramDelay(err),err)
    _=w.setTelegramUserNextAllowed(row.UserID,time.Now().UTC().Add(TelegramUserDelay))
    continue
   }
   row.PhotosSent=true;row.LastError="";if err:=w.DB.Save(&row).Error;err!=nil{w.releaseDelivery(&row,TelegramRetryDelay,err);continue}
  }
  // Re-check the subscription and exact saved-search snapshot immediately before the text/card send.
  _,link,valid=w.deliveryStillValid(row);if !valid{w.cancelDelivery(&row,"Поиск изменился во время отправки.");continue}
  text:=formatTelegramCard(row,card)
  siteURL:="";if w.PublicBaseURL!=""&&card.PropertyID>0{siteURL=fmt.Sprintf("%s/listing/?id=%d",w.PublicBaseURL,card.PropertyID)}
  if err:=bot.SendMessage(ctx,link.ChatID,text,card.OriginalURL,siteURL);err!=nil{
   row.Attempts++
   w.releaseDelivery(&row,telegramDelay(err),err);_=w.setTelegramUserNextAllowed(row.UserID,time.Now().UTC().Add(TelegramUserDelay));continue
  }
  sent:=time.Now().UTC();row.Status="sent";row.SentAt=&sent;row.LastError="";row.LeaseOwner="";row.LeaseUntil=nil
  if err:=w.DB.Save(&row).Error;err!=nil{log.Printf("telegram delivery sent but status update failed: %v",err)}
  _=w.setTelegramUserNextAllowed(row.UserID,sent.Add(TelegramUserDelay))
 }
 return nil
}
func formatTelegramCard(row models.TelegramDelivery,c deliveryCard)string{
 title:=html.EscapeString(c.Title);if title==""{title="Новое объявление"}
 address:=html.EscapeString(c.Address);if address==""{address="Адрес не указан"}
 seller:=html.EscapeString(c.SellerLabel);if seller==""{seller=html.EscapeString(c.SellerType)}
 parts:=[]string{fmt.Sprintf("<b>Поиск: %s</b>",html.EscapeString(row.SearchName)),fmt.Sprintf("<b>%s</b>",title),address}
 if c.Price!=nil{parts=append(parts,fmt.Sprintf("<b>Цена: %v ₽</b>",c.Price))}
 if c.Area!=nil{parts=append(parts,fmt.Sprintf("Площадь: %v м²",c.Area))}
 if c.Floor!=nil{parts=append(parts,fmt.Sprintf("Этаж: %v",c.Floor))}
 if c.YearBuilt!=nil{parts=append(parts,fmt.Sprintf("Год постройки: %v",c.YearBuilt))}
 if seller!=""{parts=append(parts,"Продавец: "+seller)}
 if c.PublishedAt!=""{parts=append(parts,"Опубликовано: "+html.EscapeString(c.PublishedAt))}
 if c.Source!=""{parts=append(parts,"Площадка: "+html.EscapeString(c.Source))}
 return stringsJoin(parts,"\n")
}
func stringsJoin(parts []string,sep string)string{result:="";for i,p:=range parts{if i>0{result+=sep};result+=p};return result}
func(w *Worker)PollTelegramUpdates(ctx context.Context){
 if time.Since(w.lastTelegramPoll)<10*time.Second{return}
 _,bot,err:=w.telegramBot();if err!=nil||bot==nil{return}
 w.lastTelegramPoll=time.Now()
 state,err:=w.workerState();if err!=nil{return}
 updates,err:=bot.GetUpdates(ctx,state.TelegramUpdateOffset);if err!=nil{state.LastError="Telegram updates: "+truncate(err.Error(),450);_=w.DB.Save(&state).Error;return}
 for _,update:=range updates{
  updateID:=int64(0);if n,ok:=update["update_id"].(float64);ok{updateID=int64(n)}
  message:=mapValue(update["message"]);chat:=mapValue(message["chat"]);sender:=mapValue(message["from"])
  text:=stringValue(message["text"]);chatID:=stringValue(chat["id"])
  if strings.HasPrefix(text,"/start ")&&chatID!=""&&stringValue(chat["type"])=="private"{
   rawToken:=strings.TrimSpace(strings.TrimPrefix(text,"/start "))
   hash:=sha256.Sum256([]byte(rawToken));tokenHash:=hex.EncodeToString(hash[:])
   var token models.TelegramLinkToken
   if w.DB.First(&token,"token_hash = ?",tokenHash).Error==nil&&token.UsedAt==nil&&token.ExpiresAt.After(time.Now().UTC()){
    var existing models.TelegramLink
    linkedElsewhere:=w.DB.Where("chat_id = ?",chatID).First(&existing).Error==nil&&existing.UserID!=token.UserID
    if !linkedElsewhere{
     now:=time.Now().UTC()
     err:=w.DB.Transaction(func(tx *gorm.DB)error{
      var lock models.TelegramLinkToken
      if err:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).First(&lock,"token_hash = ?",tokenHash).Error;err!=nil{return err}
      if lock.UsedAt!=nil||!lock.ExpiresAt.After(now){return errors.New("Telegram link token expired or already used")}
      link:=models.TelegramLink{UserID:lock.UserID,ChatID:chatID,Username:stringValue(sender["username"]),FirstName:stringValue(sender["first_name"]),Enabled:true,NotificationsEnabled:true,LinkedAt:now}
      if err:=tx.Clauses(clause.OnConflict{Columns:[]clause.Column{{Name:"user_id"}},DoUpdates:clause.AssignmentColumns([]string{"chat_id","username","first_name","enabled","notifications_enabled","linked_at"})}).Create(&link).Error;err!=nil{return err}
      lock.UsedAt=&now;return tx.Save(&lock).Error
     })
     if err==nil{_ = bot.SendMessage(ctx,chatID,"✅ Telegram подключён к Cobalt Realty. Настройки уведомлений доступны в личном кабинете.","","")}
    }else{_ = bot.SendMessage(ctx,chatID,"Этот Telegram-аккаунт уже связан с другим пользователем Cobalt Realty.","","")}
   }else{_ = bot.SendMessage(ctx,chatID,"Код подключения недействителен или истёк. Создайте новый код в личном кабинете.","","")}
  }
  if updateID>0{next:=updateID+1;state.TelegramUpdateOffset=&next;_=w.DB.Save(&state).Error}
 }
}
func mapValue(v any)map[string]any{if m,ok:=v.(map[string]any);ok{return m};return map[string]any{}}
func stringValue(v any)string{switch x:=v.(type){case string:return x;case float64:return fmt.Sprintf("%.0f",x);case int64:return fmt.Sprint(x)};return ""}

func(w *Worker)reserveTelegramUserSlot(userID uint64)(time.Time,error){
 now:=time.Now().UTC();var allowed time.Time
 err:=w.DB.Transaction(func(tx *gorm.DB)error{
  var state models.TelegramUserDeliveryState
  if err:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).FirstOrCreate(&state,models.TelegramUserDeliveryState{UserID:userID}).Error;err!=nil{return err}
  if state.NextAllowedAt!=nil&&state.NextAllowedAt.After(now){allowed=*state.NextAllowedAt;return nil}
  allowed=now;next:=now.Add(TelegramLeaseDuration);state.NextAllowedAt=&next
  return tx.Save(&state).Error
 })
 return allowed,err
}

func(w *Worker)setTelegramUserNextAllowed(userID uint64,next time.Time)error{
 return w.DB.Transaction(func(tx *gorm.DB)error{
  var state models.TelegramUserDeliveryState
  if err:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).FirstOrCreate(&state,models.TelegramUserDeliveryState{UserID:userID}).Error;err!=nil{return err}
  state.NextAllowedAt=&next
  return tx.Save(&state).Error
 })
}

func(w *Worker)deliveryValidationReason(row models.TelegramDelivery)string{
 var queued models.TelegramDelivery
 if err:=w.DB.First(&queued,row.ID).Error;err!=nil{return "queue item not found: "+err.Error()}
 if queued.Status!="pending"{return "queue status: "+queued.Status}
 if queued.LeaseOwner!=w.OwnerID{return "lease owner mismatch"}
 var search models.SavedSearch
 if err:=w.DB.First(&search,row.SavedSearchID).Error;err!=nil{return "saved search not found"}
 if search.UserID!=row.UserID{return "user ID mismatch"}
 if !search.NotificationsEnabled{return "search notifications are disabled"}
 if search.NotificationsEnabledAt==nil{return "search notification timestamp missing"}
 if !sameDatabaseTime(*search.NotificationsEnabledAt,row.NotificationsEnabledAt){return "notification timestamp mismatch"}
 if !sameJSON(cleanFilterJSON(search.Filters),row.FiltersSnapshot){return "saved search filter snapshot mismatch"}
 if !searchEligible(w.DB,search){return "user, subscription or Telegram link is not eligible"}
 var link models.TelegramLink
 if err:=w.DB.Where("user_id = ?",row.UserID).First(&link).Error;err!=nil{return "Telegram link missing"}
 if !link.Enabled{return "Telegram link disabled"}
 if !link.NotificationsEnabled{return "Telegram notifications disabled"}
 return "unknown validation failure"
}
