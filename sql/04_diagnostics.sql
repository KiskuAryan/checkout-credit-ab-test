-- 04_diagnostics.sql: tables for checking that the split between groups is healthy.
-- Built from `exposures` (BEFORE date exclusions) so problems stay visible.

-- Split at each stage of the funnel. A healthy test is ~50/50 at every stage.
CREATE OR REPLACE TABLE split_by_stage AS
SELECT 1 AS step, 'assigned' AS stage,
       count(*) FILTER (WHERE variant = 'control')   AS control,
       count(*) FILTER (WHERE variant = 'treatment') AS treatment
FROM raw_assignments
WHERE user_id NOT IN (SELECT user_id FROM test_accounts)
UNION ALL
SELECT 2, 'viewed_checkout',
       count(*) FILTER (WHERE variant = 'control'),
       count(*) FILTER (WHERE variant = 'treatment')
FROM exposures
UNION ALL
SELECT 3, 'analysed',
       count(*) FILTER (WHERE variant = 'control'),
       count(*) FILTER (WHERE variant = 'treatment')
FROM analysis_users
ORDER BY step;

-- Daily split: where in time does it break?
CREATE OR REPLACE TABLE split_by_day AS
SELECT
    assigned_date,
    count(*) FILTER (WHERE variant = 'control')   AS control,
    count(*) FILTER (WHERE variant = 'treatment') AS treatment,
    avg((variant = 'treatment')::INT)             AS treatment_share
FROM exposures
GROUP BY assigned_date
ORDER BY assigned_date;

-- Split by platform and app version: assigned vs. reached the analysis.
CREATE OR REPLACE TABLE split_by_app_version AS
SELECT
    u.platform,
    u.app_version,
    count(*) FILTER (WHERE a.variant = 'control')                          AS assigned_control,
    count(*) FILTER (WHERE a.variant = 'treatment')                        AS assigned_treatment,
    count(x.user_id) FILTER (WHERE a.variant = 'control')                  AS exposed_control,
    count(x.user_id) FILTER (WHERE a.variant = 'treatment')                AS exposed_treatment
FROM raw_assignments AS a
JOIN raw_users AS u USING (user_id)
LEFT JOIN exposures AS x USING (user_id)
WHERE a.user_id NOT IN (SELECT user_id FROM test_accounts)
GROUP BY ALL
ORDER BY platform, app_version;

-- Users who purchased but never logged a checkout view: should be ~0 in healthy logging.
CREATE OR REPLACE TABLE purchases_without_view AS
SELECT
    a.variant,
    u.platform,
    u.app_version,
    count(DISTINCT e.user_id) AS users
FROM events AS e
JOIN raw_assignments AS a USING (user_id)
JOIN raw_users       AS u USING (user_id)
WHERE e.event_type = 'purchase'
  AND e.user_id NOT IN (SELECT user_id FROM events WHERE event_type = 'checkout_view')
  AND e.user_id NOT IN (SELECT user_id FROM test_accounts)
GROUP BY ALL
ORDER BY users DESC;
