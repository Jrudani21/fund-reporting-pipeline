"""Config-driven validation checks for the fund reporting queries."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

import pandas as pd

from queries import connect_readonly, load_queries, run_query

REPO = Path(__file__).resolve().parents[1]
DEFAULT_RULES = REPO / "config" / "report_rules.json"
RULE_PARAM_KEYS = ("campaign", "stale_price_days", "hnw_min_value", "max_per_advisor")
REQUIRED_KEYS = RULE_PARAM_KEYS + ("required_nonempty", "max_exceptions_total")


def load_rules(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    missing = [k for k in REQUIRED_KEYS if k not in data]
    if missing:
        raise ValueError(f"missing config keys: {', '.join(missing)}")
    return data


def check_results(results: dict[str, pd.DataFrame], rules: dict) -> list[str]:
    failures = []
    for name in rules["required_nonempty"]:
        df = results.get(name)
        if df is None or len(df) == 0:
            failures.append(f"{name} returned 0 rows")
    exceptions_df = results.get("data_exceptions")
    if exceptions_df is not None:
        n = len(exceptions_df)
        limit = rules["max_exceptions_total"]
        if n > limit:
            failures.append(f"data_exceptions has {n} rows, limit {limit}")
    return failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the reporting queries and print data checks")
    parser.add_argument("--db", type=Path, default=REPO / "data/synthetic/fund_reporting.db")
    parser.add_argument("--config", type=Path, default=DEFAULT_RULES)
    parser.add_argument("--as-of", default="2026-06-30")
    parser.add_argument("--start", default="2026-04-01")
    parser.add_argument("--end", default="2026-06-30")
    args = parser.parse_args(argv)

    if not args.db.exists():
        print(f"database not found: {args.db}")
        return 1
    try:
        rules = load_rules(args.config)
    except (ValueError, OSError) as e:
        print(e)
        return 1
    params = {"as_of": args.as_of, "start": args.start, "end": args.end, **{k: rules[k] for k in RULE_PARAM_KEYS}}

    conn = connect_readonly(args.db)
    try:
        results = {name: run_query(conn, name, params) for name in load_queries()}
    except (sqlite3.Error, pd.errors.DatabaseError) as e:
        print(f"query failed: {e}")
        return 1
    finally:
        conn.close()

    for row in results["data_exceptions"].itertuples(index=False):
        print(f"EXCEPTION {row.exception_type} {row.entity_id}: {row.detail}")
    failures = check_results(results, rules)
    for f in failures:
        print(f"FAIL {f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
