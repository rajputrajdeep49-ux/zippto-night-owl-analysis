-- Experiment: night orders per assigned user (free-delivery vs control) since launch, and % lift.
WITH a AS (
    SELECT grp, COUNT(*) AS users, SUM(night_orders) AS night_orders,
           AVG(night_orders) AS per_user
    FROM exp_user_metrics GROUP BY grp
)
SELECT t.users AS free_delivery_users, c.users AS control_users,
       ROUND(t.per_user, 4) AS free_delivery_per_user,
       ROUND(c.per_user, 4) AS control_per_user,
       ROUND(100.0 * (t.per_user / c.per_user - 1), 2) AS lift_pct
FROM a t, a c WHERE t.grp = 'free_delivery' AND c.grp = 'control';
