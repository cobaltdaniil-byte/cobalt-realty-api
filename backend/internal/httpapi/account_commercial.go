package httpapi

import (
 "fmt"
 "net/http"
 "strconv"
 "strings"
 "time"

 "github.com/gin-gonic/gin"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/secretbox"
 "gorm.io/gorm"
 "gorm.io/gorm/clause"
)

func(s *Server)updateProfile(c *gin.Context){
 u:=currentUser(c)
 var body struct{Name string `json:"name"`;City string `json:"city"`;Theme string `json:"theme"`}
 if c.ShouldBindJSON(&body)!=nil{c.JSON(400,gin.H{"error":"Проверьте параметры профиля."});return}
 name:=strings.TrimSpace(body.Name);city:=strings.TrimSpace(body.City);theme:=strings.TrimSpace(body.Theme)
 if name!=""&&len(name)>120{c.JSON(400,gin.H{"error":"Имя слишком длинное."});return}
 if len(city)>160{c.JSON(400,gin.H{"error":"Название города слишком длинное."});return}
 if theme!=""&&theme!="light"&&theme!="dark"&&theme!="system"{c.JSON(400,gin.H{"error":"Выберите светлую, тёмную или системную тему."});return}
 updates:=map[string]any{};if name!=""{updates["name"]=name};if city!=""{updates["city"]=city};if theme!=""{updates["theme"]=theme}
 if len(updates)>0{if err:=s.db.Model(&models.User{}).Where("id = ?",u.ID).Updates(updates).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось сохранить профиль."});return}}
 var result models.User;if s.db.First(&result,u.ID).Error!=nil{c.JSON(500,gin.H{"error":"Не удалось загрузить профиль."});return}
 c.JSON(200,gin.H{"id":result.ID,"name":result.Name,"email":result.Email,"city":result.City,"theme":result.Theme,"balance_cents":result.BalanceCents})
}
func(s *Server)partnerProfile(c *gin.Context){
 u:=currentUser(c);var profile models.ReferralProfile
 if err:=s.db.Where("user_id = ?",u.ID).First(&profile).Error;err==gorm.ErrRecordNotFound{
  token,e:=randomToken(12);if e!=nil{c.JSON(500,gin.H{"error":"Не удалось создать реферальный код."});return}
  profile=models.ReferralProfile{UserID:u.ID,Code:strings.ToUpper(strings.ReplaceAll(strings.ReplaceAll(token,"-",""),"_",""))}
  if err:=s.db.Clauses(clause.OnConflict{Columns:[]clause.Column{{Name:"user_id"}},DoNothing:true}).Create(&profile).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось сохранить реферальный код."});return}
  if err:=s.db.Where("user_id = ?",u.ID).First(&profile).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось прочитать реферальный код."});return}
 }else if err!=nil{c.JSON(500,gin.H{"error":"Не удалось загрузить реферальный кабинет."});return}
 var events []models.ReferralEvent;if err:=s.db.Where("referrer_id = ?",u.ID).Order("created_at DESC").Limit(500).Find(&events).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось загрузить статистику рефералов."});return}
 var approved,pending int64;for _,event:=range events{if event.Status=="approved"||event.Status=="paid"{approved+=event.RewardCents}else{pending+=event.RewardCents}}
 c.JSON(200,gin.H{"code":profile.Code,"url":s.cfg.PublicBaseURL+"/register/?ref="+profile.Code,"referred_count":len(events),"approved_reward_cents":approved,"pending_reward_cents":pending,"events":events})
}
func(s *Server)partnerPayouts(c *gin.Context){
 u:=currentUser(c);var rows []models.PayoutRequest
 if err:=s.db.Where("user_id = ?",u.ID).Order("created_at DESC").Limit(100).Find(&rows).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось загрузить заявки на выплату."});return}
 c.JSON(200,gin.H{"items":rows})
}
func(s *Server)createPayout(c *gin.Context){
 u:=currentUser(c)
 var body struct{AmountCents int64 `json:"amount_cents"`;BankCode string `json:"bank_code"`;Recipient string `json:"recipient"`;IdempotencyKey string `json:"idempotency_key"`}
 if c.ShouldBindJSON(&body)!=nil||body.AmountCents<=0||body.AmountCents>1000000000||strings.TrimSpace(body.Recipient)==""||len(body.Recipient)>2000||len(body.IdempotencyKey)<8||len(body.IdempotencyKey)>80{c.JSON(400,gin.H{"error":"Проверьте сумму, банк, реквизиты и ключ операции."});return}
 banks:=map[string]bool{"sberbank":true,"tbank":true,"vtb":true,"alfa":true,"gazprombank":true,"raiffeisen":true,"other":true};body.BankCode=strings.ToLower(strings.TrimSpace(body.BankCode))
 if !banks[body.BankCode]{c.JSON(400,gin.H{"error":"Выберите банк из списка."});return}
 encryptionKey,err:=secretbox.KeyFromEnv();if err!=nil{c.JSON(503,gin.H{"error":"На сервере не настроено шифрование реквизитов."});return}
 cipherText,err:=secretbox.Encrypt(encryptionKey,[]byte(strings.TrimSpace(body.Recipient)));if err!=nil{c.JSON(500,gin.H{"error":"Не удалось зашифровать реквизиты."});return}
 payoutKey:="payout:"+body.IdempotencyKey;var payout models.PayoutRequest;var duplicate bool
 err=s.db.Transaction(func(tx *gorm.DB)error{
  var existing models.PayoutRequest
  if e:=tx.Where("idempotency_key = ?",payoutKey).First(&existing).Error;e==nil{
   if existing.UserID!=u.ID||existing.AmountCents!=body.AmountCents||existing.BankCode!=body.BankCode{return fmt.Errorf("idempotency key already used with different payout details")}
   payout=existing;duplicate=true;return nil
  }else if e!=gorm.ErrRecordNotFound{return e}
  var account models.User;if e:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).First(&account,u.ID).Error;e!=nil{return e}
  if account.BalanceCents<body.AmountCents{return fmt.Errorf("insufficient balance")}
  payout=models.PayoutRequest{UserID:u.ID,IdempotencyKey:payoutKey,AmountCents:body.AmountCents,BankCode:body.BankCode,RecipientCiphertext:cipherText,Status:"pending"}
  if e:=tx.Create(&payout).Error;e!=nil{return e}
  entry:=models.BalanceLedgerEntry{UserID:u.ID,IdempotencyKey:payoutKey+":reserve",AmountCents:-body.AmountCents,Operation:"payout_reserve",Reason:"Резервирование суммы по заявке на выплату"}
  if e:=tx.Create(&entry).Error;e!=nil{return e}
  account.BalanceCents-=body.AmountCents;return tx.Save(&account).Error
 })
 if err!=nil{if err.Error()=="insufficient balance"{c.JSON(409,gin.H{"error":"На балансе недостаточно средств."});return};if strings.Contains(err.Error(),"idempotency key already used"){c.JSON(409,gin.H{"error":"Ключ операции уже использован для другой заявки."});return};c.JSON(500,gin.H{"error":"Не удалось создать заявку на выплату."});return}
 c.JSON(http.StatusCreated,gin.H{"item":payout,"duplicate":duplicate})
}
func(s *Server)adminUsers(c *gin.Context){
 query:=strings.TrimSpace(c.Query("q"));q:=s.db.Model(&models.User{})
 if query!=""{like:="%"+query+"%";if id,err:=strconv.ParseUint(query,10,64);err==nil{q=q.Where("id = ? OR email LIKE ? OR name LIKE ?",id,like,like)}else{q=q.Where("email LIKE ? OR name LIKE ?",like,like)}}
 var total int64;if err:=q.Count(&total).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось выполнить поиск пользователей."});return}
 var users []models.User;if err:=q.Order("created_at DESC").Limit(100).Find(&users).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось загрузить пользователей."});return}
 items:=make([]gin.H,0,len(users));for _,account:=range users{var subscription models.Subscription;_=s.db.Where("user_id = ?",account.ID).First(&subscription).Error;items=append(items,gin.H{"id":account.ID,"email":account.Email,"name":account.Name,"is_admin":account.IsAdmin,"is_active":account.IsActive,"balance_cents":account.BalanceCents,"created_at":account.CreatedAt,"subscription_status":subscription.Status,"subscription_expires_at":subscription.ExpiresAt})}
 c.JSON(200,gin.H{"items":items,"total":total})
}
func(s *Server)adminTopup(c *gin.Context){
 userID,err:=strconv.ParseUint(c.Param("id"),10,64);if err!=nil{c.JSON(400,gin.H{"error":"Некорректный ID пользователя."});return}
 var body struct{AmountCents int64 `json:"amount_cents"`;Reason string `json:"reason"`;IdempotencyKey string `json:"idempotency_key"`}
 if c.ShouldBindJSON(&body)!=nil||body.AmountCents<=0||body.AmountCents>1000000000||len(body.IdempotencyKey)<8||len(body.IdempotencyKey)>80||len(body.Reason)>240{c.JSON(400,gin.H{"error":"Проверьте сумму, причину и ключ операции."});return}
 key:="admin_topup:"+body.IdempotencyKey;var duplicate bool
 err=s.db.Transaction(func(tx *gorm.DB)error{
  var existing models.BalanceLedgerEntry
  if e:=tx.Where("idempotency_key = ?",key).First(&existing).Error;e==nil{if existing.UserID!=userID||existing.AmountCents!=body.AmountCents{return fmt.Errorf("idempotency key already used with different topup")};duplicate=true;return nil}else if e!=gorm.ErrRecordNotFound{return e}
  var account models.User;if e:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).First(&account,userID).Error;e!=nil{return e}
  entry:=models.BalanceLedgerEntry{UserID:userID,IdempotencyKey:key,AmountCents:body.AmountCents,Operation:"admin_topup",Reason:strings.TrimSpace(body.Reason)}
  if e:=tx.Create(&entry).Error;e!=nil{return e};account.BalanceCents+=body.AmountCents;return tx.Save(&account).Error
 })
 if err!=nil{if strings.Contains(err.Error(),"idempotency key already used"){c.JSON(409,gin.H{"error":"Ключ операции уже использован для другой суммы."});return};c.JSON(500,gin.H{"error":"Не удалось пополнить баланс."});return}
 c.JSON(200,gin.H{"ok":true,"duplicate":duplicate,"amount_cents":body.AmountCents,"reason":body.Reason})
}
func(s *Server)adminPayouts(c *gin.Context){
 var rows []models.PayoutRequest
 if err:=s.db.Order("created_at DESC").Limit(500).Find(&rows).Error;err!=nil{
  c.JSON(500,gin.H{"error":"Не удалось загрузить выплаты."});return
 }
 var key []byte
 if len(rows)>0{
  var err error
  key,err=secretbox.KeyFromEnv()
  if err!=nil{c.JSON(503,gin.H{"error":"Не настроен ключ расшифровки реквизитов выплат."});return}
 }
 items:=make([]gin.H,0,len(rows))
 for _,row:=range rows{
  recipient:=""
  if len(row.RecipientCiphertext)>0{
   plain,err:=secretbox.Decrypt(key,row.RecipientCiphertext)
   if err!=nil{c.JSON(500,gin.H{"error":"Не удалось расшифровать реквизиты одной из заявок."});return}
   recipient=string(plain)
  }
  items=append(items,gin.H{
   "id":row.ID,"user_id":row.UserID,"amount_cents":row.AmountCents,
   "bank_code":row.BankCode,"recipient":recipient,"status":row.Status,
   "created_at":row.CreatedAt,"updated_at":row.UpdatedAt,
  })
 }
 c.JSON(200,gin.H{"items":items})
}

