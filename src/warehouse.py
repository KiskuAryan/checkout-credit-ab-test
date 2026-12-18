"""Builds the DuckDB analysis database by running sql/*.sql in order.

Run:  python -m src.warehouse            -> data/experiment.duckdb
Reads config/experiment.yaml only (never the ground-truth answer key).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "sql"
RAW_TABLES = {
    "raw_users": "users",
    "raw_assignments": "assignments",
    "raw_events": "checkout_events",
    "raw_orders": "orders",
    "raw_repayments": "repayments",
}


def load_config() -> dict:
    return yaml.safe_load((ROOT / "config" / "experiment.yaml").read_text())


def window(cfg: dict) -> tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]:
    """Test start, test end (exclusive) and data snapshot."""
    start = pd.Timestamp(cfg["experiment"]["start_date"])
    end = start + pd.Timedelta(days=cfg["experiment"]["duration_days"])
    snapshot = end + pd.Timedelta(days=cfg["analysis"]["snapshot_days_after_test"])
    return start, end, snapshot


def build(
    data_dir: Path = ROOT / "data",
    db_path: Path | str = ":memory:",
    excluded_dates: list[str] | None = None,
    excluded_app_versions: list[str] | None = None,
    cfg: dict | None = None,
) -> duckdb.DuckDBPyConnection:
    """Create views over the parquet files, set variables, run every SQL file in order.

    excluded_dates / excluded_app_versions: override config's analysis.exclusions
    (both arms are always excluded together). Used by tests and the sensitivity check.
    """
    cfg = cfg or load_config()
    if excluded_dates is None:
        excluded_dates = cfg["analysis"]["exclusions"]["assignment_dates"] or []
    if excluded_app_versions is None:
        excluded_app_versions = cfg["analysis"]["exclusions"].get("app_versions") or []
    start, end, snapshot = window(cfg)

    con = duckdb.connect(str(db_path))
    for view, file in RAW_TABLES.items():
        path = Path(data_dir) / f"{file}.parquet"
        if not path.exists():
            raise FileNotFoundError(f"{path} missing - run `make data` first")
        # Tables (not views) so the .duckdb file does not depend on parquet paths
        con.execute(f"CREATE OR REPLACE TABLE {view} AS SELECT * FROM read_parquet(?)", [str(path)])

    con.execute("SET VARIABLE test_start = ?::TIMESTAMP", [start.to_pydatetime()])
    con.execute("SET VARIABLE test_end = ?::TIMESTAMP", [end.to_pydatetime()])
    con.execute("SET VARIABLE snapshot = ?::TIMESTAMP", [snapshot.to_pydatetime()])
    con.execute("SET VARIABLE test_account_pattern = ?",
                [cfg["analysis"]["test_account_email_pattern"]])
    con.execute("SET VARIABLE excluded_dates = ?::DATE[]",
                [[date.fromisoformat(str(d)) for d in excluded_dates]])
    con.execute("SET VARIABLE excluded_app_versions = ?::VARCHAR[]",
                [[str(v) for v in excluded_app_versions]])

    for sql_file in sorted(SQL_DIR.glob("*.sql")):
        con.execute(sql_file.read_text())
    return con


def main() -> None:
    db = ROOT / "data" / "experiment.duckdb"
    db.unlink(missing_ok=True)
    con = build(db_path=db)
    pd.set_option("display.width", 160)
    for table in ["dq_summary", "split_by_stage", "variant_summary"]:
        print(f"\n== {table}")
        print(con.table(table).df().to_string(index=False))
    con.close()
    print(f"\nWrote {db.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
