package worker

import (
 "context"
 "encoding/json"
 "errors"
 "fmt"
 "log"
 "time"

 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/catalog"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/metrapi"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models"
)

func(w *Worker)ReconcileAll(ctx context.Context)error{
 if err:=w.syncFeedStates();err!=nil{return err}
 var searches []models.SavedSearch
 if err:=eligibleSearchQuery(w.DB).Order("saved_searches.created_at ASC").Find(&searches).Error;err!=nil{return err}
 if len(searches)==0{return nil}
 _,client,err:=w.metrapiClient();if err!=nil{return err}
 var failures []string
 for _,search:=range searches{
  select{case<-ctx.Done():return ctx.Err();default:}
  count,runErr:=w.ReconcileSearch(ctx,client,search)
  if runErr!=nil{failures=append(failures,fmt.Sprintf("search %d: %s",search.ID,runErr.Error()));continue}
  log.Printf("reconciliation completed search_id=%d matches=%d",search.ID,count)
 }
 if len(failures)>0{return fmt.Errorf("reconciliation completed with errors: %s",stringsJoin(failures,"; "))}
 return nil
}

func(w *Worker)ReconcileSearch(ctx context.Context,client *metrapi.Client,search models.SavedSearch)(int,error){
 started:=time.Now().UTC()
 state:=models.SavedSearchFeedState{SavedSearchID:search.ID}
 _=w.DB.First(&state,search.ID).Error
 sourceFilters:=metrapi.CleanFilters(decodeMap(search.Filters))
 if !hasGeography(sourceFilters)||catalog.IsNationwideFilters(sourceFilters){
  completed:=time.Now().UTC()
  state.LastReconcileAt=&completed;state.LastReconcileError="Telegram recovery requires a specific city or region; nationwide searches are disabled"
  _=w.DB.Save(&state).Error
  return 0,errors.New("nationwide or geography-free saved search is not eligible for recovery")
 }
 filters:=metrapi.TranslateFilters(decodeMap(search.Filters))
 now:=time.Now().UTC()
 lowerBound:=laterOf(now.Add(-24*time.Hour),search.CreatedAt.UTC(),enabledAt(search))
 filters["published_days"]=1
 cursor:="";seen:=map[string]bool{}
 matched:=0
 var resultErr error
 for page:=0;page<ReconcileMaxPages;page++{
  select{case<-ctx.Done():resultErr=ctx.Err();page=ReconcileMaxPages;continue;default:}
  var current models.SavedSearch
  if err:=w.DB.First(&current,search.ID).Error;err!=nil{resultErr=errors.New("saved search was deleted during reconciliation");break}
  if !searchEligible(w.DB,current)||!sameJSON(current.Filters,search.Filters)||!sameDatabaseTime(enabledAt(current),enabledAt(search)){resultErr=errors.New("saved search eligibility or filters changed during reconciliation");break}
  params:=metrapi.Query(filters,cursor,ReconcilePageLimit)
  response,err:=w.request(ctx,client,"/v1/items",params)
  if err!=nil{resultErr=err;break}
  items:=metrapi.Items(response)
  for _,item:=range items{
   if !catalog.SupportedItem(item)||!catalog.MatchSavedSearch(current.Filters,item){continue}
   city:=catalog.CanonicalCity(metrapi.String(item["locality"]));if city==""{city=catalog.CanonicalCity(metrapi.String(item["city_name"]))};if city==""{continue}
   published:=catalog.PublishedAt(item)
   if published==nil||published.Before(lowerBound)||published.After(now){continue}
   matched++
   if _,err:=w.persistItem(item);err!=nil{resultErr=err;break}
   if err:=w.enqueueDelivery(current,item,"reconcile");err!=nil{resultErr=err;break}
  }
  if resultErr!=nil{break}
  next:=metrapi.Cursor(response)
  if next==""||seen[next]||next==cursor{break}
  seen[next]=true;cursor=next
 }
 completed:=time.Now().UTC()
 if state.SavedSearchID==0{state.SavedSearchID=search.ID}
 state.LastReconcileAt=&completed
 state.LastReconcileCount=matched
 state.LastReconcileError=""
 if resultErr!=nil{state.LastReconcileError=truncate(resultErr.Error(),500)}
 if state.LastSuccessfulPollAt==nil&&state.SinceAt.IsZero(){state.SinceAt=started;state.FilterSnapshot,_=json.Marshal(filters)}
 if saveErr:=w.DB.Save(&state).Error;saveErr!=nil&&resultErr==nil{resultErr=saveErr}
 return matched,resultErr
}
