PYTHON ?= python3.12
PY := .venv/bin/python

.PHONY: setup power data sql analyse diagnose report notebook memo app test all clean

setup:            ## create venv and install dependencies
	$(PYTHON) -m venv .venv
	.venv/bin/pip install -r requirements.txt

power:            ## pre-experiment power analysis -> reports/power_analysis.json
	$(PY) -m src.power_analysis

data:             ## synthetic experiment data -> data/*.parquet
	$(PY) -m src.generate_data

sql:              ## run sql/*.sql in DuckDB -> data/experiment.duckdb
	$(PY) -m src.warehouse

analyse:          ## pre-registered analysis -> reports/results.json (stops on SRM)
	$(PY) -m src.analyse

diagnose:         ## split diagnostics for an SRM investigation
	$(PY) -m src.analyse --diagnose

report:           ## charts -> reports/figures/*.png
	$(PY) -m src.report

notebook:         ## execute notebooks/analysis.ipynb top to bottom (fails on any error)
	.venv/bin/jupyter nbconvert --to notebook --execute --inplace notebooks/analysis.ipynb

memo:             ## docs/decision_memo.md -> docs/decision_memo.pdf (needs Chrome; fails if > 1 page)
	$(PY) -m src.export_memo

app:              ## stakeholder dashboard on http://localhost:8501
	.venv/bin/streamlit run app/dashboard.py

test:             ## run all tests
	$(PY) -m pytest -q

all: power data sql analyse report notebook test   ## everything, end to end

clean:
	rm -rf reports data/*.parquet .pytest_cache
