"""Stakeholder dashboard for EXP-001.

Run:  make app   (or: streamlit run app/dashboard.py)
Needs: reports/results.json (make analyse) and data/experiment.duckdb (make sql).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import report  # noqa: E402
from src.warehouse import load_config  # noqa: E402
from src.whatif import with_risk_limit  # noqa: E402

STAGE_NAMES = {"assigned": "Assigned to a group", "viewed_checkout": "Viewed checkout",
               "analysed": "Analysed (after exclusions)"}
DQ_NAMES = {"duplicate_events_removed": "Duplicate events removed",
            "test_accounts_removed": "Internal test accounts removed",
            "assigned_but_no_checkout_view": "Assigned but no checkout view recorded",
            "users_removed_by_exclusions": "Users removed by exclusions (Android 4.12.0)",
            "orders_after_test_window": "Orders after the test ended (not counted)"}
SEGMENT_NAMES = {"user_type": "User type", "platform": "Platform", "country": "Country"}
DECISION_TEXT = {
    "ship": ("Ship to everyone", "success", "✅"),
    "ship_to_segment": ("Ship to {segments} only", "warning", "⚠️"),
    "dont_ship_rework": ("Don't ship: rework risk controls", "error", "⛔"),
    "dont_ship": ("Don't ship", "error", "⛔"),
}


@st.cache_data
def load_results() -> dict:
    return json.loads((ROOT / "reports" / "results.json").read_text())


@st.cache_data
def load_tables() -> dict[str, pd.DataFrame]:
    con = duckdb.connect(str(ROOT / "data" / "experiment.duckdb"), read_only=True)
    try:
        return {t: con.execute(f"SELECT * FROM {t}").df()
                for t in ["split_by_day", "split_by_stage", "dq_summary"]}
    finally:
        con.close()


def show(fig) -> None:
    st.pyplot(fig, width="stretch")
    plt.close(fig)


def segment_label(seg: str) -> str:
    key, value = seg.split("=")
    return report.SEGMENT_LABELS.get((key, value), seg).lower()


# --------------------------------------------------------------------------- page

st.set_page_config(page_title="Pay in 3 experiment", page_icon="📊", layout="wide")

missing = [p for p in ["reports/results.json", "data/experiment.duckdb"] if not (ROOT / p).exists()]
if missing:
    st.error(f"Missing {', '.join(missing)}. Run `make all` first.")
    st.stop()

cfg = load_config()
base = load_results()
tables = load_tables()

with st.sidebar:
    st.header("What if…")
    limit_pct = st.slider("Late-repayment limit set by Risk", min_value=3.0, max_value=10.0,
                          value=100 * float(base["guardrails"]["late_repayment_rate"]["ceiling"]),
                          step=0.5, format="%.1f%%",
                          help="The pre-registered limit is 5%. Moving it re-applies the same decision "
                               "rule to the same data; only pass/fail changes.")
    limit = round(limit_pct / 100, 4)
    if abs(limit - 0.05) > 1e-9:
        st.info("You are viewing a what-if. The official decision uses the pre-registered 5% limit.")
    st.divider()
    dims = st.multiselect("Segments in table", list(SEGMENT_NAMES),
                          default=list(SEGMENT_NAMES), format_func=SEGMENT_NAMES.get)

r = with_risk_limit(base, limit)
p, lr = r["primary"], r["guardrails"]["late_repayment_rate"]

st.title("Does “Pay in 3” at checkout lift conversion without raising risk?")
st.caption(f"{cfg['product']['name']} (fictional) · {cfg['experiment']['id']} · "
           f"{cfg['experiment']['start_date']} for {cfg['experiment']['duration_days']} days · "
           f"{p['n_control'] + p['n_treatment']:,} users analysed · synthetic data")

d = r["decision"]
label, kind, icon = DECISION_TEXT[d["decision"]]
label = label.format(segments=", ".join(segment_label(s) for s in d.get("segments", [])))
getattr(st, kind)(f"**Decision: {label}.** {d['reason'].capitalize()}.", icon=icon)

u = r["secondary"]["pay_in_3_uptake"]
c1, c2 = st.columns(2)
c3, c4 = st.columns(2)
c1.metric("Conversion", f"{p['treatment']:.2%}", f"{p['abs_diff'] * 100:+.2f} pp vs control",
          border=True, help=f"Treatment {p['treatment']:.2%} vs control {p['control']:.2%}: "
                            "users who bought ÷ users who viewed checkout.")
c2.metric("Relative lift", f"{p['rel_lift']:+.1%}",
          f"CI {p['rel_ci'][0]:+.1%} to {p['rel_ci'][1]:+.1%}", delta_color="off", delta_arrow="off",
          border=True, help=f"95% confidence interval. p = {p['p_value']:.2g}.")
c3.metric("Late repayment", f"{lr['rate']:.1%}",
          f"{'PASS' if lr['passed'] else 'FAIL'} · limit {limit:.1%}", delta_arrow="off",
          delta_color="normal" if lr["passed"] else "inverse", border=True,
          help=f"Pay in 3 users with a missed instalment. Upper 95% bound {lr['upper_95']:.1%} "
               f"must be below the {limit:.1%} limit.")
c4.metric("Pay in 3 uptake", f"{u['rate']:.1%}", f"{u['pay_in_3_users']:,} of {u['purchasers']:,} buyers",
          delta_color="off", delta_arrow="off", border=True,
          help="Share of treatment buyers who chose Pay in 3.")

tab_seg, tab_risk, tab_main, tab_health = st.tabs(
    ["Segments", "Repayment risk", "Conversion", "Data health"])

with tab_seg:
    show(report.segment_lift(r))
    seg = pd.DataFrame(r["segments"])
    seg = seg[seg["segment"].isin(dims)]
    st.dataframe(pd.DataFrame({
        "Segment": seg["segment"].map(SEGMENT_NAMES),
        "Value": [report.SEGMENT_LABELS[(a, b)] for a, b in zip(seg["segment"], seg["value"])],
        "Control": seg["control"].map("{:.2%}".format),
        "Treatment": seg["treatment"].map("{:.2%}".format),
        "Lift": seg["rel_lift"].map("{:+.1%}".format),
        "95% CI": seg["rel_ci"].map(lambda c: f"{c[0]:+.1%} to {c[1]:+.1%}"),
        "p (Holm)": seg["p_holm"].map(lambda v: "<0.001" if v < 0.001 else f"{v:.3f}"),
        "Late repay": seg["late_rate"].map("{:.1%}".format),
        "Upper bound": seg["late_upper_95"].map("{:.1%}".format),
        "Risk check": seg["late_passed"].map({True: "✅ PASS", False: "⛔ FAIL"}),
    }), hide_index=True, width="stretch")
    st.caption("p-values are Holm-adjusted across the 7 planned segment tests.")

with tab_risk:
    show(report.late_repayment(r))
    st.markdown(
        "A segment passes only if we're **95% confident** its true late-repayment rate is under the limit, "
        "so small segments need a lower observed rate to pass. "
        "*Late* means an instalment due within 30 days of the first Pay in 3 order was still unpaid "
        "at the data snapshot.")

with tab_main:
    show(report.conversion(r))
    a = r["secondary"]["avg_order_value"]
    rf = r["guardrails"]["refund_rate"]
    st.dataframe(pd.DataFrame({
        "Metric": ["Average order value (MYR, per buyer)", "Refund rate (guardrail)"],
        "Control": [f"{a['control']:.2f}", f"{rf['control']:.2%}"],
        "Treatment": [f"{a['treatment']:.2f}", f"{rf['treatment']:.2%}"],
        "Result": [f"{a['rel_lift']:+.1%} (p = {a['p_value']:.2g})",
                   f"{'✅ PASS' if rf['passed'] else '⛔ FAIL'} (p = {rf['p_value']:.2f})"],
    }), hide_index=True, width="stretch")
    s = base.get("sensitivity")
    if s:
        st.caption(f"Cross-check: excluding 14–17 Jan instead gives a {s['alternative']['rel_lift']:+.1%} "
                   f"lift on {s['alternative']['users']:,} users and the same decision "
                   f"({'yes' if s['same_decision'] else 'NO'}).")

with tab_health:
    st.markdown("**Split between groups.** Checked *before* any result is read; the analysis "
                "refuses to run if it fails.")
    show(report.daily_split(tables["split_by_day"],
                            cfg["analysis"]["sensitivity_exclusions"]["assignment_dates"]))
    left, right = st.columns(2)
    with left:
        st.markdown("**Users at each stage**")
        st.dataframe(tables["split_by_stage"].drop(columns="step")
                     .assign(stage=lambda d: d["stage"].map(STAGE_NAMES))
                     .rename(columns={"stage": "Stage", "control": "Control", "treatment": "Treatment"}),
                     hide_index=True, width="stretch")
        sp = base["split"]["analysed"]
        st.caption(f"After excluding Android 4.12.0: split p = {sp['p_value']:.3f} "
                   f"(alarm below {base['split']['threshold']}).")
    with right:
        st.markdown("**Removed during cleaning**")
        st.dataframe(tables["dq_summary"].assign(check_name=lambda d: d["check_name"].map(DQ_NAMES))
                     .rename(columns={"check_name": "Check", "n": "Count"}),
                     hide_index=True, width="stretch")
    st.info("Root cause: Android app 4.12.0 never recorded the checkout visit for treatment users. "
            "Everyone on that version was removed from both groups (Amendment 1 in "
            "docs/01_preregistration.md).", icon="🔎")
