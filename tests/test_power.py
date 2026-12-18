"""Checks the power calculation three independent ways."""
import numpy as np
import pytest
from statsmodels.stats.proportion import proportions_ztest

from src.stats import days_needed, minimum_detectable_effect, sample_size_two_proportions


def test_matches_textbook_value():
    # Classic example: 10% vs 12%, alpha 0.05, power 0.80 -> 3,841 per arm
    # (Fleiss, Statistical Methods for Rates and Proportions; no continuity correction).
    res = sample_size_two_proportions(0.10, 0.20, 0.05, 0.80)
    assert abs(res.n_per_arm - 3841) <= 2


def test_project_design_is_about_18_6k_per_arm():
    res = sample_size_two_proportions(0.12, 0.08, 0.05, 0.80)
    assert 18_000 < res.n_per_arm < 19_200


def test_simulated_power_is_close_to_80_percent():
    """Monte Carlo: run many fake experiments at the computed n; ~80% should be significant."""
    rng = np.random.default_rng(0)
    res = sample_size_two_proportions(0.12, 0.08, 0.05, 0.80)
    n, sims = res.n_per_arm, 2000
    hits = 0
    for _ in range(sims):
        c = rng.binomial(n, res.baseline)
        t = rng.binomial(n, res.target)
        _, p = proportions_ztest([t, c], [n, n])
        hits += p < 0.05
    assert 0.77 < hits / sims < 0.83


def test_mde_is_inverse_of_sample_size():
    res = sample_size_two_proportions(0.12, 0.08)
    assert minimum_detectable_effect(0.12, res.n_per_arm) == pytest.approx(0.08, abs=0.001)


def test_days_needed_rounds_up():
    assert days_needed(3001, 1500) == 3


@pytest.mark.parametrize("baseline,mde", [(0, 0.1), (1.2, 0.1), (0.5, 0), (0.6, 1.0)])
def test_rejects_bad_inputs(baseline, mde):
    with pytest.raises(ValueError):
        sample_size_two_proportions(baseline, mde)
