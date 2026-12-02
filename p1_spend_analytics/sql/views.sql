-- Analytical views. Power BI (or any BI tool) reads these, not the raw tables.
-- Convention: "supplier" views exclude the RDC pseudo-vendor (internal warehouse).

DROP VIEW IF EXISTS v_line_enriched;
CREATE VIEW v_line_enriched AS
SELECT f.*,
       v.vendor_name, v.is_rdc_pseudo,
       p.item_description, p.product_group, p.sub_classification, p.molecule_test_type,
       p.brand, p.dosage_form, p.units_per_pack,
       c.country_name, m.shipment_mode,
       d.full_date AS scheduled_date, d.year AS sched_year, d.quarter AS sched_quarter,
       d.month AS sched_month
FROM fact_shipment_line f
JOIN dim_vendor v     ON v.vendor_key = f.vendor_key
JOIN dim_product p    ON p.product_key = f.product_key
JOIN dim_country c    ON c.country_key = f.country_key
JOIN dim_ship_mode m  ON m.ship_mode_key = f.ship_mode_key
LEFT JOIN dim_date d  ON d.date_key = f.scheduled_date_key;

-- 1. Spend by vendor (suppliers only) with supplier performance
DROP VIEW IF EXISTS v_vendor_scorecard;
CREATE VIEW v_vendor_scorecard AS
SELECT vendor_name,
       COUNT(*)                                   AS line_items,
       COUNT(DISTINCT item_description)           AS distinct_items,
       COUNT(DISTINCT country_name)               AS countries_served,
       ROUND(SUM(line_value_usd), 2)              AS spend_usd,
       ROUND(100.0 * AVG(on_time), 2)             AS on_time_pct,
       ROUND(AVG(CASE WHEN delivery_delay_days > 0 THEN delivery_delay_days END), 1) AS avg_days_late_when_late,
       ROUND(SUM(CASE WHEN freight_alloc_usd IS NOT NULL THEN freight_alloc_usd END), 2) AS freight_usd,
       ROUND(100.0 * SUM(CASE WHEN freight_alloc_usd IS NOT NULL THEN freight_alloc_usd END)
             / NULLIF(SUM(CASE WHEN freight_alloc_usd IS NOT NULL THEN line_value_usd END), 0), 2)
                                                  AS freight_pct_of_value
FROM v_line_enriched
WHERE is_rdc_pseudo = 0
GROUP BY vendor_name;

-- 2. Spend by product
DROP VIEW IF EXISTS v_spend_by_product;
CREATE VIEW v_spend_by_product AS
SELECT product_group, sub_classification, item_description,
       COUNT(*) AS line_items,
       SUM(quantity_packs) AS packs,
       ROUND(SUM(line_value_usd), 2) AS spend_usd,
       COUNT(DISTINCT CASE WHEN is_rdc_pseudo = 0 THEN vendor_name END) AS supplier_count
FROM v_line_enriched
GROUP BY product_group, sub_classification, item_description;

-- 3. Spend, freight and service level by country
DROP VIEW IF EXISTS v_spend_by_country;
CREATE VIEW v_spend_by_country AS
SELECT country_name,
       COUNT(*) AS line_items,
       ROUND(SUM(line_value_usd), 2) AS spend_usd,
       ROUND(100.0 * SUM(CASE WHEN freight_alloc_usd IS NOT NULL THEN freight_alloc_usd END)
             / NULLIF(SUM(CASE WHEN freight_alloc_usd IS NOT NULL THEN line_value_usd END), 0), 2)
             AS freight_pct_of_value,
       ROUND(100.0 * AVG(on_time), 2) AS on_time_pct
FROM v_line_enriched
GROUP BY country_name;

-- 4. Freight cost as % of value by shipment mode and year
--    Denominator only includes lines whose freight is known, so the % is not diluted.
DROP VIEW IF EXISTS v_freight_by_mode_year;
CREATE VIEW v_freight_by_mode_year AS
SELECT shipment_mode, sched_year,
       COUNT(*) AS line_items,
       ROUND(SUM(freight_alloc_usd), 2) AS freight_usd,
       ROUND(SUM(line_value_usd), 2) AS value_usd_freight_known,
       ROUND(100.0 * SUM(freight_alloc_usd) / NULLIF(SUM(line_value_usd), 0), 2) AS freight_pct_of_value
FROM v_line_enriched
WHERE freight_alloc_usd IS NOT NULL
GROUP BY shipment_mode, sched_year;

