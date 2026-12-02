"""
Step 2 - Load the cleaned data into a SQLite star schema and create the analytical views.

Output: p1_spend_analytics/outputs/procurement.db
        p1_spend_analytics/powerbi/model/*.csv   (star-schema tables for Power BI import)

To use Postgres instead, point SQLAlchemy at a Postgres URL and run sql/schema.sql +
sql/views.sql there; the SQL is ANSI apart from SQLite's ROUND/AVG on integers.
"""
from pathlib import Path
import sqlite3
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
P1 = ROOT / "p1_spend_analytics"
DB = P1 / "outputs" / "procurement.db"
MODEL_DIR = P1 / "powerbi" / "model"
RDC_NAME = "SCMS from RDC"


def dim(series: pd.Series, key: str, name: str) -> pd.DataFrame:
    vals = sorted(series.dropna().unique())
    return pd.DataFrame({key: range(1, len(vals) + 1), name: vals})


def date_key(s: pd.Series) -> pd.Series:
    return s.dt.strftime("%Y%m%d").astype("Int64")


def main():
    df = pd.read_csv(P1 / "outputs" / "shipments_clean.csv",
                     parse_dates=["scheduled_date", "delivered_date"])

    dim_vendor = dim(df["vendor"], "vendor_key", "vendor_name")
    dim_vendor["is_rdc_pseudo"] = (dim_vendor["vendor_name"] == RDC_NAME).astype(int)

    prod_cols = ["item_description", "product_group", "sub_classification", "molecule_test_type",
                 "brand", "dosage", "dosage_form", "units_per_pack"]
    dim_product = (df[prod_cols].drop_duplicates("item_description")
                   .sort_values("item_description").reset_index(drop=True))
    dim_product.insert(0, "product_key", range(1, len(dim_product) + 1))

    dim_country = dim(df["country"], "country_key", "country_name")
    dim_mode = dim(df["shipment_mode"], "ship_mode_key", "shipment_mode")

    all_dates = pd.concat([df["scheduled_date"], df["delivered_date"]]).dropna()
    dates = pd.date_range(all_dates.min(), all_dates.max(), freq="D")
    dim_date = pd.DataFrame({
        "date_key": dates.strftime("%Y%m%d").astype(int),
        "full_date": dates.strftime("%Y-%m-%d"),
        "year": dates.year, "quarter": dates.quarter, "month": dates.month,
        "month_name": dates.strftime("%b"),
    })

    f = df.merge(dim_vendor[["vendor_key", "vendor_name"]], left_on="vendor", right_on="vendor_name") \
          .merge(dim_product[["product_key", "item_description"]], on="item_description") \
          .merge(dim_country, left_on="country", right_on="country_name") \
          .merge(dim_mode, on="shipment_mode")
    assert len(f) == len(df), "a dimension join dropped rows"
    f["scheduled_date_key"] = date_key(f["scheduled_date"])
    f["delivered_date_key"] = date_key(f["delivered_date"])

    fact_cols = ["line_id", "shipment_key", "vendor_key", "product_key", "country_key", "ship_mode_key",
                 "scheduled_date_key", "delivered_date_key", "project_code", "po_so_no", "asn_dn_no",
                 "managed_by", "fulfill_via", "inco_term", "first_line_designation", "quantity_packs",
                 "pack_price_usd", "unit_price_usd", "line_value_usd", "freight_status",
                 "freight_alloc_usd", "insurance_usd", "weight_kg_alloc", "delivery_delay_days",
                 "on_time", "valid_price"]
    fact = f[fact_cols].sort_values("line_id")

    DB.unlink(missing_ok=True)
    con = sqlite3.connect(DB)
    con.executescript((P1 / "sql" / "schema.sql").read_text())
    for name, t in [("dim_vendor", dim_vendor), ("dim_product", dim_product), ("dim_country", dim_country),
                    ("dim_ship_mode", dim_mode), ("dim_date", dim_date), ("fact_shipment_line", fact)]:
        t.to_sql(name, con, if_exists="append", index=False)
    con.executescript((P1 / "sql" / "views.sql").read_text())

    # integrity checks
    n_fact = con.execute("SELECT COUNT(*) FROM fact_shipment_line").fetchone()[0]
    n_view = con.execute("SELECT COUNT(*) FROM v_line_enriched").fetchone()[0]
    spend = con.execute("SELECT SUM(line_value_usd) FROM fact_shipment_line").fetchone()[0]
    assert n_fact == n_view == len(df), (n_fact, n_view)
    assert abs(spend - df["line_value_usd"].sum()) < 1
    print(f"fact rows {n_fact:,} | spend ${spend:,.0f} | views:",
          [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='view' ORDER BY name")])

    # Export the model for Power BI import (no ODBC driver needed)
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name in ["dim_vendor", "dim_product", "dim_country", "dim_ship_mode", "dim_date"]:
        pd.read_sql(f"SELECT * FROM {name}", con).to_csv(MODEL_DIR / f"{name}.csv", index=False)
    # Fact export carries the benchmark price and savings per line so the savings
    # measures respond to every slicer through the normal star relationships.
    pd.read_sql("""SELECT f.*, s.best_pack_price, s.savings_usd
                   FROM fact_shipment_line f
                   LEFT JOIN v_savings_line s ON s.line_id = f.line_id""", con) \
      .to_csv(MODEL_DIR / "fact_shipment_line.csv", index=False)
    pd.read_sql("SELECT * FROM v_price_variance", con).to_csv(MODEL_DIR / "v_price_variance.csv", index=False)
    con.close()


if __name__ == "__main__":
    main()
