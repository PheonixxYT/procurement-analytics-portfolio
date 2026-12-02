"""
Project 3b - Invoice unit-price anomaly detection (USAID SCMS lines, Project 1 cleaned data).

Two detectors, combined:
  1. Robust z-score of log(pack price) against the same item's prices in a 3-year window
     centred on the line's year (median / MAD, so a few bad prices can't hide themselves
     by inflating the standard deviation). |z| >= 3.5 flags the line.
  2. Isolation Forest over price-context features (robust z, log ratio to the item's
     all-time median, log quantity, log line value, RDC vs direct), contamination 1%.
     Catches odd combinations the single z-score misses (e.g. normal price, absurd quantity).

Materiality: a flag needs the price at least 25% away from the reference.
Severity:  high   = both detectors agree, or |z| >= 6
           medium = one detector only
Type:      recurring contract price = same vendor billed the same flagged price >= 3 times
           (a pricing-tier question for the category manager); otherwise one-off invoice.
Estimated overpay = packs x (price - reference median) for lines priced above the reference.

Outputs: outputs/price_anomalies.csv (all scored lines), outputs/price_alerts.csv (flagged),
         outputs/anomaly_summary.json, outputs/anomaly_example.png
"""
from pathlib import Path
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

ROOT = Path(__file__).resolve().parents[2]
CLEAN = ROOT / "p1_spend_analytics" / "outputs" / "shipments_clean.csv"
OUT = ROOT / "p3_forecast_anomaly" / "outputs"
Z_THR, MIN_REF, SEED = 3.5, 8, 42
MAD_FLOOR = 0.10      # log units: deviations under ~35% never reach |z| 3.5
MATERIALITY = 0.25    # ignore flags where price is within 25% of reference
RECURRING_MIN = 3     # same vendor + item + price flagged this often = contract-level gap


def reference_stats(d: pd.DataFrame) -> pd.DataFrame:
    """Median and MAD of log price for each item over year-1..year+1."""
    stats = []
    for (item, yr), _ in d.groupby(["item_description", "po_year"]):
        ref = d[(d.item_description == item) & (d.po_year.between(yr - 1, yr + 1))].log_price
        med = ref.median()
        mad = (ref - med).abs().median() * 1.4826
        stats.append((item, yr, med, mad, len(ref)))
    return pd.DataFrame(stats, columns=["item_description", "po_year", "ref_med", "ref_mad", "ref_n"])


