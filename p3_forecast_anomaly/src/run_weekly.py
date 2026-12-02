"""
Project 3c - Weekly job: refresh data -> forecast -> score prices -> write report + alert list.

Run locally:      python p3_forecast_anomaly/src/run_weekly.py
Past window:      AS_OF=2015-06-30 python p3_forecast_anomaly/src/run_weekly.py
                  (moves the alert window only; forecasts always use all available history)
In CI:            .github/workflows/weekly_report.yml runs this every Monday 09:00 IST.

The source data is a static historical extract (ends 2015), so "today" defaults to the last
complete month in the data. Point the pipeline at a live feed and the same code runs on new lines.

Outputs (p3_forecast_anomaly/reports/):
  <as_of>_weekly_report.md, <as_of>_alerts.csv, latest_report.md, latest_alerts.csv
Optional: if SLACK_WEBHOOK_URL is set, posts a 3-line summary to that Slack channel.
If GITHUB_STEP_SUMMARY is set (GitHub Actions), the report is shown on the run page.
"""
from pathlib import Path
import json
import os
import subprocess
import sys
import urllib.request

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
P3 = ROOT / "p3_forecast_anomaly"
OUT, REP = P3 / "outputs", P3 / "reports"
LOOKBACK_DAYS = int(os.environ.get("LOOKBACK_DAYS", 90))


def run(script):
    print(f"--> {script}", flush=True)
    subprocess.run([sys.executable, str(ROOT / script)], check=True, cwd=ROOT)


def fmt_n(v):
    return f"{v/1e6:,.1f}M" if v >= 1e6 else f"{v/1e3:,.0f}K" if v >= 1e3 else f"{v:,.0f}"


def main():
    REP.mkdir(parents=True, exist_ok=True)
    # 1. refresh: clean data (Project 1 pipeline), forecast, anomaly scoring
    run("p1_spend_analytics/src/clean.py")
    run("p3_forecast_anomaly/src/forecast.py")
    run("p3_forecast_anomaly/src/anomaly.py")

    fsum = json.loads((OUT / "forecast_summary.json").read_text())
    asum = json.loads((OUT / "anomaly_summary.json").read_text())
    fnext = pd.read_csv(OUT / "forecast_next.csv")
    fmet = pd.read_csv(OUT / "forecast_metrics.csv")
    alerts = pd.read_csv(OUT / "price_alerts.csv", parse_dates=["scheduled_date"])

    as_of = pd.Timestamp(os.environ.get("AS_OF") or pd.Period(fsum["series_end"], "M").end_time.normalize())
    window = alerts[(alerts.scheduled_date > as_of - pd.Timedelta(days=LOOKBACK_DAYS)) &
                    (alerts.scheduled_date <= as_of)].copy()
    window = window.sort_values(["severity", "est_overpay_usd"], ascending=[True, False])
    tag = as_of.strftime("%Y-%m-%d")
    window.to_csv(REP / f"{tag}_alerts.csv", index=False)
    window.to_csv(REP / "latest_alerts.csv", index=False)

    # 2. report
    L = [f"# Weekly procurement report — as of {tag}", "",
         f"Data window: shipments scheduled up to {tag}. Alerts cover the last {LOOKBACK_DAYS} days.", "",
         "## Price alerts", ""]
    if window.empty:
        L.append("No new price alerts in the window.")
    else:
        hi = window[window.severity == "high"]
        L += [f"- **{len(window)} new alerts** ({len(hi)} high, {len(window) - len(hi)} medium); "
              f"estimated amount above reference **${window.est_overpay_usd.sum():,.0f}**.",
              f"- {int((window.alert_type == 'one-off invoice').sum())} one-off invoice anomalies → check the invoice; "
              f"{int((window.alert_type == 'recurring contract price').sum())} recurring contract prices → raise with category manager.",
              "", "| Severity | Type | Vendor | Item | Country | Paid / pack | Reference | Above ref. |",
              "|---|---|---|---|---|---:|---:|---:|"]
        for _, r in window.head(15).iterrows():
            L.append(f"| {r.severity} | {r.alert_type} | {r.vendor[:30]} | {r.item_description[:45]} | {r.country} | "
                     f"${r.pack_price_usd:,.2f} | ${r.ref_price:,.2f} | ${r.est_overpay_usd:,.0f} |")
        if len(window) > 15:
            L.append(f"\n…and {len(window) - 15} more in `{tag}_alerts.csv`.")
    L += ["", "## Demand forecast — next 3 months", "",
          "Model per series chosen by backtest error on 3-month totals (4 rolling origins). "
          "SARIMA 80% band shown for scale.", "",
          "| Series | Model | " + " | ".join(sorted(fnext.month.unique())) + " | 3-mo total | Backtest 3-mo MAPE |",
          "|---|---|" + "---:|" * (fnext.month.nunique() + 2)]
    for item, g in fnext.groupby("item", sort=False):
        g = g.sort_values("month")
        m = g.selected_model.iloc[0]
        err = fmet[(fmet["item"] == item) & (fmet.model == m)].MAPE_3mo_total.iloc[0]
        L.append(f"| {item[:50]} | {m} | " + " | ".join(fmt_n(v) for v in g.forecast) +
                 f" | {fmt_n(g.forecast.sum())} | {err:.0f}% |")
    o = fsum["overall"]
    L += ["", "Backtest summary (mean across series, 3-month totals): " +
          ", ".join(f"{k} {v['MAPE_3mo_total']:.0f}%" for k, v in sorted(o.items(), key=lambda t: t[1]['MAPE_3mo_total'])) + ".",
          "", "## Detector health", "",
          f"- Lines scored: {asum['lines_scored']:,} (skipped {asum['lines_not_scored_thin_reference']} with < 8 reference prices)",
          f"- All-time alerts: {asum['high'] + asum['medium']:,} ({asum['high']} high); "
          f"z-score {asum['flag_z']}, Isolation Forest {asum['flag_iforest']}, both {asum['both']}",
          f"- Settings: {json.dumps(asum['settings'])}", ""]
    md = "\n".join(L)
    (REP / f"{tag}_weekly_report.md").write_text(md)
    (REP / "latest_report.md").write_text(md)
    print(md)

    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(md)

    hook = os.environ.get("SLACK_WEBHOOK_URL")
    if hook:
        text = (f"*Procurement weekly report {tag}*\n{len(window)} price alerts "
                f"({int((window.severity == 'high').sum())} high), "
                f"${window.est_overpay_usd.sum():,.0f} above reference.\nFull report in the repo: "
                f"p3_forecast_anomaly/reports/{tag}_weekly_report.md")
        req = urllib.request.Request(hook, data=json.dumps({"text": text}).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=20)
        print("posted Slack summary")


if __name__ == "__main__":
    main()
