"""The memo is hand-written, so check every key number in it against reports/results.json.
If the data or analysis changes, this fails until the memo is updated."""
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def ctx():
    res = ROOT / "reports" / "results.json"
    if not res.exists():
        pytest.skip("run `make analyse` first")
    return json.loads(res.read_text()), (ROOT / "docs" / "decision_memo.md").read_text()


def seg(r, value):
    return next(s for s in r["segments"] if s["segment"] == "user_type" and s["value"] == value)


def test_headline_numbers(ctx):
    r, memo = ctx
    p = r["primary"]
    expected = [
        f"{p['control']:.1%} to {p['treatment']:.1%}",
        f"{p['rel_lift']:+.1%}",
        f"+{p['rel_ci'][0] * 100:.0f}% to +{p['rel_ci'][1] * 100:.0f}%",
        f"{p['n_control'] + p['n_treatment']:,}",
        f"{r['secondary']['pay_in_3_uptake']['rate']:.1%}",
    ]
    for e in expected:
        assert e in memo, e


def test_risk_table_numbers(ctx):
    r, memo = ctx
    lr = r["guardrails"]["late_repayment_rate"]
    rows = [(seg(r, "returning"), "returning"), (seg(r, "new"), "new")]
    expected = [f"{lr['rate']:.1%} ({lr['late_users']} of {lr['pay_in_3_users']})",
                f"{lr['upper_95']:.1%}"]
    for s, _ in rows:
        expected += [f"{s['rel_lift']:+.1%}",
                     f"{s['late_rate']:.1%}** ({s['late_users']} of {s['pay_in_3_users']})"
                     if s["value"] == "returning" else
                     f"{s['late_rate']:.1%} ({s['late_users']} of {s['pay_in_3_users']})",
                     f"{s['late_upper_95']:.1%}"]
    for e in expected:
        assert e in memo, e


def test_recommendation_matches_decision(ctx):
    r, memo = ctx
    assert r["decision"]["decision"] == "ship_to_segment"
    assert r["decision"]["segments"] == ["user_type=returning"]
    assert "Turn on Pay in 3 for returning users now" in memo


def test_readme_headline_numbers(ctx):
    r, _ = ctx
    readme = (ROOT / "README.md").read_text()
    p, lr = r["primary"], r["guardrails"]["late_repayment_rate"]
    ret, new = seg(r, "returning"), seg(r, "new")
    expected = [f"{p['control']:.2%}", f"{p['treatment']:.2%}", f"{p['rel_lift']:+.1%}",
                f"95% CI {p['rel_ci'][0]:+.1%} to {p['rel_ci'][1]:+.1%}", "p = {}e{}".format(*(lambda m, e: (m, int(e)))(*f"{p['p_value']:.1e}".split("e"))),
                f"{lr['rate']:.2%}", f"upper bound {lr['upper_95']:.2%}",
                f"{ret['rel_lift']:+.1%} lift, {ret['late_rate']:.1%} late (upper bound {ret['late_upper_95']:.1%})",
                f"{new['rel_lift']:+.1%} lift, {new['late_rate']:.1%} late"]
    for e in expected:
        assert e in readme, e
