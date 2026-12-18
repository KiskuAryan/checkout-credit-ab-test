"""Proves the synthetic data contains exactly the story we planted.

Each "recovery" test measures an effect from the generated tables the way an analyst would,
then checks it is within 4 standard errors of the value in config/ground_truth.yaml.
"""
import math

import numpy as np
import pandas as pd
import pytest
from scipy.stats import chisquare
from statsmodels.stats.proportion import proportion_confint

from src.generate_data import load_configs, simulate

TOL_SE = 4  # a correct generator fails a 4-SE check about 1 time in 16,000


@pytest.fixture(scope="module")
def cfg():
    return load_configs()


@pytest.fixture(scope="module")
def tables(cfg):
    exp, truth = cfg
    return simulate(exp, truth)


@pytest.fixture(scope="module")
def clean_users(tables, cfg):
    """User-level frame with the planted problems removed (bug window, test accounts)."""
    exp, truth = cfg
    start = pd.Timestamp(exp["experiment"]["start_date"])
    u = tables["users"].merge(tables["assignments"], on="user_id")
    day = (u["assigned_at"] - start).dt.days
    u = u[~day.isin(truth["data_bug"]["days_from_start"])]
    u = u[u["email_domain"] != "qa.kopipay.test"]
    end = start + pd.Timedelta(days=exp["experiment"]["duration_days"])
    o = tables["orders"]
    buyers = o.loc[o["order_time"] < end, "user_id"].unique()
    u = u.assign(converted=u["user_id"].isin(buyers))
    return u


def assert_close(observed, expected, se, label):
    assert abs(observed - expected) <= TOL_SE * se, (
        f"{label}: observed {observed:.4f}, expected {expected:.4f} (±{TOL_SE}×SE={TOL_SE*se:.4f})"
    )


def prop_se(p, n):
    return math.sqrt(p * (1 - p) / n)


# ---------- Shape and schema ----------

def test_all_tables_present_with_expected_columns(tables):
    expected = {
        "users": {"user_id", "signup_date", "country", "platform", "app_version",
                  "email_domain", "is_new_user", "pre_period_spend"},
        "assignments": {"user_id", "experiment_id", "variant", "assigned_at"},
        "checkout_events": {"event_id", "user_id", "event_time", "event_type", "order_id",
                            "platform", "app_version"},
        "orders": {"order_id", "user_id", "order_time", "amount", "currency",
                   "payment_method", "refunded"},
        "repayments": {"order_id", "instalment_no", "amount_due", "due_date", "paid_at"},
    }
    for name, cols in expected.items():
        assert set(tables[name].columns) == cols, name


def test_user_count_near_target(tables, cfg):
    target = cfg[1]["n_users_target"]
    assert abs(len(tables["users"]) - target) / target < 0.03


def test_keys_are_unique_and_consistent(tables):
    assert tables["users"]["user_id"].is_unique
    assert tables["assignments"]["user_id"].is_unique
    assert tables["orders"]["order_id"].is_unique
    assert set(tables["orders"]["user_id"]) <= set(tables["users"]["user_id"])
    assert set(tables["repayments"]["order_id"]) <= set(tables["orders"]["order_id"])


def test_same_seed_gives_identical_data(cfg):
    exp, truth = cfg
    a, b = simulate(exp, truth), simulate(exp, truth)
    for name in a:
        pd.testing.assert_frame_equal(a[name], b[name])


# ---------- Planted problems are present ----------

def test_assignment_table_passes_srm(tables, cfg):
    counts = tables["assignments"]["variant"].value_counts()
    assert chisquare(counts.values).pvalue > cfg[0]["checks"]["srm_p_threshold"]


def test_logging_bug_causes_srm_among_checkout_viewers(tables, cfg):
    viewers = tables["checkout_events"].query("event_type == 'checkout_view'")["user_id"].unique()
    counts = tables["assignments"].query("user_id in @viewers")["variant"].value_counts()
    assert counts["treatment"] < counts["control"]
    assert chisquare(counts.values).pvalue < cfg[0]["checks"]["srm_p_threshold"]


def test_bug_only_hits_treatment_on_buggy_build(tables, cfg):
    bug = cfg[1]["data_bug"]
    ev = tables["checkout_events"].merge(tables["assignments"][["user_id", "variant"]], on="user_id")
    views = ev[ev["event_type"] == "checkout_view"]
    on_build = views["app_version"] == bug["app_version"]
    assert (views.loc[on_build, "variant"] == "control").all()
    assert on_build.sum() > 0


def test_bug_users_still_have_purchase_events(tables, cfg):
    """A clue for the analyst: purchases with no checkout view before them."""
    ev = tables["checkout_events"]
    viewers = set(ev.loc[ev["event_type"] == "checkout_view", "user_id"])
    buyers = set(ev.loc[ev["event_type"] == "purchase", "user_id"])
    assert len(buyers - viewers) > 20


def test_duplicate_events_about_one_percent(tables, cfg):
    ev = tables["checkout_events"]
    rate = ev["event_id"].duplicated().sum() / ev["event_id"].nunique()
    assert rate == pytest.approx(cfg[1]["noise"]["duplicate_event_rate"], abs=0.002)


def test_test_accounts_present(tables, cfg):
    n = (tables["users"]["email_domain"] == "qa.kopipay.test").sum()
    assert n == cfg[1]["noise"]["test_accounts"]


def test_some_orders_fall_after_test_window(tables, cfg):
    exp = cfg[0]["experiment"]
    end = pd.Timestamp(exp["start_date"]) + pd.Timedelta(days=exp["duration_days"])
    assert (tables["orders"]["order_time"] >= end).sum() > 50


