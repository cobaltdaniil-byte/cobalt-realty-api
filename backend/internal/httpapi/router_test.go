package httpapi

import (
 "net/http"
 "net/http/httptest"
 "strings"
 "testing"

 "github.com/gin-gonic/gin"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/config"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models"
)

func TestPasswordHash(t *testing.T){h,e:=passwordHash("test-password-with-sufficient-length");if e!=nil{t.Fatal(e)};if !passwordMatches("test-password-with-sufficient-length",h){t.Fatal("password rejected")};if passwordMatches("wrong-password",h){t.Fatal("wrong password accepted")}}
func TestTokenHash(t *testing.T){if len(tokenHash("test-token"))!=64{t.Fatal("unexpected hash length")};if tokenHash("test-token")=="test-token"{t.Fatal("raw token stored")}}
func TestNormalizeEmail(t *testing.T){
 got,err:=normalizeEmail("  User.Name+tag@Example.COM  ")
 if err!=nil{t.Fatal(err)}
 if got!="user.name+tag@example.com"{t.Fatalf("email was not normalized: %q",got)}
 if _,err:=normalizeEmail("not-an-email");err==nil{t.Fatal("invalid email was accepted")}
 if _,err:=normalizeEmail("User <user@example.com>");err==nil{t.Fatal("display-name format should not be accepted as account identifier")}
}


func TestPublicListingCoordinatesAreApproximateAndCRMCoordinatesRemainExact(t *testing.T){
 gin.SetMode(gin.TestMode)
 latitude:=55.123456
 longitude:=53.987654
 object:=models.PropertyObject{Latitude:&latitude,Longitude:&longitude}
 listing:=models.SourceListing{}
 publicContext,_:=gin.CreateTestContext(httptest.NewRecorder())
 publicDTO:=dtoForRequest(publicContext,object,listing)
 if publicDTO.Latitude==nil||publicDTO.Longitude==nil{t.Fatal("public listing coordinates are missing")}
 if *publicDTO.Latitude!=55.123||*publicDTO.Longitude!=53.988{
  t.Fatalf("public coordinates should be rounded to 3 decimals: %v, %v",*publicDTO.Latitude,*publicDTO.Longitude)
 }
 crmContext,_:=gin.CreateTestContext(httptest.NewRecorder())
 crmContext.Set("customer_api_key_id",uint64(7))
 crmDTO:=dtoForRequest(crmContext,object,listing)
 if crmDTO.Latitude==nil||crmDTO.Longitude==nil||*crmDTO.Latitude!=latitude||*crmDTO.Longitude!=longitude{
  t.Fatalf("CRM coordinates should remain exact: %v, %v",crmDTO.Latitude,crmDTO.Longitude)
 }
}

func TestBootstrapTokenMatching(t *testing.T){
 if !bootstrapTokenMatches("one-time-secret","one-time-secret"){t.Fatal("valid token was rejected")}
 if bootstrapTokenMatches("one-time-secret","wrong-secret"){t.Fatal("wrong token was accepted")}
 if bootstrapTokenMatches("",""){t.Fatal("empty bootstrap token must never authorize setup")}
 if bootstrapTokenMatches("one-time-secret",""){t.Fatal("empty supplied token must be rejected")}
}


func TestCatalogueAndListingDetailRequireVerifiedAccountSession(t *testing.T) {
 router := New(nil, config.Config{})
 for _, path := range []string{"/api/v1/listings", "/api/v1/listings/123"} {
  t.Run(path, func(t *testing.T) {
   recorder := httptest.NewRecorder()
   request := httptest.NewRequest(http.MethodGet, path, nil)
   router.ServeHTTP(recorder, request)
   if recorder.Code != http.StatusUnauthorized {
    t.Fatalf("expected unauthenticated request to return 401, got %d: %s", recorder.Code, recorder.Body.String())
   }
  })
 }
}


func TestCORSAllowsCRMAuthenticationHeaders(t *testing.T) {
 gin.SetMode(gin.TestMode)
 router := New(nil, config.Config{AllowedOrigins: []string{"https://crm.example"}})
 recorder := httptest.NewRecorder()
 request := httptest.NewRequest(http.MethodOptions, "/api/v1/integrations/listings", nil)
 request.Header.Set("Origin", "https://crm.example")
 request.Header.Set("Access-Control-Request-Method", "GET")
 request.Header.Set("Access-Control-Request-Headers", "authorization, x-api-key")
 router.ServeHTTP(recorder, request)
 if recorder.Code != http.StatusNoContent {
  t.Fatalf("expected CORS preflight 204, got %d", recorder.Code)
 }
 allowed := recorder.Header().Get("Access-Control-Allow-Headers")
 for _, header := range []string{"Authorization", "X-API-Key"} {
  if !strings.Contains(strings.ToLower(allowed), strings.ToLower(header)) {
   t.Fatalf("CORS does not allow %s: %q", header, allowed)
  }
 }
 if recorder.Header().Get("Access-Control-Allow-Origin") != "https://crm.example" {
  t.Fatalf("unexpected CORS origin: %q", recorder.Header().Get("Access-Control-Allow-Origin"))
 }
}


func TestListingGovernmentEligibilityBadgeMatchesFilterRule(t *testing.T) {
 rooms:=1
 year:=2000
 object:=models.PropertyObject{PropertyType:"apartment",DealType:"sale",Rooms:&rooms,YearBuilt:&year}
 listing:=models.SourceListing{SellerType:"private_owner"}
 if !dto(object,listing).GovernmentEligible {
  t.Fatal("matching one-room private-owner apartment built in 2000 should be marked")
 }
 year=1999
 if dto(object,listing).GovernmentEligible {
  t.Fatal("property built before 2000 must not be marked")
 }
 year=2000
 rooms=2
 if dto(object,listing).GovernmentEligible {
  t.Fatal("multi-room property must not be marked")
 }
 rooms=1
 listing.SellerType="agency"
 if dto(object,listing).GovernmentEligible {
  t.Fatal("agency listing must not be marked")
 }
 object.DealType="rent"
 listing.SellerType="private_owner"
 if dto(object,listing).GovernmentEligible {
  t.Fatal("rental listing must not be marked")
 }
}
