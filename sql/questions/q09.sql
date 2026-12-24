-- Q9. Refund rate (refunded GMV as % of GMV) since launch, by the ORIGINAL order's time.
-- Refund rows are stamped 6 h after the order, so using their own time would show ~0% at night.
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
       round(100.0 * sum(refund_gmv) / sum(gmv), 2) AS refund_rate_pct
FROM fact_orders WHERE since_launch GROUP BY 1 ORDER BY 1 DESC;
