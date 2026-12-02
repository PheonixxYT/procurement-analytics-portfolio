"""
Project 3a - Monthly demand forecasting for the top products (reuses Project 1's cleaned data).

Series: packs per month (by scheduled delivery month) for the 5 items with the most line items,\nplus monthly ARV and HIV-test totals in dose units (denser, closer to how budgets are planned).
Models compared with a rolling-origin backtest (4 origins x 6-month horizon) so one lucky
year can't decide the winner:
  - naive_last      : next months = last observed month
  - seasonal_naive  : next months = same month last year
  - moving_avg_6    : next months = mean of the last 6 months
  - sarima          : SARIMA on log1p(packs), order picked by AIC on each training window
                      from a small grid (seasonal period 12)
Metrics: MAPE on monthly values (months with non-zero actuals) and WAPE (sum|err|/sum actual),
which is the fairer metric for lumpy procurement demand, and the error on the 3-month total\n(what a planner actually orders against; it removes order-timing noise).

Outputs: outputs/forecast_backtest.csv, outputs/forecast_metrics.csv, outputs/forecast_next.csv,
         outputs/forecast_<item>.png, outputs/forecast_summary.json
"""
from pathlib import Path
import itertools
import json
import re
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from statsmodels.tsa.statespace.sarimax import SARIMAX

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[2]
CLEAN = ROOT / "p1_spend_analytics" / "outputs" / "shipments_clean.csv"
OUT = ROOT / "p3_forecast_anomaly" / "outputs"
N_ITEMS, HORIZON, N_ORIGINS, NEXT = 5, 6, 4, 3
GRID = [((p, d, q), (P, 1, Q, 12)) for p, d, q, P, Q in itertools.product([0, 1, 2], [1], [0, 1], [0, 1], [0, 1])]


def slug(s):
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:40]


def build_series(df):
    df = df.copy()
    df["month"] = df["scheduled_date"].dt.to_period("M")
    # Last complete month: line counts collapse at the end of the extract; stop where
    # a month has < 50% of the trailing-12 median line count.
    cnt = df.groupby("month").size()
    med = cnt.rolling(12, min_periods=6).median().shift(1)
    ok = (cnt >= 0.5 * med) | med.isna()
    end = ok[ok].index.max()  # walk back over the thin tail months
    start = pd.Period("2007-01", "M")  # 2006 has < 70 lines in total
    items = df.groupby("item_description").size().sort_values(ascending=False).head(N_ITEMS).index
    idx = pd.period_range(start, end, freq="M")
    series = {it: df[df.item_description == it].groupby("month")["quantity_packs"].sum()
              .reindex(idx, fill_value=0).astype(float) for it in items}
    # Product-group totals in a common unit (tablets / tests = packs x units per pack),
    # because packs of different items aren't additive.
    df["units"] = df["quantity_packs"] * df["units_per_pack"]
    for grp, label in [("ARV", "ARV total (dose units)"), ("HRDT", "HIV rapid tests total (tests)")]:
        series[label] = (df[df.product_group == grp].groupby("month")["units"].sum()
                         .reindex(idx, fill_value=0).astype(float))
    return series, start, end


def fit_sarima(y):
    ly = np.log1p(y.values)
    best = None
    for order, sorder in GRID:
        try:
            r = SARIMAX(ly, order=order, seasonal_order=sorder, enforce_stationarity=False,
                        enforce_invertibility=False).fit(disp=False)
            if best is None or r.aic < best[0]:
                best = (r.aic, order, sorder, r)
        except Exception:
            continue
    return best


def forecast(model, y, h):
    if model == "naive_last":
        return np.repeat(y.iloc[-1], h), None
    if model == "seasonal_naive":
        return y.iloc[-12:].values[:h], None
    if model == "moving_avg_6":
        return np.repeat(y.iloc[-6:].mean(), h), None
    if model == "sarima":
        _, order, sorder, r = fit_sarima(y)
        fc = r.get_forecast(h)
        mean = np.expm1(fc.predicted_mean).clip(min=0)
        ci = np.expm1(fc.conf_int(alpha=0.2)).clip(min=0)  # 80% interval
        return mean, {"order": order, "seasonal_order": sorder, "lo80": ci[:, 0], "hi80": ci[:, 1]}
    raise ValueError(model)


def mape(a, f):
    m = a > 0
    return float(np.mean(np.abs(a[m] - f[m]) / a[m]) * 100) if m.any() else np.nan


def wape(a, f):
    return float(np.abs(a - f).sum() / a.sum() * 100) if a.sum() > 0 else np.nan


