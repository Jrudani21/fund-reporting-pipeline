"""Export the report query results as JSON for the static dashboard in site/."""

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from generate_fund_reports import DISCLAIMER
from queries import connect_readonly, load_queries, run_query
from validate_data import RULE_PARAM_KEYS, load_rules

REPO = Path(__file__).resolve().parents[1]


def _money(x) -> float:
    return round(float(x), 2)


def build_payload(conn, params: dict) -> dict:
    r = {name: run_query(conn, name, params) for name in load_queries()}
    holdings, txns, flows = r["account_holdings"], r["transaction_detail"], r["monthly_net_flows"]
    funds = pd.read_sql_query("SELECT fund_id, fund_name, fund_type, asset_class, currency FROM funds "
                              "ORDER BY fund_id", conn)
    value = holdings.groupby("fund_id").position_value.sum(min_count=1)
    prices = r["latest_price"].set_index("fund_id")
    monthly = flows.groupby("month", as_index=False)[["purchases", "redemptions", "net_flow"]].sum()
    inflows = _money(txns[txns.direction == "INFLOW"].amount.sum())
    outflows = _money(txns[txns.direction == "OUTFLOW"].amount.sum())
    return {
        "meta": {"as_of": params["as_of"], "start": params["start"], "end": params["end"],
                 "campaign": params["campaign"], "disclaimer": DISCLAIMER},
        "kpis": {"total_position_value": _money(holdings.position_value.sum()), "inflows": inflows,
                 "outflows": outflows, "net_flow": _money(inflows - outflows),
                 "funds_priced": len(prices), "funds_total": len(funds),
                 "outreach": len(r["outreach_candidates"]), "exceptions": len(r["data_exceptions"])},
        "funds": [{"fund_id": f.fund_id, "fund_name": f.fund_name, "fund_type": f.fund_type,
                   "asset_class": f.asset_class, "currency": f.currency,
                   "position_value": None if pd.isna(value.get(f.fund_id)) else _money(value[f.fund_id]),
                   "price": None if f.fund_id not in prices.index else float(prices.loc[f.fund_id, "price"]),
                   "price_date": None if f.fund_id not in prices.index else prices.loc[f.fund_id, "price_date"]}
                  for f in funds.itertuples()],
        "monthly": [{"month": m.month, "purchases": _money(m.purchases), "redemptions": _money(m.redemptions),
                     "net_flow": _money(m.net_flow)} for m in monthly.itertuples()],
        "fund_month": [{"fund_id": x.fund_id, "month": x.month, "net_flow": _money(x.net_flow)}
                       for x in flows.itertuples()],
        "outreach": r["outreach_candidates"].to_dict(orient="records"),
        "exceptions": r["data_exceptions"].to_dict(orient="records"),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write site/data.json for the dashboard")
    parser.add_argument("--db", type=Path, default=REPO / "data/synthetic/fund_reporting.db")
    parser.add_argument("--config", type=Path, default=REPO / "config/report_rules.json")
    parser.add_argument("--out", type=Path, default=REPO / "site/data.json")
    parser.add_argument("--as-of", default="2026-06-30")
    parser.add_argument("--start", default="2026-04-01")
    parser.add_argument("--end", default="2026-06-30")
    args = parser.parse_args(argv)
    if not args.db.exists():
        print(f"database not found: {args.db}", file=sys.stderr)
        return 1
    rules = load_rules(args.config)
    params = {"as_of": args.as_of, "start": args.start, "end": args.end, **{k: rules[k] for k in RULE_PARAM_KEYS}}
    conn = connect_readonly(args.db)
    try:
        payload = build_payload(conn, params)
    finally:
        conn.close()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
