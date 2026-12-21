package models

import (
 "encoding/json"
 "time"
 "gorm.io/gorm"
)

type User struct {
 ID uint64 `gorm:"primaryKey" json:"id"`
 Email string `gorm:"size:320;uniqueIndex;not null" json:"email"`
 Name string `gorm:"size:120;not null" json:"name"`
 PasswordHash string `gorm:"size:160;not null" json:"-"`
 City string `gorm:"size:160" json:"city"`
 Theme string `gorm:"size:20;not null;default:system" json:"theme"`
 EmailVerifiedAt *time.Time `json:"email_verified_at,omitempty"`
 IsAdmin bool `gorm:"not null;default:false" json:"is_admin"`
 IsActive bool `gorm:"not null;default:true" json:"is_active"`
 BalanceCents int64 `gorm:"not null;default:0" json:"balance_cents"`
 CreatedAt time.Time
 UpdatedAt time.Time
 DeletedAt gorm.DeletedAt `gorm:"index" json:"-"`
}
type UserSession struct { ID uint64 `gorm:"primaryKey"`; UserID uint64 `gorm:"index;not null"`; TokenHash string `gorm:"size:64;uniqueIndex;not null"`; ExpiresAt time.Time `gorm:"index;not null"`; RevokedAt *time.Time; CreatedAt time.Time }
type CustomerAPIKey struct { ID uint64 `gorm:"primaryKey" json:"id"`; UserID uint64 `gorm:"index;not null" json:"user_id"`; Name string `gorm:"size:80;not null" json:"name"`; Prefix string `gorm:"size:24;index;not null" json:"prefix"`; KeyHash string `gorm:"size:64;uniqueIndex;not null" json:"-"`; LastUsedAt *time.Time `json:"last_used_at,omitempty"`; RevokedAt *time.Time `gorm:"index" json:"revoked_at,omitempty"`; CreatedAt time.Time `json:"created_at"` }
type Subscription struct { ID uint64 `gorm:"primaryKey" json:"id"`; UserID uint64 `gorm:"uniqueIndex;not null" json:"user_id"`; Status string `gorm:"size:24;index;not null;default:inactive" json:"status"`; ExpiresAt *time.Time `gorm:"index" json:"expires_at,omitempty"`; UpdatedAt time.Time }
type PropertyObject struct {
 ID uint64 `gorm:"primaryKey" json:"id"`
 CanonicalKey string `gorm:"size:190;uniqueIndex" json:"-"`
 City string `gorm:"size:160;index" json:"city"`
 Region string `gorm:"size:160;index" json:"region"`
 District string `gorm:"size:160;index" json:"district,omitempty"`
 Address string `gorm:"size:500" json:"address"`
 PropertyType string `gorm:"size:24;index" json:"property_type"`
 DealType string `gorm:"size:16;index" json:"deal_type"`
 Rooms *int `json:"rooms,omitempty"`
 Area *float64 `json:"area,omitempty"`
 YearBuilt *int `gorm:"index" json:"year_built,omitempty"`
 Floor *int `json:"floor,omitempty"`
 FloorsTotal *int `json:"floors_total,omitempty"`
 Latitude *float64 `json:"latitude,omitempty"`
 Longitude *float64 `json:"longitude,omitempty"`
 CreatedAt time.Time `gorm:"index" json:"created_at"`
 UpdatedAt time.Time
 SourceListings []SourceListing `gorm:"foreignKey:PropertyObjectID" json:"source_listings,omitempty"`
}
type SourceListing struct {
 ID uint64 `gorm:"primaryKey" json:"id"`
 PropertyObjectID uint64 `gorm:"index;not null" json:"property_object_id"`
 Source string `gorm:"size:32;index;uniqueIndex:ux_source_listing;not null" json:"source"`
 SourceListingID string `gorm:"size:190;uniqueIndex:ux_source_listing;not null" json:"source_listing_id"`
 OriginalURL string `gorm:"size:2048" json:"original_url"`
 Title string `gorm:"size:500" json:"title"`
 Description string `gorm:"type:text" json:"description"`
 Price int64 `gorm:"not null;index" json:"price"`
 Currency string `gorm:"size:8;not null;default:RUB" json:"currency"`
 SellerType string `gorm:"size:32;index" json:"seller_type"`
 SellerLabel string `gorm:"size:160" json:"seller_label,omitempty"`
 Status string `gorm:"size:24;index;not null;default:active" json:"status"`
 PhotosJSON json.RawMessage `gorm:"type:json" json:"-"`
 MetadataJSON json.RawMessage `gorm:"type:json" json:"-"`
 EventSequence string `gorm:"size:160;index" json:"-"`
 GroupID string `gorm:"size:120;index" json:"group_id,omitempty"`
 RemovedAt *time.Time `json:"removed_at,omitempty"`
 PublishedAt *time.Time `gorm:"index" json:"published_at,omitempty"`
 FirstSeenAt time.Time
 LastSeenAt time.Time `gorm:"index"`
 CreatedAt time.Time
 UpdatedAt time.Time
 PriceHistory []ListingPriceHistory `gorm:"foreignKey:SourceListingID;references:ID" json:"price_history,omitempty"`
}
type ListingPriceHistory struct { ID uint64 `gorm:"primaryKey" json:"id"`; SourceListingID uint64 `gorm:"uniqueIndex:ux_source_price_observation;not null" json:"source_listing_id"`; Price int64 `gorm:"uniqueIndex:ux_source_price_observation;not null" json:"price"`; ObservedAt time.Time `gorm:"uniqueIndex:ux_source_price_observation;index;not null" json:"observed_at"` }
type SavedSearch struct {
 ID uint64 `gorm:"primaryKey" json:"id"`
 UserID uint64 `gorm:"uniqueIndex:ux_saved_search_name;not null" json:"user_id"`
 Name string `gorm:"size:120;uniqueIndex:ux_saved_search_name;not null" json:"name"`
 Filters json.RawMessage `gorm:"type:json;not null" json:"filters"`
 NotificationsEnabled bool `gorm:"not null;default:false;index" json:"notifications_enabled"`
 NotificationsEnabledAt *time.Time `json:"notifications_enabled_at,omitempty"`
 CreatedAt time.Time
 UpdatedAt time.Time
}
type SavedSearchFeedState struct {
 SavedSearchID uint64 `gorm:"primaryKey"`
 FilterSnapshot json.RawMessage `gorm:"type:json;not null"`
 SinceAt time.Time `gorm:"not null"`
 Cursor string `gorm:"type:text"`
 NextPollAt time.Time `gorm:"index;not null"`
 LeaseOwner string `gorm:"size:100;index"`
 LeaseUntil *time.Time `gorm:"index"`
 LastError string `gorm:"size:500"`
 LastSuccessfulPollAt *time.Time
 LastEventAt *time.Time
 LastEventCount int
 LastReconcileAt *time.Time
 LastReconcileCount int
 LastReconcileError string `gorm:"size:500"`
 ReconcileLeaseOwner string `gorm:"size:100;index"`
 ReconcileLeaseUntil *time.Time `gorm:"index"`
 UpdatedAt time.Time
}
type Favorite struct { ID uint64 `gorm:"primaryKey" json:"id"`; UserID uint64 `gorm:"uniqueIndex:ux_user_favorite;not null" json:"user_id"`; PropertyObjectID uint64 `gorm:"uniqueIndex:ux_user_favorite;not null" json:"property_object_id"`; CreatedAt time.Time }
type SupportTicket struct { ID uint64 `gorm:"primaryKey" json:"id"`; UserID uint64 `gorm:"index;not null" json:"user_id"`; Subject string `gorm:"size:200;not null" json:"subject"`; Status string `gorm:"size:24;index;not null;default:open" json:"status"`; CreatedAt time.Time; UpdatedAt time.Time }
type SupportMessage struct { ID uint64 `gorm:"primaryKey" json:"id"`; TicketID uint64 `gorm:"index;not null" json:"ticket_id"`; AuthorID uint64 `gorm:"not null" json:"author_id"`; Body string `gorm:"type:text;not null" json:"body"`; CreatedAt time.Time }
type ReferralProfile struct { ID uint64 `gorm:"primaryKey" json:"id"`; UserID uint64 `gorm:"uniqueIndex;not null" json:"user_id"`; Code string `gorm:"size:32;uniqueIndex;not null" json:"code"`; CreatedAt time.Time }
type ReferralEvent struct { ID uint64 `gorm:"primaryKey" json:"id"`; ReferrerID uint64 `gorm:"index;not null" json:"referrer_id"`; ReferredID uint64 `gorm:"uniqueIndex;not null" json:"referred_id"`; Status string `gorm:"size:24;not null" json:"status"`; RewardCents int64 `gorm:"not null;default:0" json:"reward_cents"`; CreatedAt time.Time }
type BalanceLedgerEntry struct { ID uint64 `gorm:"primaryKey" json:"id"`; UserID uint64 `gorm:"index;not null" json:"user_id"`; IdempotencyKey string `gorm:"size:120;uniqueIndex;not null" json:"idempotency_key"`; AmountCents int64 `gorm:"not null" json:"amount_cents"`; Operation string `gorm:"size:32;not null" json:"operation"`; Reason string `gorm:"size:240" json:"reason,omitempty"`; CreatedAt time.Time }
type PayoutRequest struct { ID uint64 `gorm:"primaryKey" json:"id"`; UserID uint64 `gorm:"index;not null" json:"user_id"`; IdempotencyKey string `gorm:"size:120;uniqueIndex;not null" json:"idempotency_key"`; AmountCents int64 `gorm:"not null" json:"amount_cents"`; BankCode string `gorm:"size:40;not null" json:"bank_code"`; RecipientCiphertext []byte `gorm:"type:blob;not null" json:"-"`; Status string `gorm:"size:24;index;not null;default:pending" json:"status"`; CreatedAt time.Time; UpdatedAt time.Time }
type IntegrationSetting struct { ID uint64 `gorm:"primaryKey"`; Name string `gorm:"size:80;uniqueIndex;not null"`; Ciphertext []byte `gorm:"type:blob"`; PublicValue string `gorm:"size:160"`; UpdatedAt time.Time }
type RealtyWorkerState struct { ID uint64 `gorm:"primaryKey"`; TelegramUpdateOffset *int64; LastMetrapiRequestAt *time.Time; CooldownUntil *time.Time; LastError string `gorm:"size:500"`; UpdatedAt time.Time }
type TelegramLink struct { UserID uint64 `gorm:"primaryKey"`; ChatID string `gorm:"size:80;uniqueIndex;not null"`; Username string `gorm:"size:80"`; FirstName string `gorm:"size:120"`; Enabled bool `gorm:"not null;default:true;index"`; NotificationsEnabled bool `gorm:"not null;default:true"`; LinkedAt time.Time }
type TelegramLinkToken struct { TokenHash string `gorm:"primaryKey;size:64"`; UserID uint64 `gorm:"index;not null"`; ExpiresAt time.Time `gorm:"index;not null"`; UsedAt *time.Time; CreatedAt time.Time }
type TelegramUserDeliveryState struct { UserID uint64 `gorm:"primaryKey"`; NextAllowedAt *time.Time; UpdatedAt time.Time }
type TelegramDelivery struct {
 ID uint64 `gorm:"primaryKey"`
 UserID uint64 `gorm:"uniqueIndex:ux_telegram_user_dedup;index;not null"`
 DedupKey string `gorm:"size:190;uniqueIndex:ux_telegram_user_dedup;not null"`
 SavedSearchID uint64 `gorm:"index;not null"`
 SearchName string `gorm:"size:120;not null"`
 FiltersSnapshot json.RawMessage `gorm:"type:json;not null"`
 NotificationsEnabledAt time.Time `gorm:"not null"`
 ListingSnapshot json.RawMessage `gorm:"type:json;not null"`
 EventType string `gorm:"size:20;not null"`
 Status string `gorm:"size:16;not null;default:pending;index"`
 Attempts int `gorm:"not null;default:0"`
 PhotoAttempts int `gorm:"not null;default:0"`; PhotosSent bool `gorm:"not null;default:false"`
 NextAttemptAt time.Time `gorm:"index;not null"`
 LeaseOwner string `gorm:"size:100;index"`
 LeaseUntil *time.Time `gorm:"index"`
 LastError string `gorm:"size:500"`
 SentAt *time.Time
 CreatedAt time.Time
 UpdatedAt time.Time
}
type EmailActionToken struct { TokenHash string `gorm:"primaryKey;size:64"`; UserID uint64 `gorm:"index;not null"`; Purpose string `gorm:"size:24;not null;index"`; ExpiresAt time.Time `gorm:"index;not null"`; UsedAt *time.Time; CreatedAt time.Time }

func AutoMigrate(db *gorm.DB) error {
 if err:=db.AutoMigrate(&User{},&UserSession{},&CustomerAPIKey{},&Subscription{},&PropertyObject{},&SourceListing{},&ListingPriceHistory{},&SavedSearch{},&SavedSearchFeedState{},&Favorite{},&SupportTicket{},&SupportMessage{},&ReferralProfile{},&ReferralEvent{},&BalanceLedgerEntry{},&PayoutRequest{},&IntegrationSetting{},&RealtyWorkerState{},&TelegramLink{},&TelegramLinkToken{},&TelegramUserDeliveryState{},&TelegramDelivery{},&EmailActionToken{});err!=nil{return err}
 return db.FirstOrCreate(&RealtyWorkerState{ID:1},RealtyWorkerState{ID:1}).Error
}
