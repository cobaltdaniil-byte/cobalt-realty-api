-- PostgreSQL schema proposal. PostGIS may be added when spatial search is implemented.
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TYPE property_type AS ENUM ('apartment', 'house', 'land', 'commercial');
CREATE TYPE deal_type AS ENUM ('sale', 'rent');
CREATE TYPE listing_status AS ENUM ('active', 'reserved', 'sold', 'rented', 'withdrawn', 'expired', 'unknown');
CREATE TYPE seller_type AS ENUM ('private_owner', 'agent', 'agency', 'developer', 'unknown');

CREATE TABLE seller_entities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source TEXT NOT NULL,
    source_account_id TEXT,
    display_name TEXT,
    legal_entity_name TEXT,
    contact_fingerprint TEXT,
    seller_type seller_type NOT NULL DEFAULT 'unknown',
    classification_confidence NUMERIC(4,3) NOT NULL DEFAULT 0 CHECK (classification_confidence BETWEEN 0 AND 1),
    classifier_version TEXT NOT NULL DEFAULT 'seller-rules-0.1.1',
    needs_review BOOLEAN NOT NULL DEFAULT TRUE,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source, source_account_id)
);
CREATE INDEX seller_entities_contact_fingerprint_idx ON seller_entities(contact_fingerprint);
CREATE INDEX seller_entities_type_idx ON seller_entities(seller_type, needs_review);

CREATE TABLE property_objects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    property_type property_type NOT NULL,
    country_code CHAR(2) NOT NULL DEFAULT 'RU',
    region TEXT,
    city TEXT,
    district TEXT,
    street TEXT,
    house_number TEXT,
    address_raw TEXT,
    latitude DOUBLE PRECISION CHECK (latitude BETWEEN -90 AND 90),
    longitude DOUBLE PRECISION CHECK (longitude BETWEEN -180 AND 180),
    area_total_m2 NUMERIC(12,2) CHECK (area_total_m2 > 0),
    area_living_m2 NUMERIC(12,2) CHECK (area_living_m2 > 0),
    area_kitchen_m2 NUMERIC(12,2) CHECK (area_kitchen_m2 > 0),
    land_area_sotka NUMERIC(12,3) CHECK (land_area_sotka > 0),
    rooms SMALLINT CHECK (rooms >= 0),
    floor SMALLINT CHECK (floor >= 0),
    floors_total SMALLINT CHECK (floors_total > 0),
    year_built SMALLINT CHECK (year_built BETWEEN 1600 AND 2100),
    attributes JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (floor IS NULL OR floors_total IS NULL OR floor <= floors_total),
    CHECK ((latitude IS NULL) = (longitude IS NULL))
);
CREATE INDEX property_objects_type_city_idx ON property_objects(property_type, city);
CREATE INDEX property_objects_attributes_gin_idx ON property_objects USING GIN(attributes);

CREATE TABLE source_listings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    property_object_id UUID REFERENCES property_objects(id) ON DELETE SET NULL,
    seller_entity_id UUID REFERENCES seller_entities(id) ON DELETE SET NULL,
    source TEXT NOT NULL,
    source_listing_id TEXT,
    source_url TEXT,
    deal_type deal_type NOT NULL,
    status listing_status NOT NULL DEFAULT 'unknown',
    source_status TEXT,
    title TEXT,
    description TEXT,
    price NUMERIC(16,2) NOT NULL CHECK (price > 0),
    currency CHAR(3) NOT NULL DEFAULT 'RUB',
    photo_refs JSONB NOT NULL DEFAULT '[]'::jsonb,
    source_published_at TIMESTAMPTZ,
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    removed_at TIMESTAMPTZ,
    raw_attributes JSONB NOT NULL DEFAULT '{}'::jsonb,
    UNIQUE (source, source_listing_id)
);
CREATE INDEX source_listings_object_idx ON source_listings(property_object_id);
CREATE INDEX source_listings_search_idx ON source_listings(deal_type, status, price);
CREATE INDEX source_listings_seller_idx ON source_listings(seller_entity_id);

CREATE FUNCTION enforce_land_sale_only() RETURNS trigger AS $$
DECLARE linked_type property_type;
BEGIN
    IF NEW.property_object_id IS NOT NULL THEN
        SELECT property_type INTO linked_type FROM property_objects WHERE id = NEW.property_object_id;
        IF linked_type = 'land' AND NEW.deal_type <> 'sale' THEN
            RAISE EXCEPTION 'Land plots support sale only';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER source_listings_land_sale_guard
BEFORE INSERT OR UPDATE OF property_object_id, deal_type ON source_listings
FOR EACH ROW EXECUTE FUNCTION enforce_land_sale_only();

CREATE TABLE listing_price_history (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_listing_id UUID NOT NULL REFERENCES source_listings(id) ON DELETE CASCADE,
    price NUMERIC(16,2) NOT NULL CHECK (price > 0),
    currency CHAR(3) NOT NULL DEFAULT 'RUB',
    observed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    change_kind TEXT NOT NULL DEFAULT 'observed'
);
CREATE INDEX listing_price_history_listing_time_idx ON listing_price_history(source_listing_id, observed_at DESC);

CREATE TABLE seller_classification_evidence (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    seller_entity_id UUID NOT NULL REFERENCES seller_entities(id) ON DELETE CASCADE,
    evidence_kind TEXT NOT NULL,
    detail TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    classifier_version TEXT NOT NULL
);

CREATE TABLE seller_activity_snapshots (
    seller_entity_id UUID NOT NULL REFERENCES seller_entities(id) ON DELETE CASCADE,
    window_days SMALLINT NOT NULL CHECK (window_days IN (7, 30, 90)),
    unique_properties INTEGER NOT NULL DEFAULT 0 CHECK (unique_properties >= 0),
    unique_addresses INTEGER NOT NULL DEFAULT 0 CHECK (unique_addresses >= 0),
    unique_regions INTEGER NOT NULL DEFAULT 0 CHECK (unique_regions >= 0),
    measured_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (seller_entity_id, window_days, measured_at)
);
