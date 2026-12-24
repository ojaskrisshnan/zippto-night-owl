-- Q12. Night orders per ASSIGNED user since launch (users with zero night orders stay in the denominator)
WITH u AS (SELECT experiment_group AS grp, count(*) AS users FROM experiment GROUP BY 1),
n AS (SELECT experiment_group AS grp, count(*) AS night_orders
      FROM fact_orders WHERE since_launch AND is_night GROUP BY 1),
r AS (SELECT grp, users, night_orders, night_orders / users::DOUBLE AS per_user FROM u JOIN n USING (grp))
SELECT grp AS experiment_group, users, night_orders, round(per_user, 4) AS night_orders_per_user,
       round(100 * (per_user / (SELECT per_user FROM r WHERE grp = 'control') - 1), 2) AS lift_vs_control_pct
FROM r ORDER BY grp DESC;
