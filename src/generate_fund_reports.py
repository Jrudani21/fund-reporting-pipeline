"""Generate fund reporting Excel workbook."""

import argparse
import logging
import os
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from queries import connect_readonly, load_queries
from validate_data import RULE_PARAM_KEYS, check_results, load_rules

REPO = Path(__file__).resolve().parents[1]
DISCLAIMER = (
    "All client, advisor, account, transaction, price and fund records are synthetic. "
    "No data from any real insurer, no real client records, no real fund pricing. "
    "Position values are illustrative, not NAV."
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the fund reports and export the Excel workbook")
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--db", type=Path, default=REPO / "data/synthetic/fund_reporting.db")
    parser.add_argument("--config", type=Path, default=REPO / "config/report_rules.json")
    parser.add_argument("--out", type=Path, default=REPO / "reports/Fund_Reporting_Output.xlsx")
    parser.add_argument("--log", type=Path, default=REPO / "logs/run.log")
    args = parser.parse_args(argv)

    if args.start > args.end:
        parser.error("--start must be on or before --end")

    logger = logging.getLogger("fund_reports")
    for h in list(logger.handlers):
        logger.removeHandler(h)
        h.close()
    logger.setLevel(logging.INFO)
    logger.propagate = False
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    args.log.parent.mkdir(parents=True, exist_ok=True)
    fh = logging.FileHandler(args.log, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stderr)
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)

    start_time = datetime.now()
    logger.info("start")
    logger.info("params as_of=%s start=%s end=%s db=%s config=%s out=%s",
                args.as_of, args.start, args.end, args.db, args.config, args.out)

    conn = None
    try:
        if not args.db.exists():
            logger.error("database not found: %s", args.db)
            return 1
        try:
            conn = connect_readonly(args.db)
        except sqlite3.OperationalError:
            logger.error("database not found: %s", args.db)
            return 1

        try:
            rules = load_rules(args.config)
        except (ValueError, OSError) as e:
            logger.error("%s", e)
            return 1

        params = {
            "as_of": args.as_of.isoformat(),
            "start": args.start.isoformat(),
            "end": args.end.isoformat(),
            **{k: rules[k] for k in RULE_PARAM_KEYS},
        }

        sql = load_queries()
        results = {}
        for name in sql:
            try:
                df = pd.read_sql_query(sql[name], conn, params=params)
                results[name] = df
                logger.info("%s: %d rows", name, len(df))
            except (sqlite3.Error, pd.errors.DatabaseError) as e:
                logger.error("query %s failed: %s", name, e)
                return 1

        logger.info("exceptions: %d", len(results.get("data_exceptions", pd.DataFrame())))

        failures = check_results(results, rules)
        if failures:
            for f in failures:
                logger.error("%s", f)
            logger.info("report not written")
            return 1

        ah = results["account_holdings"]
        td = results["transaction_detail"]

        total_pv = round(float(ah["position_value"].sum()), 2)  # sum() skips unpriced (NaN) positions
        inflow_total = round(float(td.loc[td["direction"] == "INFLOW", "amount"].sum()), 2)
        outflow_total = round(float(td.loc[td["direction"] == "OUTFLOW", "amount"].sum()), 2)

        exec_rows = [
            ("disclaimer", DISCLAIMER),
            ("run_timestamp", datetime.now().isoformat(timespec="seconds")),
            ("as_of", args.as_of.isoformat()),
            ("start", args.start.isoformat()),
            ("end", args.end.isoformat()),
            ("total_position_value", total_pv),
            ("posted_inflow_total", inflow_total),
            ("posted_outflow_total", outflow_total),
        ]
        for name in results:
            exec_rows.append((f"rows_{name}", len(results[name])))
        exec_rows.append(("exception_count", len(results.get("data_exceptions", pd.DataFrame()))))
        exec_rows.append(("status", "PASS"))

        exec_df = pd.DataFrame(exec_rows, columns=["item", "value"])

        fund_exp = results["account_holdings"].copy()
        txn_det = results["transaction_detail"].copy()
        txn_det["month"] = txn_det["txn_date"].str[:7]
        advisor_wl = results["outreach_candidates"].copy()
        advisor_wl["status"] = ""
        advisor_wl["notes"] = ""
        data_exc = results["data_exceptions"].copy()

        ref_sql = "SELECT fund_id, fund_name, fund_type, asset_class, currency FROM funds ORDER BY fund_id"
        ref_df = pd.read_sql_query(ref_sql, conn)

        monthly_nf = results["monthly_net_flows"].copy()

        sheets = {
            "Executive Summary": exec_df,
            "Fund Exposure": fund_exp,
            "Transaction Detail": txn_det,
            "Advisor Worklist": advisor_wl,
            "Data Exceptions": data_exc,
            "Reference Data": ref_df,
            "Monthly Net Flows": monthly_nf,
        }

        args.out.parent.mkdir(parents=True, exist_ok=True)
        tmp = args.out.with_suffix(".xlsx.tmp")
        try:
            with pd.ExcelWriter(tmp, engine="openpyxl") as w:
                for name, df in sheets.items():
                    df.to_excel(w, sheet_name=name, index=False)
            os.replace(tmp, args.out)
        except OSError as e:
            tmp.unlink(missing_ok=True)
            logger.error("could not write %s: %s", args.out, e)
            return 1

        elapsed = (datetime.now() - start_time).total_seconds()
        logger.info("wrote %s", args.out)
        logger.info("elapsed %.2fs", elapsed)
        return 0
    finally:
        if conn:
            conn.close()
        for h in list(logger.handlers):
            logger.removeHandler(h)
            h.close()


if __name__ == "__main__":
    sys.exit(main())
