"""
Step 3 - Savings analysis and sensitivity checks.

Headline method (also implemented in SQL as v_savings_line):
  For every supplier line, compare its pack price with the lowest volume-weighted
  vendor price for the SAME item in the SAME year, among vendors with >= 2 lines.
  Savings = packs x (paid price - best price), floored at zero.

Why same-year: ARV prices fell sharply across 2006-2015. Comparing a 2007 purchase to a
2014 price would show "savings" that were never available. Same-year keeps it fair.

Sensitivity (so the headline number can be defended):
  A. headline (same item, same year, vendors with >= 2 lines)
  B. stricter: vendors with >= 3 lines
  C. stricter: same item, year AND INCO term (price basis includes the same delivery terms)
  D. looser upper bound: same item, any year (shows why time matters)
Outputs: outputs/savings_summary.json, outputs/savings_by_item.csv, outputs/savings_by_vendor.csv,
         outputs/savings_report.md
"""
from pathlib import Path
import json
import sqlite3
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
P1 = ROOT / "p1_spend_analytics"
OUT = P1 / "outputs"


def savings(lines: pd.DataFrame, keys: list, min_lines: int) -> pd.DataFrame:
    vp = (lines.groupby(keys + ["vendor_name"])
          .agg(n=("line_id", "size"), packs=("quantity_packs", "sum"), value=("line_value_usd", "sum"))
          .reset_index())
    vp["wavg"] = vp["value"] / vp["packs"]
    elig = vp[vp["n"] >= min_lines]
    bench = elig.groupby(keys).agg(best=("wavg", "min"), vendors=("vendor_name", "nunique")).reset_index()
    bench = bench[bench["vendors"] >= 2]
    m = lines.merge(bench, on=keys, how="inner")
    m["savings"] = (m["quantity_packs"] * (m["pack_price_usd"] - m["best"])).clip(lower=0)
    return m


