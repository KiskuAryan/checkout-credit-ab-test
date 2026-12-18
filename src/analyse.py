"""Runs the pre-registered analysis (docs/01_preregistration.md) on the DuckDB tables.

Run:
    python -m src.analyse              # full analysis -> reports/results.json
    python -m src.analyse --diagnose   # print the split diagnostics (for an SRM investigation)

Order matters and is enforced: the split (SRM) check runs first. If it fails, no metric is
reported and the script exits with an error, as the pre-registration requires.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from src.stats import (holm, mean_diff_test, minimum_detectable_effect, srm_test,
                       two_proportion_test, wilson_ci, wilson_upper)
from src.warehouse import build, load_config

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"


class SRMError(RuntimeError):
    pass


def _q(con, sql: str) -> pd.DataFrame:
    return con.execute(sql).df()


def _allocation(cfg) -> dict[str, float]:
    e = cfg["experiment"]
    return dict(zip(e["variants"], e["allocation"]))


# ---------------------------------------------------------------- checks

def check_split(con, cfg) -> dict:
    stages = _q(con, "SELECT * FROM split_by_stage ORDER BY step").set_index("stage")
    out = {stage: srm_test({"control": r.control, "treatment": r.treatment}, _allocation(cfg))
           for stage, r in stages.iterrows()}
    threshold = cfg["checks"]["srm_p_threshold"]
    out["threshold"] = threshold
    out["passed"] = out["analysed"]["p_value"] >= threshold
    return out


def check_balance(um: pd.DataFrame) -> dict:
    c, t = um[um.variant == "control"], um[um.variant == "treatment"]
    spend = mean_diff_test(c["pre_period_spend"], t["pre_period_spend"], n_boot=500)
    new = two_proportion_test(int(c.is_new_user.sum()), len(c), int(t.is_new_user.sum()), len(t))
    android = two_proportion_test(int((c.platform == "android").sum()), len(c),
                                  int((t.platform == "android").sum()), len(t))
    return {"pre_period_spend": {k: spend[k] for k in ("control", "treatment", "p_value")},
            "new_user_share": {k: new[k] for k in ("control", "treatment", "p_value")},
            "android_share": {k: android[k] for k in ("control", "treatment", "p_value")}}


# ---------------------------------------------------------------- metrics

def primary(vs: pd.DataFrame, cfg) -> dict:
    c, t = vs.loc["control"], vs.loc["treatment"]
    res = two_proportion_test(int(c.converters), int(c.users), int(t.converters), int(t.users),
                              cfg["design"]["alpha"])
    res["significant"] = res["p_value"] < cfg["design"]["alpha"]
    n_per_arm = int(min(c.users, t.users))
    res["mde_at_achieved_size"] = minimum_detectable_effect(
        res["control"], n_per_arm, cfg["design"]["alpha"], cfg["design"]["power"])
    return res


def secondary(um: pd.DataFrame, vs: pd.DataFrame) -> dict:
    buyers = um[um.converted]
    aov = mean_diff_test(buyers.loc[buyers.variant == "control", "avg_order_value"],
                         buyers.loc[buyers.variant == "treatment", "avg_order_value"])
    t = vs.loc["treatment"]
    uptake = {"rate": float(t.pay_in_3_uptake),
              "ci": wilson_ci(int(t.pay_in_3_users), int(t.converters)),
              "pay_in_3_users": int(t.pay_in_3_users), "purchasers": int(t.converters)}
    return {"avg_order_value": aov, "pay_in_3_uptake": uptake}


def guardrails(vs: pd.DataFrame, cfg) -> dict:
    g = {x["name"]: x for x in cfg["metrics"]["guardrails"]}
    ceiling = g["late_repayment_rate"]["ceiling"]
    t, c = vs.loc["treatment"], vs.loc["control"]
    x, n = int(t.late_users), int(t.pay_in_3_users)
    upper = wilson_upper(x, n)
    late = {"rate": x / n, "late_users": x, "pay_in_3_users": n, "upper_95": upper,
            "ceiling": ceiling, "passed": upper < ceiling}

    ref = two_proportion_test(int(c.refunded_orders), int(c.orders),
                              int(t.refunded_orders), int(t.orders))
    ref["passed"] = not (ref["p_value"] < cfg["design"]["alpha"] and ref["abs_diff"] > 0)
    ref["note"] = "order-level test; orders cluster within users, so the p-value is slightly optimistic"
    return {"late_repayment_rate": late, "refund_rate": ref}


def segments(con, cfg) -> list[dict]:
    seg = _q(con, "SELECT * FROM segment_summary")
    ceiling = next(g["ceiling"] for g in cfg["metrics"]["guardrails"]
                   if g["name"] == "late_repayment_rate")
    rows = []
    for (s, v), g in seg.groupby(["segment", "segment_value"], sort=True):
        g = g.set_index("variant")
        c, t = g.loc["control"], g.loc["treatment"]
        r = two_proportion_test(int(c.converters), int(c.users), int(t.converters), int(t.users))
        late_up = wilson_upper(int(t.late_users), int(t.pay_in_3_users)) if t.pay_in_3_users else None
        rows.append({"segment": s, "value": v, **r,
                     "late_rate": float(t.late_users / t.pay_in_3_users) if t.pay_in_3_users else None,
                     "late_users": int(t.late_users), "pay_in_3_users": int(t.pay_in_3_users),
                     "late_upper_95": late_up,
                     "late_passed": late_up is not None and late_up < ceiling})
    reject, adj = holm([r["p_value"] for r in rows], cfg["design"]["alpha"])
    for r, rej, a in zip(rows, reject, adj):
        r["p_holm"], r["significant_holm"] = a, rej
    return rows


def decide(prim: dict, guard: dict, segs: list[dict]) -> dict:
    """The pre-registered decision table (section 8)."""
    if not prim["significant"]:
        return {"decision": "dont_ship", "reason": "no significant change in conversion"}
    if prim["abs_diff"] < 0:
        return {"decision": "dont_ship", "reason": "conversion decreased"}
    if not guard["refund_rate"]["passed"]:
        return {"decision": "dont_ship", "reason": "refund guardrail failed"}
    if guard["late_repayment_rate"]["passed"]:
        return {"decision": "ship", "reason": "conversion up and both guardrails pass"}
    ok = [s for s in segs if s["significant_holm"] and s["abs_diff"] > 0 and s["late_passed"]]
    if ok:
        return {"decision": "ship_to_segment",
                "segments": [f'{s["segment"]}={s["value"]}' for s in ok],
                "reason": "conversion up, late-repayment guardrail fails overall but passes "
                          "(with a significant lift) in these planned segments"}
    return {"decision": "dont_ship_rework",
            "reason": "conversion up but late-repayment guardrail fails in every segment"}


# ---------------------------------------------------------------- orchestration

def run(con, cfg) -> dict:
    split = check_split(con, cfg)
    if not split["passed"]:
        raise SRMError(
            f"Sample ratio mismatch: analysed split p = {split['analysed']['p_value']:.2e} "
            f"< {split['threshold']}. Metrics are NOT reported. "
            "Investigate with `python -m src.analyse --diagnose`, then record the root cause "
            "and any exclusion as a dated amendment in docs/01_preregistration.md.")
    vs = _q(con, "SELECT * FROM variant_summary").set_index("variant")
    um = _q(con, "SELECT * FROM user_metrics ORDER BY user_id")  # fixed order: bootstrap is seeded by position
    prim = primary(vs, cfg)
    guard = guardrails(vs, cfg)
    segs = segments(con, cfg)
    return {"split": split, "balance": check_balance(um), "primary": prim,
            "secondary": secondary(um, vs), "guardrails": guard, "segments": segs,
            "decision": decide(prim, guard, segs),
            "data_quality": _q(con, "SELECT * FROM dq_summary").set_index("check_name")["n"]
                            .astype(int).to_dict()}


def sensitivity(cfg, main_result: dict) -> dict | None:
    """Re-run with whole bug dates excluded instead of the targeted exclusion."""
    sens = cfg["analysis"].get("sensitivity_exclusions")
    if not sens:
        return None
    con = build(excluded_dates=sens.get("assignment_dates", []),
                excluded_app_versions=sens.get("app_versions", []))
    try:
        r = run(con, cfg)
    finally:
        con.close()
    keys = lambda x: {"users": x["primary"]["n_control"] + x["primary"]["n_treatment"],
                      "rel_lift": x["primary"]["rel_lift"], "p_value": x["primary"]["p_value"],
                      "late_rate": x["guardrails"]["late_repayment_rate"]["rate"],
                      "decision": x["decision"]["decision"]}
    return {"exclusions": sens, "main": keys(main_result), "alternative": keys(r),
            "same_decision": r["decision"]["decision"] == main_result["decision"]["decision"]}


def diagnose(con) -> None:
    pd.set_option("display.width", 160)
    for t in ["split_by_stage", "split_by_day", "split_by_app_version", "purchases_without_view"]:
        print(f"\n== {t}")
        print(_q(con, f"SELECT * FROM {t}").to_string(index=False))


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    raise TypeError(type(o))


def print_summary(r: dict) -> None:
    p, g = r["primary"], r["guardrails"]
    print(f"Split check: p = {r['split']['analysed']['p_value']:.3f}  (passed)")
    print(f"Conversion: {p['control']:.2%} -> {p['treatment']:.2%}  "
          f"lift {p['rel_lift']:+.1%} [95% CI {p['rel_ci'][0]:+.1%}, {p['rel_ci'][1]:+.1%}]  "
          f"p = {p['p_value']:.2g}")
    a = r["secondary"]["avg_order_value"]
    print(f"Avg order value: {a['control']:.2f} -> {a['treatment']:.2f}  "
          f"({a['rel_lift']:+.1%}, p = {a['p_value']:.2g})")
    u = r["secondary"]["pay_in_3_uptake"]
    print(f"Pay in 3 uptake: {u['rate']:.1%} of treatment purchasers")
    lr = g["late_repayment_rate"]
    print(f"Late repayment: {lr['rate']:.2%} (upper 95% {lr['upper_95']:.2%} vs ceiling "
          f"{lr['ceiling']:.0%}) -> {'PASS' if lr['passed'] else 'FAIL'}")
    rf = g["refund_rate"]
    print(f"Refund rate: {rf['control']:.2%} -> {rf['treatment']:.2%} -> "
          f"{'PASS' if rf['passed'] else 'FAIL'}")
    print("\nSegments (Holm-adjusted):")
    for s in r["segments"]:
        late = f"{s['late_rate']:.1%} (≤{s['late_upper_95']:.1%})" if s["late_rate"] is not None else "-"
        print(f"  {s['segment']:9s} {s['value']:9s} lift {s['rel_lift']:+6.1%}  "
              f"p_holm {s['p_holm']:.3f} {'*' if s['significant_holm'] else ' '}  "
              f"late {late} {'PASS' if s['late_passed'] else 'FAIL'}")
    d = r["decision"]
    print(f"\nDECISION: {d['decision']} {d.get('segments', '')}\n  {d['reason']}")
    if r.get("sensitivity"):
        s = r["sensitivity"]
        print(f"\nSensitivity ({s['exclusions']}): same decision = {s['same_decision']}; "
              f"lift {s['alternative']['rel_lift']:+.1%} on {s['alternative']['users']:,} users")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--diagnose", action="store_true")
    args = ap.parse_args(argv)
    cfg = load_config()
    con = build(cfg=cfg)
    try:
        if args.diagnose:
            diagnose(con)
            return 0
        try:
            result = run(con, cfg)
        except SRMError as e:
            print(f"STOPPED: {e}", file=sys.stderr)
            return 1
    finally:
        con.close()

    result["sensitivity"] = sensitivity(cfg, result)
    result["meta"] = {"experiment_id": cfg["experiment"]["id"],
                      "exclusions": cfg["analysis"]["exclusions"],
                      "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "results.json").write_text(json.dumps(result, indent=2, default=_json_default))
    print_summary(result)
    print("\nWrote reports/results.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
