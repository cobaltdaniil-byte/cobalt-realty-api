package httpapi

import (
 "crypto/subtle"
 "net/http"
 "strconv"
 "strings"
 "time"

 "github.com/gin-gonic/gin"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models"
 "gorm.io/gorm"
 "gorm.io/gorm/clause"
)

func bootstrapTokenMatches(configured,received string)bool{
 if strings.TrimSpace(configured)==""||strings.TrimSpace(received)==""{return false}
 return subtle.ConstantTimeCompare([]byte(configured),[]byte(received))==1
}

func(s *Server)bootstrapAdmin(c *gin.Context){
 var body struct{
  Name string `json:"name"`
  Email string `json:"email"`
  Password string `json:"password"`
  Token string `json:"token"`
 }
 if c.ShouldBindJSON(&body)!=nil{c.JSON(400,gin.H{"error":"Проверьте форму создания администратора."});return}
 if strings.TrimSpace(s.cfg.AdminBootstrapToken)==""{
  c.JSON(503,gin.H{"error":"Первичная настройка администратора отключена на сервере."});return
 }
 lockKey:="admin-bootstrap:"+c.ClientIP()
 if s.locked(lockKey){c.Header("Retry-After","900");c.JSON(429,gin.H{"error":"Слишком много попыток. Повторите позже."});return}
 if !bootstrapTokenMatches(s.cfg.AdminBootstrapToken,body.Token){
  s.fail(lockKey);c.JSON(401,gin.H{"error":"Токен первичной настройки неверен."});return
 }
 email,err:=normalizeEmail(body.Email)
 if err!=nil||strings.TrimSpace(body.Name)==""||len(body.Name)>120||len(body.Password)<12||len(body.Password)>200{
  c.JSON(400,gin.H{"error":"Укажите имя, корректный email и пароль от 12 до 200 символов."});return
 }
 hash,err:=passwordHash(body.Password);if err!=nil{c.JSON(500,gin.H{"error":"Не удалось создать администратора."});return}
 verifiedAt:=time.Now().UTC()
 account:=models.User{Email:email,Name:strings.TrimSpace(body.Name),PasswordHash:hash,Theme:"system",IsAdmin:true,IsActive:true,EmailVerifiedAt:&verifiedAt}
 err=s.db.Transaction(func(tx *gorm.DB)error{
  marker:=models.IntegrationSetting{Name:"admin_bootstrap_state"}
  if err:=tx.Clauses(clause.OnConflict{
   Columns:[]clause.Column{{Name:"name"}},
   DoNothing:true,
  }).Create(&marker).Error;err!=nil{return err}
  if err:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).
   Where("name = ?","admin_bootstrap_state").First(&marker).Error;err!=nil{return err}
  if marker.PublicValue=="completed"{return gorm.ErrRecordNotFound}
  var count int64
  if err:=tx.Model(&models.User{}).Where("is_admin = ?",true).Count(&count).Error;err!=nil{return err}
  if count>0{
   marker.PublicValue="completed"
   if err:=tx.Save(&marker).Error;err!=nil{return err}
   return gorm.ErrRecordNotFound
  }
  if err:=tx.Create(&account).Error;err!=nil{return err}
  marker.PublicValue="completed"
  return tx.Save(&marker).Error
 })
 if err!=nil{
  if err==gorm.ErrRecordNotFound{c.JSON(409,gin.H{"error":"Первый администратор уже создан. Используйте обычный вход."});return}
  c.JSON(409,gin.H{"error":"Не удалось создать администратора. Возможно, email уже зарегистрирован."});return
 }
 s.clear(lockKey)
 c.JSON(http.StatusCreated,gin.H{
  "id":account.ID,"email":account.Email,"name":account.Name,"is_admin":true,
  "email_verified":true,
  "message":"Первый администратор создан. Войдите в панель и настройте SMTP для подтверждения email остальных пользователей.",
 })
}

