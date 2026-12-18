"""Every SQL table is re-computed independently in pandas and must match exactly.

This is the check on AI-written SQL: two separate implementations of the same
definition (from the pre-registration) must agree before any number is trusted.
"""
import numpy as np
import pandas as pd
import pytest

from src.generate_data import load_configs, simulate, write_tables
from src.warehouse import build, load_config, window

BUG_DATES = ["2026-01-14", "2026-01-15", "2026-01-16", "2026-01-17"]


@pytest.fixture(scope="module")
def raw(tmp_path_factory):
    exp, truth = load_configs()
    tables = simulate(exp, truth)
    d = tmp_path_factory.mktemp("data")
    write_tables(tables, d)
    return d, tables


@pytest.fixture(scope="module")
def con(raw):
    c = build(raw[0], excluded_dates=[], excluded_app_versions=[])
    yield c
    c.close()


@pytest.fixture(scope="module")
def con_excl(raw):
    c = build(raw[0], excluded_dates=BUG_DATES, excluded_app_versions=[])
    yield c
    c.close()


@pytest.fixture(scope="module")
def pd_users(raw):
    """Independent pandas version of the analysis population and user metrics."""
    _, t = raw
    cfg = load_config()
    start, end, snapshot = window(cfg)

    ev = t["checkout_events"].drop_duplicates("event_id")
    test_ids = set(t["users"].loc[t["users"]["email_domain"].str.endswith(".test"), "user_id"])
    views = ev[(ev["event_type"] == "checkout_view")
               & (ev["event_time"] >= start) & (ev["event_time"] < end)]
    first_view = views.groupby("user_id")["event_time"].min().rename("first_view_at")
    u = (t["assignments"].merge(first_view, left_on="user_id", right_index=True)
         .merge(t["users"], on="user_id"))
    u = u[~u["user_id"].isin(test_ids)].copy()
    u["assigned_date"] = u["assigned_at"].dt.normalize()

    o = t["orders"].merge(u[["user_id", "first_view_at"]], on="user_id")
    o = o[(o["order_time"] >= o["first_view_at"]) & (o["order_time"] < end)]
    per = o.groupby("user_id").agg(n_orders=("order_id", "size"),
                                   avg_order_value=("amount", "mean"),
                                   n_refunded=("refunded", "sum"))
    u = u.merge(per, left_on="user_id", right_index=True, how="left")
    u["converted"] = u["n_orders"].notna()

    first_pi3 = o[o["payment_method"] == "pay_in_3"].groupby("user_id")["order_time"].min()
    r = t["repayments"].merge(t["orders"][["order_id", "user_id", "payment_method"]], on="order_id")
    r = r[r["user_id"].isin(first_pi3.index)]
    r = r.assign(first=r["user_id"].map(first_pi3).dt.normalize())
    r["missed"] = ((r["due_date"] <= r["first"] + pd.Timedelta(days=30))
                   & (r["due_date"] < snapshot) & r["paid_at"].isna())
    missed = r.groupby("user_id")["missed"].any()
    u["used_pay_in_3"] = u["user_id"].isin(first_pi3.index)
    u["missed_repayment"] = u["user_id"].map(missed)
    return u


# ---------- Cleaning ----------

def test_duplicates_removed(con, raw):
    ev = raw[1]["checkout_events"]
    n_sql = con.execute("SELECT count(*) FROM events").fetchone()[0]
    assert n_sql == ev["event_id"].nunique()
    assert con.execute("SELECT count(*) - count(DISTINCT event_id) FROM events").fetchone()[0] == 0


def test_no_test_accounts_in_analysis(con):
    n = con.execute("""SELECT count(*) FROM analysis_users
                   WHERE user_id IN (SELECT user_id FROM test_accounts)""").fetchone()[0]
    assert n == 0
    assert con.execute("SELECT count(*) FROM test_accounts").fetchone()[0] == 25


def test_exposures_match_pandas(con, pd_users):
    sql = con.execute("SELECT variant, count(*) n FROM exposures GROUP BY 1").df().set_index("variant")
    assert sql["n"].to_dict() == pd_users["variant"].value_counts().to_dict()


def test_no_orders_outside_window_or_before_view(con):
    bad = con.execute("""SELECT count(*) FROM orders_in_window o JOIN analysis_users u USING (user_id)
                     WHERE o.order_time < u.first_view_at
                        OR o.order_time >= getvariable('test_end')""").fetchone()[0]
    assert bad == 0


# ---------- User-level metrics ----------

def test_user_metrics_one_row_per_user(con):
    assert con.execute("SELECT count(*) = count(DISTINCT user_id) FROM user_metrics").fetchone()[0]


def test_user_level_values_match_pandas(con, pd_users):
    sql = con.execute("SELECT * FROM user_metrics").df().set_index("user_id").sort_index()
    pdf = pd_users.set_index("user_id").sort_index()
    assert list(sql.index) == list(pdf.index)
    assert (sql["converted"] == pdf["converted"]).all()
    assert (sql["used_pay_in_3"] == pdf["used_pay_in_3"]).all()
    np.testing.assert_allclose(sql["avg_order_value"], pdf["avg_order_value"], equal_nan=True)
    both = pdf["missed_repayment"].notna()
    assert (sql["missed_repayment"].notna() == both).all()
    assert (sql.loc[both, "missed_repayment"].astype(bool)
            == pdf.loc[both, "missed_repayment"].astype(bool)).all()


# ---------- Variant summary ----------