# ---------- Planted effects are recoverable ----------

@pytest.mark.parametrize("segment,is_new", [("new_user", True), ("returning_user", False)])
def test_conversion_by_segment_and_arm(clean_users, cfg, segment, is_new):
    conv = cfg[1]["conversion"]
    seg = clean_users[clean_users["is_new_user"] == is_new]
    for variant in ["control", "treatment"]:
        g = seg[seg["variant"] == variant]
        expected = conv["control"][segment]
        if variant == "treatment":
            expected *= 1 + conv["treatment_relative_lift"][segment]
        assert_close(g["converted"].mean(), expected, prop_se(expected, len(g)),
                     f"{segment}/{variant} conversion")


def test_no_planted_effect_by_platform_or_country(clean_users):
    """Platform and country have no planted effect: lifts should be similar across them."""
    lifts = []
    for col in ["platform", "country"]:
        for _, g in clean_users.groupby(col):
            r = g.groupby("variant")["converted"].mean()
            lifts.append(r["treatment"] / r["control"] - 1)
    assert all(0 < x < 0.35 for x in lifts), lifts


def test_pay_in_3_only_in_treatment_with_planted_uptake(tables, cfg):
    o = tables["orders"].merge(tables["assignments"], on="user_id").merge(
        tables["users"][["user_id", "is_new_user", "email_domain"]], on="user_id")
    o = o[o["email_domain"] != "qa.kopipay.test"]
    assert not ((o["variant"] == "control") & (o["payment_method"] == "pay_in_3")).any()

    pi3 = cfg[1]["pay_in_3"]["uptake_among_treatment_purchasers"]
    t = o[o["variant"] == "treatment"].groupby("user_id").agg(
        is_new=("is_new_user", "first"),
        used=("payment_method", lambda s: (s == "pay_in_3").any()))
    for seg, is_new in [("new_user", True), ("returning_user", False)]:
        g = t[t["is_new"] == is_new]
        assert_close(g["used"].mean(), pi3[seg], prop_se(pi3[seg], len(g)), f"{seg} uptake")


def test_late_repayment_rates(tables, cfg):
    """Uses the pre-registered definition: due within 30 days of first Pay in 3 order, unpaid."""
    exp = cfg[0]["experiment"]
    snapshot = pd.Timestamp(exp["start_date"]) + pd.Timedelta(
        days=exp["duration_days"] + cfg[1]["repayment"]["observation_days_after_test"])
    r = tables["repayments"].merge(tables["orders"][["order_id", "user_id", "order_time"]],
                                   on="order_id")
    r = r.merge(tables["users"][["user_id", "is_new_user"]], on="user_id")
    first = r.groupby("user_id")["order_time"].transform("min").dt.normalize()
    in_window = (r["due_date"] <= first + pd.Timedelta(days=30)) & (r["due_date"] < snapshot)
    r = r.assign(missed=in_window & r["paid_at"].isna())
    per_user = r.groupby("user_id").agg(is_new=("is_new_user", "first"), missed=("missed", "any"))
    late = cfg[1]["pay_in_3"]["late_repayment_rate"]
    for seg, is_new in [("new_user", True), ("returning_user", False)]:
        g = per_user[per_user["is_new"] == is_new]
        assert_close(g["missed"].mean(), late[seg], prop_se(late[seg], len(g)), f"{seg} late")
    # Story check with the pre-registered rule (one-sided 95% Wilson upper bound vs 5% ceiling):
    # guardrail must FAIL overall and PASS for returning users.
    ceiling = 0.05

    def upper(g):
        return proportion_confint(g["missed"].sum(), len(g), alpha=0.10, method="wilson")[1]

    assert upper(per_user) > ceiling
    assert upper(per_user[~per_user["is_new"]]) < ceiling


def test_unpaid_but_not_yet_due_instalments_exist(tables, cfg):
    """Planted trap: naive 'paid_at IS NULL' counts instalments that weren't due yet."""
    exp = cfg[0]["experiment"]
    snapshot = pd.Timestamp(exp["start_date"]) + pd.Timedelta(
        days=exp["duration_days"] + cfg[1]["repayment"]["observation_days_after_test"])
    r = tables["repayments"]
    assert ((r["paid_at"].isna()) & (r["due_date"] >= snapshot)).sum() > 10


def test_order_value_lift(tables, cfg):
    ov = cfg[1]["order_value"]
    o = tables["orders"].merge(tables["assignments"], on="user_id")
    means = o.groupby("variant")["amount"].mean()
    ses = o.groupby("variant")["amount"].sem()
    assert_close(means["control"], ov["control_mean"], ses["control"], "control AOV")
    assert_close(means["treatment"], ov["control_mean"] * (1 + ov["treatment_relative_lift"]),
                 ses["treatment"], "treatment AOV")


def test_refund_rate(tables, cfg):
    rate = tables["orders"]["refunded"].mean()
    exp = cfg[1]["refund_rate"]
    assert_close(rate, exp, prop_se(exp, len(tables["orders"])), "refund rate")


def test_repayment_schedule_is_three_instalments(tables):
    r = tables["repayments"]
    per_order = r.groupby("order_id")["instalment_no"].apply(lambda s: sorted(s))
    assert per_order.apply(lambda x: x == [1, 2, 3]).all()
    assert r.loc[r["instalment_no"] == 1, "paid_at"].notna().all()  # first paid at checkout
    assert (r["amount_due"] > 0).all()
