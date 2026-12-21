package httpapi
import("crypto/hmac";"math";"crypto/rand";"crypto/sha256";"encoding/base64";"encoding/json";"fmt";"net/http";"strconv";"strings";"sync";"time";"github.com/gin-gonic/gin";"github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/config";"github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/domain";"github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models";"gorm.io/gorm")
const cookieName="cobalt_session";const sessionTTL=14*24*time.Hour
type Server struct{db *gorm.DB;cfg config.Config;mu sync.Mutex;failed map[string][]time.Time}
type listingDTO struct{ID uint64 `json:"id"`;Title string `json:"title"`;City string `json:"city"`;Address string `json:"address,omitempty"`;PropertyType string `json:"property_type"`;DealType string `json:"deal_type"`;Price int64 `json:"price"`;Currency string `json:"currency"`;Area *float64 `json:"area,omitempty"`;Latitude *float64 `json:"latitude,omitempty"`;Longitude *float64 `json:"longitude,omitempty"`;Rooms *int `json:"rooms,omitempty"`;YearBuilt *int `json:"year_built,omitempty"`;Floor *int `json:"floor,omitempty"`;FloorsTotal *int `json:"floors_total,omitempty"`;Source string `json:"source"`;SellerType string `json:"seller_type"`;Photos []string `json:"photos"`;OriginalURL string `json:"original_url,omitempty"`;Status string `json:"status"`;GovernmentEligible bool `json:"government_eligible"`;PriceHistory []models.ListingPriceHistory `json:"price_history,omitempty"`}
func New(db *gorm.DB,cfg config.Config)*gin.Engine{s:=&Server{db:db,cfg:cfg,failed:map[string][]time.Time{}};gin.SetMode(gin.ReleaseMode);r:=gin.New();r.Use(gin.Recovery(),gin.Logger(),s.cors(),s.originGuard());r.GET("/health",func(c *gin.Context){d,e:=db.DB();if e!=nil||d.Ping()!=nil{c.JSON(503,gin.H{"status":"unavailable"});return};c.JSON(200,gin.H{"status":"ok","service":"cobalt-realty-api"})});v:=r.Group("/api/v1");v.GET("/listings",s.auth(),s.listings);v.GET("/integrations/listings",s.customerAPIKeyAuth(),s.listings);v.GET("/integrations/listings/:id",s.customerAPIKeyAuth(),s.listing);v.GET("/listings/:id",s.auth(),s.listing);a:=v.Group("/account");a.POST("/register",s.register);a.POST("/login",s.login(false));a.POST("/email/verification/send",s.requestEmailVerification);a.POST("/email/verify",s.verifyEmail);a.POST("/password/forgot",s.requestPasswordReset);a.POST("/password/reset",s.resetPassword);a.POST("/logout",s.logout);a.GET("/me",s.auth(),s.me);a.GET("/api-keys",s.auth(),s.listAPIKeys);a.POST("/api-keys",s.auth(),s.createAPIKey);a.DELETE("/api-keys/:id",s.auth(),s.revokeAPIKey);a.PATCH("/profile",s.auth(),s.updateProfile);a.GET("/saved-searches",s.auth(),s.saved);a.POST("/saved-searches",s.auth(),s.save);a.DELETE("/saved-searches/:id",s.auth(),s.deleteSaved);a.PUT("/saved-searches/:id",s.auth(),s.updateSavedSearch);a.PATCH("/saved-searches/:id/notifications",s.auth(),s.toggleSavedSearchNotifications);a.GET("/telegram",s.auth(),s.telegramStatus);a.POST("/telegram/link-code",s.auth(),s.createTelegramLinkCode);a.PATCH("/telegram/notifications",s.auth(),s.toggleTelegramNotifications);a.DELETE("/telegram",s.auth(),s.unlinkTelegram);a.GET("/partner",s.auth(),s.partnerProfile);a.GET("/partner/payouts",s.auth(),s.partnerPayouts);a.POST("/partner/payouts",s.auth(),s.createPayout);a.GET("/favorites",s.auth(),s.favorites);a.POST("/favorites/:id",s.auth(),s.addFavorite);a.DELETE("/favorites/:id",s.auth(),s.removeFavorite);a.GET("/tickets",s.auth(),s.tickets);a.POST("/tickets",s.auth(),s.createTicket);a.GET("/tickets/:id/messages",s.auth(),s.ticketMessages);a.POST("/tickets/:id/messages",s.auth(),s.replyTicket);v.POST("/admin/login",s.login(true));v.POST("/admin/bootstrap",s.bootstrapAdmin);admin:=v.Group("/admin");admin.Use(s.auth(),s.requireAdmin());admin.GET("/admins",s.adminAdmins);admin.POST("/admins",s.adminCreate);admin.PATCH("/admins/:id/role",s.adminSetRole);admin.GET("/integrations",s.adminIntegrations);admin.PUT("/integrations",s.updateAdminIntegrations);admin.POST("/diagnostics/telegram",s.adminDiagnosticsTelegram);admin.POST("/diagnostics/email",s.adminDiagnosticsEmail);admin.POST("/diagnostics/metrapi",s.adminDiagnosticsMetrapi);admin.GET("/notifications/searches",s.adminNotificationSearches);admin.GET("/users",s.adminUsers);admin.POST("/users/:id/topups",s.adminTopup);admin.GET("/users/:id/ledger",s.adminUserLedger);admin.PATCH("/users/:id/active",s.adminUpdateUserActive);admin.GET("/users/:id/notification-queue",s.adminUserNotificationQueue);admin.DELETE("/users/:id/notification-queue",s.clearUserNotificationQueue);admin.PUT("/users/:id/subscription",s.adminSetSubscription);admin.GET("/payouts",s.adminPayouts);admin.PATCH("/payouts/:id/status",s.adminSetPayoutStatus);admin.GET("/referrals",s.adminReferralEvents);admin.PATCH("/referrals/:id/status",s.adminSetReferralStatus);admin.GET("/tickets",s.adminTickets);admin.GET("/tickets/:id/messages",s.adminTicketMessages);admin.POST("/tickets/:id/messages",s.adminReplyTicket);admin.PATCH("/tickets/:id/status",s.adminSetTicketStatus);return r}
func(s *Server)cors()gin.HandlerFunc{allowed:=map[string]bool{};for _,x:=range s.cfg.AllowedOrigins{allowed[x]=true};return func(c *gin.Context){o:=strings.TrimRight(c.GetHeader("Origin"),"/");if allowed[o]&&o!=""{c.Header("Access-Control-Allow-Origin",o);c.Header("Access-Control-Allow-Credentials","true");c.Header("Vary","Origin");c.Header("Access-Control-Allow-Headers","Content-Type, X-Request-ID, Authorization, X-API-Key");c.Header("Access-Control-Allow-Methods","GET, POST, PUT, PATCH, DELETE, OPTIONS")};if c.Request.Method=="OPTIONS"{c.AbortWithStatus(204);return};c.Next()}}
func(s *Server)originGuard()gin.HandlerFunc{allowed:=map[string]bool{};for _,x:=range s.cfg.AllowedOrigins{allowed[x]=true};return func(c *gin.Context){switch c.Request.Method{case "POST","PUT","PATCH","DELETE":o:=strings.TrimRight(c.GetHeader("Origin"),"/");if c.Request.Method!=""&&c.Request.Header.Get("Cookie")!=""&&(o==""||!allowed[o]){c.AbortWithStatusJSON(403,gin.H{"error":"Источник запроса не разрешён."});return}};c.Next()}}
func(s *Server)auth()gin.HandlerFunc{return func(c *gin.Context){raw,e:=c.Cookie(cookieName);if e!=nil||raw==""{c.AbortWithStatusJSON(401,gin.H{"error":"Требуется вход в аккаунт."});return};var ss models.UserSession;if s.db.Where("token_hash = ? AND revoked_at IS NULL AND expires_at > ?",tokenHash(raw),time.Now().UTC()).First(&ss).Error!=nil{c.AbortWithStatusJSON(401,gin.H{"error":"Сессия недействительна или истекла."});return};var u models.User;if s.db.First(&u,ss.UserID).Error!=nil||!u.IsActive||u.EmailVerifiedAt==nil{c.AbortWithStatusJSON(401,gin.H{"error":"Аккаунт недоступен."});return};c.Set("user",u);c.Next()}}
func user(c *gin.Context)models.User{x,_:=c.Get("user");return x.(models.User)}
func(s *Server)register(c *gin.Context){
 var b struct{
  Name string `json:"name"`
  Email string `json:"email"`
  Password string `json:"password"`
  ReferralCode string `json:"referral_code"`
 }
 if c.ShouldBindJSON(&b)!=nil{c.JSON(400,gin.H{"error":"Проверьте форму."});return}
 b.Name=strings.TrimSpace(b.Name)
 email,err:=normalizeEmail(b.Email)
 if err!=nil{c.JSON(400,gin.H{"error":"Укажите корректный email."});return}
 if b.Name==""||len(b.Name)>120||len(b.Password)<10||len(b.Password)>200{
  c.JSON(400,gin.H{"error":"Укажите имя и пароль от 10 до 200 символов."});return
 }
 lockKey:="register:"+c.ClientIP()+"|"+email
 if s.locked(lockKey){c.Header("Retry-After","900");c.JSON(429,gin.H{"error":"Слишком много попыток. Повторите позже."});return}
 encodedPassword,err:=passwordHash(b.Password)
 if err!=nil{c.JSON(500,gin.H{"error":"Не удалось создать аккаунт."});return}
 u:=models.User{Email:email,Name:b.Name,PasswordHash:encodedPassword,Theme:"system",IsActive:true}
 err=s.db.Transaction(func(tx *gorm.DB)error{
  if err:=tx.Create(&u).Error;err!=nil{return err}
  referralCode:=strings.ToUpper(strings.TrimSpace(b.ReferralCode))
  if referralCode!=""{
   var profile models.ReferralProfile
   lookupErr:=tx.Where("code = ?",referralCode).First(&profile).Error
   if lookupErr==nil&&profile.UserID!=u.ID{
    event:=models.ReferralEvent{ReferrerID:profile.UserID,ReferredID:u.ID,Status:"registered"}
    if err:=tx.Create(&event).Error;err!=nil{return err}
   }else if lookupErr!=nil&&lookupErr!=gorm.ErrRecordNotFound{return lookupErr}
  }
  return nil
 })
 if err!=nil{
  s.fail(lockKey)
  c.JSON(409,gin.H{"error":"Не удалось создать аккаунт. Проверьте email и повторите попытку."})
  return
 }
 s.clear(lockKey)
 if err:=s.sendVerificationEmail(u);err!=nil{
  c.JSON(http.StatusCreated,gin.H{
   "id":u.ID,"email":u.Email,"name":u.Name,"email_verification_required":true,
   "email_sent":false,"message":"Аккаунт создан. Письмо подтверждения пока не отправлено. Повторите отправку после настройки почты.",
  })
  return
 }
 c.JSON(http.StatusCreated,gin.H{
  "id":u.ID,"email":u.Email,"name":u.Name,"email_verification_required":true,
  "email_sent":true,"message":"Аккаунт создан. Проверьте почту и подтвердите адрес перед входом.",
 })
}