def test_variant_summary_matches_pandas(con, pd_users):
    sql = con.execute("SELECT * FROM variant_summary").df().set_index("variant")
    g = pd_users.groupby("variant")
    exp = pd.DataFrame({
        "users": g.size(),
        "converters": g["converted"].sum(),
        "conversion_rate": g["converted"].mean(),
        "avg_order_value": g["avg_order_value"].mean(),
        "pay_in_3_users": g["used_pay_in_3"].sum(),
        "late_repayment_rate": g["missed_repayment"].apply(lambda s: s.dropna().astype(float).mean()),
        "refunded_orders": g["n_refunded"].sum(),
        "orders": g["n_orders"].sum(),
    })
    for col in exp.columns:
        np.testing.assert_allclose(sql[col].astype(float), exp[col].astype(float),
                                   rtol=1e-12, equal_nan=True, err_msg=col)
    uptake = exp["pay_in_3_users"] / exp["converters"]
    np.testing.assert_allclose(sql["pay_in_3_uptake"], uptake, rtol=1e-12)


def test_conversion_denominator_is_users_not_events(con):
    """Classic AI mistake guard: conversion must use distinct users."""
    s = con.execute("SELECT sum(users) AS u, sum(converters) AS c FROM variant_summary").fetchone()
    n_users = con.execute("SELECT count(*) FROM analysis_users").fetchone()[0]
    n_view_events = con.execute("SELECT count(*) FROM events WHERE event_type='checkout_view'").fetchone()[0]
    assert s[0] == n_users < n_view_events


def test_control_never_uses_pay_in_3(con):
    row = con.execute("SELECT pay_in_3_users, late_users FROM variant_summary WHERE variant='control'")
    assert row.fetchone() == (0, 0)


# ---------- Segments ----------

def test_segments_sum_to_total(con):
    totals = con.execute("""SELECT segment, variant, sum(users) AS n FROM segment_summary
                        GROUP BY ALL""").df()
    overall = con.execute("SELECT variant, users FROM variant_summary").df().set_index("variant")["users"]
    for _, row in totals.iterrows():
        assert row["n"] == overall[row["variant"]], row["segment"]


def test_segment_values_match_pandas(con, pd_users):
    sql = con.execute("""SELECT * FROM segment_summary WHERE segment = 'user_type'""").df()
    pdf = pd_users.assign(segment_value=np.where(pd_users["is_new_user"], "new", "returning"))
    g = pdf.groupby(["segment_value", "variant"])
    exp = pd.DataFrame({"users": g.size(), "conversion_rate": g["converted"].mean(),
                        "late_users": g["missed_repayment"].apply(lambda s: s.fillna(False).astype(bool).sum())})
    sql = sql.set_index(["segment_value", "variant"]).loc[exp.index]
    assert (sql["users"] == exp["users"]).all()
    np.testing.assert_allclose(sql["conversion_rate"], exp["conversion_rate"], rtol=1e-12)
    assert (sql["late_users"] == exp["late_users"]).all()


# ---------- Diagnostics ----------

def test_split_by_stage_shows_drop_only_in_treatment(con):
    s = con.execute("SELECT * FROM split_by_stage ORDER BY step").df().set_index("stage")
    assert s.loc["viewed_checkout", "treatment"] < s.loc["assigned", "treatment"]
    lost_c = s.loc["assigned", "control"] - s.loc["viewed_checkout", "control"]
    lost_t = s.loc["assigned", "treatment"] - s.loc["viewed_checkout", "treatment"]
    assert lost_t > 10 * max(lost_c, 1)


def test_split_by_day_sums_to_exposures(con):
    a = con.execute("SELECT sum(control + treatment) FROM split_by_day").fetchone()[0]
    b = con.execute("SELECT count(*) FROM exposures").fetchone()[0]
    assert a == b


def test_diagnostics_point_at_buggy_build(con):
    top = con.execute("SELECT * FROM purchases_without_view LIMIT 1").df().iloc[0]
    assert (top["variant"], top["platform"], top["app_version"]) == ("treatment", "android", "4.12.0")


# ---------- Exclusions ----------

def test_exclusion_removes_exactly_those_dates_from_both_arms(con, con_excl):
    removed = con.execute(f"""SELECT count(*) FROM exposures
                          WHERE assigned_date IN ({",".join(f"DATE '{d}'" for d in BUG_DATES)})""").fetchone()[0]
    n_all = con.execute("SELECT count(*) FROM analysis_users").fetchone()[0]
    n_excl = con_excl.execute("SELECT count(*) FROM analysis_users").fetchone()[0]
    assert n_all - n_excl == removed > 0
    dq = con_excl.execute("""SELECT n FROM dq_summary
                         WHERE check_name = 'users_removed_by_exclusions'""").fetchone()[0]
    assert dq == removed
    left = con_excl.execute("SELECT DISTINCT variant FROM analysis_users").df()["variant"]
    assert set(left) == {"control", "treatment"}


def test_diagnostics_unaffected_by_exclusion(con, con_excl):
    """Diagnostics are built before exclusions so the bug stays visible."""
    a = con.execute("SELECT * FROM split_by_day").df()
    b = con_excl.execute("SELECT * FROM split_by_day").df()
    pd.testing.assert_frame_equal(a, b)


def test_app_version_exclusion_removes_both_arms(raw):
    c = build(raw[0], excluded_dates=[], excluded_app_versions=["4.12.0"])
    left = c.execute("SELECT count(*) FROM analysis_users WHERE app_version = '4.12.0'").fetchone()[0]
    removed = c.execute("""SELECT count(*) FROM exposures x JOIN raw_users u USING (user_id)
                           WHERE u.app_version = '4.12.0'""").fetchone()[0]
    dq = c.execute("""SELECT n FROM dq_summary
                      WHERE check_name = 'users_removed_by_exclusions'""").fetchone()[0]
    c.close()
    assert left == 0 and dq == removed > 0
