-- Q10. Duplicate order rows removed (same order_id seen more than once in the raw file)
SELECT count(*) - count(DISTINCT order_id) AS duplicate_rows_removed FROM raw_orders;
