import pandas as pd
import pytest

from queries import load_queries, run_query

P = {"as_of": "2026-06-30", "start": "2026-04-01", "end": "2026-06-30", "campaign": "Q2-2026-HNW-REVIEW",
     "stale_price_days": 5, "hnw_min_value": 100000, "max_per_advisor": 5}


def test_load_queries_names():
    assert set(load_queries()) >= {"latest_price", "account_holdings", "transaction_detail"}


def test_load_queries_rejects_duplicate(tmp_path):
    f = tmp_path / "q.sql"
    f.write_text("-- name: a\nSELECT 1;\n-- name: a\nSELECT 2;\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_queries(f)


def test_load_queries_rejects_empty_name(tmp_path):
    f = tmp_path / "q.sql"
    f.write_text("-- name: \nSELECT 1;\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_queries(f)


def test_latest_price(conn):
    df = run_query(conn, "latest_price", P)
    assert set(df.fund_id) == {f"F{i:03d}" for i in range(1, 13)} - {"F011"}
    assert df.set_index("fund_id").loc["F012", "price_date"] == "2026-06-15"
    assert (df.price > 0).all() and (df.price_date <= "2026-06-30").all()
    plain = conn.execute("SELECT MAX(price_date) FROM fund_prices WHERE fund_id='F001' AND price > 0 "
                         "AND price_date <= '2026-06-30'").fetchone()[0]
    assert df.set_index("fund_id").loc["F001", "price_date"] == plain


def test_account_holdings_value(conn):
    df = run_query(conn, "account_holdings", P)
    assert len(df) > 0
    priced = df.dropna(subset=["price"])
    assert ((priced.units * priced.price).round(2) == priced.position_value).all()
    assert df[df.fund_id == "F011"].position_value.isna().all()


def test_transaction_detail(conn):
    df = run_query(conn, "transaction_detail", P)
    assert len(df) > 0 and df.txn_date.between("2026-04-01", "2026-06-30").all()
    assert set(df.txn_type) <= {"PURCHASE", "REDEMPTION"}
    assert (df[df.txn_type == "REDEMPTION"].signed_amount < 0).all()
    assert "T005001" not in set(df.txn_id)  # invalid row excluded from reported figures
    n = conn.execute("SELECT COUNT(*) FROM transactions WHERE status='POSTED' AND txn_type IN ('PURCHASE','REDEMPTION') "
                     "AND units > 0 AND amount > 0 AND txn_date BETWEEN '2026-04-01' AND '2026-06-30'").fetchone()[0]
    assert len(df) == n
    assert isinstance(df, pd.DataFrame)