func(s *Server)adminSetPayoutStatus(c *gin.Context){
 payoutID,err:=strconv.ParseUint(c.Param("id"),10,64);if err!=nil{c.JSON(400,gin.H{"error":"Некорректный ID выплаты."});return}
 var body struct{Status string `json:"status"`;Reason string `json:"reason"`};if c.ShouldBindJSON(&body)!=nil||(body.Status!="paid"&&body.Status!="rejected"){c.JSON(400,gin.H{"error":"Статус выплаты должен быть paid или rejected."});return}
 var payout models.PayoutRequest
 err=s.db.Transaction(func(tx *gorm.DB)error{
  if e:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).First(&payout,payoutID).Error;e!=nil{return e}
  if payout.Status==body.Status{return nil};if payout.Status!="pending"{return fmt.Errorf("payout is not pending")}
  if body.Status=="rejected"{
   var account models.User;if e:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).First(&account,payout.UserID).Error;e!=nil{return e}
   entry:=models.BalanceLedgerEntry{UserID:payout.UserID,IdempotencyKey:payout.IdempotencyKey+":refund",AmountCents:payout.AmountCents,Operation:"payout_refund"}
   result:=tx.Clauses(clause.OnConflict{DoNothing:true}).Create(&entry);if result.Error!=nil{return result.Error}
   if result.RowsAffected>0{account.BalanceCents+=payout.AmountCents;if e:=tx.Save(&account).Error;e!=nil{return e}}
  }
  payout.Status=body.Status;payout.UpdatedAt=time.Now().UTC();return tx.Save(&payout).Error
 })
 if err!=nil{if strings.Contains(err.Error(),"not pending"){c.JSON(409,gin.H{"error":"Эта выплата уже обработана."});return};c.JSON(500,gin.H{"error":"Не удалось изменить выплату."});return}
 c.JSON(200,gin.H{"id":payout.ID,"status":payout.Status,"reason":body.Reason})
}
func(s *Server)adminReferralEvents(c *gin.Context){var rows []models.ReferralEvent;if err:=s.db.Order("created_at DESC").Limit(500).Find(&rows).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось загрузить реферальные начисления."});return};c.JSON(200,gin.H{"items":rows})}
func(s *Server)adminSetReferralStatus(c *gin.Context){
 id,err:=strconv.ParseUint(c.Param("id"),10,64);if err!=nil{c.JSON(400,gin.H{"error":"Некорректный ID начисления."});return}
 var body struct{Status string `json:"status"`;RewardCents int64 `json:"reward_cents"`};if c.ShouldBindJSON(&body)!=nil||(body.Status!="approved"&&body.Status!="rejected"){c.JSON(400,gin.H{"error":"Статус должен быть approved или rejected."});return}
 var event models.ReferralEvent
 err=s.db.Transaction(func(tx *gorm.DB)error{
  if e:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).First(&event,id).Error;e!=nil{return e}
  if event.Status=="approved"&&body.Status=="approved"{if event.RewardCents!=body.RewardCents{return fmt.Errorf("approved reward cannot be changed")};return nil}
  if event.Status=="approved"||event.Status=="paid"{return fmt.Errorf("approved referral cannot be reversed here")}
  if body.Status=="approved"{
   if body.RewardCents<=0{return fmt.Errorf("reward amount must be positive")}
   var referred models.User
   if e:=tx.First(&referred,event.ReferredID).Error;e!=nil{return e}
   if !referred.IsActive||referred.EmailVerifiedAt==nil{return fmt.Errorf("referred account is not verified and active")}
   var referrer models.User;if e:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).First(&referrer,event.ReferrerID).Error;e!=nil{return e}
   entry:=models.BalanceLedgerEntry{UserID:event.ReferrerID,IdempotencyKey:fmt.Sprintf("referral:%d",event.ID),AmountCents:body.RewardCents,Operation:"referral_reward",Reason:"Реферальное начисление"}
   result:=tx.Clauses(clause.OnConflict{DoNothing:true}).Create(&entry);if result.Error!=nil{return result.Error}
   if result.RowsAffected>0{referrer.BalanceCents+=body.RewardCents;if e:=tx.Save(&referrer).Error;e!=nil{return e}}
   event.RewardCents=body.RewardCents
  }
  event.Status=body.Status;return tx.Save(&event).Error
 })
 if err!=nil{if strings.Contains(err.Error(),"cannot be changed")||strings.Contains(err.Error(),"cannot be reversed"){c.JSON(409,gin.H{"error":"Начисление уже обработано."});return};if strings.Contains(err.Error(),"positive"){c.JSON(400,gin.H{"error":"Сумма начисления должна быть положительной."});return};if strings.Contains(err.Error(),"not verified"){c.JSON(409,gin.H{"error":"Начисление можно одобрить только после подтверждения email приглашённым пользователем."});return};c.JSON(500,gin.H{"error":"Не удалось изменить начисление."});return}
 c.JSON(200,event)
}


