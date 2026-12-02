"""
Project 2 - Late-delivery risk classifier (DataCo Smart Supply Chain dataset).

Design choices that matter more than the model:
  1. Leakage control. Only fields known when the order is placed are used.
     Dropped: Days for shipping (real), Delivery Status, shipping date, Order Status,
     and anything derived from them. With them in, accuracy is ~98% and meaningless.
  2. Population. Cancelled shipments are labelled 0 by construction (they never ship),
     so they are removed; the model scores orders that will ship.
  3. Grain. The label is per order, but the file is per order item. Items are
     aggregated to one row per order so the same order never sits in train and test.
  4. Time-based split. Train on the earliest 70% of orders, validate on the next 10%
     (threshold tuning), test on the latest 20%. This mimics scoring future orders.
  5. Metrics. Precision/recall, PR-AUC and precision in the top-k riskiest orders,
     because the business action is "expedite the riskiest N orders", not "be accurate".

Outputs (p2_late_delivery_risk/outputs/):
  metrics.json, model_comparison.md, pr_curves.png, shap_summary.png, shap_beeswarm.png,
  feature_importance.csv, high_risk_orders.csv, high_risk_routes.csv, lgbm_model.txt
"""
from pathlib import Path
import json
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import lightgbm as lgb
import shap
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, roc_auc_score, precision_recall_curve,
                             precision_score, recall_score, f1_score, confusion_matrix, accuracy_score, brier_score_loss)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "DataCoSupplyChainDataset.csv"
OUT = ROOT / "p2_late_delivery_risk" / "outputs"
SEED = 42

LEAKY = ["Days for shipping (real)", "Delivery Status", "shipping date (DateOrders)", "Order Status"]
CAT = ["shipping_mode", "market", "order_region", "order_country", "customer_segment",
       "payment_type", "main_department", "main_category"]
NUM = ["scheduled_days", "n_items", "total_qty", "order_sales", "avg_discount_rate", "avg_item_price",
       "order_profit", "order_dow", "order_hour", "order_month", "is_weekend"]


def load_orders() -> pd.DataFrame:
    d = pd.read_csv(RAW, encoding="latin-1")
    d = d[d["Delivery Status"] != "Shipping canceled"].copy()
    d["order_dt"] = pd.to_datetime(d["order date (DateOrders)"], format="%m/%d/%Y %H:%M")
    d = d.drop(columns=LEAKY)

    # main line of the order = highest-value item (gives the order its category)
    d = d.sort_values(["Order Id", "Sales"], ascending=[True, False])
    first = d.groupby("Order Id").first()
    g = d.groupby("Order Id")
    o = pd.DataFrame({
        "order_dt": first["order_dt"],
        "label_late": first["Late_delivery_risk"],
        "shipping_mode": first["Shipping Mode"],
        "scheduled_days": first["Days for shipment (scheduled)"],
        "market": first["Market"],
        "order_region": first["Order Region"],
        "order_country": first["Order Country"],
        "order_city": first["Order City"],
        "customer_segment": first["Customer Segment"],
        "payment_type": first["Type"],
        "main_department": first["Department Name"],
        "main_category": first["Category Name"],
        "n_items": g.size(),
        "total_qty": g["Order Item Quantity"].sum(),
        "order_sales": g["Sales"].sum(),
        "avg_discount_rate": g["Order Item Discount Rate"].mean(),
        "avg_item_price": g["Order Item Product Price"].mean(),
        "order_profit": g["Order Profit Per Order"].sum(),
    }).reset_index().rename(columns={"Order Id": "order_id"})
    o["order_dow"] = o["order_dt"].dt.dayofweek
    o["order_hour"] = o["order_dt"].dt.hour
    o["order_month"] = o["order_dt"].dt.month
    o["is_weekend"] = (o["order_dow"] >= 5).astype(int)
    # rare countries -> "Other" (fit on full data is harmless: it uses counts, not the label)
    vc = o["order_country"].value_counts()
    o.loc[o["order_country"].map(vc) < 100, "order_country"] = "Other"
    return o.sort_values("order_dt").reset_index(drop=True)


def capacity_point(y, p, frac, seed=SEED):
    """Precision/recall if the team can only act on the riskiest `frac` of orders.
    Ties are broken randomly so a coarse score isn't credited with a lucky order."""
    rng = np.random.default_rng(seed)
    order = np.lexsort((rng.random(len(p)), -p))
    k = int(len(p) * frac)
    hit = y[order[:k]].sum()
    return {"precision": round(float(hit / k), 4), "recall": round(float(hit / y.sum()), 4)}


