-- 03_segments.sql: the pre-registered segments, in long format
-- (one row per segment x value x variant) so the stats code can loop over them.

CREATE OR REPLACE TABLE segment_summary AS
WITH long AS (
    SELECT 'user_type' AS segment,
           CASE WHEN is_new_user THEN 'new' ELSE 'returning' END AS segment_value,
           *
    FROM user_metrics
    UNION ALL
    SELECT 'platform', platform, * FROM user_metrics
    UNION ALL
    SELECT 'country',  country,  * FROM user_metrics
)
SELECT
    segment,
    segment_value,
    variant,
    count(*)                                AS users,
    count(*) FILTER (WHERE converted)       AS converters,
    avg(converted::INT)                     AS conversion_rate,
    count(*) FILTER (WHERE used_pay_in_3)   AS pay_in_3_users,
    count(*) FILTER (WHERE missed_repayment) AS late_users,
    avg(missed_repayment::INT)              AS late_repayment_rate
FROM long
GROUP BY ALL
ORDER BY segment, segment_value, variant;
