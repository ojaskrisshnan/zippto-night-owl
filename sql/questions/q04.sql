-- Q4. Average order value (GMV) of night and day orders since launch
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS period, round(avg(gmv), 2) AS aov
FROM fact_orders WHERE since_launch GROUP BY 1 ORDER BY 1 DESC;