def evaluate(y, p, thr):
    pred = (p >= thr).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred).ravel()
    return {
        "pr_auc": round(average_precision_score(y, p), 4),
        "roc_auc": round(roc_auc_score(y, p), 4),
        "threshold": round(float(thr), 4),
        "precision": round(precision_score(y, pred), 4),
        "recall": round(recall_score(y, pred), 4),
        "f1": round(f1_score(y, pred), 4),
        "accuracy": round(accuracy_score(y, pred), 4),
        "brier": round(float(brier_score_loss(y, p)), 4),
        "capacity_30pct": capacity_point(y, p, 0.30),
        "capacity_50pct": capacity_point(y, p, 0.50),
        "confusion": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }


def rule_key(df):
    """Two operating rules found in EDA: shipping mode, and the Same Day 12:00 cut-off."""
    return df["shipping_mode"] + np.where((df["shipping_mode"] == "Same Day") & (df["order_hour"] >= 12),
                                          " (after 12:00)", "")


def best_f1_threshold(y, p):
    pr, rc, th = precision_recall_curve(y, p)
    f1 = 2 * pr * rc / np.clip(pr + rc, 1e-9, None)
    return th[np.nanargmax(f1[:-1])]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    o = load_orders()
    n = len(o)
    i_tr, i_va = int(n * 0.7), int(n * 0.8)
    tr, va, te = o.iloc[:i_tr], o.iloc[i_tr:i_va], o.iloc[i_va:]
    y_tr, y_va, y_te = tr.label_late.values, va.label_late.values, te.label_late.values
    split_info = {k: {"orders": len(s), "from": str(s.order_dt.min().date()), "to": str(s.order_dt.max().date()),
                      "late_rate": round(float(s.label_late.mean()), 4)} for k, s in
                  [("train", tr), ("valid", va), ("test", te)]}
    print(json.dumps(split_info, indent=1))

    # ---------- naive baseline: late rate of the shipping mode in training
    mode_rate = tr.groupby("shipping_mode").label_late.mean()
    p_naive_va, p_naive_te = va.shipping_mode.map(mode_rate).values, te.shipping_mode.map(mode_rate).values
    # ---------- rule baseline: late rate of (mode, same-day cut-off) cell in training
    rule_rate = tr.assign(k=rule_key(tr)).groupby("k").label_late.mean()
    p_rule_va, p_rule_te = rule_key(va).map(rule_rate).values, rule_key(te).map(rule_rate).values

    # ---------- logistic regression baseline
    pre = ColumnTransformer([
        ("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=50), CAT),
        ("num", StandardScaler(), NUM)])
    logit = Pipeline([("pre", pre), ("clf", LogisticRegression(max_iter=2000, C=1.0))])
    logit.fit(tr[CAT + NUM], y_tr)
    p_lr_va, p_lr_te = logit.predict_proba(va[CAT + NUM])[:, 1], logit.predict_proba(te[CAT + NUM])[:, 1]

    # ---------- LightGBM
    def to_lgb(df):
        x = df[CAT + NUM].copy()
        for c in CAT:
            x[c] = pd.Categorical(x[c], categories=sorted(o[c].unique()))
        return x
    X_tr, X_va, X_te = to_lgb(tr), to_lgb(va), to_lgb(te)
    gbm = lgb.LGBMClassifier(n_estimators=2000, learning_rate=0.03, num_leaves=31, min_child_samples=50,
                             subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0,
                             random_state=SEED, verbose=-1)
    gbm.fit(X_tr, y_tr, eval_set=[(X_va, y_va)], eval_metric="binary_logloss",
            callbacks=[lgb.early_stopping(100, verbose=False)])
    p_gb_va, p_gb_te = gbm.predict_proba(X_va)[:, 1], gbm.predict_proba(X_te)[:, 1]
    print("best iteration:", gbm.best_iteration_)

    # ---------- evaluate on the untouched test period, thresholds tuned on validation
    results = {}
    MODELS = [("naive_mode_rate", "Naive: late rate of shipping mode", p_naive_va, p_naive_te),
              ("rule_mode_cutoff", "Rule: mode + Same Day 12:00 cut-off", p_rule_va, p_rule_te),
              ("logistic_regression", "Logistic regression", p_lr_va, p_lr_te),
              ("lightgbm", "LightGBM", p_gb_va, p_gb_te)]
    for name, _, pva, pte in MODELS:
        results[name] = evaluate(y_te, pte, best_f1_threshold(y_va, pva))

    # Residual signal: inside the two modes the rules can't decide (Standard, Second Class),
    # does the model rank late orders above on-time ones better than chance (ROC-AUC 0.5)?
    seg = te.shipping_mode.isin(["Standard Class", "Second Class"]).values
    results["within_uncertain_modes"] = {}
    for m in ["Standard Class", "Second Class"]:
        mk = (te.shipping_mode == m).values
        results["within_uncertain_modes"][m] = {
            "orders": int(mk.sum()), "late_rate": round(float(y_te[mk].mean()), 4),
            "lightgbm_roc_auc": round(roc_auc_score(y_te[mk], p_gb_te[mk]), 4),
            "logistic_roc_auc": round(roc_auc_score(y_te[mk], p_lr_te[mk]), 4)}
    results["base_rate_test"] = round(float(y_te.mean()), 4)
    results["rule_cells_train_late_rate"] = rule_rate.round(4).to_dict()
    results["split"] = split_info
    results["lightgbm_best_iteration"] = int(gbm.best_iteration_)
    (OUT / "metrics.json").write_text(json.dumps(results, indent=2))
    for k, *_ in MODELS:
        print(k, {m: results[k][m] for m in ["pr_auc", "roc_auc", "precision", "recall", "f1", "capacity_30pct"]})
    print(results["within_uncertain_modes"])

    # ---------- PR curves
    fig, ax = plt.subplots(figsize=(6.4, 4.6), dpi=150)
    for name, p, c in [("Naive (mode late-rate)", p_naive_te, "#9aa5b1"), ("Rule (mode + 12:00 cut-off)", p_rule_te, "#1baf7a"),
                       ("Logistic regression", p_lr_te, "#eb6834"), ("LightGBM", p_gb_te, "#2a78d6")]:
        pr, rc, _ = precision_recall_curve(y_te, p)
        ax.plot(rc, pr, lw=2, color=c, label=f"{name}  (PR-AUC {average_precision_score(y_te, p):.3f})")
    ax.axhline(y_te.mean(), color="#9aa5b1", ls=":", lw=1, label=f"Base rate {y_te.mean():.2f}")
    ax.set_xlabel("Recall (share of late orders caught)"); ax.set_ylabel("Precision")
    ax.set_title("Precision-recall on the held-out test period", loc="left", fontsize=11)
    ax.set_ylim(0.4, 1.01); ax.grid(alpha=.25); ax.legend(frameon=False, fontsize=8, loc="lower left")
    for s in ["top", "right"]: ax.spines[s].set_visible(False)
    fig.tight_layout(); fig.savefig(OUT / "pr_curves.png"); plt.close(fig)

    # ---------- SHAP
    sample = X_te.sample(min(4000, len(X_te)), random_state=SEED)
    expl = shap.TreeExplainer(gbm)
    sv = expl.shap_values(sample)
    sv = sv[1] if isinstance(sv, list) else sv
    imp = pd.DataFrame({"feature": sample.columns, "mean_abs_shap": np.abs(sv).mean(0)}) \
            .sort_values("mean_abs_shap", ascending=False)
    imp["gain_importance"] = imp.feature.map(dict(zip(sample.columns, gbm.booster_.feature_importance("gain"))))
    imp.round(5).to_csv(OUT / "feature_importance.csv", index=False)
    plt.figure(); shap.summary_plot(sv, sample, plot_type="bar", show=False, max_display=12, color="#2a78d6")
    plt.title("What drives predicted late-delivery risk (mean |SHAP|)", loc="left", fontsize=11)
    plt.tight_layout(); plt.savefig(OUT / "shap_summary.png", dpi=150); plt.close()
    plt.figure(); shap.summary_plot(sv, sample, show=False, max_display=12)
    plt.tight_layout(); plt.savefig(OUT / "shap_beeswarm.png", dpi=150); plt.close()

    # Direction check for the top feature: how risk moves with shipping mode
    mode_effect = (pd.DataFrame({"mode": sample["shipping_mode"].astype(str),
                                 "shap": sv[:, list(sample.columns).index("shipping_mode")]})
                   .groupby("mode").shap.mean().sort_values(ascending=False).round(3).to_dict())

    # ---------- outputs: ranked lists
    te_out = te[["order_id", "order_dt", "shipping_mode", "scheduled_days", "market", "order_region",
                 "order_country", "order_city", "customer_segment", "main_category", "order_sales"]].copy()
    te_out["risk_score"] = p_gb_te.round(4)
    te_out["flag_high_risk"] = (p_gb_te >= results["lightgbm"]["threshold"]).astype(int)
    te_out["actual_late"] = y_te
    te_out["risk_rank"] = te_out.risk_score.rank(ascending=False, method="first").astype(int)
    te_out.sort_values("risk_rank").to_csv(OUT / "high_risk_orders.csv", index=False)

    routes = (te_out.groupby(["shipping_mode", "market", "order_region"])
              .agg(orders=("order_id", "size"), mean_risk=("risk_score", "mean"),
                   flagged=("flag_high_risk", "sum"), actual_late_rate=("actual_late", "mean"),
                   sales=("order_sales", "sum"))
              .query("orders >= 30").sort_values("mean_risk", ascending=False).reset_index())
    routes.round(4).to_csv(OUT / "high_risk_routes.csv", index=False)
    gbm.booster_.save_model(str(OUT / "lgbm_model.txt"))

    # ---------- markdown summary
    R = results
    lines = ["# Late-delivery risk — model comparison (held-out test period)", "",
             f"Test period {split_info['test']['from']} → {split_info['test']['to']}, "
             f"{split_info['test']['orders']:,} orders, late rate {R['base_rate_test']:.1%}. "
             "Thresholds were tuned for F1 on the validation period, never on test.", "",
             "| Model | PR-AUC | ROC-AUC | Precision @F1 thr | Recall @F1 thr | Precision, top 30% | Recall, top 30% | Precision, top 50% | Recall, top 50% |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for k, lab, *_ in MODELS:
        m = R[k]
        lines.append(f"| {lab} | {m['pr_auc']:.3f} | {m['roc_auc']:.3f} | {m['precision']:.3f} | {m['recall']:.3f} | "
                     f"{m['capacity_30pct']['precision']:.3f} | {m['capacity_30pct']['recall']:.3f} | "
                     f"{m['capacity_50pct']['precision']:.3f} | {m['capacity_50pct']['recall']:.3f} |")
    lines += ["", "\"Top 30%\" = the team can expedite or proactively notify only the riskiest 30% of orders. "
              "With a 57% base rate the F1-optimal threshold flags almost every order, so capacity points are the useful view.",
              "", "## Late rate by rule cell (training period)", "", "| Cell | Late rate |", "|---|---:|"]
    lines += [f"| {k} | {v:.1%} |" for k, v in sorted(R["rule_cells_train_late_rate"].items(), key=lambda t: -t[1])]
    lines += ["", "## Is there signal beyond the rules?", "",
              "ROC-AUC inside the two modes where the rules leave uncertainty (0.5 = no better than chance):", "",
              "| Mode | Test orders | Late rate | LightGBM ROC-AUC | Logistic ROC-AUC |", "|---|---:|---:|---:|---:|"]
    for m, v in R["within_uncertain_modes"].items():
        lines.append(f"| {m} | {v['orders']:,} | {v['late_rate']:.1%} | {v['lightgbm_roc_auc']:.3f} | {v['logistic_roc_auc']:.3f} |")
    lines += ["", "## Top drivers (mean |SHAP| on test sample)", "", "| Feature | Mean abs SHAP |", "|---|---:|"]
    for _, r in imp.head(10).iterrows():
        lines.append(f"| {r.feature} | {r.mean_abs_shap:.4f} |")
    lines += ["", "Average SHAP contribution of each shipping mode (positive = pushes toward late):", ""]
    lines += [f"- {k}: {v:+.3f}" for k, v in mode_effect.items()]
    lines += ["", "## Highest-risk routes (mode × market × region, ≥30 test orders)", "",
              "| Mode | Market | Region | Orders | Mean risk | Actual late rate |", "|---|---|---|---:|---:|---:|"]
    for _, r in routes.head(10).iterrows():
        lines.append(f"| {r.shipping_mode} | {r.market} | {r.order_region} | {r.orders} | {r.mean_risk:.2f} | "
                     f"{r.actual_late_rate:.2f} |")
    (OUT / "model_comparison.md").write_text("\n".join(lines) + "\n")
    print(imp.head(8).to_string()); print(mode_effect)


if __name__ == "__main__":
    main()