def score(d: pd.DataFrame) -> pd.DataFrame:
    d = d[(d.valid_price == 1) & (d.quantity_packs > 0)].copy()
    d["log_price"] = np.log(d.pack_price_usd)
    d = d.merge(reference_stats(d), on=["item_description", "po_year"])
    # floor the MAD so items with near-identical prices don't turn a 5% gap into a huge z
    d["robust_z"] = (d.log_price - d.ref_med) / np.maximum(d.ref_mad, MAD_FLOOR)
    d.loc[d.ref_n < MIN_REF, "robust_z"] = np.nan
    d["ref_price"] = np.exp(d.ref_med)
    d["price_vs_ref_pct"] = (d.pack_price_usd / d.ref_price - 1) * 100

    scored = d[d.robust_z.notna()].copy()
    item_med = scored.groupby("item_description").log_price.transform("median")
    X = np.column_stack([
        scored.robust_z.clip(-20, 20),
        scored.log_price - item_med,
        np.log1p(scored.quantity_packs),
        np.log1p(scored.line_value_usd),
        scored.is_rdc_fulfilled,
    ])
    iso = IsolationForest(n_estimators=400, contamination=0.01, random_state=SEED).fit(X)
    scored["iforest_score"] = -iso.score_samples(X)  # higher = more anomalous
    material = (scored.price_vs_ref_pct.abs() >= MATERIALITY * 100)
    scored["flag_z"] = ((scored.robust_z.abs() >= Z_THR) & material).astype(int)
    scored["flag_iforest"] = ((iso.predict(X) == -1) & material).astype(int)
    scored["severity"] = np.select(
        [(scored.flag_z & scored.flag_iforest).astype(bool) | (scored.robust_z.abs() >= 6),
         (scored.flag_z | scored.flag_iforest).astype(bool)], ["high", "medium"], default="")
    scored["direction"] = np.where(scored.robust_z > 0, "above reference", "below reference")
    # Recurring = the same vendor billed the same flagged price for this item repeatedly:
    # a contract / price-tier question for the category manager, not an invoice error.
    flagged = scored.severity != ""
    key = scored.vendor + "|" + scored.item_description + "|" + scored.pack_price_usd.round(2).astype(str)
    rep = key[flagged].map(key[flagged].value_counts())
    scored["alert_type"] = ""
    scored.loc[flagged, "alert_type"] = np.where(rep >= RECURRING_MIN, "recurring contract price", "one-off invoice")
    scored["est_overpay_usd"] = np.where(
        (scored.severity != "") & (scored.pack_price_usd > scored.ref_price),
        scored.quantity_packs * (scored.pack_price_usd - scored.ref_price), 0.0)
    return scored


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(CLEAN, parse_dates=["scheduled_date"])
    s = score(df)
    cols = ["line_id", "scheduled_date", "po_year", "vendor", "country", "item_description", "product_group",
            "quantity_packs", "pack_price_usd", "ref_price", "price_vs_ref_pct", "robust_z", "iforest_score",
            "flag_z", "flag_iforest", "severity", "alert_type", "direction", "line_value_usd", "est_overpay_usd"]
    s[cols].to_csv(OUT / "price_anomalies.csv", index=False)
    alerts = s[s.severity != ""].sort_values(["severity", "est_overpay_usd"], ascending=[True, False])
    alerts[cols].to_csv(OUT / "price_alerts.csv", index=False)

    summary = {
        "lines_scored": int(len(s)),
        "lines_not_scored_thin_reference": int((df.valid_price == 1).sum() - len(s)),
        "flag_z": int(s.flag_z.sum()), "flag_iforest": int(s.flag_iforest.sum()),
        "both": int((s.flag_z & s.flag_iforest).sum()),
        "high": int((s.severity == "high").sum()), "medium": int((s.severity == "medium").sum()),
        "est_overpay_usd_high": round(float(alerts.loc[alerts.severity == "high", "est_overpay_usd"].sum()), 0),
        "est_overpay_usd_all": round(float(alerts.est_overpay_usd.sum()), 0),
        "above_reference": int((alerts.direction == "above reference").sum()),
        "one_off_invoice": int((alerts.alert_type == "one-off invoice").sum()),
        "recurring_contract_price": int((alerts.alert_type == "recurring contract price").sum()),
        "recurring_groups": int(alerts[alerts.alert_type == "recurring contract price"]
                                .groupby(["vendor", "item_description", "pack_price_usd"]).ngroups),
        "settings": {"z_threshold": Z_THR, "mad_floor_log": MAD_FLOOR, "materiality": MATERIALITY,
                     "min_reference_lines": MIN_REF, "iforest_contamination": 0.01},
        "below_reference": int((alerts.direction == "below reference").sum()),
    }
    (OUT / "anomaly_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))

    # example plot: the item with the largest high-severity overpay
    top_item = (alerts[alerts.severity == "high"].groupby("item_description").est_overpay_usd.sum()
                .idxmax())
    it = s[s.item_description == top_item].sort_values("scheduled_date")
    fig, ax = plt.subplots(figsize=(7.5, 3.4), dpi=140)
    ax.scatter(it.scheduled_date, it.pack_price_usd, s=12, color="#9aa5b1", label="Line price", zorder=2)
    ref = it.groupby("po_year").ref_price.first()
    ax.step(pd.to_datetime(ref.index.astype(str) + "-07-01"), ref.values, where="mid", color="#2a78d6", lw=1.6,
            label="Reference median (±1 yr)", zorder=3)
    for sev, c in [("medium", "#eda100"), ("high", "#d03b3b")]:
        f = it[it.severity == sev]
        ax.scatter(f.scheduled_date, f.pack_price_usd, s=36, color=c, edgecolor="white", lw=.8,
                   label=f"{sev.title()} alert", zorder=4)
    ax.set_title(top_item, loc="left", fontsize=10); ax.set_ylabel("Pack price (USD)")
    ax.grid(alpha=.25); ax.legend(frameon=False, fontsize=7)
    for sp in ["top", "right"]: ax.spines[sp].set_visible(False)
    fig.tight_layout(); fig.savefig(OUT / "anomaly_example.png"); plt.close(fig)
    print(alerts[cols].head(10)[["vendor", "item_description", "pack_price_usd", "ref_price", "robust_z",
                                 "severity", "alert_type", "est_overpay_usd"]].to_string())


if __name__ == "__main__":
    main()
