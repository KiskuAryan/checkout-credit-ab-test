"""Stats helpers checked against hand calculations and known behaviour."""
import math

import numpy as np
import pytest

from src.stats import holm, mean_diff_test, srm_test, two_proportion_test, wilson_ci, wilson_upper


def test_srm_balanced_and_broken():
    ok = srm_test({"control": 5000, "treatment": 5050}, {"control": 0.5, "treatment": 0.5})
    assert ok["p_value"] > 0.5
    bad = srm_test({"control": 20748, "treatment": 19612}, {"control": 0.5, "treatment": 0.5})
    # hand calc: chi2 = (568^2/20180)*2 = 31.97
    assert bad["chi2"] == pytest.approx(31.97, abs=0.01)
    assert bad["p_value"] < 1e-6


def test_two_proportion_hand_calculation():
    r = two_proportion_test(100, 1000, 130, 1000)
    assert r["abs_diff"] == pytest.approx(0.03)
    se = math.sqrt(0.1 * 0.9 / 1000 + 0.13 * 0.87 / 1000)
    assert r["abs_ci"][0] == pytest.approx(0.03 - 1.959964 * se, abs=1e-6)
    # pooled z = 0.03 / sqrt(0.115*0.885*(2/1000)) = 2.1032 -> p = 0.0354
    assert r["p_value"] == pytest.approx(0.0354, abs=0.0005)
    assert r["rel_lift"] == pytest.approx(0.30)
    assert r["rel_ci"][0] < 0.30 < r["rel_ci"][1]


def test_relative_ci_coverage_by_simulation():
    """95% CI on relative lift should contain the true lift ~95% of the time."""
    rng = np.random.default_rng(1)
    pc, pt, n, hits, sims = 0.12, 0.135, 15000, 0, 1000
    for _ in range(sims):
        r = two_proportion_test(rng.binomial(n, pc), n, rng.binomial(n, pt), n)
        hits += r["rel_ci"][0] <= pt / pc - 1 <= r["rel_ci"][1]
    assert 0.93 < hits / sims < 0.97


def test_wilson_upper_is_one_sided():
    # one-sided 95% upper == upper of two-sided 90%
    assert wilson_upper(30, 600) == pytest.approx(wilson_ci(30, 600, alpha=0.10)[1])
    assert wilson_upper(30, 600) < wilson_ci(30, 600, alpha=0.05)[1]
    assert 0.05 < wilson_upper(30, 600) < 0.07


def test_mean_diff_welch_and_bootstrap_agree():
    rng = np.random.default_rng(2)
    c = rng.lognormal(4.25, 0.6, 3000)
    t = rng.lognormal(4.29, 0.6, 3000)
    r = mean_diff_test(c, t)
    assert r["abs_diff"] == pytest.approx(t.mean() - c.mean())
    for a, b in zip(r["welch_ci"], r["bootstrap_ci"]):
        assert a == pytest.approx(b, abs=1.0)


def test_holm_matches_textbook_example():
    reject, adj = holm([0.01, 0.04, 0.03, 0.005])
    # sorted: .005*4=.02, .01*3=.03, .03*2=.06, .04*1 -> max(.06,.04)=.06
    assert adj == pytest.approx([0.03, 0.06, 0.06, 0.02])
    assert reject == [True, False, False, True]
