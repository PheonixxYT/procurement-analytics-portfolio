# Project 1 — Procurement spend analytics pipeline + dashboard

Pharma procurement data: 10,324 delivered line items of HIV and malaria medicines and test kits
(USAID SCMS, 2006–2015, $1.63B, 73 vendors, 43 countries).

**Pipeline:** raw CSV → pandas cleaning → SQLite star schema (1 fact, 5 dimensions) → 12 SQL views →
Power BI model + interactive HTML dashboard + savings report.

## Results

| | |
|---|---|
| Total spend | **$1,628M**, of which $1,085M (67%) shipped from the program's own regional warehouses (RDC) and $542M direct from suppliers |
| On-time delivery | **88.5%** overall; direct suppliers 94.7% vs RDC warehouse 82.8% |
| Freight | **4.3%** of goods value where freight is known; air 7.0%, air charter 3.6%, ocean 2.9%, truck 2.1% |
| Savings opportunity | **$17.4M (5.6%)** of $310M benchmarkable supplier spend, if each line had been bought at the best observed vendor price for the same item in the same year |
| Concentration | Top 10 items hold 89% of the savings opportunity, led by Efavirenz 600mg ($3.7M) and Aluvia 200/50mg ($2.8M) |

### The savings number holds up under stricter rules

| Benchmark rule | Benchmarked spend | Savings | % |
|---|---:|---:|---:|
| Same item + same year, vendors with ≥2 lines (**headline**) | $310M | $17.4M | 5.6% |
| Same item + same year, vendors with ≥3 lines | $247M | $14.0M | 5.7% |
| Same item + same year + same INCO term (strictest like-for-like) | $184M | $5.4M | 3.0% |
| Same item, any year (**wrong**: ignores falling prices) | $477M | $80.4M | 16.9% |

The last row is there on purpose: ARV prices fell every year, so comparing a 2007 purchase with a 2014
price would claim savings that never existed. Full write-up: [`outputs/savings_report.md`](outputs/savings_report.md).

## Data engineering decisions

- **RDC is a channel, not a supplier.** "SCMS from RDC" is 67% of spend but is the program's own warehouse.
  It stays in total spend and is excluded from supplier rankings and price benchmarks (`dim_vendor.is_rdc_pseudo`).
- **Freight on sibling lines.** 2,445 lines say *"See ASN-xxx (ID#:yyy)"*: the freight bill sits on line yyy.
  Lines are grouped into shipments and that freight is split across them by value. Every reference
  resolves (0 orphans). Freight now covers 87% of spend; the rest is "included in commodity price" (counted as 0)
  or "invoiced separately" (unknown, excluded from the ratio rather than diluting it).
- **Nothing is silently dropped.** Row count and total spend are asserted equal at every stage, and the SQL
  savings view is asserted to match the pandas calculation to the dollar.

## Files

| Path | What it is |
|---|---|
| `src/clean.py` | Cleaning: dates, freight/weight references, flags, cleaning log |
| `src/build_db.py` | Star schema load, views, integrity checks, Power BI CSV export |
| `src/savings.py` | Savings analysis + 4-scenario sensitivity + markdown report |
| `src/export_dashboard.py` | Builds the interactive HTML dashboard |
| `sql/schema.sql`, `sql/views.sql` | DDL and 12 analytical views (ANSI SQL; runs on Postgres with minor changes) |
| `docs/data_dictionary.md` | Lineage, column definitions, KPI definitions, DQ rules, limitations |
| `powerbi/` | `BUILD_GUIDE.md` (30-min build), `measures.dax` (19 measures), `theme.json`, `model/*.csv` |
| `dashboard/index.html` | Self-contained interactive dashboard (filters: year range, product group, channel) |
| `outputs/` | `procurement.db`, `savings_report.md`, `savings_by_item.csv`, `savings_by_vendor.csv`, `cleaning_log.txt` |

## Power BI

The `.pbix` must be built in Power BI Desktop (Windows). Everything it needs is generated: follow
[`powerbi/BUILD_GUIDE.md`](powerbi/BUILD_GUIDE.md). The guide ends with the card values the finished report
must show, so you can check the build.

## Run

```bash
make data   # or: bash scripts/download_data.sh
make p1
```
