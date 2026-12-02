# Late-delivery risk — model comparison (held-out test period)

Test period 2017-07-10 → 2018-01-31, 12,580 orders, late rate 57.5%. Thresholds were tuned for F1 on the validation period, never on test.

| Model | PR-AUC | ROC-AUC | Precision @F1 thr | Recall @F1 thr | Precision, top 30% | Recall, top 30% | Precision, top 50% | Recall, top 50% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Naive: late rate of shipping mode | 0.786 | 0.744 | 0.575 | 1.000 | 0.901 | 0.471 | 0.753 | 0.656 |
| Rule: mode + Same Day 12:00 cut-off | 0.803 | 0.776 | 0.590 | 1.000 | 0.918 | 0.479 | 0.773 | 0.673 |
| Logistic regression | 0.841 | 0.753 | 0.578 | 0.989 | 0.900 | 0.470 | 0.762 | 0.663 |
| LightGBM | 0.860 | 0.780 | 0.603 | 0.954 | 0.920 | 0.481 | 0.778 | 0.677 |

"Top 30%" = the team can expedite or proactively notify only the riskiest 30% of orders. With a 57% base rate the F1-optimal threshold flags almost every order, so capacity points are the useful view.

## Late rate by rule cell (training period)

| Cell | Late rate |
|---|---:|
| First Class | 100.0% |
| Same Day (after 12:00) | 100.0% |
| Second Class | 80.1% |
| Standard Class | 40.0% |
| Same Day | 0.0% |

## Is there signal beyond the rules?

ROC-AUC inside the two modes where the rules leave uncertainty (0.5 = no better than chance):

| Mode | Test orders | Late rate | LightGBM ROC-AUC | Logistic ROC-AUC |
|---|---:|---:|---:|---:|
| Standard Class | 7,508 | 39.6% | 0.511 | 0.510 |
| Second Class | 2,470 | 80.2% | 0.499 | 0.487 |

## Top drivers (mean |SHAP| on test sample)

| Feature | Mean abs SHAP |
|---|---:|
| shipping_mode | 1.2559 |
| scheduled_days | 0.4976 |
| order_hour | 0.2096 |
| order_country | 0.0516 |
| avg_discount_rate | 0.0260 |
| avg_item_price | 0.0257 |
| order_sales | 0.0223 |
| main_category | 0.0158 |
| order_profit | 0.0157 |
| order_region | 0.0128 |

Average SHAP contribution of each shipping mode (positive = pushes toward late):

- First Class: +3.413
- Second Class: +0.564
- Standard Class: -0.949
- Same Day: -0.970

## Highest-risk routes (mode × market × region, ≥30 test orders)

| Mode | Market | Region | Orders | Mean risk | Actual late rate |
|---|---|---|---:|---:|---:|
| First Class | Pacific Asia | South Asia | 167 | 1.00 | 1.00 |
| First Class | Pacific Asia | Eastern Asia | 195 | 1.00 | 1.00 |
| First Class | Pacific Asia | Southeast Asia | 242 | 1.00 | 1.00 |
| First Class | Europe | Western Europe | 665 | 1.00 | 1.00 |
| First Class | Pacific Asia | Oceania | 208 | 1.00 | 1.00 |
| First Class | Europe | Southern Europe | 213 | 1.00 | 1.00 |
| First Class | Europe | Northern Europe | 210 | 1.00 | 1.00 |
| Second Class | Pacific Asia | Eastern Asia | 235 | 0.83 | 0.81 |
| Second Class | Pacific Asia | Oceania | 272 | 0.81 | 0.78 |
| Second Class | Europe | Western Europe | 808 | 0.80 | 0.80 |
