-- Refund rate (refunded GMV as % of GMV) for night and day orders since launch.
SELECT period, ROUND(SUM(gmv), 2) AS gmv, ROUND(SUM(refund_amount), 2) AS refunded_gmv,
       ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 2) AS refund_rate_pct
FROM delivered_launch
GROUP BY period
ORDER BY period DESC;
