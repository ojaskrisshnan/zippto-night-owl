-- 01_clean.sql : raw CSV -> one trustworthy row per order.
-- Everything is read as text first, so no value is silently coerced on load.
CREATE OR REPLACE TABLE raw_orders AS
SELECT * FROM read_csv('data/raw/orders.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE stores    AS SELECT * FROM read_csv('data/raw/stores.csv', header = true);
CREATE OR REPLACE TABLE customers AS SELECT * FROM read_csv('data/raw/customers.csv', header = true);
CREATE OR REPLACE TABLE riders    AS SELECT * FROM read_csv('data/raw/riders.csv', header = true);
CREATE OR REPLACE TABLE experiment AS SELECT * FROM read_csv('data/raw/experiment_assignment.csv', header = true);
CREATE OR REPLACE TABLE rider_cost AS SELECT * FROM read_csv('data/raw/cost_rider_by_hour.csv', header = true);
CREATE OR REPLACE TABLE cost_sheet AS SELECT * FROM read_json_auto('data/raw/cost_sheet.json');

-- Step 1. Type the columns, move UTC rows to IST, standardise city names.
--   * created_at ending in 'Z' is UTC  -> add 5h30m. No 'Z' is already IST.
--   * TRIM is essential: some city values carry stray spaces ('bengaluru ').
CREATE OR REPLACE TABLE typed_orders AS
SELECT
    order_id,
    regexp_replace(order_id, '-R$', '')              AS parent_order_id,
    customer_id, store_id, rider_id,
    CASE lower(trim(city))
        WHEN 'bengaluru' THEN 'Bengaluru' WHEN 'bangalore' THEN 'Bengaluru' WHEN 'blr' THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'    WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurugram'  THEN 'Gurugram'  WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad' WHEN 'hyd'       THEN 'Hyderabad'
    END                                              AS city,
    CASE WHEN created_at LIKE '%Z'
         THEN strptime(created_at, '%Y-%m-%dT%H:%M:%SZ') + INTERVAL 330 MINUTE
         ELSE strptime(created_at, '%Y-%m-%d %H:%M:%S')
    END                                              AS ts_ist,
    created_at LIKE '%Z'                             AS was_utc,
    source_system, status,
    gmv::DOUBLE AS gmv, discount::DOUBLE AS discount, delivery_fee::DOUBLE AS delivery_fee,
    promo_code,
    promised_minutes::INT     AS promised_minutes,
    delivered_minutes::DOUBLE AS delivered_minutes,
    lower(is_test) = 'true'   AS is_test
FROM raw_orders;

-- Step 2. Duplicates: the same order_id exported twice (often once in IST by the app and
--   once in UTC by legacy_pos). After step 1 the copies are identical, so keep any one.
CREATE OR REPLACE TABLE dedup_orders AS
SELECT * EXCLUDE (rn) FROM (
    SELECT *, row_number() OVER (PARTITION BY order_id ORDER BY source_system, ts_ist) AS rn
    FROM typed_orders)
WHERE rn = 1;

-- Step 3. Refunds are separate negative rows ('<order_id>-R') stamped 6 hours AFTER the order.
--   Attach them to the parent order, so a refund on a night order counts as night.
CREATE OR REPLACE TABLE refunds AS
SELECT parent_order_id, -sum(gmv) AS refund_gmv
FROM dedup_orders
WHERE status = 'REFUNDED' AND NOT is_test
GROUP BY 1;

-- Step 4. Final order table: no tests, no refund rows (refund is now a column).
CREATE OR REPLACE TABLE orders_clean AS
SELECT o.* EXCLUDE (parent_order_id, is_test),
       coalesce(r.refund_gmv, 0) AS refund_gmv
FROM dedup_orders o
LEFT JOIN refunds r ON r.parent_order_id = o.order_id
WHERE NOT o.is_test AND o.status <> 'REFUNDED';