func(s *Server)login(admin bool)gin.HandlerFunc{return func(c *gin.Context){
 var b struct{Email string `json:"email"`;Password string `json:"password"`}
 if c.ShouldBindJSON(&b)!=nil{c.JSON(400,gin.H{"error":"Проверьте email и пароль."});return}
 email,err:=normalizeEmail(b.Email)
 if err!=nil{c.JSON(401,gin.H{"error":"Неверные данные для входа."});return}
 key:=c.ClientIP()+"|"+email
 if s.locked(key){c.Header("Retry-After","900");c.JSON(429,gin.H{"error":"Слишком много попыток. Повторите позже."});return}
 var u models.User
 if s.db.Where("email = ?",email).First(&u).Error!=nil||!u.IsActive||
  !passwordMatches(b.Password,u.PasswordHash)||(admin&&!u.IsAdmin){
  s.fail(key);c.JSON(401,gin.H{"error":"Неверные данные для входа."});return
 }
 if u.EmailVerifiedAt==nil{
  c.JSON(403,gin.H{"code":"email_verification_required","error":"Сначала подтвердите email. При необходимости запросите новое письмо."})
  return
 }
 s.clear(key)
 if !s.makeSession(c,u){return}
 c.JSON(200,gin.H{"id":u.ID,"email":u.Email,"name":u.Name,"is_admin":u.IsAdmin})
}}

