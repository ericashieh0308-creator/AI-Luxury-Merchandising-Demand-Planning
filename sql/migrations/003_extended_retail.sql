PRAGMA foreign_keys = ON;
CREATE TABLE extended_product (
    sku TEXT PRIMARY KEY NOT NULL, category TEXT, division TEXT, description TEXT
) STRICT;
CREATE TABLE extended_store (store TEXT PRIMARY KEY NOT NULL, name TEXT) STRICT;
CREATE TABLE extended_observation (
    source_record INTEGER PRIMARY KEY,
    day TEXT NOT NULL, sku TEXT NOT NULL REFERENCES extended_product,
    store TEXT NOT NULL REFERENCES extended_store, units INTEGER, revenue INTEGER, cogs INTEGER,
    discount INTEGER, discount_rate INTEGER, inventory INTEGER, active INTEGER,
    state TEXT NOT NULL, raw_fields TEXT NOT NULL
) STRICT;
CREATE INDEX extended_key ON extended_observation(sku,store,day);
CREATE INDEX extended_day ON extended_observation(day);
CREATE TABLE extended_issue (
    source_record INTEGER NOT NULL, code TEXT NOT NULL,
    severity TEXT NOT NULL CHECK(severity IN ('HIGH','MEDIUM','LOW'))
) STRICT;
CREATE TABLE extended_rejected (
    source_record INTEGER PRIMARY KEY, raw_fields TEXT NOT NULL
) STRICT;
CREATE TABLE catalog_snapshot (
    source_record INTEGER PRIMARY KEY, sku TEXT NOT NULL, brand TEXT, category TEXT,
    country TEXT, currency TEXT, price INTEGER, promotion TEXT, attributes TEXT
) STRICT;
CREATE TABLE planning_assumption (
    scenario TEXT NOT NULL, metric TEXT NOT NULL, value TEXT NOT NULL, unit TEXT NOT NULL,
    provenance TEXT NOT NULL CHECK(provenance='ASSUMPTION'), PRIMARY KEY(scenario,metric)
) STRICT;
