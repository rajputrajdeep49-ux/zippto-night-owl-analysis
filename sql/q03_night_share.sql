-- Share of orders since launch that are night orders (%).
SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE period = 'night') / COUNT(*), 2) AS night_share_pct,
       COUNT(*) FILTER (WHERE period = 'night') AS night_orders,
       COUNT(*) AS total_orders
FROM delivered_launch;
