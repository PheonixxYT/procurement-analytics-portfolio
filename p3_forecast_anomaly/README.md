# Project 3 — Demand forecasting + invoice price anomaly alerts

Reuses Project 1's cleaned USAID SCMS data. Three parts: monthly demand forecasts, unit-price anomaly
detection, and a scheduled GitHub Actions job that writes a weekly report and alert list.

## 3a. Demand forecasting

**Series:** monthly demand (Jan 2007 – Aug 2015, 104 months) for the 5 most-ordered items, plus ARV and HIV-test
totals in dose units. **Backtest:** 4 rolling origins × 6-month horizon. **Models:** last value, seasonal naive
(same month last year), 6-month moving average, SARIMA on log demand (order chosen by AIC per window, period 12).

Error on the **3-month total** (the quantity a planner orders against), MAPE, lower is better:

| Series | Last value | Seasonal naive | MA-6 | SARIMA |
|---|---:|---:|---:|---:|
| ARV total (dose units) | 25% | 18% | 15% | **14%** |
| Efavirenz 600mg | 117% | 67% | 64% | **42%** |
| Nevirapine 200mg | 749% | 171% | 378% | **124%** |
| Lamivudine/Zidovudine 150/300mg | 130% | 144% | 101% | **74%** |
| Lamivudine/Nevirapine/Zidovudine | 78% | 48% | **43%** | 63% |
| HIV Determine kit, 100 tests | 114% | 70% | **58%** | 84% |
| HIV rapid tests total | 101% | 69% | **54%** | 73% |
| **Mean across series** | 188% | 84% | 102% | **68%** |

SARIMA beats the last-value baseline on all 7 series and seasonal naive on 4 (the ARV items), and has the lowest
mean error. On the three combination/test-kit series the 6-month moving average does better.
The weekly job uses each series' winner.

**About MAPE on monthly values:** it averages above 1,000% for every model, because a single month with a tiny
order (say 200 packs against a typical 200,000) produces a 99,900% error. Month-level demand here reflects
*when procurement orders were scheduled*, not consumption. That's why the report uses WAPE (monthly; MA-6 best at 67%)
and MAPE on 3-month totals, which remove timing noise. The ARV total is forecastable to ±14% a quarter ahead;
individual items are not much better than ±40–70%, and the 80% intervals in the plots say so.

## 3b. Invoice price anomalies

Two detectors on 9,909 priced lines (397 skipped: fewer than 8 reference prices):

1. **Robust z-score** of log pack price against the same item over a 3-year window (median/MAD, MAD floored so
   items with near-identical prices don't turn a 5% gap into an alert). |z| ≥ 3.5.
2. **Isolation Forest** (1% contamination) on price ratio, quantity, line value and channel.

A flag also needs the price to be **≥25% from reference** (materiality). Results:

| | |
|---|---|
| Alerts | **576** over 10 years (383 high = both detectors agree or \|z\| ≥ 6; 193 medium) |
| Isolation Forest | 100 flags, all also caught by the z-score: it confirms the most extreme cases and drives severity |
| Amount above reference | $11.1M across all alerts, $6.5M on high-severity |
| Split | **243 one-off invoice anomalies** (check the invoice) vs **333 recurring contract prices** in 65 vendor-item-price groups (raise with the category manager) |

The recurring split matters. The largest alerts are Aluvia 200/50mg bought from AbbVie at $60.80–$82 per pack
while the same pack ran $20–$40 elsewhere: a second price tier that persisted for years
(see `outputs/anomaly_example.png`). That's a contract question, not an invoice error, and it routes to a different person.

## 3c. Weekly job

`src/run_weekly.py` reruns the cleaning step, forecasts and price scoring, then writes:

- `reports/<date>_weekly_report.md` and `reports/latest_report.md`: new alerts in the last 90 days (severity, type,
  vendor, item, paid vs reference), 3-month forecast per series with its backtest error, detector health
- `reports/<date>_alerts.csv` and `reports/latest_alerts.csv`: the alert list

[`.github/workflows/weekly_report.yml`](../.github/workflows/weekly_report.yml) runs it every **Monday 09:00 IST**
(and on demand). It downloads the data, runs the job, shows the report on the Actions run page, uploads it as an
artifact, commits it back to the repo and, if a `SLACK_WEBHOOK_URL` secret is set, posts a 3-line summary to Slack.

The source is a historical extract ending in 2015, so "this week" is the last complete month in the data
(2015-08-31). The latest run flagged 33 alerts in that 90-day window, 31 of them recurring prices from a
South African local wholesaler at 3–4× reference. Pointed at a live feed, the same code runs on new lines unchanged.

## Run

```bash
make data && make p3
AS_OF=2015-06-30 python p3_forecast_anomaly/src/run_weekly.py   # alert window ending on another date
```
