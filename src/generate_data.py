"""Synthetic fund reporting database generator."""

import argparse
import sqlite3
import random
from pathlib import Path
from datetime import date, timedelta


REPO = Path(__file__).resolve().parents[1]
SCHEMA_PATH = REPO / "database" / "schema.sql"
DEFAULT_DB = REPO / "data" / "synthetic" / "fund_reporting.db"


FUND_NAME_PARTS = [
    ("Northwind", "Apex", "Borealis", "Cedar", "Delta", "Evergreen"),
    ("Balanced", "Growth", "Income", "Stable", "Dynamic", "Core"),
    ("Fund", "Portfolio", "Trust", "Series", "Class", "Pool"),
]
ADVISOR_FIRST = ["James", "Maria", "Robert", "Sarah", "David", "Lisa", "Michael", "Jennifer", "William", "Patricia"]
ADVISOR_LAST = ["Anderson", "Thompson", "White", "Harris", "Martin", "Clark", "Lewis", "Walker", "Hall", "Young"]
CLIENT_FIRST = ["Alex", "Blake", "Casey", "Drew", "Ellis", "Finley", "Gray", "Hayden", "Jordan", "Kai"]
CLIENT_LAST = ["Bennett", "Carter", "Davis", "Evans", "Foster", "Grant", "Hayes", "Irving", "Jenkins", "Kelly"]
PROVINCES = ["ON", "BC", "AB", "QC", "MB", "SK", "NS", "NB", "NL", "PE"]
ACCOUNT_TYPES = ["RRSP", "TFSA", "NON-REGISTERED", "LIRA", "LIF", "RRIF"]
ASSET_CLASSES = ["Equity", "Fixed Income", "Balanced", "Money Market"]
PRICE_START = date(2026, 1, 2)
PRICE_END = date(2026, 6, 30)
SNAPSHOT_DATES = [
    date(2026, 1, 30), date(2026, 2, 27), date(2026, 3, 31),
    date(2026, 4, 30), date(2026, 5, 29), date(2026, 6, 30),
]
OUTREACH_CLIENTS = [f"C{i:04d}" for i in range(1, 11)]


def _weekdays(start: date, end: date) -> list[date]:
    days = []
    d = start
    while d <= end:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    return days


def _fund_name(rng: random.Random, idx: int) -> str:
    a = rng.choice(FUND_NAME_PARTS[0])
    b = rng.choice(FUND_NAME_PARTS[1])
    c = rng.choice(FUND_NAME_PARTS[2])
    return f"{a} {b} {c} {idx}"


def _advisor_name(rng: random.Random, idx: int) -> str:
    return f"{rng.choice(ADVISOR_FIRST)} {rng.choice(ADVISOR_LAST)} {idx}"


def _client_name(rng: random.Random, idx: int) -> str:
    return f"{rng.choice(CLIENT_FIRST)} {rng.choice(CLIENT_LAST)} {idx}"


def build_database(db_path: Path, seed: int = 42, inject_errors: bool = True) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    rng = random.Random(seed)

    conn = sqlite3.connect(db_path)
    try:
        _populate(conn, rng, inject_errors)
    finally:
        conn.close()


