# Weekly procurement report — as of 2015-08-31

Data window: shipments scheduled up to 2015-08-31. Alerts cover the last 90 days.

## Price alerts

- **33 new alerts** (28 high, 5 medium); estimated amount above reference **$339,246**.
- 2 one-off invoice anomalies → check the invoice; 31 recurring contract prices → raise with category manager.

| Severity | Type | Vendor | Item | Country | Paid / pack | Reference | Above ref. |
|---|---|---|---|---|---:|---:|---:|
| high | recurring contract price | ABBVIE LOGISTICS (FORMERLY ABB | Lopinavir/Ritonavir 200/50mg [Aluvia], tablet | Vietnam | $60.80 | $19.32 | $207,400 |
| high | recurring contract price | ABBVIE LOGISTICS (FORMERLY ABB | Lopinavir/Ritonavir 200/50mg [Aluvia], tablet | Vietnam | $60.80 | $19.32 | $111,996 |
| high | recurring contract price | PHARMACY DIRECT | Abacavir 300mg, tablets, 60 Tabs | South Africa | $53.56 | $11.45 | $3,706 |
| high | recurring contract price | PHARMACY DIRECT | Abacavir 300mg, tablets, 60 Tabs | South Africa | $53.56 | $11.45 | $3,453 |
| high | recurring contract price | PHARMACY DIRECT | Abacavir 300mg, tablets, 60 Tabs | South Africa | $53.56 | $11.45 | $2,948 |
| high | recurring contract price | PHARMACY DIRECT | Abacavir 300mg, tablets, 60 Tabs | South Africa | $53.56 | $11.45 | $1,474 |
| high | recurring contract price | PHARMACY DIRECT | Abacavir 300mg, tablets, 60 Tabs | South Africa | $49.85 | $11.45 | $1,267 |
| high | recurring contract price | PHARMACY DIRECT | Lamivudine/Zidovudine 150/300mg, tablets, 60  | South Africa | $23.00 | $6.60 | $443 |
| high | recurring contract price | PHARMACY DIRECT | Lamivudine/Zidovudine 150/300mg, tablets, 60  | South Africa | $23.00 | $6.60 | $426 |
| high | recurring contract price | PHARMACY DIRECT | Efavirenz 600mg, tablets, 30 Tabs | South Africa | $12.09 | $3.30 | $413 |
| high | recurring contract price | PHARMACY DIRECT | Tenofovir Disoproxil Fumarate 300mg, tablets, | South Africa | $14.85 | $4.02 | $412 |
| high | recurring contract price | PHARMACY DIRECT | Lamivudine/Zidovudine 150/300mg, tablets, 60  | South Africa | $23.00 | $6.60 | $394 |
| high | recurring contract price | PHARMACY DIRECT | Tenofovir Disoproxil Fumarate 300mg, tablets, | South Africa | $14.85 | $4.02 | $390 |
| high | recurring contract price | PHARMACY DIRECT | Tenofovir Disoproxil Fumarate 300mg, tablets, | South Africa | $14.85 | $4.02 | $390 |
| high | recurring contract price | PHARMACY DIRECT | Efavirenz 600mg, tablets, 30 Tabs | South Africa | $12.09 | $3.30 | $387 |

…and 18 more in `2015-08-31_alerts.csv`.

## Demand forecast — next 3 months

Model per series chosen by backtest error on 3-month totals (4 rolling origins). SARIMA 80% band shown for scale.

| Series | Model | 2015-09 | 2015-10 | 2015-11 | 3-mo total | Backtest 3-mo MAPE |
|---|---|---:|---:|---:|---:|---:|
| Efavirenz 600mg, tablets, 30 Tabs | sarima | 182K | 135K | 183K | 500K | 42% |
| Nevirapine 200mg, tablets, 60 Tabs | sarima | 79K | 87K | 78K | 243K | 124% |
| Lamivudine/Zidovudine 150/300mg, tablets, 60 Tabs | sarima | 263K | 250K | 132K | 645K | 74% |
| Lamivudine/Nevirapine/Zidovudine 150/200/300mg, ta | moving_avg_6 | 529K | 529K | 529K | 1.6M | 43% |
| HIV 1/2, Determine Complete HIV Kit, 100 Tests | moving_avg_6 | 27K | 27K | 27K | 82K | 58% |
| ARV total (dose units) | sarima | 155.8M | 122.6M | 133.8M | 412.2M | 14% |
| HIV rapid tests total (tests) | moving_avg_6 | 3.1M | 3.1M | 3.1M | 9.2M | 54% |

Backtest summary (mean across series, 3-month totals): sarima 68%, seasonal_naive 84%, moving_avg_6 102%, naive_last 188%.

## Detector health

- Lines scored: 9,909 (skipped 397 with < 8 reference prices)
- All-time alerts: 576 (383 high); z-score 576, Isolation Forest 100, both 100
- Settings: {"z_threshold": 3.5, "mad_floor_log": 0.1, "materiality": 0.25, "min_reference_lines": 8, "iforest_contamination": 0.01}
