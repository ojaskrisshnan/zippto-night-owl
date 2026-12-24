-- Q2. Net GMV (GMV minus refunds) by city since launch, ranked
SELECT rank() OVER (ORDER BY sum(gmv - refund_gmv) DESC) AS rank, city,
       round(sum(gmv), 2) AS gmv, round(sum(refund_gmv), 2) AS refunds,
       round(sum(gmv - refund_gmv), 2) AS net_gmv
FROM fact_orders WHERE since_launch GROUP BY city ORDER BY rank;
