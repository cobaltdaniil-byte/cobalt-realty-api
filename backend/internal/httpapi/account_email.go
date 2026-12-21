package httpapi

import (
 "context"
 "fmt"
 "log"
 "net/mail"
 "net/url"
 "strconv"
 "strings"
 "time"

 "github.com/gin-gonic/gin"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/mailer"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/secretbox"
 "gorm.io/gorm"
 "gorm.io/gorm/clause"
)

const emailVerificationTTL=24*time.Hour
const passwordResetTTL=time.Hour

func normalizeEmail(value string)(string,error){
 value=strings.ToLower(strings.TrimSpace(value))
 address,err:=mail.ParseAddress(value)
 if err!=nil||address.Address!=value{return "",fmt.Errorf("invalid email address")}
 return value,nil
}

func(s *Server)issueEmailActionToken(userID uint64,purpose string,ttl time.Duration)(string,error){
 raw,err:=randomToken(32);if err!=nil{return "",err}
 now:=time.Now().UTC()
 token:=models.EmailActionToken{TokenHash:tokenHash(raw),UserID:userID,Purpose:purpose,ExpiresAt:now.Add(ttl),CreatedAt:now}
 err=s.db.Transaction(func(tx *gorm.DB)error{
  if err:=tx.Model(&models.EmailActionToken{}).
   Where("user_id = ? AND purpose = ? AND used_at IS NULL",userID,purpose).
   Update("used_at",now).Error;err!=nil{return err}
  return tx.Create(&token).Error
 })
 if err!=nil{return "",err}
 return raw,nil
}

func(s *Server)sendAccountEmail(ctx context.Context,to,subject,body string)error{
 names:=[]string{"smtp_host","smtp_port","smtp_username","smtp_password","smtp_from"}
 var settings []models.IntegrationSetting
 if err:=s.db.Where("name IN ?",names).Find(&settings).Error;err!=nil{return err}
 values:=map[string]string{}
 if len(settings)==0{return fmt.Errorf("SMTP integration is not configured")}
 key,err:=secretbox.KeyFromEnv();if err!=nil{return err}
 for _,row:=range settings{
  if len(row.Ciphertext)==0{continue}
  plain,err:=secretbox.Decrypt(key,row.Ciphertext);if err!=nil{return fmt.Errorf("decrypt SMTP setting %s: %w",row.Name,err)}
  values[row.Name]=strings.TrimSpace(string(plain))
 }
 port:=values["smtp_port"];if port==""{port="587"}
 if _,err:=strconv.Atoi(port);err!=nil{return fmt.Errorf("SMTP port is invalid")}
 cfg:=mailer.Config{
  Host:values["smtp_host"],Port:port,Username:values["smtp_username"],
  Password:values["smtp_password"],From:values["smtp_from"],
  ImplicitTLS:port=="465",Timeout:25*time.Second,
 }
 return mailer.Send(ctx,cfg,to,subject,body)
}

func(s *Server)sendVerificationEmail(u models.User)error{
 token,err:=s.issueEmailActionToken(u.ID,"verify_email",emailVerificationTTL);if err!=nil{return err}
 link:=strings.TrimRight(s.cfg.PublicBaseURL,"/")+"/verify-email/?token="+url.QueryEscape(token)
 body:="Здравствуйте, "+u.Name+"!\n\nПодтвердите адрес электронной почты Cobalt Realty, открыв ссылку:\n"+link+
  "\n\nСсылка действует 24 часа. Если вы не создавали аккаунт, просто проигнорируйте это письмо."
 return s.sendAccountEmail(context.Background(),u.Email,"Подтверждение email — Cobalt Realty",body)
}

func(s *Server)sendPasswordResetEmail(u models.User)error{
 token,err:=s.issueEmailActionToken(u.ID,"password_reset",passwordResetTTL);if err!=nil{return err}
 link:=strings.TrimRight(s.cfg.PublicBaseURL,"/")+"/reset-password/?token="+url.QueryEscape(token)
 body:="Здравствуйте, "+u.Name+"!\n\nЧтобы задать новый пароль Cobalt Realty, откройте ссылку:\n"+link+
  "\n\nСсылка действует 1 час. Если вы не запрашивали сброс пароля, проигнорируйте письмо."
 return s.sendAccountEmail(context.Background(),u.Email,"Сброс пароля — Cobalt Realty",body)
}

func(s *Server)requestEmailVerification(c *gin.Context){
 var body struct{Email string `json:"email"`}
 if c.ShouldBindJSON(&body)!=nil{c.JSON(400,gin.H{"error":"Укажите email."});return}
 email,err:=normalizeEmail(body.Email)
 if err!=nil{c.JSON(400,gin.H{"error":"Укажите корректный email."});return}
 // Rate-limit by IP rather than by account so the endpoint does not reveal
 // whether a submitted address belongs to a registered user.
 key:="verify:"+c.ClientIP()
 if s.locked(key){c.Header("Retry-After","900");c.JSON(429,gin.H{"error":"Слишком много запросов. Повторите позже."});return}
 var u models.User
 if s.db.Where("email = ?",email).First(&u).Error==nil&&u.EmailVerifiedAt==nil&&u.IsActive{
  if err:=s.sendVerificationEmail(u);err!=nil{log.Printf("email verification delivery failed: %v",err)}
 }
 s.fail(key)
 c.JSON(200,gin.H{"ok":true,"message":"Если аккаунт существует и email ещё не подтверждён, письмо будет отправлено."})
}

