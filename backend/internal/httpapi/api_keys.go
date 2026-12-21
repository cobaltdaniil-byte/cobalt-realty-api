package httpapi

import (
 "net/http"
 "strconv"
 "strings"
 "time"

 "github.com/gin-gonic/gin"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models"
)

func(s *Server)listAPIKeys(c *gin.Context){
 u:=currentUser(c)
 var rows []models.CustomerAPIKey
 if err:=s.db.Where("user_id = ?",u.ID).Order("created_at DESC").Limit(100).Find(&rows).Error;err!=nil{
  c.JSON(500,gin.H{"error":"Не удалось загрузить API-ключи."});return
 }
 c.JSON(200,gin.H{"items":rows})
}

func(s *Server)createAPIKey(c *gin.Context){
 u:=currentUser(c)
 var body struct{Name string `json:"name"`}
 if c.ShouldBindJSON(&body)!=nil{c.JSON(400,gin.H{"error":"Укажите название API-ключа."});return}
 name:=strings.TrimSpace(body.Name)
 if name==""||len(name)>80{c.JSON(400,gin.H{"error":"Название должно содержать от 1 до 80 символов."});return}
 var active int64
 if err:=s.db.Model(&models.CustomerAPIKey{}).Where("user_id = ? AND revoked_at IS NULL",u.ID).Count(&active).Error;err!=nil{
  c.JSON(500,gin.H{"error":"Не удалось проверить лимит ключей."});return
 }
 if active>=10{c.JSON(409,gin.H{"error":"Можно создать не более 10 активных API-ключей."});return}
 random,err:=randomToken(32);if err!=nil{c.JSON(500,gin.H{"error":"Не удалось создать API-ключ."});return}
 token:="cbr_live_"+random
 prefix:=token[:16]
 row:=models.CustomerAPIKey{UserID:u.ID,Name:name,Prefix:prefix,KeyHash:tokenHash(token),CreatedAt:time.Now().UTC()}
 if err:=s.db.Create(&row).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось сохранить API-ключ."});return}
 c.JSON(http.StatusCreated,gin.H{
  "item":gin.H{"id":row.ID,"name":row.Name,"prefix":row.Prefix,"created_at":row.CreatedAt},
  "key":token,
  "message":"Скопируйте ключ сейчас. Полное значение больше не будет показано.",
 })
}

func(s *Server)revokeAPIKey(c *gin.Context){
 u:=currentUser(c)
 id,err:=strconv.ParseUint(c.Param("id"),10,64)
 if err!=nil{c.JSON(400,gin.H{"error":"Некорректный ID API-ключа."});return}
 now:=time.Now().UTC()
 result:=s.db.Model(&models.CustomerAPIKey{}).
  Where("id = ? AND user_id = ? AND revoked_at IS NULL",id,u.ID).
  Update("revoked_at",now)
 if result.Error!=nil{c.JSON(500,gin.H{"error":"Не удалось отозвать API-ключ."});return}
 if result.RowsAffected==0{c.JSON(404,gin.H{"error":"Активный API-ключ не найден."});return}
 c.JSON(200,gin.H{"id":id,"revoked_at":now})
}

func(s *Server)customerAPIKeyAuth()gin.HandlerFunc{
 return func(c *gin.Context){
  raw:=strings.TrimSpace(c.GetHeader("X-API-Key"))
  if raw==""{
   authorization:=strings.TrimSpace(c.GetHeader("Authorization"))
   if len(authorization)>7&&strings.EqualFold(authorization[:7],"Bearer "){raw=strings.TrimSpace(authorization[7:])}
  }
  if !strings.HasPrefix(raw,"cbr_live_"){
   c.AbortWithStatusJSON(401,gin.H{"error":"Требуется действующий CRM API-ключ."});return
  }
  var key models.CustomerAPIKey
  if s.db.Where("key_hash = ? AND revoked_at IS NULL",tokenHash(raw)).First(&key).Error!=nil{
   c.AbortWithStatusJSON(401,gin.H{"error":"API-ключ недействителен или отозван."});return
  }
  var u models.User
  if s.db.First(&u,key.UserID).Error!=nil||!u.IsActive||u.EmailVerifiedAt==nil{
   c.AbortWithStatusJSON(403,gin.H{"error":"Аккаунт недоступен для интеграций."});return
  }
  now:=time.Now().UTC()
  if err:=s.db.Model(&models.CustomerAPIKey{}).Where("id = ?",key.ID).Update("last_used_at",now).Error;err!=nil{
   c.AbortWithStatusJSON(500,gin.H{"error":"Не удалось зафиксировать использование API-ключа."});return
  }
  c.Set("user",u)
  c.Set("customer_api_key_id",key.ID)
  c.Next()
 }
}