def main():
    con = sqlite3.connect(OUT / "procurement.db")
    lines = pd.read_sql("""SELECT line_id, vendor_name, item_description, product_group, sched_year,
                                  inco_term, quantity_packs, pack_price_usd, line_value_usd
                           FROM v_line_enriched
                           WHERE is_rdc_pseudo = 0 AND valid_price = 1 AND quantity_packs > 0""", con)
    direct_spend = lines["line_value_usd"].sum()
    total_spend = con.execute("SELECT SUM(line_value_usd) FROM fact_shipment_line").fetchone()[0]

    scen = {
        "A_headline_item_year_min2": (["item_description", "sched_year"], 2),
        "B_item_year_min3": (["item_description", "sched_year"], 3),
        "C_item_year_incoterm_min2": (["item_description", "sched_year", "inco_term"], 2),
        "D_item_anyyear_min2_upper_bound": (["item_description"], 2),
    }
    results, frames = {}, {}
    for name, (keys, k) in scen.items():
        m = savings(lines, keys, k)
        frames[name] = m
        results[name] = {
            "benchmarked_spend_usd": round(m["line_value_usd"].sum(), 0),
            "savings_usd": round(m["savings"].sum(), 0),
            "savings_pct_of_benchmarked": round(100 * m["savings"].sum() / m["line_value_usd"].sum(), 2),
            "lines": int(len(m)),
        }

    # cross-check the SQL view reproduces scenario A
    sql_sav = con.execute("SELECT SUM(savings_usd) FROM v_savings_line").fetchone()[0]
    assert abs(sql_sav - results["A_headline_item_year_min2"]["savings_usd"]) < 1, "SQL/pandas mismatch"

    a = frames["A_headline_item_year_min2"]
    by_item = (a.groupby(["item_description", "product_group"])
               .agg(lines=("line_id", "size"), actual_spend_usd=("line_value_usd", "sum"),
                    savings_usd=("savings", "sum"))
               .assign(savings_pct=lambda d: 100 * d.savings_usd / d.actual_spend_usd)
               .sort_values("savings_usd", ascending=False).reset_index())
    # best vendor per item (most frequent best-price vendor across years) for the recommendation
    vp = (lines.groupby(["item_description", "sched_year", "vendor_name"])
          .agg(n=("line_id", "size"), packs=("quantity_packs", "sum"), value=("line_value_usd", "sum"))
          .reset_index())
    vp = vp[vp.n >= 2].assign(wavg=lambda d: d.value / d.packs)
    best_v = vp.loc[vp.groupby(["item_description", "sched_year"])["wavg"].idxmin()]
    top_best = (best_v.groupby("item_description")["vendor_name"]
                .agg(lambda s: s.value_counts().index[0]).rename("usual_best_price_vendor"))
    by_item = by_item.merge(top_best, on="item_description", how="left")
    by_item.round(2).to_csv(OUT / "savings_by_item.csv", index=False)

    by_vendor = (a.groupby("vendor_name")
                 .agg(lines=("line_id", "size"), actual_spend_usd=("line_value_usd", "sum"),
                      overpay_vs_best_usd=("savings", "sum"))
                 .assign(overpay_pct=lambda d: 100 * d.overpay_vs_best_usd / d.actual_spend_usd)
                 .sort_values("overpay_vs_best_usd", ascending=False).reset_index())
    by_vendor.round(2).to_csv(OUT / "savings_by_vendor.csv", index=False)

    concentration = by_item["savings_usd"].head(10).sum() / by_item["savings_usd"].sum()
    summary = {
        "total_spend_usd": round(total_spend, 0),
        "direct_supplier_spend_usd": round(direct_spend, 0),
        "rdc_channel_spend_usd": round(total_spend - direct_spend, 0),
        "scenarios": results,
        "top10_items_share_of_savings": round(concentration, 3),
    }
    (OUT / "savings_summary.json").write_text(json.dumps(summary, indent=2))

    # ---- markdown report
    A = results["A_headline_item_year_min2"]
    md = [
        "# Savings analysis — best observed vendor price",
        "",
        f"**Headline:** had each benchmarkable supplier line been bought at the best observed vendor "
        f"price for the same item in the same year, spend would have been "
        f"**${A['savings_usd']/1e6:,.1f}M lower** "
        f"({A['savings_pct_of_benchmarked']:.1f}% of the ${A['benchmarked_spend_usd']/1e6:,.0f}M benchmarked).",
        "",
        f"The top 10 items account for {100*concentration:.0f}% of the opportunity, so a sourcing review "
        f"can start with a short list.",
        "",
        "## Scope",
        f"- Total spend in the dataset: ${total_spend/1e6:,.0f}M",
        f"- Of which shipped from the program's own Regional Distribution Centres (RDC): "
        f"${(total_spend-direct_spend)/1e6:,.0f}M. RDC is a warehouse, not a supplier, so it is excluded "
        "from vendor benchmarking.",
        f"- Direct supplier spend: ${direct_spend/1e6:,.0f}M, of which ${A['benchmarked_spend_usd']/1e6:,.0f}M "
        "has at least two vendors supplying the same item in the same year (the only lines where a "
        "price comparison is meaningful).",
        "",
        "## Sensitivity",
        "| Scenario | Benchmarked spend | Savings | % |",
        "|---|---:|---:|---:|",
    ]
    labels = {
        "A_headline_item_year_min2": "A. Same item + year, vendors with ≥2 lines (headline)",
        "B_item_year_min3": "B. Same item + year, vendors with ≥3 lines",
        "C_item_year_incoterm_min2": "C. Same item + year + INCO term",
        "D_item_anyyear_min2_upper_bound": "D. Same item, any year (inflated upper bound)",
    }
    for k, r in results.items():
        md.append(f"| {labels[k]} | ${r['benchmarked_spend_usd']/1e6:,.0f}M | "
                  f"${r['savings_usd']/1e6:,.1f}M | {r['savings_pct_of_benchmarked']:.1f}% |")
    md += [
        "",
        "Scenario D is shown only to make a point: ignoring time inflates the figure because prices fell "
        "steadily over 2006–2015. Scenario C controls for delivery terms, since an EXW price and a DDP price "
        "for the same pack are not like-for-like.",
        "",
        "## Top 10 items by savings opportunity",
        "| Item | Spend benchmarked | Savings | % | Usual best-price vendor |",
        "|---|---:|---:|---:|---|",
    ]
    for _, r in by_item.head(10).iterrows():
        md.append(f"| {r.item_description} | ${r.actual_spend_usd/1e6:,.1f}M | ${r.savings_usd/1e6:,.2f}M | "
                  f"{r.savings_pct:.1f}% | {r.usual_best_price_vendor} |")
    md += ["", "## Vendors paid most above the best price",
           "| Vendor | Spend benchmarked | Over best price | % |", "|---|---:|---:|---:|"]
    for _, r in by_vendor.head(8).iterrows():
        md.append(f"| {r.vendor_name} | ${r.actual_spend_usd/1e6:,.1f}M | ${r.overpay_vs_best_usd/1e6:,.2f}M | "
                  f"{r.overpay_pct:.1f}% |")
    md += ["", "## Caveats",
           "- The best price is an observed price, not a quoted one; capacity, lead time, registration "
           "status in the destination country or quality-assurance approval may explain why a higher-priced "
           "vendor was chosen.",
           "- Pack price is compared on identical item descriptions only, so pack size and strength match.",
           "- Figures are in USD as recorded; no inflation adjustment (comparisons are within the same year)."]
    (OUT / "savings_report.md").write_text("\n".join(md) + "\n")
    print(json.dumps(summary, indent=2))
    print(by_item.head(10)[["item_description", "savings_usd", "savings_pct", "usual_best_price_vendor"]]
          .to_string())


if __name__ == "__main__":
    main()
