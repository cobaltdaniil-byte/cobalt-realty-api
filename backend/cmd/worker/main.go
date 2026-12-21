package main

import (
 "context"
 "log"
 "os"
 "os/signal"
 "syscall"
 "time"

 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/config"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/worker"
 "gorm.io/driver/mysql"
 "gorm.io/gorm"
)

func main(){
 cfg,err:=config.Load()
 if err!=nil{log.Fatal(err)}
 var db *gorm.DB
 ready:=false
 for attempt:=0;attempt<60;attempt++{
  db,err=gorm.Open(mysql.Open(cfg.MySQLDSN),&gorm.Config{})
  if err==nil{
   sqlDB,e:=db.DB()
   if e==nil&&sqlDB.Ping()==nil&&workerSchemaReady(db){ready=true;break}
  }
  time.Sleep(time.Second)
 }
 if !ready{log.Fatalf("MySQL schema did not become ready: %v",err)}
 sqlDB,err:=db.DB()
 if err!=nil{log.Fatal(err)}
 sqlDB.SetMaxOpenConns(20)
 sqlDB.SetMaxIdleConns(5)
 sqlDB.SetConnMaxLifetime(3*time.Minute)

 service:=worker.New(db,cfg.MetrapiBaseURL,cfg.PublicBaseURL)
 ctx,stop:=signal.NotifyContext(context.Background(),os.Interrupt,syscall.SIGTERM)
 defer stop()
 process:=os.Getenv("WORKER_PROCESS")
 log.Printf("Cobalt Realty background process started: %s",process)
 switch process{
 case "feed":service.RunFeedReader(ctx)
 case "telegram":service.RunTelegramDispatcher(ctx)
 case "reconcile":service.RunReconciler(ctx)
 case "", "all":service.Run(ctx)
 default:log.Fatalf("unknown WORKER_PROCESS=%q",process)
 }
}

func workerSchemaReady(db *gorm.DB)bool{
 required:=[]any{
  &models.User{},&models.SavedSearch{},&models.SavedSearchFeedState{},
  &models.Subscription{},&models.TelegramLink{},&models.TelegramDelivery{},
  &models.TelegramUserDeliveryState{},&models.IntegrationSetting{},&models.RealtyWorkerState{},
 }
 for _,model:=range required{if !db.Migrator().HasTable(model){return false}}
 if !db.Migrator().HasColumn(&models.SavedSearchFeedState{},"ReconcileLeaseOwner")||
  !db.Migrator().HasColumn(&models.SavedSearchFeedState{},"ReconcileLeaseUntil"){return false}
 var count int64
 return db.Model(&models.RealtyWorkerState{}).Where("id = ?",1).Count(&count).Error==nil&&count==1
}