func(s *Server)adminUserLedger(c *gin.Context){
 userID,err:=strconv.ParseUint(c.Param("id"),10,64)
 if err!=nil{c.JSON(400,gin.H{"error":"Некорректный ID пользователя."});return}
 var rows []models.BalanceLedgerEntry
 if err:=s.db.Where("user_id = ?",userID).Order("created_at DESC").Limit(500).Find(&rows).Error;err!=nil{
  c.JSON(500,gin.H{"error":"Не удалось загрузить историю баланса."});return
 }
 c.JSON(200,gin.H{"user_id":userID,"items":rows})
}
func(s *Server)adminUpdateUserActive(c *gin.Context){
 userID,err:=strconv.ParseUint(c.Param("id"),10,64)
 if err!=nil{c.JSON(400,gin.H{"error":"Некорректный ID пользователя."});return}
 var body struct{Active bool `json:"active"`}
 if c.ShouldBindJSON(&body)!=nil{c.JSON(400,gin.H{"error":"Не задано состояние пользователя."});return}
 err=s.db.Transaction(func(tx *gorm.DB)error{
  result:=tx.Model(&models.User{}).Where("id = ?",userID).Update("is_active",body.Active)
  if result.Error!=nil{return result.Error}
  if result.RowsAffected==0{return gorm.ErrRecordNotFound}
  if !body.Active{
   now:=time.Now().UTC()
   return tx.Model(&models.UserSession{}).Where("user_id = ? AND revoked_at IS NULL",userID).Update("revoked_at",&now).Error
  }
  return nil
 })
 if err!=nil{
  if err==gorm.ErrRecordNotFound{c.JSON(404,gin.H{"error":"Пользователь не найден."});return}
  c.JSON(500,gin.H{"error":"Не удалось изменить доступ пользователя."});return
 }
 c.JSON(200,gin.H{"user_id":userID,"active":body.Active})
}