-- 5. Monthly on-time delivery trend
DROP VIEW IF EXISTS v_otd_monthly;
CREATE VIEW v_otd_monthly AS
SELECT sched_year, sched_month,
       COUNT(*) AS line_items,
       ROUND(100.0 * AVG(on_time), 2) AS on_time_pct,
       ROUND(SUM(line_value_usd), 2) AS spend_usd
FROM v_line_enriched
GROUP BY sched_year, sched_month;

-- 6. Price by vendor x item x year (the comparison base for variance and savings)
--    Weighted average pack price = value / packs. Supplier lines only, valid prices only.
DROP VIEW IF EXISTS v_vendor_item_year_price;
CREATE VIEW v_vendor_item_year_price AS
SELECT product_key, item_description, product_group, sched_year, vendor_name,
       COUNT(*)              AS line_items,
       SUM(quantity_packs)   AS packs,
       SUM(line_value_usd)   AS value_usd,
       SUM(line_value_usd) * 1.0 / SUM(quantity_packs) AS wavg_pack_price
FROM v_line_enriched
WHERE is_rdc_pseudo = 0 AND valid_price = 1 AND quantity_packs > 0
GROUP BY product_key, item_description, product_group, sched_year, vendor_name;

-- 7. Unit-price variance for the same item across vendors (same year)
DROP VIEW IF EXISTS v_price_variance;
CREATE VIEW v_price_variance AS
SELECT item_description, product_group, sched_year,
       COUNT(*)                                  AS vendors,
       ROUND(MIN(wavg_pack_price), 4)            AS min_pack_price,
       ROUND(MAX(wavg_pack_price), 4)            AS max_pack_price,
       ROUND(SUM(value_usd) / SUM(packs), 4)     AS market_wavg_price,
       ROUND(100.0 * (MAX(wavg_pack_price) - MIN(wavg_pack_price)) / MIN(wavg_pack_price), 1)
                                                 AS spread_pct,
       ROUND(SUM(value_usd), 2)                  AS spend_usd
FROM v_vendor_item_year_price
GROUP BY item_description, product_group, sched_year
HAVING COUNT(*) >= 2;

-- 8. Benchmark price per item-year: lowest vendor average among vendors with >= 2 lines
--    (a single line is too thin to treat as a repeatable price).
DROP VIEW IF EXISTS v_benchmark_price;
CREATE VIEW v_benchmark_price AS
SELECT product_key, sched_year,
       MIN(wavg_pack_price) AS best_pack_price,
       COUNT(*)             AS eligible_vendors
FROM v_vendor_item_year_price
WHERE line_items >= 2
GROUP BY product_key, sched_year;

-- 9. Savings opportunity per line: what this line would have cost at the
--    best observed vendor price for the same item in the same year.
DROP VIEW IF EXISTS v_savings_line;
CREATE VIEW v_savings_line AS
SELECT e.line_id, e.vendor_name, e.item_description, e.product_group, e.country_name,
       e.sched_year, e.quantity_packs, e.pack_price_usd, e.line_value_usd,
       b.best_pack_price, b.eligible_vendors,
       CASE WHEN e.pack_price_usd > b.best_pack_price
            THEN e.quantity_packs * (e.pack_price_usd - b.best_pack_price) ELSE 0 END AS savings_usd
FROM v_line_enriched e
JOIN v_benchmark_price b
  ON b.product_key = e.product_key AND b.sched_year = e.sched_year
WHERE e.is_rdc_pseudo = 0 AND e.valid_price = 1 AND b.eligible_vendors >= 2;

-- 10. Savings rolled up by item (the "if item X had been bought at the best price" table)
DROP VIEW IF EXISTS v_savings_by_item;
CREATE VIEW v_savings_by_item AS
SELECT item_description, product_group,
       COUNT(*)                         AS lines_benchmarked,
       ROUND(SUM(line_value_usd), 2)    AS actual_spend_usd,
       ROUND(SUM(savings_usd), 2)       AS savings_usd,
       ROUND(100.0 * SUM(savings_usd) / SUM(line_value_usd), 2) AS savings_pct
FROM v_savings_line
GROUP BY item_description, product_group;

DROP VIEW IF EXISTS v_savings_by_vendor;
CREATE VIEW v_savings_by_vendor AS
SELECT vendor_name,
       COUNT(*)                         AS lines_benchmarked,
       ROUND(SUM(line_value_usd), 2)    AS actual_spend_usd,
       ROUND(SUM(savings_usd), 2)       AS overpay_vs_best_usd,
       ROUND(100.0 * SUM(savings_usd) / SUM(line_value_usd), 2) AS overpay_pct
FROM v_savings_line
GROUP BY vendor_name;
