# /// script
# requires-python = ">=3.11"
# dependencies = ["duckdb>=1.1", "pandas>=2.2", "statsmodels>=0.14"]
# ///
"""Build a small Parquet data lake from data/raw, then run queries.sql on it.

Run all queries: uv run lake.py        Run only query 5: uv run lake.py 5
"""
import re
import sys
from pathlib import Path

import duckdb
import pandas as pd

from analyze import RAW, county_snow, load

HERE = Path(__file__).parent
LAKE = HERE / "data" / "lake"


def build(con: duckdb.DuckDBPyConnection) -> None:
    """data/raw JSON -> data/lake/<table>/year=YYYY/*.parquet"""
    crashes = load("daily").rename(
        columns={"county_name": "county", "accident_descriptor": "severity", "n": "crashes"})
    crashes["county"] = crashes["county"].str.title()
    names = {f["id"]: f["properties"]["NAME"].title()
             for f in pd.read_json(RAW / "counties.json")["features"]}
    snowfall = county_snow().dropna().rename("inches").reset_index()
    snowfall["county"] = snowfall.pop("fips").map(names)
    for name, df in (("crashes", crashes), ("snowfall", snowfall)):
        df["date"] = pd.to_datetime(df["date"])
        con.register("df", df)
        con.sql(f"""COPY (SELECT * REPLACE (CAST(date AS DATE) AS date), YEAR(date) AS year FROM df)
                    TO '{LAKE / name}' (FORMAT parquet, PARTITION_BY (year), OVERWRITE_OR_IGNORE)""")


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    if not LAKE.exists():
        LAKE.mkdir(parents=True)
        build(con)
    for name in ("crashes", "snowfall"):
        con.sql(f"CREATE VIEW {name} AS SELECT * FROM read_parquet('{LAKE / name}/*/*.parquet', hive_partitioning=true)")
    return con


def queries() -> dict[int, tuple[str, str]]:
    """queries.sql -> {number: (question, sql)}"""
    parts = re.split(r"^-- (\d+)\. (.+)$", (HERE / "queries.sql").read_text(), flags=re.M)
    return {int(n): (title, sql) for n, title, sql in zip(parts[1::3], parts[2::3], parts[3::3])}


def main() -> None:
    con, wanted = connect(), [int(a) for a in sys.argv[1:]]
    total = con.execute("SELECT SUM(crashes) FROM crashes").fetchone()[0]
    assert total == load("daily")["n"].sum(), "the lake lost or duplicated crashes; delete data/lake and rerun"
    for number, (title, sql) in queries().items():
        if not wanted or number in wanted:
            print(f"\n{number}. {title}\n{con.execute(sql).df().to_string(index=False)}")


if __name__ == "__main__":
    main()
