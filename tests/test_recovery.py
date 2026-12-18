"""End-to-end: does the analysis recover the planted truth?

This is the ONLY analysis-side code allowed to read config/ground_truth.yaml.
Each 95% confidence interval from the analysis must contain the true value.
"""
import pytest

from src.analyse import SRMError, run
from src.generate_data import load_configs, simulate, write_tables
from src.warehouse import build, load_config


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory):
    exp, truth = load_configs()
    d = tmp_path_factory.mktemp("data")
    write_tables(simulate(exp, truth), d)
    return d


@pytest.fixture(scope="module")
def truth():
    return load_configs()[1]


@pytest.fixture(scope="module")
def result(data_dir):
    cfg = load_config()
    con = build(data_dir, cfg=cfg)
    try:
        return run(con, cfg)
    finally:
        con.close()


def true_rates(truth):
    c = truth["conversion"]["control"]
    lift = truth["conversion"]["treatment_relative_lift"]
    share = truth["segments"]["new_user_share"]
    ctrl = share * c["new_user"] + (1 - share) * c["returning_user"]
    trt = (share * c["new_user"] * (1 + lift["new_user"])
           + (1 - share) * c["returning_user"] * (1 + lift["returning_user"]))
    return ctrl, trt


def seg(result, segment, value):
    return next(s for s in result["segments"] if s["segment"] == segment and s["value"] == value)


def test_srm_gate_blocks_analysis_without_exclusion(data_dir):
    cfg = load_config()
    con = build(data_dir, excluded_dates=[], excluded_app_versions=[], cfg=cfg)
    with pytest.raises(SRMError):
        run(con, cfg)
    con.close()


def test_split_passes_after_exclusion(result):
    assert result["split"]["passed"]


def test_groups_balanced_before_treatment(result):
    for k, v in result["balance"].items():
        assert v["p_value"] > 0.01, k


def test_overall_lift_ci_contains_truth(result, truth):
    ctrl, trt = true_rates(truth)
    lo, hi = result["primary"]["rel_ci"]
    assert lo <= trt / ctrl - 1 <= hi


@pytest.mark.parametrize("value,key", [("new", "new_user"), ("returning", "returning_user")])
def test_segment_lift_ci_contains_truth(result, truth, value, key):
    s = seg(result, "user_type", value)
    true_lift = truth["conversion"]["treatment_relative_lift"][key]
    assert s["rel_ci"][0] <= true_lift <= s["rel_ci"][1]


@pytest.mark.parametrize("value,key", [("new", "new_user"), ("returning", "returning_user")])
def test_segment_late_rate_ci_contains_truth(result, truth, value, key):
    from src.stats import wilson_ci
    s = seg(result, "user_type", value)
    lo, hi = wilson_ci(s["late_users"], s["pay_in_3_users"])
    assert lo <= truth["pay_in_3"]["late_repayment_rate"][key] <= hi


def test_order_value_ci_contains_truth(result, truth):
    ov = truth["order_value"]
    true_diff = ov["control_mean"] * ov["treatment_relative_lift"]
    lo, hi = result["secondary"]["avg_order_value"]["welch_ci"]
    assert lo <= true_diff <= hi


def test_refund_guardrail_passes(result):
    """Planted refund rate is identical in both groups."""
    assert result["guardrails"]["refund_rate"]["passed"]


def test_decision_matches_planted_story(result):
    d = result["decision"]
    assert d["decision"] == "ship_to_segment"
    assert d["segments"] == ["user_type=returning"]


def test_analysis_is_reproducible(data_dir):
    """Same data -> byte-identical results, even though DuckDB returns rows in parallel order."""
    import json
    cfg = load_config()
    outs = []
    for _ in range(3):
        con = build(data_dir, cfg=cfg)
        outs.append(json.dumps(run(con, cfg), sort_keys=True, default=float))
        con.close()
    assert outs[0] == outs[1] == outs[2]
