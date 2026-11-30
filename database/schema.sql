PRAGMA foreign_keys = ON;

CREATE TABLE funds (
    fund_id TEXT PRIMARY KEY,
    fund_name TEXT NOT NULL,
    fund_type TEXT NOT NULL CHECK (fund_type IN ('MUTUAL', 'SEGREGATED')),
    asset_class TEXT NOT NULL,
    currency TEXT NOT NULL
);

CREATE TABLE advisors (
    advisor_id TEXT PRIMARY KEY,
    advisor_name TEXT NOT NULL,
    region TEXT NOT NULL
);

CREATE TABLE clients (
    client_id TEXT PRIMARY KEY,
    client_name TEXT NOT NULL,
    segment TEXT NOT NULL CHECK (segment IN ('HNW', 'MASS')),
    advisor_id TEXT NOT NULL REFERENCES advisors(advisor_id)
);

CREATE TABLE accounts (
    account_id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL REFERENCES clients(client_id),
    account_type TEXT NOT NULL,
    opened_date TEXT NOT NULL
);

CREATE TABLE fund_prices (
    fund_id TEXT NOT NULL REFERENCES funds(fund_id),
    price_date TEXT NOT NULL,
    price REAL NOT NULL,
    PRIMARY KEY (fund_id, price_date)
);

CREATE TABLE holdings (
    holding_id INTEGER PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(account_id),
    fund_id TEXT NOT NULL REFERENCES funds(fund_id),
    as_of_date TEXT NOT NULL,
    units REAL NOT NULL
);

CREATE TABLE transactions (
    txn_id TEXT PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(account_id),
    fund_id TEXT NOT NULL REFERENCES funds(fund_id),
    txn_date TEXT NOT NULL,
    txn_type TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('POSTED', 'PENDING')),
    units REAL NOT NULL,
    amount REAL NOT NULL
);

CREATE TABLE outreach_history (
    outreach_id INTEGER PRIMARY KEY,
    client_id TEXT NOT NULL REFERENCES clients(client_id),
    campaign TEXT NOT NULL,
    contacted_date TEXT NOT NULL,
    channel TEXT NOT NULL
);
