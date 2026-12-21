package httpapi

import (
 "net/http"
 "strconv"
 "strings"
 "time"

 "github.com/gin-gonic/gin"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models"
 "gorm.io/gorm"
)

func(s *Server)adminTickets(c *gin.Context){
 q:=s.db.Model(&models.SupportTicket{})
 if status:=strings.TrimSpace(c.Query("status"));status!=""{q=q.Where("status = ?",status)}
 if userID:=strings.TrimSpace(c.Query("user_id"));userID!=""{if id,e:=strconv.ParseUint(userID,10,64);e==nil{q=q.Where("user_id = ?",id)}}
 var total int64;if err:=q.Count(&total).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось выполнить поиск обращений."});return}
 var rows []models.SupportTicket;if err:=q.Order("updated_at DESC").Limit(200).Find(&rows).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось загрузить обращения."});return}
 c.JSON(200,gin.H{"items":rows,"total":total})
}
func(s *Server)adminTicketMessages(c *gin.Context){
 id,err:=strconv.ParseUint(c.Param("id"),10,64);if err!=nil{c.JSON(400,gin.H{"error":"Некорректное обращение."});return}
 var ticket models.SupportTicket;if err:=s.db.First(&ticket,id).Error;err!=nil{c.JSON(404,gin.H{"error":"Обращение не найдено."});return}
 var rows []models.SupportMessage;if err:=s.db.Where("ticket_id = ?",id).Order("created_at ASC").Limit(1000).Find(&rows).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось загрузить переписку."});return}
 c.JSON(200,gin.H{"ticket":ticket,"items":rows})
}
func(s *Server)adminReplyTicket(c *gin.Context){
 id,err:=strconv.ParseUint(c.Param("id"),10,64);if err!=nil{c.JSON(400,gin.H{"error":"Некорректное обращение."});return}
 var body struct{Message string `json:"message"`}
 if c.ShouldBindJSON(&body)!=nil||strings.TrimSpace(body.Message)==""||len(body.Message)>10000{c.JSON(400,gin.H{"error":"Введите сообщение."});return}
 author:=currentUser(c);var ticket models.SupportTicket;if err:=s.db.First(&ticket,id).Error;err!=nil{c.JSON(404,gin.H{"error":"Обращение не найдено."});return}
 if ticket.Status=="closed"{c.JSON(409,gin.H{"error":"Обращение закрыто."});return}
 message:=models.SupportMessage{TicketID:id,AuthorID:author.ID,Body:strings.TrimSpace(body.Message)}
 err=s.db.Transaction(func(tx *gorm.DB)error{
  if err:=tx.Create(&message).Error;err!=nil{return err}
  return tx.Model(&ticket).Updates(map[string]any{"status":"open","updated_at":time.Now().UTC()}).Error
 })
 if err!=nil{c.JSON(500,gin.H{"error":"Не удалось отправить ответ."});return};c.JSON(http.StatusCreated,message)
}
func(s *Server)adminSetTicketStatus(c *gin.Context){
 id,err:=strconv.ParseUint(c.Param("id"),10,64);if err!=nil{c.JSON(400,gin.H{"error":"Некорректное обращение."});return}
 var body struct{Status string `json:"status"`};if c.ShouldBindJSON(&body)!=nil||(body.Status!="open"&&body.Status!="pending"&&body.Status!="closed"){c.JSON(400,gin.H{"error":"Выберите статус open, pending или closed."});return}
 var ticket models.SupportTicket;if err:=s.db.First(&ticket,id).Error;err!=nil{c.JSON(404,gin.H{"error":"Обращение не найдено."});return}
 ticket.Status=body.Status;ticket.UpdatedAt=time.Now().UTC()
 if err:=s.db.Save(&ticket).Error;err!=nil{c.JSON(500,gin.H{"error":"Не удалось изменить статус."});return};c.JSON(200,ticket)
}
