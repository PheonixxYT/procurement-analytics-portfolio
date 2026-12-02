# Data dictionary — Procurement Spend Analytics

**Source:** USAID Supply Chain Management System (SCMS) Delivery History Dataset, 10,324 line items of HIV/AIDS
and malaria medicines and test kits delivered to 43 countries between 2006 and 2015. Public domain (USAID / data.gov).
**Owner (portfolio):** Adit Uppal · **Refresh:** static source; pipeline is re-runnable end to end (`make p1`).
**Grain:** one purchase-order line item (`line_id`). All money in USD as recorded; no FX or inflation adjustment.

## Lineage

```
raw CSV ──clean.py──▶ shipments_clean.csv ──build_db.py──▶ procurement.db (star schema + views)
                                                             ├─▶ powerbi/model/*.csv  → Power BI
                                                             └─▶ savings.py → savings_report.md
```

## fact_shipment_line

| Column | Type | Definition | Source / rule |
|---|---|---|---|
| line_id | int, PK | SCMS line item ID | `ID` |
| shipment_key | int | Groups lines that share one freight bill | `line_id` of the line holding the freight cost; lines whose freight says *"See ASN-x (ID#:y)"* get `y` |
| vendor_key, product_key, country_key, ship_mode_key | int, FK | Dimension keys | surrogate keys |
| scheduled_date_key, delivered_date_key | int (yyyymmdd) | Promised and actual delivery dates | Two raw formats (`2-Jun-06`, `11/18/09`) unified |
| project_code, po_so_no, asn_dn_no | text | Program project, purchase/sales order, shipping notice | as recorded |
| managed_by | text | Office that managed the order | as recorded |
| fulfill_via | text | `Direct Drop` from supplier, or `From RDC` (program warehouse) | as recorded |
| inco_term | text | Vendor INCO term (EXW, FCA, DDP …). `N/A - From RDC` for warehouse lines | as recorded |
| first_line_designation | 0/1 | Product is a first-line treatment regimen | `Yes` → 1 |
| quantity_packs | int | Packs ordered on the line | `Line Item Quantity` |
| pack_price_usd | real | Price per pack. **The comparable price unit**: an item description fixes strength and pack size | `Pack Price` |
| unit_price_usd | real | Price per dose unit (tablet, test, ml) | `Unit Price` |
| line_value_usd | real | Commodity value of the line (≈ packs × pack price; max deviation $50) | `Line Item Value` |
| freight_status | text | `recorded` · `on_sibling_line` · `included` (in commodity price) · `invoiced_separately` | derived from text in `Freight Cost (USD)` |
| freight_alloc_usd | real, nullable | Freight attributable to the line. Shipment freight split across its lines by value share. `0` when included in commodity price; `NULL` when invoiced separately | derived |
| insurance_usd | real | Line item insurance | as recorded |
| weight_kg_alloc | real, nullable | Shipment weight split by value share (proxy) | derived |
| delivery_delay_days | int | delivered − scheduled, in days (negative = early) | derived |
| on_time | 0/1 | 1 if delivered on or before the scheduled date | derived |
| valid_price | 0/1 | 0 for the 17 lines with zero/blank value; excluded from price statistics | derived |

## Dimensions

| Table | Key columns | Notes |
|---|---|---|
| dim_vendor | vendor_key, vendor_name, is_rdc_pseudo | 73 vendors. `SCMS from RDC` (67% of spend) is the program's own warehouse, flagged `is_rdc_pseudo = 1` and excluded from supplier rankings and price benchmarks |
| dim_product | product_key, item_description, product_group, sub_classification, molecule_test_type, brand, dosage, dosage_form, units_per_pack | 184 items. Product groups: ARV (antiretrovirals), HRDT (HIV rapid diagnostic tests), ANTM (antimalarials), ACT (artemisinin combination therapy), MRDT (malaria RDT) |
| dim_country | country_key, country_name | 43 countries |
| dim_ship_mode | ship_mode_key, shipment_mode | Air, Air Charter, Ocean, Truck, Unknown (360 blanks) |
| dim_date | date_key, full_date, year, quarter, month, month_name | Continuous calendar covering all scheduled and delivered dates |

## KPI definitions

| KPI | Definition | Where |
|---|---|---|
| Spend | Σ line_value_usd | all views; DAX `[Spend]` |
| Freight % of value | Σ freight_alloc_usd ÷ Σ line_value_usd, **only over lines where freight is known** (so lines with unknown freight don't dilute the ratio) | `v_freight_by_mode_year`, `v_vendor_scorecard` |
| On-time delivery (OTD) | share of lines with `on_time = 1` (line-weighted) | `v_vendor_scorecard`, `v_otd_monthly` |
| Vendor average price | Σ value ÷ Σ packs for one vendor × item × year (volume-weighted) | `v_vendor_item_year_price` |
| Price spread | (max − min vendor average) ÷ min, same item and year, ≥ 2 vendors | `v_price_variance` |
| Benchmark price | lowest vendor average for the item-year among vendors with ≥ 2 lines | `v_benchmark_price` |
| Savings opportunity | Σ packs × max(0, paid pack price − benchmark), supplier lines with ≥ 2 eligible vendors | `v_savings_line`, `savings.py` |

## Data-quality rules applied

1. Sentinel strings (`Pre-PQ Process`, `Date Not Captured`) → NULL, never coerced to a date.
2. Every freight reference resolves to an existing line (checked: 0 orphans of 2,445).
3. Row count and total spend are asserted equal across raw CSV → clean CSV → fact table → enriched view.
4. SQL savings view and pandas savings calculation are asserted to agree to within $1.
5. No rows are dropped; questionable rows are flagged (`valid_price`, `freight_status`) so totals always reconcile to source.

## Known limitations

- On-time is measured against the *scheduled* date, which may have been revised; the dataset doesn't keep the original promise date.
- Freight for 239 lines is invoiced separately and unknown (≈ $19M of value). Freight % excludes those lines.
- Weight allocation by value is a proxy; product density varies.
