-- Star schema for procurement spend analytics (SQLite; Postgres-compatible apart from
-- INTEGER PRIMARY KEY autoincrement semantics).
-- Grain of the fact table: one purchase-order line item delivered to a country.

DROP TABLE IF EXISTS fact_shipment_line;
DROP TABLE IF EXISTS dim_vendor;
DROP TABLE IF EXISTS dim_product;
DROP TABLE IF EXISTS dim_country;
DROP TABLE IF EXISTS dim_date;
DROP TABLE IF EXISTS dim_ship_mode;

CREATE TABLE dim_vendor (
    vendor_key        INTEGER PRIMARY KEY,
    vendor_name       TEXT NOT NULL UNIQUE,
    is_rdc_pseudo     INTEGER NOT NULL DEFAULT 0   -- 1 = "SCMS from RDC" (internal warehouse, not a supplier)
);

CREATE TABLE dim_product (
    product_key        INTEGER PRIMARY KEY,
    item_description   TEXT NOT NULL UNIQUE,       -- fixes molecule + strength + pack size
    product_group      TEXT,
    sub_classification TEXT,
    molecule_test_type TEXT,
    brand              TEXT,
    dosage             TEXT,
    dosage_form        TEXT,
    units_per_pack     INTEGER
);

CREATE TABLE dim_country (
    country_key   INTEGER PRIMARY KEY,
    country_name  TEXT NOT NULL UNIQUE
);

CREATE TABLE dim_ship_mode (
    ship_mode_key INTEGER PRIMARY KEY,
    shipment_mode TEXT NOT NULL UNIQUE
);

CREATE TABLE dim_date (
    date_key   INTEGER PRIMARY KEY,               -- yyyymmdd
    full_date  TEXT NOT NULL,
    year       INTEGER, quarter INTEGER, month INTEGER, month_name TEXT
);

CREATE TABLE fact_shipment_line (
    line_id               INTEGER PRIMARY KEY,
    shipment_key          INTEGER NOT NULL,       -- groups lines that share one freight bill
    vendor_key            INTEGER NOT NULL REFERENCES dim_vendor(vendor_key),
    product_key           INTEGER NOT NULL REFERENCES dim_product(product_key),
    country_key           INTEGER NOT NULL REFERENCES dim_country(country_key),
    ship_mode_key         INTEGER NOT NULL REFERENCES dim_ship_mode(ship_mode_key),
    scheduled_date_key    INTEGER REFERENCES dim_date(date_key),
    delivered_date_key    INTEGER REFERENCES dim_date(date_key),
    project_code          TEXT,
    po_so_no              TEXT,
    asn_dn_no             TEXT,
    managed_by            TEXT,
    fulfill_via           TEXT,
    inco_term             TEXT,
    first_line_designation INTEGER,
    quantity_packs        INTEGER,
    pack_price_usd        REAL,
    unit_price_usd        REAL,
    line_value_usd        REAL,
    freight_status        TEXT,                   -- recorded | on_sibling_line | included | invoiced_separately
    freight_alloc_usd     REAL,                   -- NULL when not knowable
    insurance_usd         REAL,
    weight_kg_alloc       REAL,
    delivery_delay_days   INTEGER,
    on_time               INTEGER,                -- 1 delivered on/before scheduled date
    valid_price           INTEGER                 -- 0 = zero/blank value line, excluded from price stats
);

CREATE INDEX ix_fact_vendor  ON fact_shipment_line(vendor_key);
CREATE INDEX ix_fact_product ON fact_shipment_line(product_key);
CREATE INDEX ix_fact_country ON fact_shipment_line(country_key);
CREATE INDEX ix_fact_sched   ON fact_shipment_line(scheduled_date_key);
