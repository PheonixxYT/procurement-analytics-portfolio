#!/usr/bin/env bash
# Download both raw datasets into data/raw/.
# Kaggle needs an API token, so the default source is a public GitHub mirror of each
# original file (same bytes as the Kaggle / data.gov releases). Override with env vars.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/raw

SCMS_URL="${SCMS_URL:-https://raw.githubusercontent.com/satoshi-f13/usaid-scms-dashboard/main/data/SCMS_Delivery_History_Dataset.csv}"
DATACO_URL="${DATACO_URL:-https://raw.githubusercontent.com/McGill-MMA-EnterpriseAnalytics/DataCo_Supply_Chain/main/data/raw/DataCoSupplyChainDataset.csv}"

fetch() {  # url dest expected_min_bytes
  if [[ -s "$2" ]]; then echo "exists: $2"; return; fi
  echo "downloading $2"
  curl -fsSL --retry 3 -o "$2.part" "$1"
  [[ $(wc -c < "$2.part") -ge $3 ]] || { echo "download too small: $2"; exit 1; }
  mv "$2.part" "$2"
}

fetch "$SCMS_URL"   data/raw/SCMS_Delivery_History_Dataset.csv 3000000
if [[ "${SKIP_DATACO:-0}" != "1" ]]; then
  fetch "$DATACO_URL" data/raw/DataCoSupplyChainDataset.csv 90000000
fi
echo "done"
