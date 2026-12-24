-- Q7. City with the most negative contribution margin per night order
WITH bill AS (SELECT city, sum(store_cost) AS store_cost FROM store_nights GROUP BY 1)
SELECT f.city, count(*) AS night_orders,
       round((sum(margin_before_store) - any_value(b.store_cost)) / count(*), 2) AS contribution_margin_per_order
FROM fact_orders f JOIN bill b USING (city)
WHERE since_launch AND is_night GROUP BY 1 ORDER BY 3;
