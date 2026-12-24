-- Contribution margin per order, night and day, since launch (night store cost incl. empty store-nights).
WITH v AS (
    SELECT period, COUNT(*) AS orders, SUM(variable_cm) AS variable_cm
    FROM delivered_launch GROUP BY period
),
f AS (SELECT 'night' AS period, SUM(cost) AS fixed_cost, COUNT(DISTINCT store_id) AS night_stores,
             COUNT(DISTINCT night_date) AS nights FROM store_nights)
SELECT v.period, v.orders,
       ROUND(v.variable_cm, 2) AS variable_cm,
       coalesce(f.fixed_cost, 0) AS fixed_store_cost,
       ROUND((v.variable_cm - coalesce(f.fixed_cost, 0)) / v.orders, 2) AS cm_per_order
FROM v LEFT JOIN f USING (period)
ORDER BY v.period DESC;
