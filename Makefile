PY ?= python3

.PHONY: all data p1 p2 p3 clean

all: data p1 p2 p3

data:
	bash scripts/download_data.sh

# Project 1: clean -> star schema + views -> savings analysis -> HTML dashboard
p1:
	$(PY) p1_spend_analytics/src/clean.py
	$(PY) p1_spend_analytics/src/build_db.py
	$(PY) p1_spend_analytics/src/savings.py
	$(PY) p1_spend_analytics/src/export_dashboard.py

# Project 2: late-delivery risk classifier
p2:
	$(PY) p2_late_delivery_risk/src/train.py

# Project 3: forecast + price alerts + weekly report (same command the GitHub Action runs)
p3:
	$(PY) p3_forecast_anomaly/src/run_weekly.py

clean:
	rm -rf p1_spend_analytics/outputs/* p2_late_delivery_risk/outputs/* p3_forecast_anomaly/outputs/*
