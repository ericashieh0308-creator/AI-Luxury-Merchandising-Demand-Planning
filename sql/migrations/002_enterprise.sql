PRAGMA foreign_keys = ON;
CREATE TABLE input_file (
    id INTEGER PRIMARY KEY, domain TEXT NOT NULL CHECK(domain IN ('fashion','beauty')),
    role TEXT NOT NULL, name TEXT NOT NULL, sha256 TEXT NOT NULL,
    provenance TEXT NOT NULL CHECK(provenance IN ('OBSERVED','SIMULATED')),
    UNIQUE(domain, role, name)
) STRICT;
CREATE TABLE calendar (
    day TEXT PRIMARY KEY NOT NULL, week_start TEXT NOT NULL,
    iso_year INTEGER NOT NULL, iso_week INTEGER NOT NULL, weekday INTEGER NOT NULL
) STRICT;
CREATE TABLE retailer_product (
    sku TEXT PRIMARY KEY NOT NULL, description TEXT, division TEXT, category TEXT,
    subcategory TEXT, segment TEXT
) STRICT;
CREATE TABLE retailer_store (code TEXT PRIMARY KEY NOT NULL, store_type TEXT) STRICT;
CREATE TABLE retailer_supplier (code TEXT PRIMARY KEY NOT NULL) STRICT;
CREATE TABLE retailer_channel (code TEXT PRIMARY KEY NOT NULL) STRICT;
CREATE TABLE sales_type (code TEXT PRIMARY KEY NOT NULL, classification TEXT NOT NULL) STRICT;
CREATE TABLE stock_status (code TEXT PRIMARY KEY NOT NULL) STRICT;
CREATE TABLE retail_sale (
    file_id INTEGER NOT NULL REFERENCES input_file, line INTEGER NOT NULL,
    day TEXT NOT NULL REFERENCES calendar, sku TEXT NOT NULL REFERENCES retailer_product,
    store TEXT NOT NULL REFERENCES retailer_store, supplier TEXT NOT NULL REFERENCES retailer_supplier,
    channel TEXT NOT NULL REFERENCES retailer_channel, sales_type TEXT NOT NULL REFERENCES sales_type,
    is_return INTEGER NOT NULL CHECK(is_return IN (0,1)), return_reason TEXT,
    raw_quantity INTEGER NOT NULL, raw_sales INTEGER NOT NULL, raw_cogs INTEGER NOT NULL,
    transaction_count INTEGER NOT NULL CHECK(transaction_count >= 0),
    quantity INTEGER, sales INTEGER, cogs INTEGER, currency TEXT NOT NULL,
    signature TEXT NOT NULL, source_fields TEXT NOT NULL,
    PRIMARY KEY(file_id,line)
) STRICT;
CREATE INDEX sale_signature ON retail_sale(signature);
CREATE INDEX sale_day ON retail_sale(day);
CREATE TABLE stock_interval (
    file_id INTEGER NOT NULL REFERENCES input_file, line INTEGER NOT NULL,
    sku TEXT NOT NULL REFERENCES retailer_product, store TEXT NOT NULL REFERENCES retailer_store,
    supplier TEXT NOT NULL REFERENCES retailer_supplier, channel TEXT NOT NULL REFERENCES retailer_channel,
    status TEXT NOT NULL REFERENCES stock_status, start_day TEXT NOT NULL, source_end TEXT NOT NULL,
    end_exclusive TEXT, quantity INTEGER NOT NULL, selling_value INTEGER NOT NULL,
    cost INTEGER NOT NULL, unit_price INTEGER NOT NULL, unit_cost INTEGER NOT NULL,
    currency TEXT NOT NULL, signature TEXT NOT NULL, source_fields TEXT NOT NULL,
    PRIMARY KEY(file_id,line), CHECK(end_exclusive IS NULL OR start_day < end_exclusive)
) STRICT;
CREATE INDEX stock_key_dates ON stock_interval(sku,store,start_day,end_exclusive);
CREATE INDEX stock_signature ON stock_interval(signature);
CREATE TABLE beauty_product (
    sku TEXT PRIMARY KEY NOT NULL, brand TEXT, category_code TEXT, category_id TEXT
) STRICT;
CREATE TABLE beauty_event (
    file_id INTEGER NOT NULL REFERENCES input_file, line INTEGER NOT NULL,
    timestamp_utc TEXT NOT NULL, day TEXT NOT NULL REFERENCES calendar,
    sku TEXT REFERENCES beauty_product, event_type TEXT NOT NULL, price INTEGER,
    signature TEXT NOT NULL, PRIMARY KEY(file_id,line)
) STRICT;
CREATE INDEX beauty_signature ON beauty_event(signature);
CREATE INDEX beauty_day_sku ON beauty_event(day,sku,event_type);
CREATE TABLE ingestion_exception (
    file_id INTEGER NOT NULL REFERENCES input_file, line INTEGER NOT NULL,
    code TEXT NOT NULL, severity TEXT NOT NULL CHECK(severity IN ('CRITICAL','HIGH','MEDIUM','LOW')),
    rejected INTEGER NOT NULL CHECK(rejected IN (0,1))
) STRICT;
CREATE INDEX exception_file ON ingestion_exception(file_id,line,rejected);
PRAGMA user_version = 2;
