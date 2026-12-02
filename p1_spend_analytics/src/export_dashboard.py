"""
Step 4 - Export a compact line-level dataset and inject it into the HTML dashboard template.
The page filters and aggregates in the browser, so every chart responds to the filters
exactly like the Power BI report does.

Output: p1_spend_analytics/dashboard/index.html
"""
from pathlib import Path
import json
import sqlite3
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
P1 = ROOT / "p1_spend_analytics"


def short_vendor(name: str) -> str:
    name = name.split(" (")[0]
    for s in [" LIMITED", " Limited", " LTD.", " LTD", " Ltd", ", Ltd", " Plc", ", Plc", " GmbH & Co. KG",
              " Pvt.", " PVT.", " Inc.", " INC.", " S.A.", " B.V.", " BV"]:
        name = name.replace(s, "")
    return name.strip(" ,.").title() if name.isupper() else name.strip(" ,.")


def main():
    con = sqlite3.connect(P1 / "outputs" / "procurement.db")
    d = pd.read_sql("""
        SELECT e.line_id, e.vendor_name, e.is_rdc_pseudo, e.item_description, e.product_group,
               e.country_name, e.shipment_mode, e.sched_year, e.line_value_usd, e.freight_alloc_usd,
               e.on_time, e.delivery_delay_days, s.savings_usd, s.best_pack_price
        FROM v_line_enriched e LEFT JOIN v_savings_line s ON s.line_id = e.line_id""", con)

    dicts = {}
    for col in ["vendor_name", "item_description", "product_group", "country_name", "shipment_mode"]:
        cats = sorted(d[col].unique())
        dicts[col] = cats
        d[col] = d[col].map({c: i for i, c in enumerate(cats)})

    rows = []
    for r in d.itertuples(index=False):
        rows.append([
            r.vendor_name, r.item_description, r.product_group, r.country_name, r.shipment_mode,
            int(r.sched_year), round(r.line_value_usd, 2),
            None if pd.isna(r.freight_alloc_usd) else round(r.freight_alloc_usd, 2),
            int(r.on_time), int(r.delivery_delay_days),
            None if pd.isna(r.best_pack_price) else round(r.savings_usd, 2),
        ])

    summary = json.loads((P1 / "outputs" / "savings_summary.json").read_text())
    pv = pd.read_sql("""SELECT item_description, sched_year, vendors, min_pack_price, max_pack_price,
                               spread_pct, spend_usd FROM v_price_variance
                        WHERE spend_usd > 1e6 ORDER BY spread_pct DESC LIMIT 12""", con)

    payload = {
        "cols": ["v", "p", "g", "c", "m", "y", "val", "fr", "ot", "dl", "sav"],
        "rows": rows,
        "dict": {
            "v": dicts["vendor_name"], "vshort": [short_vendor(x) for x in dicts["vendor_name"]],
            "rdc": dicts["vendor_name"].index("SCMS from RDC"),
            "p": dicts["item_description"], "g": dicts["product_group"],
            "c": dicts["country_name"], "m": dicts["shipment_mode"],
        },
        "scenarios": summary["scenarios"],
        "priceVariance": pv.to_dict(orient="records"),
    }
    blob = json.dumps(payload, separators=(",", ":"))
    tpl = (P1 / "dashboard" / "template.html").read_text()
    out = tpl.replace("/*__DATA__*/null", blob)
    assert out != tpl, "placeholder not found in template"
    (P1 / "dashboard" / "index.html").write_text(out)
    print(f"dashboard written: {len(out)/1024:,.0f} KB, {len(rows):,} lines")


if __name__ == "__main__":
    main()
