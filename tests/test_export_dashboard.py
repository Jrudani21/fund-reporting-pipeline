import json

from export_dashboard import build_payload, main
from queries import run_query

P = {"as_of": "2026-06-30", "start": "2026-04-01", "end": "2026-06-30", "campaign": "Q2-2026-HNW-REVIEW",
     "stale_price_days": 5, "hnw_min_value": 100000, "max_per_advisor": 5}


def test_payload_matches_queries(conn):
    data = build_payload(conn, P)
    holdings = run_query(conn, "account_holdings", P)
    txns = run_query(conn, "transaction_detail", P)
    flows = run_query(conn, "monthly_net_flows", P)
    k = data["kpis"]
    assert k["total_position_value"] == round(float(holdings.position_value.sum()), 2)
    assert k["inflows"] == round(float(txns[txns.direction == "INFLOW"].amount.sum()), 2)
    assert k["outflows"] == round(float(txns[txns.direction == "OUTFLOW"].amount.sum()), 2)
    assert k["exceptions"] == 4 and len(data["exceptions"]) == 4
    assert k["outreach"] == len(data["outreach"]) == 17
    assert len(data["fund_month"]) == len(flows)
    assert abs(sum(m["purchases"] for m in data["monthly"]) - flows.purchases.sum()) < 0.01
    by_fund = {f["fund_id"]: f for f in data["funds"]}
    assert len(by_fund) == 12 and by_fund["F011"]["position_value"] is None


def test_main_writes_json(db_path, tmp_path):
    out = tmp_path / "data.json"
    assert main(["--db", str(db_path), "--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["meta"]["as_of"] == "2026-06-30"


def test_main_missing_db(tmp_path):
    assert main(["--db", str(tmp_path / "nope.db"), "--out", str(tmp_path / "d.json")]) == 1
    assert not (tmp_path / "nope.db").exists()
