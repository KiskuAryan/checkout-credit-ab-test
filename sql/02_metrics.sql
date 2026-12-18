-- 02_metrics.sql: one row per analysis user, then one row per variant.
-- Unit of analysis = user (the unit of randomisation). Never count events as users.

-- Orders that count: placed after the user's first checkout view and before the test ended.
CREATE OR REPLACE TABLE orders_in_window AS
SELECT o.*
FROM raw_orders AS o
JOIN analysis_users AS u USING (user_id)
WHERE o.order_time >= u.first_view_at
  AND o.order_time <  getvariable('test_end');

-- Late repayment, per pre-registration:
--   a Pay in 3 user is "late" if any instalment due within 30 days of their FIRST Pay in 3 order
--   (and due before the data snapshot) is still unpaid at the snapshot.
--   Instalments not yet due are NOT missed.
CREATE OR REPLACE TABLE pay_in_3_users AS
WITH first_pi3 AS (
    SELECT user_id, min(order_time) AS first_pi3_at
    FROM orders_in_window
    WHERE payment_method = 'pay_in_3'
    GROUP BY user_id
)
SELECT
    f.user_id,
    f.first_pi3_at,
    coalesce(bool_or(
        r.due_date <= CAST(f.first_pi3_at AS DATE) + INTERVAL 30 DAY
        AND r.due_date < getvariable('snapshot')   -- safety net: implied by the 30-day rule while
                                                   -- snapshot >= test end + 30 days
        AND r.paid_at IS NULL
    ), FALSE) AS missed_repayment
FROM first_pi3 AS f
JOIN raw_orders     AS o ON o.user_id = f.user_id AND o.payment_method = 'pay_in_3'
JOIN raw_repayments AS r ON r.order_id = o.order_id
GROUP BY f.user_id, f.first_pi3_at;

CREATE OR REPLACE TABLE user_metrics AS
WITH o AS (
    SELECT
        user_id,
        count(*)                AS n_orders,
        avg(amount)             AS avg_order_value,
        sum(amount)             AS revenue,
        sum(refunded::INT)      AS n_refunded
    FROM orders_in_window
    GROUP BY user_id
)
SELECT
    u.user_id,
    u.variant,
    u.assigned_date,
    u.is_new_user,
    u.platform,
    u.country,
    u.app_version,
    u.pre_period_spend,
    o.user_id IS NOT NULL            AS converted,
    coalesce(o.n_orders, 0)          AS n_orders,
    o.avg_order_value,                               -- NULL for non-buyers
    coalesce(o.revenue, 0)           AS revenue,
    coalesce(o.n_refunded, 0)        AS n_refunded,
    p.user_id IS NOT NULL            AS used_pay_in_3,
    p.missed_repayment                               -- NULL for non-Pay-in-3 users
FROM analysis_users AS u
LEFT JOIN o              USING (user_id)
LEFT JOIN pay_in_3_users AS p USING (user_id);

CREATE OR REPLACE TABLE variant_summary AS
SELECT
    variant,
    count(*)                                        AS users,
    count(*) FILTER (WHERE converted)               AS converters,
    avg(converted::INT)                             AS conversion_rate,
    avg(avg_order_value)                            AS avg_order_value,      -- per purchaser
    stddev_samp(avg_order_value)                    AS avg_order_value_sd,
    count(*) FILTER (WHERE used_pay_in_3)           AS pay_in_3_users,
    count(*) FILTER (WHERE used_pay_in_3)
        / nullif(count(*) FILTER (WHERE converted), 0)::DOUBLE AS pay_in_3_uptake,
    count(*) FILTER (WHERE missed_repayment)        AS late_users,
    avg(missed_repayment::INT)                      AS late_repayment_rate,  -- among Pay in 3 users
    sum(n_orders)::BIGINT                           AS orders,
    sum(n_refunded)::BIGINT                         AS refunded_orders,
    sum(n_refunded) / nullif(sum(n_orders), 0)::DOUBLE AS refund_rate,
    avg(pre_period_spend)                           AS avg_pre_period_spend,
    avg(is_new_user::INT)                           AS new_user_share
FROM user_metrics
GROUP BY variant
ORDER BY variant;
