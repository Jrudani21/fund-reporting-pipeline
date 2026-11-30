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

-- name: monthly_net_flows
-- How much net money went into or out of each fund each month, and how did that change from last month?
-- Same posted-and-valid filter as transaction_detail; LAG gives the prior month (empty for a fund's first month).
WITH txns AS (
    SELECT
        t.fund_id,
        substr(t.txn_date, 1, 7) AS month,
        t.txn_type,
        t.amount
    FROM transactions t
    WHERE t.status = 'POSTED'
      AND t.txn_type IN ('PURCHASE', 'REDEMPTION')
      AND t.units > 0
      AND t.amount > 0
      AND t.txn_date <= :as_of
),
monthly AS (
    SELECT
        fund_id,
        month,
        ROUND(SUM(CASE WHEN txn_type = 'PURCHASE' THEN amount ELSE 0 END), 2) AS purchases,
        ROUND(SUM(CASE WHEN txn_type = 'REDEMPTION' THEN amount ELSE 0 END), 2) AS redemptions,
        ROUND(
            SUM(CASE WHEN txn_type = 'PURCHASE' THEN amount ELSE 0 END) -
            SUM(CASE WHEN txn_type = 'REDEMPTION' THEN amount ELSE 0 END),
            2
        ) AS net_flow
    FROM txns
    GROUP BY fund_id, month
)
SELECT
    fund_id,
    month,
    purchases,
    redemptions,
    net_flow,
    LAG(net_flow) OVER (PARTITION BY fund_id ORDER BY month) AS prev_net_flow,
    ROUND(
        net_flow - LAG(net_flow) OVER (PARTITION BY fund_id ORDER BY month),
        2
    ) AS change_vs_prev
FROM monthly
ORDER BY fund_id, month;

-- name: outreach_candidates
-- Which high-net-worth clients should each advisor call this campaign?
-- Value at or above the threshold, not yet contacted for the campaign (NOT EXISTS), top N per advisor by value.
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
),
holdings_val AS (
    SELECT
        h.account_id,
        h.fund_id,
        h.units,
        lp.price,
        ROUND(h.units * lp.price, 2) AS position_value
    FROM holdings h
    LEFT JOIN latest_price lp ON lp.fund_id = h.fund_id
    WHERE h.as_of_date = :as_of
      AND lp.price IS NOT NULL
),
client_value AS (
    SELECT
        c.client_id,
        c.client_name,
        c.advisor_id,
        c.segment,
        SUM(hv.position_value) AS total_value
    FROM holdings_val hv
    JOIN accounts a ON a.account_id = hv.account_id
    JOIN clients c ON c.client_id = a.client_id
    WHERE c.segment = 'HNW'
    GROUP BY c.client_id, c.client_name, c.advisor_id, c.segment
    HAVING total_value >= :hnw_min_value
),
ranked AS (
    SELECT
        cv.advisor_id,
        ad.advisor_name,
        cv.client_id,
        cv.client_name,
        cv.total_value,
        ROW_NUMBER() OVER (PARTITION BY cv.advisor_id ORDER BY cv.total_value DESC, cv.client_id) AS rank_in_advisor
    FROM client_value cv
    JOIN advisors ad ON ad.advisor_id = cv.advisor_id
    WHERE NOT EXISTS (
        SELECT 1
        FROM outreach_history oh
        WHERE oh.client_id = cv.client_id
          AND oh.campaign = :campaign
    )
)
SELECT
    advisor_id,
    advisor_name,
    client_id,
    client_name,
    total_value,
    rank_in_advisor
FROM ranked
WHERE rank_in_advisor <= :max_per_advisor
ORDER BY advisor_id, rank_in_advisor;

-- name: data_exceptions
-- Which records would make the report wrong if nobody looked at them?
-- Missing price, stale price, duplicate holding, invalid transaction; one row per problem.
SELECT 'MISSING_PRICE' AS exception_type,
       f.fund_id AS entity_id,
       'no valid price on or before ' || :as_of AS detail
FROM funds f
LEFT JOIN (
    SELECT fund_id
    FROM fund_prices
    WHERE price > 0
      AND price_date <= :as_of
) vp ON vp.fund_id = f.fund_id
WHERE vp.fund_id IS NULL

UNION ALL

SELECT 'STALE_PRICE' AS exception_type,
       f.fund_id AS entity_id,
       'latest price ' || MAX(fp.price_date) AS detail
FROM funds f
JOIN fund_prices fp ON fp.fund_id = f.fund_id
WHERE fp.price > 0
  AND fp.price_date <= :as_of
GROUP BY f.fund_id
HAVING MAX(fp.price_date) < date(:as_of, '-' || :stale_price_days || ' days')

UNION ALL

SELECT 'DUPLICATE_HOLDING' AS exception_type,
       h.account_id || '|' || h.fund_id || '|' || h.as_of_date AS entity_id,
       COUNT(*) || ' rows' AS detail
FROM holdings h
GROUP BY h.account_id, h.fund_id, h.as_of_date
HAVING COUNT(*) > 1

UNION ALL

SELECT 'INVALID_TRANSACTION' AS exception_type,
       t.txn_id AS entity_id,
       t.txn_type || ' units=' || t.units || ' amount=' || t.amount AS detail
FROM transactions t
WHERE t.txn_type NOT IN ('PURCHASE', 'REDEMPTION', 'ADJUSTMENT')
   OR (
       t.txn_type IN ('PURCHASE', 'REDEMPTION')
       AND (t.units <= 0 OR t.amount <= 0)
   )

ORDER BY exception_type, entity_id;
