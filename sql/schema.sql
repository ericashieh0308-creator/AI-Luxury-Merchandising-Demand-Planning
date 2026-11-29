PRAGMA foreign_keys = ON;

CREATE TABLE dim_date (
    date_key TEXT PRIMARY KEY NOT NULL,
    iso_year INTEGER NOT NULL,
    iso_week INTEGER NOT NULL CHECK (iso_week BETWEEN 1 AND 53)
) STRICT;

CREATE TABLE dim_brand (brand_id TEXT PRIMARY KEY NOT NULL) STRICT;
CREATE TABLE dim_category (category_id TEXT PRIMARY KEY NOT NULL) STRICT;

CREATE TABLE dim_source (source_id TEXT PRIMARY KEY NOT NULL) STRICT;
CREATE TABLE dim_scenario (scenario_id TEXT PRIMARY KEY NOT NULL) STRICT;

CREATE TABLE dim_product (
    product_id TEXT PRIMARY KEY NOT NULL,
    brand_id TEXT NOT NULL REFERENCES dim_brand,
    category_id TEXT NOT NULL REFERENCES dim_category
) STRICT;

CREATE TABLE fact_sales (
    source_id TEXT NOT NULL REFERENCES dim_source,
    event_id TEXT NOT NULL,
    date_key TEXT NOT NULL REFERENCES dim_date,
    timestamp_utc TEXT NOT NULL CHECK (substr(timestamp_utc, 1, 10) = date_key),
    product_id TEXT NOT NULL REFERENCES dim_product,
    scenario_id TEXT REFERENCES dim_scenario,
    currency TEXT NOT NULL CHECK (currency GLOB '[A-Z][A-Z][A-Z]'),
    price_minor INTEGER NOT NULL CHECK (price_minor >= 0),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    event_type TEXT NOT NULL CHECK (event_type IN ('purchase', 'return')),
    target_kind TEXT NOT NULL CHECK (target_kind IN ('units', 'purchase_events')),
    provenance TEXT NOT NULL CHECK (provenance IN ('OBSERVED', 'DERIVED', 'SIMULATED')),
    PRIMARY KEY (source_id, event_id),
    CHECK (target_kind = 'units' OR (quantity = 1 AND event_type = 'purchase')),
    CHECK ((provenance = 'SIMULATED') = (scenario_id IS NOT NULL)),
    CHECK ((provenance = 'SIMULATED') = (source_id = 'public_demo'))
) STRICT;

CREATE INDEX idx_sales_product_date ON fact_sales (product_id, date_key);