func(s *Server)adminAdmins(c *gin.Context){
 var accounts []models.User
 if err:=s.db.Where("is_admin = ?",true).Order("created_at ASC").Limit(100).Find(&accounts).Error;err!=nil{
  c.JSON(500,gin.H{"error":"Не удалось загрузить список администраторов."});return
 }
 items:=make([]gin.H,0,len(accounts))
 for _,account:=range accounts{
  items=append(items,gin.H{
   "id":account.ID,"name":account.Name,"email":account.Email,
   "is_active":account.IsActive,"email_verified_at":account.EmailVerifiedAt,
   "created_at":account.CreatedAt,
  })
 }
 c.JSON(200,gin.H{"items":items})
}

func(s *Server)adminCreate(c *gin.Context){
 var body struct{Name string `json:"name"`;Email string `json:"email"`;Password string `json:"password"`}
 if c.ShouldBindJSON(&body)!=nil{c.JSON(400,gin.H{"error":"Проверьте форму администратора."});return}
 email,err:=normalizeEmail(body.Email)
 if err!=nil||strings.TrimSpace(body.Name)==""||len(body.Name)>120||len(body.Password)<12||len(body.Password)>200{
  c.JSON(400,gin.H{"error":"Укажите имя, корректный email и пароль от 12 до 200 символов."});return
 }
 hash,err:=passwordHash(body.Password);if err!=nil{c.JSON(500,gin.H{"error":"Не удалось создать администратора."});return}
 account:=models.User{Email:email,Name:strings.TrimSpace(body.Name),PasswordHash:hash,Theme:"system",IsAdmin:true,IsActive:true}
 if err:=s.db.Create(&account).Error;err!=nil{c.JSON(409,gin.H{"error":"Не удалось создать администратора. Возможно, email уже зарегистрирован."});return}
 emailSent:=true
 if err:=s.sendVerificationEmail(account);err!=nil{emailSent=false}
 c.JSON(http.StatusCreated,gin.H{
  "id":account.ID,"name":account.Name,"email":account.Email,
  "is_admin":true,"email_sent":emailSent,
  "message":map[bool]string{true:"Администратор создан. Подтвердите email перед первым входом.",false:"Учётная запись создана, но SMTP не отправил письмо. Повторите отправку после настройки почты."}[emailSent],
 })
}

func(s *Server)adminSetRole(c *gin.Context){
 id,err:=strconv.ParseUint(c.Param("id"),10,64)
 if err!=nil{c.JSON(400,gin.H{"error":"Некорректный ID администратора."});return}
 var body struct{IsAdmin bool `json:"is_admin"`}
 if c.ShouldBindJSON(&body)!=nil{c.JSON(400,gin.H{"error":"Не указана новая роль."});return}
 actor:=currentUser(c)
 if actor.ID==id&&!body.IsAdmin{
  c.JSON(409,gin.H{"error":"Нельзя снять административную роль у собственной текущей сессии."});return
 }
 var account models.User
 err=s.db.Transaction(func(tx *gorm.DB)error{
  if err:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).First(&account,id).Error;err!=nil{return err}
  if account.IsAdmin==body.IsAdmin{return nil}
  if !body.IsAdmin{
   var count int64
   if err:=tx.Model(&models.User{}).Where("is_admin = ?",true).Count(&count).Error;err!=nil{return err}
   if count<=1{return gorm.ErrRecordNotFound}
  }
  account.IsAdmin=body.IsAdmin
  account.UpdatedAt=time.Now().UTC()
  return tx.Save(&account).Error
 })
 if err!=nil{
  if err==gorm.ErrRecordNotFound{c.JSON(409,gin.H{"error":"Нельзя удалить последнего администратора, либо администратор не найден."});return}
  c.JSON(500,gin.H{"error":"Не удалось изменить роль."});return
 }
 c.JSON(200,gin.H{"id":account.ID,"is_admin":account.IsAdmin})
}