func(s *Server)verifyEmail(c *gin.Context){
 var body struct{Token string `json:"token"`}
 if c.ShouldBindJSON(&body)!=nil||strings.TrimSpace(body.Token)==""{c.JSON(400,gin.H{"error":"Ссылка подтверждения недействительна."});return}
 hash:=tokenHash(strings.TrimSpace(body.Token));now:=time.Now().UTC()
 var user models.User
 err:=s.db.Transaction(func(tx *gorm.DB)error{
  var token models.EmailActionToken
  if err:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).
   Where("token_hash = ? AND purpose = ? AND used_at IS NULL AND expires_at > ?",hash,"verify_email",now).
   First(&token).Error;err!=nil{return err}
  if err:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).First(&user,token.UserID).Error;err!=nil{return err}
  if !user.IsActive{return fmt.Errorf("account disabled")}
  if user.EmailVerifiedAt==nil{
   if err:=tx.Model(&user).Update("email_verified_at",now).Error;err!=nil{return err}
   user.EmailVerifiedAt=&now
  }
  token.UsedAt=&now
  return tx.Save(&token).Error
 })
 if err!=nil{c.JSON(400,gin.H{"error":"Ссылка подтверждения истекла или уже использована. Запросите новое письмо."});return}
 if !s.makeSession(c,user){return}
 c.JSON(200,gin.H{"ok":true,"message":"Email подтверждён. Аккаунт активирован."})
}

func(s *Server)requestPasswordReset(c *gin.Context){
 var body struct{Email string `json:"email"`}
 if c.ShouldBindJSON(&body)!=nil{c.JSON(400,gin.H{"error":"Укажите email."});return}
 email,err:=normalizeEmail(body.Email)
 if err!=nil{c.JSON(400,gin.H{"error":"Укажите корректный email."});return}
 key:="password-reset:"+c.ClientIP()
 if s.locked(key){c.Header("Retry-After","900");c.JSON(429,gin.H{"error":"Слишком много запросов. Повторите позже."});return}
 var u models.User
 if s.db.Where("email = ? AND is_active = ?",email,true).First(&u).Error==nil&&u.EmailVerifiedAt!=nil{
  if err:=s.sendPasswordResetEmail(u);err!=nil{log.Printf("password reset email delivery failed: %v",err)}
 }
 s.fail(key)
 c.JSON(200,gin.H{"ok":true,"message":"Если аккаунт с таким email существует, инструкция по сбросу будет отправлена."})
}

func(s *Server)resetPassword(c *gin.Context){
 var body struct{Token string `json:"token"`;Password string `json:"password"`}
 if c.ShouldBindJSON(&body)!=nil||strings.TrimSpace(body.Token)==""||len(body.Password)<10||len(body.Password)>200{
  c.JSON(400,gin.H{"error":"Укажите действительную ссылку и пароль длиной от 10 до 200 символов."});return
 }
 encodedPassword,err:=passwordHash(body.Password);if err!=nil{c.JSON(500,gin.H{"error":"Не удалось сохранить новый пароль."});return}
 hash:=tokenHash(strings.TrimSpace(body.Token));now:=time.Now().UTC()
 err=s.db.Transaction(func(tx *gorm.DB)error{
  var token models.EmailActionToken
  if err:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).
   Where("token_hash = ? AND purpose = ? AND used_at IS NULL AND expires_at > ?",hash,"password_reset",now).
   First(&token).Error;err!=nil{return err}
  var u models.User
  if err:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).First(&u,token.UserID).Error;err!=nil{return err}
  if !u.IsActive||u.EmailVerifiedAt==nil{return fmt.Errorf("account unavailable")}
  if err:=tx.Model(&u).Update("password_hash",encodedPassword).Error;err!=nil{return err}
  if err:=tx.Model(&models.UserSession{}).Where("user_id = ? AND revoked_at IS NULL",u.ID).Update("revoked_at",now).Error;err!=nil{return err}
  token.UsedAt=&now
  if err:=tx.Save(&token).Error;err!=nil{return err}
  return tx.Model(&models.EmailActionToken{}).
   Where("user_id = ? AND purpose = ? AND used_at IS NULL AND token_hash <> ?",u.ID,"password_reset",hash).
   Update("used_at",now).Error
 })
 if err!=nil{c.JSON(400,gin.H{"error":"Ссылка сброса истекла или уже использована. Запросите новую."});return}
 c.JSON(200,gin.H{"ok":true,"message":"Пароль изменён. Войдите с новым паролем."})
}

func(s *Server)adminDiagnosticsEmail(c *gin.Context){
 u:=currentUser(c)
 ctx,cancel:=context.WithTimeout(c.Request.Context(),30*time.Second);defer cancel()
 err:=s.sendAccountEmail(ctx,u.Email,"Проверка почтовой интеграции — Cobalt Realty",
  "Почтовая интеграция Cobalt Realty настроена и отправляет сообщения.")
 if err!=nil{c.JSON(502,gin.H{"ok":false,"error":err.Error()});return}
 c.JSON(200,gin.H{"ok":true,"sent_to":u.Email,"sent_at":time.Now().UTC()})
}
