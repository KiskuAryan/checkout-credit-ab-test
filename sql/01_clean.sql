-- 01_clean.sql: turn raw logs into one clean row per analysable user.
--
-- Inputs (views over data/*.parquet): raw_users, raw_assignments, raw_events, raw_orders, raw_repayments
-- Variables (set by src/warehouse.py from config/experiment.yaml):
--   test_start, test_end (exclusive), snapshot, test_account_pattern,
--   excluded_dates (DATE[]), excluded_app_versions (VARCHAR[])

-- 1. Events: drop double-logged rows (same event_id), keep the earliest copy.
CREATE OR REPLACE TABLE events AS
SELECT *
FROM raw_events
QUALIFY row_number() OVER (PARTITION BY event_id ORDER BY event_time) = 1;

-- 2. Internal QA accounts: never part of the analysis.
CREATE OR REPLACE TABLE test_accounts AS
SELECT user_id
FROM raw_users
WHERE email_domain LIKE getvariable('test_account_pattern');

-- 3. Exposures: assigned users who actually saw checkout during the test.
--    This is the denominator of the primary metric, so it is defined by checkout views,
--    NOT by the assignment log.
CREATE OR REPLACE TABLE exposures AS
SELECT
    a.user_id,
    a.variant,
    a.assigned_at,
    CAST(a.assigned_at AS DATE) AS assigned_date,
    min(e.event_time)           AS first_view_at
FROM raw_assignments AS a
JOIN events AS e
  ON e.user_id = a.user_id
 AND e.event_type = 'checkout_view'
 AND e.event_time >= getvariable('test_start')
 AND e.event_time <  getvariable('test_end')
WHERE a.user_id NOT IN (SELECT user_id FROM test_accounts)
GROUP BY ALL;

-- 4. Analysis population: exposures minus any pre-registered / amended exclusions,
--    with the user attributes needed for segments.
CREATE OR REPLACE TABLE analysis_users AS
SELECT
    x.*,
    u.is_new_user,
    u.platform,
    u.country,
    u.app_version,
    u.pre_period_spend
FROM exposures AS x
JOIN raw_users AS u USING (user_id)
WHERE NOT list_contains(getvariable('excluded_dates'), x.assigned_date)
  AND NOT list_contains(getvariable('excluded_app_versions'), u.app_version);

-- 5. Data-quality log: what was removed and why.
CREATE OR REPLACE TABLE dq_summary AS
SELECT 'duplicate_events_removed' AS check_name,
       (SELECT count(*) FROM raw_events) - (SELECT count(*) FROM events) AS n
UNION ALL
SELECT 'test_accounts_removed', (SELECT count(*) FROM test_accounts)
UNION ALL
SELECT 'assigned_but_no_checkout_view',
       (SELECT count(*) FROM raw_assignments
         WHERE user_id NOT IN (SELECT user_id FROM exposures)
           AND user_id NOT IN (SELECT user_id FROM test_accounts))
UNION ALL
SELECT 'users_removed_by_exclusions',
       (SELECT count(*) FROM exposures) - (SELECT count(*) FROM analysis_users)
UNION ALL
SELECT 'orders_after_test_window',
       (SELECT count(*) FROM raw_orders WHERE order_time >= getvariable('test_end'));