def _populate(conn: sqlite3.Connection, rng: random.Random, inject_errors: bool) -> None:
    with conn:
        conn.execute("PRAGMA foreign_keys = ON")
        schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
        conn.executescript(schema_sql)

        price_dates = _weekdays(PRICE_START, PRICE_END)
        price_date_strs = [d.isoformat() for d in price_dates]

        # funds: F001-F012
        funds_data = []
        for i in range(1, 13):
            fid = f"F{i:03d}"
            ftype = "MUTUAL" if i <= 6 else "SEGREGATED"
            asset = ASSET_CLASSES[(i - 1) % 4]
            currency = "USD" if i in (5, 10) else "CAD"
            funds_data.append((fid, _fund_name(rng, i), ftype, asset, currency))
        conn.executemany("INSERT INTO funds VALUES (?, ?, ?, ?, ?)", funds_data)

        # advisors: ADV001-ADV020
        advisors_data = []
        for i in range(1, 21):
            aid = f"ADV{i:03d}"
            advisors_data.append((aid, _advisor_name(rng, i), rng.choice(PROVINCES)))
        conn.executemany("INSERT INTO advisors VALUES (?, ?, ?)", advisors_data)

        # clients: C0001-C0150
        clients_data = []
        for i in range(1, 151):
            cid = f"C{i:04d}"
            segment = "HNW" if i <= 30 else "MASS"
            if i <= 30:
                aid = f"ADV{((i - 1) // 6) + 1:03d}"
            else:
                aid = f"ADV{((i - 31) % 20) + 1:03d}"
            clients_data.append((cid, _client_name(rng, i), segment, aid))
        conn.executemany("INSERT INTO clients VALUES (?, ?, ?, ?)", clients_data)

        # accounts: A0001-A0300
        accounts_data = []
        for j in range(1, 301):
            aid = f"A{j:04d}"
            cid = f"C{((j - 1) // 2) + 1:04d}"
            atype = rng.choice(ACCOUNT_TYPES)
            year = rng.randint(2015, 2025)
            month = rng.randint(1, 12)
            day = rng.randint(1, 28)
            opened = date(year, month, day).isoformat()
            accounts_data.append((aid, cid, atype, opened))
        conn.executemany("INSERT INTO accounts VALUES (?, ?, ?, ?)", accounts_data)

        # fund_prices: every fund, every weekday
        fund_ids = [f"F{i:03d}" for i in range(1, 13)]
        prices_data = []
        for fid in fund_ids:
            price = rng.uniform(10.0, 50.0)
            for pdate in price_date_strs:
                prices_data.append((fid, pdate, round(price, 4)))
                price *= 1 + rng.uniform(-0.01, 0.01)
        conn.executemany("INSERT INTO fund_prices VALUES (?, ?, ?)", prices_data)

        # price lookup for transactions/holdings valuation
        price_map = {}
        for fid in fund_ids:
            price_map[fid] = {}
        # rebuild from inserted data for exact values
        cur = conn.execute("SELECT fund_id, price_date, price FROM fund_prices")
        for fid, pdate, price in cur:
            price_map[fid][pdate] = price

        # holdings: month-end snapshots, 2-4 funds per account drawn once
        holdings_data = []
        holding_id = 1
        account_funds = {}
        for j in range(1, 301):
            aid = f"A{j:04d}"
            cid = f"C{((j - 1) // 2) + 1:04d}"
            is_hnw = int(cid[1:]) <= 30
            chosen = rng.sample(fund_ids, rng.randint(2, 4))
            account_funds[aid] = chosen
            for snap in SNAPSHOT_DATES:
                snap_str = snap.isoformat()
                for fid in chosen:
                    if cid == "C0030":
                        units = 100.0
                    elif is_hnw:
                        units = round(rng.uniform(2000, 20000), 4)
                    else:
                        units = round(rng.uniform(50, 2000), 4)
                    holdings_data.append((holding_id, aid, fid, snap_str, units))
                    holding_id += 1
        conn.executemany("INSERT INTO holdings VALUES (?, ?, ?, ?, ?)", holdings_data)

        # transactions: T000001-T005000
        txns_data = []
        for k in range(1, 5001):
            txn_id = f"T{k:06d}"
            aid = f"A{rng.randint(1, 300):04d}"
            fid = rng.choice(account_funds[aid])
            txn_date = rng.choice(price_date_strs)
            r = rng.random()
            if r < 0.55:
                txn_type = "PURCHASE"
            elif r < 0.90:
                txn_type = "REDEMPTION"
            else:
                txn_type = "ADJUSTMENT"
            status = "POSTED" if rng.random() < 0.90 else "PENDING"
            units = round(rng.uniform(10, 1000), 4)
            price = price_map[fid][txn_date]
            amount = round(units * price, 2)
            txns_data.append((txn_id, aid, fid, txn_date, txn_type, status, units, amount))
        conn.executemany("INSERT INTO transactions VALUES (?, ?, ?, ?, ?, ?, ?, ?)", txns_data)

        # outreach_history
        outreach_data = []
        for i, cid in enumerate(OUTREACH_CLIENTS, 1):
            outreach_data.append((i, cid, "Q2-2026-HNW-REVIEW", "2026-06-01", "PHONE"))
        conn.executemany("INSERT INTO outreach_history VALUES (?, ?, ?, ?, ?)", outreach_data)

        # error injections
        if inject_errors:
            conn.execute("DELETE FROM fund_prices WHERE fund_id = 'F011'")
            conn.execute("DELETE FROM fund_prices WHERE fund_id = 'F012' AND price_date > '2026-06-15'")

            # duplicate holding for (A0007, F003, 2026-06-30)
            cur = conn.execute(
                "SELECT COUNT(*), units FROM holdings WHERE account_id = 'A0007' AND fund_id = 'F003' AND as_of_date = '2026-06-30'"
            )
            cnt, existing_units = cur.fetchone()
            if cnt >= 1:
                units = existing_units
                conn.execute(
                    "INSERT INTO holdings (account_id, fund_id, as_of_date, units) VALUES ('A0007', 'F003', '2026-06-30', ?)",
                    (units,),
                )
            else:
                conn.executemany(
                    "INSERT INTO holdings (account_id, fund_id, as_of_date, units) VALUES (?, ?, ?, ?)",
                    [("A0007", "F003", "2026-06-30", 5000.0), ("A0007", "F003", "2026-06-30", 5000.0)],
                )

            conn.execute(
                "INSERT INTO transactions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                ("T005001", "A0001", "F001", "2026-06-15", "PURCHASE", "POSTED", -10.0, -250.0),
            )

TABLES = ["funds", "advisors", "clients", "accounts", "fund_prices", "holdings", "transactions", "outreach_history"]


def main() -> None:
    parser = argparse.ArgumentParser(description="Build synthetic fund reporting database")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="Output database path")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    args = parser.parse_args()
    build_database(args.db, args.seed, inject_errors=True)
    conn = sqlite3.connect(args.db)
    try:
        for t in TABLES:
            print(f"{t}: {conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
