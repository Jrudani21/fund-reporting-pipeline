import json
import os

import openpyxl
import pytest

import generate_fund_reports
from generate_fund_reports import main
from queries import load_queries
from validate_data import REPO

ARGS = ["--as-of", "2026-06-30", "--start", "2026-04-01", "--end", "2026-06-30"]
SHEETS = ["Executive Summary", "Fund Exposure", "Transaction Detail", "Advisor Worklist", "Data Exceptions",
          "Reference Data", "Monthly Net Flows"]


def _io(tmp_path):
    out = tmp_path / "r.xlsx"
    return out, ["--out", str(out), "--log", str(tmp_path / "l.log")]


def test_success_writes_all_sheets(db_path, tmp_path):
    out, io = _io(tmp_path)
    assert main(ARGS + ["--db", str(db_path)] + io) == 0
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == SHEETS
    ids = {row[1] for row in wb["Data Exceptions"].iter_rows(min_row=2, values_only=True)}
    assert {"F011", "F012", "A0007|F003|2026-06-30", "T005001"} <= ids
    log = (tmp_path / "l.log").read_text(encoding="utf-8")
    assert str(out) in log and "account_holdings" in log
    assert not out.with_suffix(".xlsx.tmp").exists()


def test_failed_check_exits_1_and_writes_nothing(db_path, tmp_path):
    out, io = _io(tmp_path)
    rules = json.loads((REPO / "config" / "report_rules.json").read_text(encoding="utf-8"))
    rules["max_exceptions_total"] = 0
    cfg = tmp_path / "rules.json"
    cfg.write_text(json.dumps(rules), encoding="utf-8")
    assert main(ARGS + ["--db", str(db_path), "--config", str(cfg)] + io) == 1
    assert not out.exists()
    assert not out.with_suffix(".xlsx.tmp").exists()


def test_broken_query_exits_1(db_path, tmp_path, monkeypatch):
    out, io = _io(tmp_path)
    real = load_queries()
    broken = {**real, "transaction_detail": "SELECT * FROM no_such_table"}
    monkeypatch.setattr(generate_fund_reports, "load_queries", lambda *a, **k: broken)
    assert main(ARGS + ["--db", str(db_path)] + io) == 1
    assert not out.exists()


def test_missing_db_exits_1_and_creates_nothing(tmp_path):
    out, io = _io(tmp_path)
    assert main(ARGS + ["--db", str(tmp_path / "nope.db")] + io) == 1
    assert not (tmp_path / "nope.db").exists()
    assert not out.exists()


def test_as_of_before_prices_fails_cleanly(db_path, tmp_path):
    out, io = _io(tmp_path)
    args = ["--as-of", "2026-01-01", "--start", "2026-01-01", "--end", "2026-01-01", "--db", str(db_path)]
    assert main(args + io) == 1
    assert not out.exists()


@pytest.mark.parametrize("flag,value", [("--as-of", "2026-13-01"), ("--start", "2026-07-15")])
def test_bad_dates_exit_2(flag, value, db_path, tmp_path):
    out, io = _io(tmp_path)
    args = ARGS + ["--db", str(db_path)] + io
    args[args.index(flag) + 1] = value
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2
    assert not out.exists()


def test_locked_output_keeps_previous_file(db_path, tmp_path, monkeypatch):
    out, io = _io(tmp_path)
    out.write_bytes(b"old")

    def locked(*a, **k):
        raise PermissionError("file is open in Excel")

    monkeypatch.setattr(os, "replace", locked)
    assert main(ARGS + ["--db", str(db_path)] + io) == 1
    assert out.read_bytes() == b"old"
    assert not out.with_suffix(".xlsx.tmp").exists()
