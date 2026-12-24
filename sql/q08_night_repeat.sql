-- Night repeat rate: of customers with a night order since launch, what % placed 2 or more?
WITH u AS (
    SELECT customer_id, COUNT(*) AS n
    FROM delivered_launch
    WHERE period = 'night' AND customer_id IS NOT NULL
    GROUP BY customer_id
)
SELECT COUNT(*) AS night_customers,
       COUNT(*) FILTER (WHERE n >= 2) AS repeaters,
       ROUND(100.0 * COUNT(*) FILTER (WHERE n >= 2) / COUNT(*), 2) AS repeat_rate_pct
FROM u;
