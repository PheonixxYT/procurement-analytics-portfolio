# Power BI build guide (≈ 30 minutes)

Everything the report needs is already produced by the pipeline. This guide wires it into Power BI Desktop
(Windows, free). The `.pbix` is not committed because it's a binary built on your machine — build it once
with these steps, save it as `powerbi/Procurement_Spend.pbix`, and add 3 screenshots to the repo README.

## 1. Load the model

**Option A — CSV (no drivers needed).** Home → Get data → Text/CSV, load each file in `powerbi/model/`:
`fact_shipment_line`, `dim_vendor`, `dim_product`, `dim_country`, `dim_ship_mode`, `dim_date`, `v_price_variance`.

Faster: Home → Get data → Blank query → Advanced editor, paste this once per table, changing the file name:

```m
let
    Folder = "C:\path\to\portfolio\p1_spend_analytics\powerbi\model\",
    Source = Csv.Document(File.Contents(Folder & "fact_shipment_line.csv"),
                          [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),
    Typed = Table.TransformColumnTypes(Promoted, {
        {"line_value_usd", type number}, {"freight_alloc_usd", type number},
        {"pack_price_usd", type number}, {"best_pack_price", type number},
        {"savings_usd", type number}, {"quantity_packs", Int64.Type},
        {"on_time", Int64.Type}, {"delivery_delay_days", Int64.Type}}, "en-US")
in
    Typed
```

**Option B — straight from the database.** Install the SQLite ODBC driver, then Get data → ODBC →
`Driver={SQLite3 ODBC Driver};Database=...\outputs\procurement.db` and select the tables and `v_` views.
(With Postgres, use the native PostgreSQL connector against the same schema.)

## 2. Relationships (Model view)

All single-direction, many-to-one, from the fact to each dimension:

| From (many) | To (one) |
|---|---|
| fact_shipment_line[vendor_key] | dim_vendor[vendor_key] |
| fact_shipment_line[product_key] | dim_product[product_key] |
| fact_shipment_line[country_key] | dim_country[country_key] |
| fact_shipment_line[ship_mode_key] | dim_ship_mode[ship_mode_key] |
| fact_shipment_line[scheduled_date_key] | dim_date[date_key] (active) |
| fact_shipment_line[delivered_date_key] | dim_date[date_key] (inactive; use `USERELATIONSHIP` if needed) |

Mark `dim_date` as a date table (Table tools → Mark as date table → `full_date`, after setting it to Date type).
Hide all key columns from report view.

## 3. Measures

Home → Enter data → name the table `_Measures` → Load. Add every measure from `measures.dax`.
Formats: Spend/Freight/Savings → Currency, 0 decimals, display units Millions. Percent measures → Percentage, 1 decimal.

## 4. Theme

View → Themes → Browse for themes → `theme.json`.

## 5. Pages

**Page 1 — Spend overview**
- Cards: `Spend`, `Supplier Spend`, `RDC Channel Spend`, `On-Time Delivery %`, `Freight % of Value`
- Bar chart: `dim_vendor[vendor_name]` × `Spend`, Top N = 15, filter `is_rdc_pseudo = 0`
- Treemap: `dim_product[product_group]` → `sub_classification` × `Spend`
- Filled map or bar: `dim_country[country_name]` × `Spend`
- Line: `dim_date[year]` × `Spend`
- Slicers: year, product group, fulfill_via

**Page 2 — Supplier performance**
- Table: vendor, `Supplier Spend`, `On-Time Delivery %` (conditional formatting: red < 80%), `Avg Days Late (late lines)`, `Freight % of Value`, `OTD vs Portfolio (pp)`
- Scatter: x = `Supplier Spend`, y = `On-Time Delivery %`, details = vendor. Top-left quadrant = big spend, poor service
- Column: `dim_ship_mode[shipment_mode]` × `Freight % of Value`
- Line: `dim_date[year]` × `On-Time Delivery %`

**Page 3 — Price variance & savings**
- Card: `Savings Headline` (use a multi-row card or a text box with the measure)
- Cards: `Savings Opportunity USD`, `Benchmarked Spend`, `Savings %`
- Bar: `dim_product[item_description]` × `Savings Opportunity USD`, Top N = 10
- Matrix: rows `item_description`, columns `vendor_name`, values `Wavg Pack Price`, with a year slicer set to a single year. Conditional formatting by value shows the spread
- Table from `v_price_variance`: item, year, vendors, min, max, `spread_pct`, sorted by spend

**Page 4 — Data notes**
Text box summarising the data dictionary: grain, RDC treatment, freight rules, savings method and the
sensitivity table from `outputs/savings_report.md`. Reviewers notice this page.

## 6. Check the numbers

With no slicers applied the cards must read: Spend **$1,628M**, Supplier spend **$542M**,
Savings **$17.4M** on **$310M** benchmarked. If they differ, a relationship or type is wrong.
