"""Synthetic experiment data with planted effects.

Reads config/experiment.yaml (dates, markets) and config/ground_truth.yaml (the answer key).
Writes data/{users,assignments,checkout_events,orders,repayments}.parquet.

Run:  python -m src.generate_data

What the data looks like to an analyst:
- One row per user who reached checkout during the 28-day test, randomised 50/50 at first checkout view.
- Event log with realistic problems: ~1% double-logged events, internal test accounts,
  purchases after the test window, and a 2-day logging bug on one Android app version.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DAY = pd.Timedelta(days=1)


def load_configs() -> tuple[dict, dict]:
    exp = yaml.safe_load((ROOT / "config" / "experiment.yaml").read_text())
    truth = yaml.safe_load((ROOT / "config" / "ground_truth.yaml").read_text())
    return exp, truth


def _choice(rng, shares: dict, n: int) -> np.ndarray:
    keys = list(shares)
    return rng.choice(keys, size=n, p=[shares[k] for k in keys])


def _lognormal(rng, mean: np.ndarray | float, sigma: float, n: int) -> np.ndarray:
    """Lognormal draws whose expected value equals `mean`."""
    mu = np.log(mean) - sigma**2 / 2
    return rng.lognormal(mu, sigma, n)


def make_users(rng, exp, truth) -> pd.DataFrame:
    start = pd.Timestamp(exp["experiment"]["start_date"])
    days = exp["experiment"]["duration_days"]
    seg = truth["segments"]

    # Daily arrivals: weekends ~12% busier than weekdays, mean = target / days
    base = truth["n_users_target"] / days
    weekday = np.array([(start + d * DAY).day_of_week for d in range(days)])
    factor = np.where(weekday >= 5, 1.125, 0.95)
    counts = rng.poisson(base * factor)
    day_idx = np.repeat(np.arange(days), counts)
    n = len(day_idx)

    # First checkout view between 07:00 and 24:00
    secs = rng.uniform(7 * 3600, 24 * 3600, n)
    first_view = start + pd.to_timedelta(day_idx, unit="D") + pd.to_timedelta(secs, unit="s")

    is_new = rng.random(n) < seg["new_user_share"]
    platform = _choice(rng, seg["platform_share"], n)
    country = _choice(rng, {k: v for k, v in seg["country_share"].items()}, n)

    signup_days_before = np.where(
        is_new, rng.integers(0, 31, n), rng.integers(31, 900, n)
    )
    signup_date = (first_view.normalize() - pd.to_timedelta(signup_days_before, unit="D"))

    # Spend in the 8 weeks before the test (0 for new users; they mostly didn't exist yet)
    pre_spend = np.where(is_new, 0.0, np.round(_lognormal(rng, 250.0, 0.9, n), 2))

    # App version is fixed per user at first checkout view
    bug = truth["data_bug"]
    app_version = np.where(rng.random(n) < 0.6, "4.11.2", "4.11.0")
    android = platform == "android"
    on_bug_days = np.isin(day_idx, bug["days_from_start"])
    got_bug_build = android & on_bug_days & (rng.random(n) < bug["share_of_android_on_bug_days"])
    app_version = np.where(got_bug_build, bug["app_version"], app_version)
    after_bug = android & (day_idx > max(bug["days_from_start"])) & (rng.random(n) < 0.7)
    app_version = np.where(after_bug, "4.12.1", app_version)

    email_domain = _choice(
        rng, {"gmail.com": 0.55, "yahoo.com": 0.20, "outlook.com": 0.15, "icloud.com": 0.10}, n
    ).astype(object)  # fixed-width numpy strings would truncate below
    test_idx = rng.choice(n, size=truth["noise"]["test_accounts"], replace=False)
    email_domain[test_idx] = "qa.kopipay.test"

    return pd.DataFrame(
        {
            "user_id": [f"U{i:06d}" for i in range(1, n + 1)],
            "signup_date": signup_date,
            "country": country,
            "platform": platform,
            "app_version": app_version,
            "email_domain": email_domain,
            "is_new_user": is_new,
            "pre_period_spend": pre_spend,
            "_first_view": first_view,
            "_day": day_idx,
        }
    )


def simulate(exp: dict, truth: dict) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(truth["seed"])
    start = pd.Timestamp(exp["experiment"]["start_date"])
    days = exp["experiment"]["duration_days"]
    snapshot = start + (days + truth["repayment"]["observation_days_after_test"]) * DAY

    users = make_users(rng, exp, truth)
    n = len(users)
    is_new = users["is_new_user"].to_numpy()
    is_test = (users["email_domain"] == "qa.kopipay.test").to_numpy()

    # ---- Assignment (logged server-side, so the logging bug does NOT affect this table)
    treat = rng.random(n) < exp["experiment"]["allocation"][1]
    variant = np.where(treat, "treatment", "control")
    assignments = pd.DataFrame(
        {
            "user_id": users["user_id"],
            "experiment_id": exp["experiment"]["id"],
            "variant": variant,
            "assigned_at": users["_first_view"],
        }
    )

    # ---- Conversion (user level)
    conv = truth["conversion"]
    p = np.where(is_new, conv["control"]["new_user"], conv["control"]["returning_user"])
    lift = np.where(
        is_new,
        conv["treatment_relative_lift"]["new_user"],
        conv["treatment_relative_lift"]["returning_user"],
    )
    p = np.where(treat, p * (1 + lift), p)
    converted = (rng.random(n) < p) | is_test  # QA accounts always "buy"

    # ---- Checkout views: first view at assignment, plus 0-3 extra views within 3 days
    extra = rng.poisson(0.5, n)
    view_user = np.concatenate([np.arange(n), np.repeat(np.arange(n), extra)])
    view_time = np.concatenate(
        [
            users["_first_view"].to_numpy(),
            users["_first_view"].to_numpy()[np.repeat(np.arange(n), extra)]
            + pd.to_timedelta(rng.uniform(0.01, 3, extra.sum()), unit="D").to_numpy(),
        ]
    )

    # ---- Orders: first purchase shortly after first view; some second orders later
    buyers = np.flatnonzero(converted)
    first_time = users["_first_view"].to_numpy()[buyers] + pd.to_timedelta(
        rng.exponential(20, len(buyers)) + 1, unit="m"
    ).to_numpy()
    second = buyers[rng.random(len(buyers)) < truth["second_order_prob"]]
    second_time = users["_first_view"].to_numpy()[second] + pd.to_timedelta(
        rng.uniform(1, 20, len(second)), unit="D"
    ).to_numpy()
    test_second = np.flatnonzero(is_test)  # QA accounts place extra orders
    test_time = users["_first_view"].to_numpy()[test_second] + pd.to_timedelta(
        rng.uniform(0.1, 2, len(test_second)), unit="D"
    ).to_numpy()

    order_user = np.concatenate([buyers, second, test_second])
    order_time = np.concatenate([first_time, second_time, test_time])
    keep = order_time < snapshot.to_datetime64()
    order_user, order_time = order_user[keep], order_time[keep]
    m = len(order_user)

    # Payment method is a per-user habit: Pay in 3 users use it for all their orders
    pi3 = truth["pay_in_3"]
    uptake = np.where(is_new, pi3["uptake_among_treatment_purchasers"]["new_user"],
                      pi3["uptake_among_treatment_purchasers"]["returning_user"])
    uses_pi3 = treat & (rng.random(n) < uptake)
    other_method = rng.choice(["card", "wallet_balance", "online_banking"], n, p=[0.5, 0.35, 0.15])
    method = np.where(uses_pi3, "pay_in_3", other_method)[order_user]

    ov = truth["order_value"]
    mean_amt = np.where(treat[order_user], ov["control_mean"] * (1 + ov["treatment_relative_lift"]),
                        ov["control_mean"])
    amount = np.round(_lognormal(rng, mean_amt, ov["sigma"], m), 2)
    refunded = rng.random(m) < truth["refund_rate"]

    order_sort = np.argsort(order_time, kind="stable")
    order_user, order_time = order_user[order_sort], order_time[order_sort]
    method, amount, refunded = method[order_sort], amount[order_sort], refunded[order_sort]
    order_id = np.array([f"O{i:07d}" for i in range(1, m + 1)])

    orders = pd.DataFrame(
        {
            "order_id": order_id,
            "user_id": users["user_id"].to_numpy()[order_user],
            "order_time": order_time,
            "amount": amount,
            "currency": exp["product"]["currency"],
            "payment_method": method,
            "refunded": refunded,
        }
    )

    # ---- Repayments for Pay in 3 orders
    late_rate = np.where(is_new, pi3["late_repayment_rate"]["new_user"],
                         pi3["late_repayment_rate"]["returning_user"])
    is_late_user = uses_pi3 & (rng.random(n) < late_rate)
    due_days = truth["repayment"]["instalment_due_days"]

    pi3_orders = np.flatnonzero(method == "pay_in_3")
    first_pi3_of_user = ~pd.Series(order_user[pi3_orders]).duplicated().to_numpy()
    rows = []
    for k, oi in enumerate(pi3_orders):
        u = order_user[oi]
        # A late user misses instalment 2 or 3 on their first Pay in 3 order
        missed_no = rng.choice([2, 3]) if (is_late_user[u] and first_pi3_of_user[k]) else None
        for no, dd in enumerate(due_days, start=1):
            due = pd.Timestamp(order_time[oi]).normalize() + dd * DAY
            if no == 1:
                paid = pd.Timestamp(order_time[oi])
            elif no == missed_no:
                paid = pd.NaT
            else:
                paid = due - int(rng.integers(0, 3)) * DAY + pd.Timedelta(hours=int(rng.integers(8, 22)))
            if paid is not pd.NaT and paid >= snapshot:
                paid = pd.NaT  # not yet paid at snapshot
            rows.append((order_id[oi], no, round(amount[oi] / 3, 2), due, paid))
    repayments = pd.DataFrame(rows, columns=["order_id", "instalment_no", "amount_due",
                                             "due_date", "paid_at"])

    # ---- Event log
    views = pd.DataFrame({"user_id": users["user_id"].to_numpy()[view_user],
                          "event_time": view_time, "event_type": "checkout_view",
                          "order_id": None})
    purchases = pd.DataFrame({"user_id": orders["user_id"], "event_time": orders["order_time"],
                              "event_type": "purchase", "order_id": orders["order_id"]})
    events = pd.concat([views, purchases], ignore_index=True)
    events = events.merge(users[["user_id", "platform", "app_version"]], on="user_id")
    events = events.merge(assignments[["user_id", "variant"]], on="user_id")

    # Planted bug: treatment checkout_view events from the buggy Android build are never logged
    bug = truth["data_bug"]
    dropped = (
        (events["event_type"] == "checkout_view")
        & (events["app_version"] == bug["app_version"])
        & (events["variant"] == bug["affected_variant"])
    )
    events = events.loc[~dropped].drop(columns=["variant"])
    events = events.sort_values("event_time", kind="stable").reset_index(drop=True)
    events.insert(0, "event_id", [f"E{i:08d}" for i in range(1, len(events) + 1)])

    # Planted noise: ~1% of events double-logged with the same event_id
    dup = events.sample(frac=truth["noise"]["duplicate_event_rate"], random_state=truth["seed"])
    events = (pd.concat([events, dup]).sort_values(["event_time", "event_id"], kind="stable")
              .reset_index(drop=True))

    users_out = users.drop(columns=["_first_view", "_day"])
    # Event systems log to the second, not the nanosecond
    assignments["assigned_at"] = assignments["assigned_at"].dt.floor("s")
    events["event_time"] = events["event_time"].dt.floor("s")
    orders["order_time"] = orders["order_time"].dt.floor("s")
    repayments["paid_at"] = repayments["paid_at"].dt.floor("s")
    return {"users": users_out, "assignments": assignments, "checkout_events": events,
            "orders": orders, "repayments": repayments}


def write_tables(tables: dict[str, pd.DataFrame], out_dir: Path = DATA) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_parquet(out_dir / f"{name}.parquet", index=False)


def main() -> dict[str, pd.DataFrame]:
    exp, truth = load_configs()
    tables = simulate(exp, truth)
    write_tables(tables)
    for name, df in tables.items():
        print(f"{name:16s} {len(df):>8,} rows")
    return tables


if __name__ == "__main__":
    main()
