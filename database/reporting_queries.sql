-- name: latest_price
-- What is each fund's most recent usable unit price on the reporting date?
-- Valid = positive and dated on or before as_of; a fund with none drops out (Data Exceptions flags it).
WITH valid_prices AS (
    SELECT
        fp.fund_id,
        fp.price_date,
        fp.price,
        ROW_NUMBER() OVER (PARTITION BY fp.fund_id ORDER BY fp.price_date DESC) AS rn
    FROM fund_prices fp
    WHERE fp.price > 0
      AND fp.price_date <= :as_of
)
SELECT
    vp.fund_id,
    f.fund_name,
    vp.price_date,
    vp.price
FROM valid_prices vp
JOIN funds f ON f.fund_id = vp.fund_id
WHERE vp.rn = 1
ORDER BY vp.fund_id;

-- name: account_holdings
-- What does each advisor's book hold on the reporting date, and what is each position worth?
-- Units times latest valid price; position_value stays empty when the fund has no price.
WITH valid_prices AS (
    SELECT
        fp.fund_id,
        fp.price_date,
        fp.price,
        ROW_NUMBER() OVER (PARTITION BY fp.fund_id ORDER BY fp.price_date DESC) AS rn
    FROM fund_prices fp
    WHERE fp.price > 0
      AND fp.price_date <= :as_of
),
latest_price AS (
    SELECT fund_id, price
    FROM valid_prices
    WHERE rn = 1
)
SELECT
    c.advisor_id,
    ad.advisor_name,
    c.client_id,
    c.client_name,
    c.segment,
    h.account_id,
    h.fund_id,
    f.fund_name,
    f.fund_type,
    h.units,
    lp.price,
    ROUND(h.units * lp.price, 2) AS position_value
FROM holdings h
JOIN accounts a ON a.account_id = h.account_id
JOIN clients c ON c.client_id = a.client_id
JOIN advisors ad ON ad.advisor_id = c.advisor_id
JOIN funds f ON f.fund_id = h.fund_id
LEFT JOIN latest_price lp ON lp.fund_id = h.fund_id
WHERE h.as_of_date = :as_of
ORDER BY c.advisor_id, c.client_id, h.account_id, h.fund_id;

-- name: transaction_detail
-- Which posted purchases and redemptions fall in the reporting window, and which way did money move?
-- Invalid rows (non-positive units or amount) are left to Data Exceptions, not reported figures.
SELECT
    t.txn_id,
    t.txn_date,
    t.account_id,
    a.client_id,
    c.advisor_id,
    t.fund_id,
    f.fund_name,
    t.txn_type,
    t.units,
    t.amount,
    CASE t.txn_type
        WHEN 'PURCHASE' THEN 'INFLOW'
        WHEN 'REDEMPTION' THEN 'OUTFLOW'
    END AS direction,
    CASE t.txn_type
        WHEN 'PURCHASE' THEN t.amount
        WHEN 'REDEMPTION' THEN -t.amount
    END AS signed_amount
FROM transactions t
JOIN accounts a ON a.account_id = t.account_id
JOIN clients c ON c.client_id = a.client_id
JOIN funds f ON f.fund_id = t.fund_id
WHERE t.status = 'POSTED'
  AND t.txn_type IN ('PURCHASE', 'REDEMPTION')
  AND t.units > 0
  AND t.amount > 0
  AND t.txn_date BETWEEN :start AND :end
ORDER BY t.txn_date, t.txn_id;
