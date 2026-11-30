import sqlite3

import pytest

from generate_data import build_database
from queries import connect_readonly

EXPECTED = {"funds": 12, "advisors": 20, "clients": 150, "accounts": 300, "outreach_history": 10}


def test_row_counts(conn):
    for table, n in EXPECTED.items():
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == n
    assert conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 5001
    assert conn.execute("SELECT COUNT(*) FROM holdings").fetchone()[0] > 1000


def test_foreign_keys_hold(conn):
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_hnw_segment(conn):
    hnw = {r[0] for r in conn.execute("SELECT client_id FROM clients WHERE segment='HNW'")}
    assert hnw == {f"C{i:04d}" for i in range(1, 31)}
    per_adv = dict(conn.execute("SELECT advisor_id, COUNT(*) FROM clients WHERE segment='HNW' GROUP BY advisor_id"))
    assert per_adv == {f"ADV{i:03d}": 6 for i in range(1, 6)}


def test_connect_readonly_never_creates(tmp_path):
    with pytest.raises(sqlite3.OperationalError):
        connect_readonly(tmp_path / "nope.db")
    assert not (tmp_path / "nope.db").exists()


def test_injected_errors_present(conn):
    assert conn.execute("SELECT COUNT(*) FROM fund_prices WHERE fund_id='F011'").fetchone()[0] == 0
    assert conn.execute("SELECT MAX(price_date) FROM fund_prices WHERE fund_id='F012'").fetchone()[0] == "2026-06-15"
    assert conn.execute(
        "SELECT COUNT(*) FROM holdings WHERE account_id='A0007' AND fund_id='F003' AND as_of_date='2026-06-30'"
    ).fetchone()[0] == 2
    assert conn.execute("SELECT units, amount FROM transactions WHERE txn_id='T005001'").fetchone() == (-10, -250.0)


def test_clean_build_has_no_injected_errors(clean_db_path):
    c = connect_readonly(clean_db_path)
    try:
        assert c.execute("SELECT COUNT(*) FROM fund_prices WHERE fund_id='F011'").fetchone()[0] > 0
        assert c.execute("SELECT MAX(price_date) FROM fund_prices WHERE fund_id='F012'").fetchone()[0] == "2026-06-30"
        dups = c.execute(
            "SELECT COUNT(*) FROM (SELECT 1 FROM holdings GROUP BY account_id, fund_id, as_of_date HAVING COUNT(*) > 1)"
        ).fetchone()[0]
        assert dups == 0
        assert c.execute("SELECT COUNT(*) FROM transactions WHERE txn_id='T005001'").fetchone()[0] == 0
    finally:
        c.close()


def _dump(path):
    c = connect_readonly(path)
    try:
        return (
            c.execute("SELECT * FROM transactions ORDER BY txn_id").fetchall(),
            c.execute("SELECT * FROM fund_prices ORDER BY fund_id, price_date").fetchall(),
        )
    finally:
        c.close()


def test_same_seed_same_data(tmp_path):
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    build_database(a)
    build_database(b)
    assert _dump(a) == _dump(b)


def test_rebuild_is_idempotent(tmp_path):
    p = tmp_path / "same.db"
    build_database(p)
    build_database(p)
    c = connect_readonly(p)
    try:
        assert c.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 5001
    finally:
        c.close()
