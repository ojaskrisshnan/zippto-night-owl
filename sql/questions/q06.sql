-- Q6. Contribution margin per order since launch.
-- The full store bill comes from store_nights, so a store-night with no orders is still charged.
WITH bill AS (SELECT sum(store_cost) AS store_cost FROM store_nights),
p AS (SELECT is_night, count(*) AS orders, sum(net_revenue) AS net_revenue,
             sum(rider_cost) AS rider, sum(packaging_cost) AS packaging
      FROM fact_orders WHERE since_launch GROUP BY 1)
SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS period, orders,
       round(net_revenue / orders, 2) AS net_revenue_per_order,
       round(rider / orders, 2) AS rider_per_order, round(packaging / orders, 2) AS packaging_per_order,
       round(CASE WHEN is_night THEN store_cost ELSE 0 END / orders, 2) AS store_per_order,
       round((net_revenue - rider - packaging - CASE WHEN is_night THEN store_cost ELSE 0 END) / orders, 2)
         AS contribution_margin_per_order
FROM p CROSS JOIN bill ORDER BY period DESC;
