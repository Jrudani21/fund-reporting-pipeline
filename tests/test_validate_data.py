import json

import pandas as pd
import pytest

from queries import load_queries, run_query
from validate_data import REPO, check_results, load_rules

RULES_PATH = REPO / "config" / "report_rules.json"


def _results(conn, rules):
    params = {"as_of": "2026-06-30", "start": "2026-04-01", "end": "2026-06-30",
              **{k: rules[k] for k in ("campaign", "stale_price_days", "hnw_min_value", "max_per_advisor")}}
    return {name: run_query(conn, name, params) for name in load_queries()}


def test_pass_on_default_data(conn):
    rules = load_rules(RULES_PATH)
    assert check_results(_results(conn, rules), rules) == []


def test_empty_required_query_fails(conn):
    rules = load_rules(RULES_PATH)
    results = _results(conn, rules)
    results["latest_price"] = results["latest_price"].iloc[0:0]
    failures = check_results(results, rules)
    assert len(failures) == 1 and "latest_price" in failures[0]


def test_too_many_exceptions_fails(conn):
    rules = {**load_rules(RULES_PATH), "max_exceptions_total": 0}
    assert len(check_results(_results(conn, rules), rules)) == 1


def test_load_rules_missing_key(tmp_path):
    data = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    del data["hnw_min_value"]
    p = tmp_path / "rules.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="hnw_min_value"):
        load_rules(p)


def test_results_are_dataframes(conn):
    rules = load_rules(RULES_PATH)
    assert all(isinstance(df, pd.DataFrame) for df in _results(conn, rules).values())
