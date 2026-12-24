-- Which city has the most negative contribution margin per night order?
WITH v AS (
    SELECT city, COUNT(*) AS n, SUM(variable_cm) AS vcm
    FROM delivered_launch WHERE period = 'night' GROUP BY city
),
f AS (
    SELECT city, SUM(cost) AS fixed, COUNT(DISTINCT store_id) AS stores
    FROM store_nights GROUP BY city
)
SELECT city, coalesce(v.n, 0) AS night_orders,
       ROUND(coalesce(v.vcm, 0), 2) AS variable_cm,
       coalesce(f.fixed, 0) AS fixed_store_cost, f.stores AS night_stores,
       ROUND((coalesce(v.vcm, 0) - coalesce(f.fixed, 0)) / NULLIF(v.n, 0), 2) AS cm_per_night_order
FROM v FULL OUTER JOIN f USING (city)
ORDER BY cm_per_night_order;
