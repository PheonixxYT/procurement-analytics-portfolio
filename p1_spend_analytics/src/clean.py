"""
Step 1 - Clean the USAID SCMS Delivery History dataset.

Input : data/raw/SCMS_Delivery_History_Dataset.csv  (10,324 line items, 2006-2015)
Output: p1_spend_analytics/outputs/shipments_clean.csv  + a data-quality log

Key cleaning decisions (all documented in docs/data_dictionary.md):
  * Dates: parsed from two different formats; sentinel strings
    ("Pre-PQ Process", "Date Not Captured") become NULL.
  * Freight / weight: the raw columns mix numbers with text:
      - "See ASN-123 (ID#:456)"      -> cost is booked on sibling line 456 in the
                                        same shipment; we allocate that line's
                                        freight across every line of the shipment
                                        in proportion to line value.
      - "Freight Included in Commodity Cost" -> freight_status = 'included', amount 0
      - "Invoiced Separately"        -> freight_status = 'invoiced_separately', NULL
      - "Weight Captured Separately" -> NULL weight
  * Pack price is the comparable price unit: every Item Description fixes the
    pack size, so the same item can be compared across vendors on pack price.
"""
from pathlib import Path
import re
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "SCMS_Delivery_History_Dataset.csv"
OUT = ROOT / "p1_spend_analytics" / "outputs"

RENAME = {
    "ID": "line_id", "Project Code": "project_code", "PQ #": "pq_no", "PO / SO #": "po_so_no",
    "ASN/DN #": "asn_dn_no", "Country": "country", "Managed By": "managed_by",
    "Fulfill Via": "fulfill_via", "Vendor INCO Term": "inco_term", "Shipment Mode": "shipment_mode",
    "PQ First Sent to Client Date": "pq_sent_date", "PO Sent to Vendor Date": "po_sent_date",
    "Scheduled Delivery Date": "scheduled_date", "Delivered to Client Date": "delivered_date",
    "Delivery Recorded Date": "recorded_date", "Product Group": "product_group",
    "Sub Classification": "sub_classification", "Vendor": "vendor", "Item Description": "item_description",
    "Molecule/Test Type": "molecule_test_type", "Brand": "brand", "Dosage": "dosage",
    "Dosage Form": "dosage_form", "Unit of Measure (Per Pack)": "units_per_pack",
    "Line Item Quantity": "quantity_packs", "Line Item Value": "line_value_usd",
    "Pack Price": "pack_price_usd", "Unit Price": "unit_price_usd",
    "Manufacturing Site": "manufacturing_site", "First Line Designation": "first_line_designation",
    "Weight (Kilograms)": "weight_kg_raw", "Freight Cost (USD)": "freight_raw",
    "Line Item Insurance (USD)": "insurance_usd",
}

REF_RE = re.compile(r"ID#:(\d+)")


def parse_date(s: pd.Series) -> pd.Series:
    s = s.where(~s.isin(["Pre-PQ Process", "Date Not Captured", "N/A - From RDC"]))
    a = pd.to_datetime(s, format="%d-%b-%y", errors="coerce")
    b = pd.to_datetime(s, format="%m/%d/%y", errors="coerce")
    return a.fillna(b)


def split_numeric_or_ref(raw: pd.Series):
    num = pd.to_numeric(raw, errors="coerce")
    ref = raw.astype(str).str.extract(REF_RE)[0].astype("float").astype("Int64")
    return num, ref


