# Project 2 — Late-delivery risk classifier

DataCo Smart Supply Chain dataset: 180,519 order items → 62,897 shipped orders (2015–2018).
Task: score each order at the moment it is placed for the risk that it arrives late, and rank the riskiest orders and routes.

## Results (held-out test period, Jul 2017 – Jan 2018, 12,580 orders, 57.5% late)

| Model | PR-AUC | ROC-AUC | Brier ↓ | Precision, top 30% | Recall, top 30% | Precision, top 50% |
|---|---:|---:|---:|---:|---:|---:|
| Naive: late rate of shipping mode | 0.786 | 0.744 | 0.188 | 0.901 | 0.471 | 0.753 |
| Rule: mode + Same Day 12:00 cut-off | 0.803 | 0.776 | **0.174** | 0.918 | 0.479 | 0.773 |
| Logistic regression | 0.841 | 0.753 | 0.188 | 0.900 | 0.470 | 0.762 |
| **LightGBM** | **0.860** | **0.780** | 0.175 | **0.921** | **0.481** | **0.778** |

"Top 30%" means the logistics team can expedite or warn customers on only the riskiest 30% of orders.
That capacity view is the useful one: with 57% of orders late, the F1-optimal threshold flags almost everything
(recall 0.95, precision 0.60), which is not an actionable list.

## What actually drives late delivery

SHAP and the error analysis agree. Late risk in this dataset is set by two operating rules:

| Order type | Late rate (training) |
|---|---:|
| First Class | **100%** |
| Same Day, ordered at or after 12:00 | **100%** |
| Second Class | 80% |
| Standard Class | 40% |
| Same Day, ordered before 12:00 | **0%** |

Inside Standard and Second Class, no model ranks late orders above on-time ones better than chance
(ROC-AUC 0.51 and 0.50). Region, market, product, customer segment and order value add nothing measurable.

**So the honest conclusion is:** LightGBM wins on ranking metrics, but by a hair over a four-line rule, and the rule is
better calibrated. The business recommendations come from the rules, not the model:
1. First Class promises 1-day delivery and misses it every time. Fix the promise (quote 2 days) or the process.
2. Same Day has a hard noon cut-off. Show it at checkout and route afternoon orders to next-day.
3. For Standard and Second Class, invest in data about carrier and warehouse events; order attributes alone can't predict lateness.

## Method

- **Leakage removed.** `Days for shipping (real)`, `Delivery Status`, shipping date and `Order Status` are only known
  after the fact. With them in, any model scores ~98% accuracy and is useless.
- **Cancelled shipments removed** (7,754 items). They are labelled "not late" by construction.
- **Order grain.** The label is per order; items are aggregated so one order never straddles train and test.
- **Time-based split.** Train 70% (2015-01 → 2017-03), validate 10% (threshold tuning, early stopping), test the latest 20%.
- **Baselines first.** Naive mode rate and a rule baseline, then logistic regression (one-hot + scaled), then LightGBM
  with native categoricals and early stopping on log-loss. Early stopping on PR-AUC stopped at 12 trees and left
  First Class orders scored at 0.69 despite a 100% late rate; log-loss fixed the calibration (0.997).

## Outputs

| File | What it is |
|---|---|
| `outputs/model_comparison.md` | Full results, rule table, within-mode test, top routes |
| `outputs/metrics.json` | All metrics including confusion matrices and split dates |
| `outputs/pr_curves.png` | Precision-recall curves, all four models |
| `outputs/shap_summary.png`, `shap_beeswarm.png` | Global feature importance and direction |
| `outputs/high_risk_orders.csv` | Every test order with risk score, rank, flag and actual outcome |
| `outputs/high_risk_routes.csv` | Shipping mode × market × region ranked by mean risk (≥30 orders) |
| `outputs/feature_importance.csv` | Mean \|SHAP\| and gain importance |
| `outputs/lgbm_model.txt` | Saved LightGBM model |

## Run

```bash
make data && make p2     # ~10 s after the 96 MB download
```
