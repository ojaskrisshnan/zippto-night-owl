-- Q11. Raw rows stamped in UTC (created_at ends in 'Z'; all of them are source_system = legacy_pos)
SELECT count(*) AS utc_rows, round(100.0 * count(*) / (SELECT count(*) FROM raw_orders), 2) AS pct_of_raw
FROM raw_orders WHERE created_at LIKE '%Z';
