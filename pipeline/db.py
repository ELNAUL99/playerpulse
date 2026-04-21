"""
pipeline/db.py
--------------
Central DuckDB connection.  Swap this file to target Snowflake / BigQuery /
Databricks without changing any other pipeline code.

Snowflake example:
    import duckdb
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute(f"ATTACH 'snowflake://...' AS sf (TYPE SNOWFLAKE)")
    return con
"""

from pathlib import Path
import duckdb

DB_PATH = Path("data/warehouse.duckdb")


def get_connection() -> duckdb.DuckDBPyConnection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(DB_PATH))
