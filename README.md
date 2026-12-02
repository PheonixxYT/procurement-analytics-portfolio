# Procurement & Supply Chain Analytics Portfolio

Three end-to-end projects on real procurement and logistics data: spend visibility, supplier risk,
demand planning and price controls. Built with Python, SQL, LightGBM, SARIMA and Power BI.

| # | Project | Data | Headline result |
|---|---|---|---|
| 1 | [Procurement spend analytics pipeline + dashboard](p1_spend_analytics/) | USAID SCMS pharma shipments, 10,324 lines, $1.63B | **$17.4M (5.6%)** savings had each item been bought at the best observed vendor price that year; robust to 3 stricter rules |
| 2 | [Late-delivery risk classifier](p2_late_delivery_risk/) | DataCo Smart Supply Chain, 62,897 orders | LightGBM PR-AUC **0.860** vs 0.786 naive; found the two rules behind lateness (First Class always late; Same Day after 12:00 always late) |
| 3 | [Demand forecasting + price anomaly alerts](p3_forecast_anomaly/) | USAID SCMS (reuses Project 1 pipeline) | SARIMA quarterly ARV forecast within **14%**; 576 material price alerts split into one-off invoices vs recurring contract prices; weekly GitHub Actions report |

## How the projects map to the role

| Requirement | Where it is shown |
|---|---|
| Data pipelines, SQL, data modelling | P1: pandas cleaning → star schema → 12 SQL views, integrity asserts at every stage |
| Dashboards, spend visibility | P1: Power BI kit (DAX, model, build guide) + interactive HTML dashboard |
| Supplier performance | P1 vendor scorecard (on-time, delay, freight %); P2 high-risk routes |
| Cost-saving recommendations | P1 savings analysis with sensitivity; P3 recurring contract-price alerts |
| Classification, model evaluation | P2: baselines → logistic regression → LightGBM, PR-AUC, capacity-based precision/recall, calibration |
| Explainability | P2: SHAP summary and beeswarm, rule extraction |
| Forecasting | P3: SARIMA vs 3 naive baselines, rolling-origin backtest, MAPE/WAPE |
| Anomaly detection, alerting, automation | P3: robust z-score + Isolation Forest, scheduled GitHub Actions job, Slack hook |
| Documentation, governance | P1 data dictionary (lineage, KPI definitions, DQ rules); method notes in every README |

## Run everything

```bash
pip install -r requirements.txt
make all          # downloads data (~100 MB), then runs P1, P2, P3  (~2 minutes)
```

Or one at a time: `make data`, `make p1`, `make p2`, `make p3`. Python 3.11+.

## Repo layout

```
data/raw/                     downloaded by scripts/download_data.sh (not committed)
p1_spend_analytics/           src/  sql/  docs/  powerbi/  dashboard/  outputs/
p2_late_delivery_risk/        src/  outputs/
p3_forecast_anomaly/          src/  outputs/  reports/
.github/workflows/weekly_report.yml
Makefile  requirements.txt
```

## Data sources

- **USAID Supply Chain Management System (SCMS) Delivery History Dataset**, public domain, published on data.gov /
  USAID DDL and mirrored on Kaggle as "Supply Chain Shipment Pricing Data".
- **DataCo Smart Supply Chain for Big Data Analysis** (Constante, Silva & Pereira, Mendeley Data, CC BY 4.0),
  mirrored on Kaggle.

`scripts/download_data.sh` pulls copies of the original files from public GitHub mirrors (row counts match the published releases: 10,324 and 180,519) so it runs without a Kaggle API key
(override with `SCMS_URL` / `DATACO_URL`).
