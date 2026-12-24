-- Average order value (GMV) of night and of day orders since launch.
SELECT period, COUNT(*) AS orders, ROUND(AVG(gmv), 2) AS aov
FROM delivered_launch
GROUP BY period
ORDER BY period DESC;
