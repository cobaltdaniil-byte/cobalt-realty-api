package worker

import (
 "context"
 "errors"
 "fmt"
 "log"
 "time"

 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/catalog"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/metrapi"
 "github.com/cobaltdaniil-byte/cobalt-realty-api/backend/internal/models"
 "gorm.io/gorm"
 "gorm.io/gorm/clause"
)

func(w *Worker)ReconcileAll(ctx context.Context)error{
 if err:=w.syncFeedStates();err!=nil{return err}
 var searches []models.SavedSearch
 if err:=eligibleSearchQuery(w.DB).Order("saved_searches.created_at ASC").Find(&searches).Error;err!=nil{return err}
 if len(searches)==0{return nil}
 _,client,err:=w.metrapiClient()
 if err!=nil{return err}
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

func(w *Worker)reconcileLeaseDuration()time.Duration{
 duration:=time.Duration(ReconcileMaxPages)*(w.metrapiPacingInterval()+30*time.Second)+time.Minute
 if duration<ReconcileLeaseDuration{return ReconcileLeaseDuration}
 return duration
}
func(w *Worker)claimReconcileLease(search models.SavedSearch)(bool,error){
 now:=time.Now().UTC()
 claimed:=false
 err:=w.DB.Transaction(func(tx *gorm.DB)error{
  var state models.SavedSearchFeedState
  err:=tx.Clauses(clause.Locking{Strength:"UPDATE"}).First(&state,search.ID).Error
  if errors.Is(err,gorm.ErrRecordNotFound){
   state=models.SavedSearchFeedState{
    SavedSearchID:search.ID,
    FilterSnapshot:cleanFilterJSON(search.Filters),
    SinceAt:searchStart(search),
    NextPollAt:now,
   }
   if err:=tx.Create(&state).Error;err!=nil{return err}
  }else if err!=nil{return err}
  if state.ReconcileLeaseUntil!=nil&&state.ReconcileLeaseUntil.After(now)&&state.ReconcileLeaseOwner!=w.OwnerID{
   return nil
  }
  expires:=now.Add(w.reconcileLeaseDuration())
  state.ReconcileLeaseOwner=w.OwnerID
  state.ReconcileLeaseUntil=&expires
  claimed=true
  return tx.Save(&state).Error
 })
 return claimed,err
}

func(w *Worker)renewReconcileLease(searchID uint64)error{
 now:=time.Now().UTC()
 result:=w.DB.Model(&models.SavedSearchFeedState{}).
  Where("saved_search_id = ? AND reconcile_lease_owner = ? AND reconcile_lease_until > ?",searchID,w.OwnerID,now).
  Update("reconcile_lease_until",now.Add(w.reconcileLeaseDuration()))
 if result.Error!=nil{return result.Error}
 if result.RowsAffected==0{return errors.New("reconciliation lease expired or was claimed by another worker")}
 return nil
}

func(w *Worker)releaseReconcileLease(searchID uint64){
 _=w.DB.Model(&models.SavedSearchFeedState{}).
  Where("saved_search_id = ? AND reconcile_lease_owner = ?",searchID,w.OwnerID).
  Updates(map[string]any{"reconcile_lease_owner":"","reconcile_lease_until":nil}).Error
}

func(w *Worker)ReconcileSearch(ctx context.Context,client *metrapi.Client,search models.SavedSearch)(int,error){
 sourceFilters:=metrapi.CleanFilters(decodeMap(search.Filters))
 if !hasGeography(sourceFilters)||catalog.IsNationwideFilters(sourceFilters){
  now:=time.Now().UTC()
  state:=models.SavedSearchFeedState{SavedSearchID:search.ID,FilterSnapshot:cleanFilterJSON(search.Filters),SinceAt:searchStart(search),NextPollAt:now}
  _=w.DB.FirstOrCreate(&state,models.SavedSearchFeedState{SavedSearchID:search.ID}).Error
  _=w.DB.Model(&models.SavedSearchFeedState{}).Where("saved_search_id = ?",search.ID).
   Updates(map[string]any{"last_reconcile_at":now,"last_reconcile_error":"Telegram recovery requires a specific city or region; nationwide searches are disabled"}).Error
  return 0,errors.New("nationwide or geography-free saved search is not eligible for recovery")
 }
 claimed,err:=w.claimReconcileLease(search)
 if err!=nil{return 0,err}
 if !claimed{return 0,nil}
 defer w.releaseReconcileLease(search.ID)

 started:=time.Now().UTC()
 filters:=metrapi.TranslateFilters(decodeMap(search.Filters))
 lowerBound:=laterOf(started.Add(-24*time.Hour),search.CreatedAt.UTC(),enabledAt(search))
 // Push the exact cutoff to Metrapi as well as validating published_at locally.
 filters["date_from"]=lowerBound.Format(time.RFC3339Nano)
 filters["date_to"]=started.Format(time.RFC3339Nano)
 delete(filters,"published_days")

 cursor:=""
 seen:=map[string]bool{}
 matched:=0
 var resultErr error
 for page:=0;page<ReconcileMaxPages;page++{
  select{
  case<-ctx.Done():
   resultErr=ctx.Err()
   page=ReconcileMaxPages
   continue
  default:
  }
  if err:=w.renewReconcileLease(search.ID);err!=nil{resultErr=err;break}
  var current models.SavedSearch
  if err:=w.DB.First(&current,search.ID).Error;err!=nil{resultErr=errors.New("saved search was deleted during reconciliation");break}
  if !searchEligible(w.DB,current)||!sameJSON(cleanFilterJSON(current.Filters),cleanFilterJSON(search.Filters))||
   !sameDatabaseTime(enabledAt(current),enabledAt(search)){
   resultErr=errors.New("saved search eligibility or filters changed during reconciliation")
   break
  }
  params:=metrapi.Query(filters,cursor,ReconcilePageLimit)
  response,err:=w.request(ctx,client,"/v1/items",params)
  if err!=nil{resultErr=err;break}
  items:=metrapi.Items(response)
  for _,item:=range items{
   if !catalog.SupportedItem(item)||!catalog.MatchSavedSearch(current.Filters,item){continue}
   city:=catalog.CanonicalCity(metrapi.String(item["locality"]))
   if city==""{city=catalog.CanonicalCity(metrapi.String(item["city_name"]))}
   if city==""{continue}
   published:=catalog.PublishedAt(item)
   if published==nil||published.Before(lowerBound)||published.After(started){continue}
   matched++
   if _,err:=w.persistItem(item);err!=nil{resultErr=err;break}
   if err:=w.enqueueDelivery(current,item,"reconcile");err!=nil{resultErr=err;break}
  }
  if resultErr!=nil{break}
  next:=metrapi.Cursor(response)
  if next==""||seen[next]||next==cursor{break}
  seen[next]=true
  cursor=next
 }

 // A concurrent edit after the last page must still be reflected in diagnostics.
 var latest models.SavedSearch
 if err:=w.DB.First(&latest,search.ID).Error;err!=nil{
  if resultErr==nil{resultErr=errors.New("saved search was deleted during reconciliation")}
 }else if !searchEligible(w.DB,latest)||!sameJSON(cleanFilterJSON(latest.Filters),cleanFilterJSON(search.Filters))||
  !sameDatabaseTime(enabledAt(latest),enabledAt(search)){
  if resultErr==nil{resultErr=errors.New("saved search eligibility or filters changed during reconciliation")}
 }
 completed:=time.Now().UTC()
 updates:=map[string]any{
  "last_reconcile_at":completed,
  "last_reconcile_count":matched,
  "last_reconcile_error":"",
 }
 if resultErr!=nil{updates["last_reconcile_error"]=truncate(resultErr.Error(),500)}
 result:=w.DB.Model(&models.SavedSearchFeedState{}).
  Where("saved_search_id = ? AND reconcile_lease_owner = ?",search.ID,w.OwnerID).
  Updates(updates)
 if result.Error!=nil&&resultErr==nil{resultErr=result.Error}
 if result.RowsAffected==0&&resultErr==nil{resultErr=errors.New("reconciliation lease was lost before diagnostics were saved")}
 return matched,resultErr
}