MODELS = ["naive_last", "seasonal_naive", "moving_avg_6", "sarima"]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(CLEAN, parse_dates=["scheduled_date"])
    series, start, end = build_series(df)
    print(f"series {start} -> {end}, {len(next(iter(series.values())))} months")

    rows = []
    for item, y in series.items():
        n = len(y)
        origins = [n - HORIZON * k for k in range(N_ORIGINS, 0, -1)]  # non-overlapping test windows
        for o in origins:
            train, test = y.iloc[:o], y.iloc[o:o + HORIZON]
            for m in MODELS:
                f, info = forecast(m, train, len(test))
                for i, (per, a) in enumerate(test.items()):
                    rows.append({"item": item, "origin": str(train.index[-1]), "model": m, "month": str(per),
                                 "step": i + 1, "actual": a, "forecast": float(f[i])})
    bt = pd.DataFrame(rows)
    bt.to_csv(OUT / "forecast_backtest.csv", index=False)

    met = (bt.groupby(["item", "model"])
           .apply(lambda g: pd.Series({"MAPE": mape(g.actual.values, g.forecast.values),
                                       "WAPE": wape(g.actual.values, g.forecast.values)}))
           .reset_index())
    # 3-month total error: what a planner orders against. Absolute % error of the sum of
    # steps 1-3 and of steps 4-6 at each origin, averaged.
    q = bt.assign(block=(bt.step - 1) // 3).groupby(["item", "model", "origin", "block"])[["actual", "forecast"]].sum()
    q["ape"] = (q.forecast - q.actual).abs() / q.actual.replace(0, np.nan) * 100
    q3 = q.groupby(["item", "model"]).ape.mean().rename("MAPE_3mo_total").reset_index()
    met = met.merge(q3, on=["item", "model"])
    # Series are in different units, so "overall" is the mean of per-series scores (macro average),
    # plus how many series each model wins on the planning metric.
    overall = met.groupby("model")[["MAPE", "WAPE", "MAPE_3mo_total"]].mean()
    best_by_item = met.loc[met.groupby("item").MAPE_3mo_total.idxmin()].set_index("item")["model"].to_dict()
    overall["series_won_3mo"] = pd.Series(best_by_item).value_counts().reindex(overall.index, fill_value=0)
    met.round(1).to_csv(OUT / "forecast_metrics.csv", index=False)
    print(met.pivot(index="item", columns="model", values="WAPE").round(1).to_string())
    print(met.pivot(index="item", columns="model", values="MAPE_3mo_total").round(1).to_string())
    print(overall.round(1))

    # ---- final forecasts: refit each item's backtest winner AND SARIMA on full history
    nxt, plots = [], []
    future = pd.period_range(end + 1, periods=NEXT, freq="M")
    for item, y in series.items():
        win = best_by_item[item]
        f_win, _ = forecast(win, y, NEXT)
        f_sar, info = forecast("sarima", y, NEXT)
        for i, per in enumerate(future):
            nxt.append({"item": item, "month": str(per), "selected_model": win,
                        "forecast": round(float(f_win[i])), "sarima_forecast": round(float(f_sar[i])),
                        "sarima_lo80": round(float(info["lo80"][i])), "sarima_hi80": round(float(info["hi80"][i])),
                        "sarima_order": f"{info['order']}x{info['seasonal_order']}"})

        fig, ax = plt.subplots(figsize=(7.5, 3.2), dpi=140)
        sc = 1e6 if "total" in item else 1e3
        hist = y.iloc[-48:]
        ax.plot(hist.index.to_timestamp(), hist.values / sc, color="#2a78d6", lw=1.8, label="Actual")
        last_bt = bt[(bt.item == item) & (bt.origin == bt[bt.item == item].origin.max())]
        for m, c in [("sarima", "#eb6834"), (win, "#1baf7a")] if win != "sarima" else [("sarima", "#eb6834")]:
            s = last_bt[last_bt.model == m]
            ax.plot(pd.PeriodIndex(s.month, freq="M").to_timestamp(), s.forecast / sc, color=c, lw=1.6,
                    ls="--", label=f"Backtest: {m}")
        ft = future.to_timestamp()
        ax.fill_between(ft, info["lo80"] / sc, info["hi80"] / sc, color="#eb6834", alpha=.15, lw=0)
        ax.plot(ft, f_sar / sc, color="#eb6834", lw=2, label="Next 3 months: SARIMA (80% band)")
        ax.set_title(item, loc="left", fontsize=10)
        ax.set_ylabel("Units (millions)" if "total" in item else "Packs (thousands)"); ax.grid(alpha=.25); ax.legend(frameon=False, fontsize=7, ncol=2)
        for sp in ["top", "right"]: ax.spines[sp].set_visible(False)
        fig.tight_layout()
        p = OUT / f"forecast_{slug(item)}.png"
        fig.savefig(p); plt.close(fig); plots.append(p.name)

    pd.DataFrame(nxt).to_csv(OUT / "forecast_next.csv", index=False)
    summary = {
        "series_start": str(start), "series_end": str(end), "items": list(series),
        "backtest": f"{N_ORIGINS} origins x {HORIZON}-month horizon",
        "overall": overall.round(2).to_dict(orient="index"),
        "best_model_by_item": best_by_item, "plots": plots,
        "selection_metric": "MAPE_3mo_total",
        "sarima_beats_seasonal_naive_3mo": int(
            (met.pivot(index="item", columns="model", values="MAPE_3mo_total")
             .eval("sarima < seasonal_naive")).sum()),
        "sarima_beats_naive_last_3mo": int(
            (met.pivot(index="item", columns="model", values="MAPE_3mo_total")
             .eval("sarima < naive_last")).sum()),
    }
    (OUT / "forecast_summary.json").write_text(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