func(s *Server)makeSession(c *gin.Context,u models.User)bool{t,e:=randomToken(32);if e!=nil{c.JSON(500,gin.H{"error":"Не удалось создать сессию."});return false};exp:=time.Now().UTC().Add(sessionTTL);if s.db.Create(&models.UserSession{UserID:u.ID,TokenHash:tokenHash(t),ExpiresAt:exp}).Error!=nil{c.JSON(500,gin.H{"error":"Не удалось сохранить сессию."});return false};c.SetSameSite(http.SameSiteStrictMode);c.SetCookie(cookieName,t,int(sessionTTL.Seconds()),"/",s.cfg.SessionDomain,s.cfg.SessionSecure,true);return true}
func(s *Server)logout(c *gin.Context){if t,e:=c.Cookie(cookieName);e==nil{now:=time.Now().UTC();s.db.Model(&models.UserSession{}).Where("token_hash = ?",tokenHash(t)).Update("revoked_at",&now)};c.SetCookie(cookieName,"",-1,"/",s.cfg.SessionDomain,s.cfg.SessionSecure,true);c.Status(204)}
func(s *Server)me(c *gin.Context){
 u:=user(c)
 var subscription models.Subscription
 hasSubscription:=s.db.Where("user_id = ?",u.ID).Order("updated_at DESC").First(&subscription).Error==nil
 active:=hasSubscription&&subscription.Status=="active"&&(subscription.ExpiresAt==nil||subscription.ExpiresAt.After(time.Now().UTC()))
 var expiresAt *time.Time
 if hasSubscription{expiresAt=subscription.ExpiresAt}
 c.JSON(200,gin.H{"id":u.ID,"email":u.Email,"name":u.Name,"city":u.City,"theme":u.Theme,"is_admin":u.IsAdmin,"balance_cents":u.BalanceCents,"subscription":gin.H{"status":subscription.Status,"active":active,"expires_at":expiresAt}})
}
func(s *Server)listings(c *gin.Context){q:=s.db.Model(&models.PropertyObject{}).Joins("JOIN source_listings sl ON sl.property_object_id = property_objects.id").Where("sl.status = ?","active");if v:=strings.TrimSpace(c.Query("city"));v!=""{q=q.Where("property_objects.city LIKE ?","%"+v+"%")} ;if v:=strings.TrimSpace(c.Query("region"));v!=""{q=q.Where("property_objects.region LIKE ?","%"+v+"%")};if v:=strings.TrimSpace(c.Query("address"));v!=""{q=q.Where("property_objects.address LIKE ?","%"+v+"%")};for k,col:=range map[string]string{"property_type":"property_objects.property_type","deal_type":"property_objects.deal_type","source":"sl.source","seller_type":"sl.seller_type"}{if v:=c.Query(k);v!=""{q=q.Where(col+" = ?",strings.ToLower(v))}};if v:=c.Query("rooms");v!=""{if n,e:=strconv.Atoi(v);e==nil{q=q.Where("property_objects.rooms = ?",n)}};for key,op:=range map[string]string{"min_price":">=","max_price":"<=","min_area":">=","max_area":"<=","year_from":">=","year_to":"<="}{if v:=c.Query(key);v!=""{col:="sl.price";if strings.Contains(key,"area"){col="property_objects.area"};if strings.Contains(key,"year"){col="property_objects.year_built"};if strings.Contains(key,"area"){n,e:=strconv.ParseFloat(v,64);if e==nil&&n>=0{q=q.Where(col+op+" ?",n)}}else{n,e:=strconv.ParseInt(v,10,64);if e==nil&&n>=0{q=q.Where(col+op+" ?",n)}}}};if c.Query("government")=="true"||c.Query("private_owner_only")=="true"{q=q.Where("sl.seller_type = ?","private_owner")};if c.Query("government")=="true"{q=q.Where("property_objects.property_type = ? AND property_objects.deal_type = ? AND property_objects.rooms = 1 AND property_objects.year_built BETWEEN 2000 AND ?","apartment","sale",time.Now().Year())};
 if qtext:=strings.TrimSpace(c.Query("q"));qtext!=""{
  like:="%"+strings.ToLower(qtext)+"%"
  q=q.Where("LOWER(property_objects.address) LIKE ? OR LOWER(property_objects.city) LIKE ? OR LOWER(sl.title) LIKE ? OR LOWER(sl.description) LIKE ?",like,like,like,like)
 }
 lat,latErr:=strconv.ParseFloat(c.Query("latitude"),64)
 lon,lonErr:=strconv.ParseFloat(c.Query("longitude"),64)
 radius,radiusErr:=strconv.ParseFloat(c.Query("radius_km"),64)
 if latErr==nil&&lonErr==nil&&radiusErr==nil&&lat>=-90&&lat<=90&&lon>=-180&&lon<=180&&radius>0&&radius<=500{
  distance:="6371 * ACOS(LEAST(1, GREATEST(-1, COS(RADIANS(?))*COS(RADIANS(property_objects.latitude))*COS(RADIANS(property_objects.longitude)-RADIANS(?))+SIN(RADIANS(?))*SIN(RADIANS(property_objects.latitude)))))"
  q=q.Where("property_objects.latitude IS NOT NULL AND property_objects.longitude IS NOT NULL AND "+distance+" <= ?",lat,lon,lat,radius)
 }
 
 var total int64;if q.Distinct("property_objects.id").Count(&total).Error!=nil{c.JSON(500,gin.H{"error":"Не удалось выполнить поиск."});return};limit:=24;if n,e:=strconv.Atoi(c.Query("limit"));e==nil&&n>0{limit=min(n,100)};offset:=0;if n,e:=strconv.Atoi(c.Query("offset"));e==nil&&n>0{offset=n};var objects []models.PropertyObject;err:=q.Distinct("property_objects.id").Order("property_objects.created_at DESC").Preload("SourceListings",func(tx *gorm.DB)*gorm.DB{return tx.Where("status = ?","active").Order("last_seen_at DESC")}).Limit(limit).Offset(offset).Find(&objects).Error;if err!=nil{c.JSON(500,gin.H{"error":"Не удалось загрузить каталог."});return};items:=make([]listingDTO,0,len(objects));for _,o:=range objects{if len(o.SourceListings)>0{items=append(items,dtoForRequest(c,o,o.SourceListings[0]))}};c.JSON(200,gin.H{"items":items,"total":total,"limit":limit,"offset":offset})}
