# fund-reporting-pipeline

Synthetic data pipeline that produces a fund reporting workbook for a data reporting analyst role at a Canadian life insurer.

## Business problem

Advisors need outreach lists backed by SQL-extracted asset positions, transaction detail, and fund pricing for mutual and segregated funds. The workbook supports advisor reviews, flow tracking, and data quality checks.

## Data

All client, advisor, account, transaction, price and fund records are synthetic. No data from any real insurer, no real client records, no real fund pricing. Position values are illustrative, not NAV.

There is no openly licensed Canadian dataset with fund-level daily prices, client accounts, holdings or transactions. Public industry sources exist, such as the fund categories published by the Canadian Investment Funds Standards Committee (https://www.cifsc.org/mutual-fund-categories/), but they are category lists and aggregates, not client-level records, so this repo links to them for context and copies no figures.

`src/generate_data.py` builds the SQLite database with a fixed seed (42), so the same seed gives the same data. It injects four known data errors on purpose, so the checks have something real to catch:

- fund F011 has no price
- fund F012's prices stop on 2026-06-15 (stale)
- holding (A0007, F003, 2026-06-30) appears twice
- transaction T005001 has negative units and amount

## Schema

Tables: funds, advisors, clients, accounts, fund_prices, holdings, transactions, outreach_history.

```mermaid
erDiagram
    advisors ||--o{ clients : ""
    clients ||--o{ accounts : ""
    clients ||--o{ outreach_history : ""
    accounts ||--o{ holdings : ""
    accounts ||--o{ transactions : ""
    funds ||--o{ fund_prices : ""
    funds ||--o{ holdings : ""
    funds ||--o{ transactions : ""
```

## The SQL

1. latest_price — each fund's latest usable price on the reporting date — CTE + ROW_NUMBER() OVER (PARTITION BY fund_id ORDER BY price_date DESC)
2. account_holdings — each advisor's book with position values — multi-table JOIN, LEFT JOIN to latest price (unpriced positions stay visible with an empty value)
3. transaction_detail — posted purchases and redemptions in the window with direction and signed amount — CASE, filters that keep invalid rows out of reported figures
4. monthly_net_flows — net flow per fund per month and change vs the prior month — GROUP BY + LAG() window function
5. outreach_candidates — HNW clients above a value threshold, not yet contacted for the campaign, top N per advisor — CTE, NOT EXISTS, ROW_NUMBER() per advisor
6. data_exceptions — missing price, stale price, duplicate holding, invalid transaction — UNION ALL of LEFT JOIN / GROUP BY ... HAVING checks

## How to run

```
pip install -r requirements.txt
python src/generate_data.py
python src/generate_fund_reports.py --as-of 2026-06-30 --start 2026-04-01 --end 2026-06-30
python -m pytest
```

Optional check-only run: `python src/validate_data.py` (prints each data exception and any failed check).

Report rules live in `config/report_rules.json`: campaign `Q2-2026-HNW-REVIEW`, stale-price window 5 days, HNW threshold 100000, at most 5 outreach clients per advisor, the five report queries that must return rows, and at most 10 data exceptions.

## What the workbook contains

Sheets in order:
- Executive Summary — synthetic-data statement, run time, dates, totals, row count per query, exception count, status
- Fund Exposure — query 2
- Transaction Detail — query 3 plus a month column
- Advisor Worklist — query 5 plus empty status and notes columns for the advisor
- Data Exceptions — query 6
- Reference Data — fund list for lookups
- Monthly Net Flows — query 4

Built by hand in Excel and saved as `reports/sample_output.xlsx` (steps in `docs/excel-steps.md`):
- two PivotTables: exposure by advisor and fund against fund type, and transaction amounts by fund and month against transaction type
- an XLOOKUP that adds fund_name and fund_type to Monthly Net Flows from Reference Data
- a clustered column PivotChart of monthly purchases against redemptions

Default run output (rows returned): latest_price 11, account_holdings 927, transaction_detail 2085, monthly_net_flows 72, outreach_candidates 17, data_exceptions 4. Exit code 0. Workbook written to reports/Fund_Reporting_Output.xlsx, log to logs/run.log.

## Dashboard

Live: https://fund-reporting-pipeline.vercel.app

`site/index.html` is a static dashboard of the same report: headline figures, monthly purchases against redemptions, position value by fund, net flow by fund and month, the advisor outreach list and the data exceptions. Its data file `site/data.json` comes from the same six queries:

```
python src/export_dashboard.py
python -m http.server 8765 --directory site
```

Vercel serves the `site` folder as a static page (`vercel.json`); nothing is built on deploy.

## Data checks and fail-closed behaviour

generate_fund_reports.py exits:
- 0 — all checks passed, workbook written atomically (temp file renamed into place; half-written file never replaces the previous one)
- 1 — database file missing, a query fails, a required query returns 0 rows, more data exceptions than max_exceptions_total, or workbook cannot be written (e.g. open in Excel — previous workbook stays untouched)
- 2 — bad arguments (malformed date, or --start after --end)

Data exceptions within the limit are reported in the Data Exceptions sheet but do not block the run. The duplicate holding is listed in Data Exceptions but still double-counts in Fund Exposure, to show why the check matters before anyone trusts the totals. No emails are sent; the Advisor Worklist is a list for advisors to work from.

## Tests

Tests cover each query, each injected error, a clean build with zero exceptions, and the fail-closed paths. Run `python -m pytest -v` to list them.
