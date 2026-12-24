-- 02_marts.sql : delivered orders with flags and unit economics.
CREATE OR REPLACE TABLE delivered_flags AS
SELECT o.*,
       hour(ts_ist)                                   AS order_hour,
       CAST(ts_ist AS DATE)                           AS order_date,
       hour(ts_ist) < 4                               AS is_night,
       ts_ist >= TIMESTAMP '2026-09-28 00:00:00'      AS since_launch,
       date_diff('day', DATE '2026-08-03', CAST(ts_ist AS DATE)) // 7 + 1 AS week_no,
       delivered_minutes <= promised_minutes          AS on_time,
       e.experiment_group
FROM orders_clean o
LEFT JOIN experiment e USING (customer_id)
WHERE status = 'DELIVERED';

-- Every night-enabled store is paid for on every night since launch, orders or not.
CREATE OR REPLACE TABLE store_nights AS
SELECT s.store_id, s.city, d.night_date::DATE AS night_date,
       c.night_store_cost_per_store_per_night_inr AS store_cost,
       count(o.order_id) AS delivered_orders
FROM stores s
CROSS JOIN (SELECT unnest(generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY)) AS night_date) d
CROSS JOIN cost_sheet c
LEFT JOIN delivered_flags o
       ON o.store_id = s.store_id AND o.order_date = d.night_date AND o.is_night AND o.since_launch
WHERE s.night_enabled
GROUP BY ALL;

-- Contribution margin per order. Refunds are kept separate (refund_gmv), per the brief's definition.
CREATE OR REPLACE TABLE fact_orders AS
SELECT f.*,
       c.gross_margin_on_goods * (f.gmv - f.discount)                  AS goods_margin,
       c.gross_margin_on_goods * (f.gmv - f.discount) + f.delivery_fee AS net_revenue,
       rc.rider_cost_per_order                                         AS rider_cost,
       c.packaging_cost_per_order                                      AS packaging_cost,
       CASE WHEN f.is_night AND f.since_launch
            THEN sn.store_cost / sn.delivered_orders ELSE 0 END        AS store_cost,
       net_revenue - rider_cost - packaging_cost                       AS margin_before_store,
       margin_before_store - (CASE WHEN f.is_night AND f.since_launch
            THEN sn.store_cost / sn.delivered_orders ELSE 0 END)       AS contribution_margin,
       CASE WHEN order_hour < 4 THEN '00-04 Night'
            WHEN order_hour < 6 THEN '04-06 Early'
            WHEN order_hour < 12 THEN '06-12 Morning'
            WHEN order_hour < 18 THEN '12-18 Afternoon'
            WHEN order_hour < 22 THEN '18-22 Evening'
            ELSE '22-24 Late evening' END                              AS hour_band
FROM delivered_flags f
CROSS JOIN cost_sheet c
JOIN rider_cost rc ON rc.hour = f.order_hour
LEFT JOIN store_nights sn ON sn.store_id = f.store_id AND sn.night_date = f.order_date AND f.is_night;
