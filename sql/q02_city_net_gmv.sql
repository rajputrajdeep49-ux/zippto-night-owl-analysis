-- Net GMV (GMV minus refunds) by city since launch, ranked.
SELECT city,
       ROUND(SUM(gmv - refund_amount), 2) AS net_gmv,
       ROUND(SUM(gmv), 2)                 AS gmv,
       ROUND(SUM(refund_amount), 2)       AS refunds,
       RANK() OVER (ORDER BY SUM(gmv - refund_amount) DESC) AS rnk
FROM delivered_launch
GROUP BY city
ORDER BY net_gmv DESC;
