-- On-time % (delivered within the promised minutes) for night and day orders since launch.
SELECT period, COUNT(*) AS orders,
       ROUND(100.0 * AVG(on_time), 2) AS on_time_pct
FROM delivered_launch
GROUP BY period
ORDER BY period DESC;
