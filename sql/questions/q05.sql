-- Q5. On-time % (delivered_minutes <= promised_minutes) since launch
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
       round(100.0 * avg(on_time::INT), 2) AS on_time_pct
FROM fact_orders WHERE since_launch GROUP BY 1 ORDER BY 1 DESC;