func(s *Server)listing(c *gin.Context){id,e:=strconv.ParseUint(c.Param("id"),10,64);if e!=nil{c.JSON(400,gin.H{"error":"Некорректный идентификатор."});return};var o models.PropertyObject;if s.db.Preload("SourceListings",func(tx *gorm.DB)*gorm.DB{return tx.Order("last_seen_at DESC")}).Preload("SourceListings.PriceHistory",func(tx *gorm.DB)*gorm.DB{return tx.Order("observed_at ASC")}).First(&o,id).Error!=nil||len(o.SourceListings)==0{c.JSON(404,gin.H{"error":"Объявление не найдено."});return};d:=dtoForRequest(c,o,o.SourceListings[0]);d.PriceHistory=o.SourceListings[0].PriceHistory;c.JSON(200,d)}
func dtoForRequest(c *gin.Context,o models.PropertyObject,l models.SourceListing)listingDTO{
 d:=dto(o,l)
 if _,exact:=c.Get("customer_api_key_id");!exact{
  if d.Latitude!=nil{rounded:=math.Round(*d.Latitude*1000)/1000;d.Latitude=&rounded}
  if d.Longitude!=nil{rounded:=math.Round(*d.Longitude*1000)/1000;d.Longitude=&rounded}
 }
 return d
}
func dto(o models.PropertyObject,l models.SourceListing)listingDTO{var photos []string;_ = json.Unmarshal(l.PhotosJSON,&photos);if photos==nil{photos=[]string{}};title:=l.Title;if title==""{title=o.PropertyType+" в "+o.City};return listingDTO{ID:o.ID,Title:title,City:o.City,Address:o.Address,PropertyType:o.PropertyType,DealType:o.DealType,Price:l.Price,Currency:l.Currency,Area:o.Area,Latitude:o.Latitude,Longitude:o.Longitude,Rooms:o.Rooms,YearBuilt:o.YearBuilt,Floor:o.Floor,FloorsTotal:o.FloorsTotal,Source:l.Source,SellerType:l.SellerType,Photos:photos,OriginalURL:l.OriginalURL,Status:l.Status,GovernmentEligible:domain.GovernmentEligible(o.PropertyType,o.DealType,o.Rooms,o.YearBuilt,l.SellerType,time.Now().Year())}}
func(s *Server)saved(c *gin.Context){var rows []models.SavedSearch;if s.db.Where("user_id = ?",user(c).ID).Order("created_at DESC").Find(&rows).Error!=nil{c.JSON(500,gin.H{"error":"Не удалось загрузить поиски."});return};c.JSON(200,gin.H{"items":rows})}
func(s *Server)save(c *gin.Context){var b struct{Name string `json:"name"`;Filters json.RawMessage `json:"filters"`};if c.ShouldBindJSON(&b)!=nil||strings.TrimSpace(b.Name)==""||len(b.Name)>120||len(b.Filters)==0||!json.Valid(b.Filters){c.JSON(400,gin.H{"error":"Укажите название и корректные фильтры."});return};r:=models.SavedSearch{UserID:user(c).ID,Name:strings.TrimSpace(b.Name),Filters:b.Filters};if s.db.Create(&r).Error!=nil{c.JSON(409,gin.H{"error":"Поиск с таким названием уже существует."});return};c.JSON(201,r)}
func(s *Server)deleteSaved(c *gin.Context){id,e:=strconv.ParseUint(c.Param("id"),10,64);if e!=nil{c.JSON(400,gin.H{"error":"Некорректный идентификатор."});return};r:=s.db.Where("id = ? AND user_id = ?",id,user(c).ID).Delete(&models.SavedSearch{});if r.Error!=nil{c.JSON(500,gin.H{"error":"Не удалось удалить поиск."});return};if r.RowsAffected==0{c.JSON(404,gin.H{"error":"Поиск не найден."});return};c.Status(204)}
func(s *Server)favorites(c *gin.Context){var r []models.Favorite;if s.db.Where("user_id = ?",user(c).ID).Order("created_at DESC").Find(&r).Error!=nil{c.JSON(500,gin.H{"error":"Не удалось загрузить избранное."});return};c.JSON(200,gin.H{"items":r})}
func(s *Server)addFavorite(c *gin.Context){id,e:=strconv.ParseUint(c.Param("id"),10,64);if e!=nil{c.JSON(400,gin.H{"error":"Некорректный объект."});return};r:=models.Favorite{UserID:user(c).ID,PropertyObjectID:id};if s.db.FirstOrCreate(&r,models.Favorite{UserID:r.UserID,PropertyObjectID:id}).Error!=nil{c.JSON(500,gin.H{"error":"Не удалось добавить в избранное."});return};c.JSON(201,r)}
func(s *Server)removeFavorite(c *gin.Context){id,e:=strconv.ParseUint(c.Param("id"),10,64);if e!=nil{c.JSON(400,gin.H{"error":"Некорректный объект."});return};s.db.Where("user_id = ? AND property_object_id = ?",user(c).ID,id).Delete(&models.Favorite{});c.Status(204)}
func(s *Server)tickets(c *gin.Context){var rows []models.SupportTicket;if s.db.Where("user_id = ?",user(c).ID).Order("updated_at DESC").Find(&rows).Error!=nil{c.JSON(500,gin.H{"error":"Не удалось загрузить обращения."});return};c.JSON(200,gin.H{"items":rows})}
func(s *Server)createTicket(c *gin.Context){var b struct{Subject string `json:"subject"`;Message string `json:"message"`};if c.ShouldBindJSON(&b)!=nil||strings.TrimSpace(b.Subject)==""||strings.TrimSpace(b.Message)==""||len(b.Subject)>200||len(b.Message)>10000{c.JSON(400,gin.H{"error":"Заполните тему и сообщение."});return};var t models.SupportTicket;e:=s.db.Transaction(func(tx *gorm.DB)error{t=models.SupportTicket{UserID:user(c).ID,Subject:strings.TrimSpace(b.Subject),Status:"open"};if e:=tx.Create(&t).Error;e!=nil{return e};return tx.Create(&models.SupportMessage{TicketID:t.ID,AuthorID:user(c).ID,Body:strings.TrimSpace(b.Message)}).Error});if e!=nil{c.JSON(500,gin.H{"error":"Не удалось создать обращение."});return};c.JSON(201,t)}
func(s *Server)locked(k string)bool{s.mu.Lock();defer s.mu.Unlock();cut:=time.Now().Add(-15*time.Minute);v:=s.failed[k][:0];for _,t:=range s.failed[k]{if t.After(cut){v=append(v,t)}};s.failed[k]=v;return len(v)>=8}
func(s *Server)fail(k string){s.mu.Lock();defer s.mu.Unlock();s.failed[k]=append(s.failed[k],time.Now())}
func(s *Server)clear(k string){s.mu.Lock();defer s.mu.Unlock();delete(s.failed,k)}
func randomToken(n int)(string,error){b:=make([]byte,n);_,e:=rand.Read(b);return base64.RawURLEncoding.EncodeToString(b),e}
func tokenHash(v string)string{h:=sha256.Sum256([]byte(v));return fmt.Sprintf("%x",h)}
func passwordHash(v string)(string,error){salt:=make([]byte,16);if _,e:=rand.Read(salt);e!=nil{return "",e};sum:=pbkdf2([]byte(v),salt,310000,32);return "pbkdf2_sha256$310000$"+base64.RawStdEncoding.EncodeToString(salt)+"$"+base64.RawStdEncoding.EncodeToString(sum),nil}
func passwordMatches(v,encoded string)bool{p:=strings.Split(encoded,"$");if len(p)!=4||p[0]!="pbkdf2_sha256"{return false};n,e:=strconv.Atoi(p[1]);if e!=nil||n<100000||n>1000000{return false};salt,e1:=base64.RawStdEncoding.DecodeString(p[2]);want,e2:=base64.RawStdEncoding.DecodeString(p[3]);if e1!=nil||e2!=nil{return false};return hmac.Equal(pbkdf2([]byte(v),salt,n,len(want)),want)}
func pbkdf2(pass,salt []byte,iter,length int)[]byte{var out []byte;for block:=uint32(1);len(out)<length;block++{m:=hmac.New(sha256.New,pass);m.Write(salt);m.Write([]byte{byte(block>>24),byte(block>>16),byte(block>>8),byte(block)});u:=m.Sum(nil);t:=append([]byte(nil),u...);for i:=1;i<iter;i++{m=hmac.New(sha256.New,pass);m.Write(u);u=m.Sum(nil);for j:=range t{t[j]^=u[j]}};out=append(out,t...)};return out}

func currentUser(c *gin.Context) models.User { return user(c) }
