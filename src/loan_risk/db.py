"""Load the CSV files into SQLite and run the SQL files in sql/."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = ROOT / "sql"


def load_tables(data_dir: Path) -> dict[str, pd.DataFrame]:
    loans = pd.read_csv(data_dir / "loans.csv")
    perf = pd.read_csv(data_dir / "loan_performance.csv.gz")
    return {"loans": loans, "loan_performance": perf}


def connect(tables: dict[str, pd.DataFrame]) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    for name, df in tables.items():
        df.to_sql(name, con, index=False)
    con.execute("CREATE INDEX ix_perf ON loan_performance(loan_id, snapshot_month)")
    return con


def run_sql(con: sqlite3.Connection, filename: str) -> pd.DataFrame:
    return pd.read_sql_query((SQL_DIR / filename).read_text(), con)