def main():
    log = []
    df = pd.read_csv(RAW, encoding="utf-8-sig").rename(columns=RENAME)
    log.append(f"raw rows: {len(df):,}")

    # --- text tidy
    for c in [c for c in df.columns if pd.api.types.is_string_dtype(df[c]) or df[c].dtype == object]:
        df[c] = df[c].astype(str).str.strip().replace({"nan": np.nan})
    df["shipment_mode"] = df["shipment_mode"].fillna("Unknown")
    df["vendor"] = df["vendor"].str.replace(r"\s+", " ", regex=True)

    # --- dates
    for c in ["pq_sent_date", "po_sent_date", "scheduled_date", "delivered_date", "recorded_date"]:
        df[c] = parse_date(df[c])
    log.append(f"rows missing scheduled/delivered date: "
               f"{df[['scheduled_date','delivered_date']].isna().any(axis=1).sum()}")

    # --- freight: numeric, reference, or status text
    f_num, f_ref = split_numeric_or_ref(df["freight_raw"])
    raw_f = df["freight_raw"].astype(str)
    df["freight_status"] = np.select(
        [f_num.notna(), f_ref.notna(), raw_f.str.startswith("Freight Included"),
         raw_f.str.startswith("Invoiced Separately")],
        ["recorded", "on_sibling_line", "included", "invoiced_separately"], default="unknown")
    df["freight_usd_line"] = f_num  # freight booked directly on this line

    # Build shipment groups: a line that references ID#:X belongs to X's shipment.
    df["shipment_key"] = df["line_id"]
    has_ref = f_ref.notna()
    df.loc[has_ref, "shipment_key"] = f_ref[has_ref].astype(int)
    valid_keys = set(df["line_id"])
    orphan = has_ref & ~df["shipment_key"].isin(valid_keys)
    log.append(f"freight references: {has_ref.sum():,} lines -> {f_ref[has_ref].nunique():,} anchor lines; "
               f"{orphan.sum()} reference a line missing from the file")

    # Allocate anchor-line freight across its shipment by line value.
    anchor_freight = df.set_index("line_id")["freight_usd_line"]
    df["shipment_freight_usd"] = df["shipment_key"].map(anchor_freight)
    grp_val = df.groupby("shipment_key")["line_value_usd"].transform("sum")
    share = np.where(grp_val > 0, df["line_value_usd"] / grp_val, 0)
    df["freight_alloc_usd"] = np.where(df["freight_status"].isin(["recorded", "on_sibling_line"]),
                                       df["shipment_freight_usd"] * share, np.nan)
    df.loc[df["freight_status"] == "included", "freight_alloc_usd"] = 0.0

    # --- weight (same reference logic; allocate by value as a proxy)
    w_num, _ = split_numeric_or_ref(df["weight_kg_raw"])
    anchor_w = pd.Series(w_num.values, index=df["line_id"])
    df["weight_kg_alloc"] = df["shipment_key"].map(anchor_w) * share

    # --- derived fields
    df["delivery_delay_days"] = (df["delivered_date"] - df["scheduled_date"]).dt.days
    df["on_time"] = (df["delivery_delay_days"] <= 0).astype("Int64").where(df["delivery_delay_days"].notna())
    df["po_year"] = df["scheduled_date"].dt.year
    df["is_rdc_fulfilled"] = (df["fulfill_via"] == "From RDC").astype(int)
    df["first_line_designation"] = (df["first_line_designation"] == "Yes").astype(int)

    # --- sanity filters (logged, not silently dropped)
    bad_value = (df["line_value_usd"] <= 0) | df["line_value_usd"].isna()
    log.append(f"lines with zero/blank value (kept, excluded from price stats): {bad_value.sum()}")
    df["valid_price"] = (~bad_value & (df["pack_price_usd"] > 0)).astype(int)

    dup = df.duplicated("line_id").sum()
    assert dup == 0, "duplicate line ids"

    keep = [c for c in df.columns if c not in ("weight_kg_raw", "freight_raw", "shipment_freight_usd")]
    df[keep].to_csv(OUT / "shipments_clean.csv", index=False)

    cov = df.groupby("freight_status")["line_value_usd"].agg(["count", "sum"])
    log.append("freight status coverage:\n" + cov.to_string())
    log.append(f"total spend: ${df['line_value_usd'].sum():,.0f}; "
               f"allocated freight: ${df['freight_alloc_usd'].sum():,.0f}")
    (OUT / "cleaning_log.txt").write_text("\n".join(log) + "\n")
    print("\n".join(log))


if __name__ == "__main__":
    main()
