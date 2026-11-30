import pandas as pd
import pytest

from queries import connect_readonly, load_queries, run_query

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


def test_monthly_net_flows_matches_python(conn):
    df = run_query(conn, "monthly_net_flows", P)
    raw = pd.read_sql_query(
        "SELECT fund_id, substr(txn_date,1,7) m, txn_type, amount FROM transactions WHERE status='POSTED' "
        "AND txn_type IN ('PURCHASE','REDEMPTION') AND units > 0 AND amount > 0", conn)
    sub = raw[(raw.fund_id == "F001") & (raw.m == "2026-05")]
    expected = sub[sub.txn_type == "PURCHASE"].amount.sum() - sub[sub.txn_type == "REDEMPTION"].amount.sum()
    got = df[(df.fund_id == "F001") & (df.month == "2026-05")].net_flow.iloc[0]
    assert abs(got - expected) < 0.01
    f1 = df[df.fund_id == "F001"].sort_values("month")
    assert pd.isna(f1.prev_net_flow.iloc[0])
    assert (f1.prev_net_flow.iloc[1:].values == f1.net_flow.iloc[:-1].values).all()


def test_outreach_candidates(conn):
    df = run_query(conn, "outreach_candidates", P)
    assert len(df) > 0
    assert not set(df.client_id) & {f"C{i:04d}" for i in range(1, 11)}
    assert set(df.client_id) <= {f"C{i:04d}" for i in range(1, 31)}
    assert (df.total_value >= 100000).all()
    sizes = df.groupby("advisor_id").size().to_dict()
    assert sizes == {"ADV002": 2, "ADV003": 5, "ADV004": 5, "ADV005": 5}  # cap really bites
    assert "C0030" not in set(df.client_id)  # below threshold
    h = run_query(conn, "account_holdings", P)
    totals = (h[(h.advisor_id == "ADV003") & (h.segment == "HNW")].groupby("client_id").position_value.sum()
              .sort_values(ascending=False))
    assert len(totals) == 6
    adv3 = df[df.advisor_id == "ADV003"].sort_values("rank_in_advisor")
    assert list(adv3.client_id) == list(totals.index[:5])
    assert totals.index[5] not in set(df.client_id)


@pytest.mark.parametrize("etype,entity", [
    ("MISSING_PRICE", "F011"), ("STALE_PRICE", "F012"),
    ("DUPLICATE_HOLDING", "A0007|F003|2026-06-30"), ("INVALID_TRANSACTION", "T005001")])
def test_each_injected_error_caught(conn, etype, entity):
    df = run_query(conn, "data_exceptions", P)
    assert ((df.exception_type == etype) & (df.entity_id == entity)).any()


def test_exceptions_exactly_the_injected_four(conn):
    assert len(run_query(conn, "data_exceptions", P)) == 4


def test_clean_data_has_no_exceptions(clean_db_path):
    c = connect_readonly(clean_db_path)
    try:
        assert len(run_query(c, "data_exceptions", P)) == 0
    finally:
        c.close()
