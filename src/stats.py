"""Statistics helpers for the experiment.

Power and sample size (milestone 1), plus the tests used in the analysis (milestone 4):
SRM check, two-proportion z-test, Wilson bounds, Welch/bootstrap, Holm correction.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy.stats import chisquare, norm, ttest_ind
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportion_confint, proportions_ztest


@dataclass(frozen=True)
class PowerResult:
    baseline: float
    target: float
    alpha: float
    power: float
    n_per_arm: int
    n_total: int


def sample_size_two_proportions(
    baseline: float, mde_relative: float, alpha: float = 0.05, power: float = 0.80
) -> PowerResult:
    """Users needed per arm for a two-sided two-proportion z-test.

    Standard normal-approximation formula (Fleiss, no continuity correction):

        n = [ z_{1-a/2} * sqrt(2 * pbar * (1 - pbar))
              + z_{1-b} * sqrt(p1(1-p1) + p2(1-p2)) ]^2 / (p2 - p1)^2
    """
    if not 0 < baseline < 1:
        raise ValueError("baseline must be between 0 and 1")
    if mde_relative <= 0:
        raise ValueError("mde_relative must be positive")

    p1 = baseline
    p2 = baseline * (1 + mde_relative)
    if p2 >= 1:
        raise ValueError("baseline * (1 + mde) must be below 1")

    pbar = (p1 + p2) / 2
    z_a = norm.ppf(1 - alpha / 2)
    z_b = norm.ppf(power)
    numerator = (
        z_a * math.sqrt(2 * pbar * (1 - pbar))
        + z_b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))
    ) ** 2
    n = math.ceil(numerator / (p2 - p1) ** 2)
    return PowerResult(p1, p2, alpha, power, n, 2 * n)


def days_needed(n_total: int, users_per_day: float) -> int:
    """Whole days of traffic needed to reach n_total users."""
    return math.ceil(n_total / users_per_day)


def minimum_detectable_effect(
    baseline: float, n_per_arm: int, alpha: float = 0.05, power: float = 0.80
) -> float:
    """Smallest relative lift detectable with n_per_arm users (binary search)."""
    lo, hi = 1e-4, 5.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if sample_size_two_proportions(baseline, mid, alpha, power).n_per_arm > n_per_arm:
            lo = mid
        else:
            hi = mid
    return hi


# ---------------------------------------------------------------------------
# Tests used in the analysis
# ---------------------------------------------------------------------------


def srm_test(counts: dict[str, int], allocation: dict[str, float]) -> dict:
    """Sample ratio mismatch: chi-square goodness of fit against the planned split."""
    keys = list(allocation)
    observed = np.array([counts[k] for k in keys], dtype=float)
    expected = observed.sum() * np.array([allocation[k] for k in keys])
    stat, p = chisquare(observed, expected)
    return {"counts": {k: int(counts[k]) for k in keys},
            "expected": {k: float(e) for k, e in zip(keys, expected)},
            "chi2": float(stat), "p_value": float(p)}


def two_proportion_test(x_c: int, n_c: int, x_t: int, n_t: int, alpha: float = 0.05) -> dict:
    """Treatment vs control for a rate.

    p-value: pooled two-sided z-test. CI on the absolute difference: unpooled Wald.
    CI on the relative lift: delta method on log(p_t / p_c).
    """
    p_c, p_t = x_c / n_c, x_t / n_t
    _, p_value = proportions_ztest([x_t, x_c], [n_t, n_c])
    z = norm.ppf(1 - alpha / 2)
    diff = p_t - p_c
    se_diff = math.sqrt(p_c * (1 - p_c) / n_c + p_t * (1 - p_t) / n_t)
    out = {"control": p_c, "treatment": p_t, "n_control": n_c, "n_treatment": n_t,
           "abs_diff": diff, "abs_ci": [diff - z * se_diff, diff + z * se_diff],
           "p_value": float(p_value)}
    if x_c > 0 and x_t > 0:
        log_rr = math.log(p_t / p_c)
        se_log = math.sqrt((1 - p_t) / x_t + (1 - p_c) / x_c)
        out["rel_lift"] = p_t / p_c - 1
        out["rel_ci"] = [math.exp(log_rr - z * se_log) - 1, math.exp(log_rr + z * se_log) - 1]
    return out


def wilson_upper(x: int, n: int, alpha: float = 0.05) -> float:
    """One-sided (1 - alpha) upper bound = upper end of a two-sided (1 - 2*alpha) Wilson interval."""
    return float(proportion_confint(x, n, alpha=2 * alpha, method="wilson")[1])


def wilson_ci(x: int, n: int, alpha: float = 0.05) -> list[float]:
    lo, hi = proportion_confint(x, n, alpha=alpha, method="wilson")
    return [float(lo), float(hi)]


def mean_diff_test(control: np.ndarray, treatment: np.ndarray, alpha: float = 0.05,
                   n_boot: int = 2000, seed: int = 0) -> dict:
    """Welch's t-test plus a percentile bootstrap CI (spend data is skewed)."""
    control, treatment = np.asarray(control, float), np.asarray(treatment, float)
    t = ttest_ind(treatment, control, equal_var=False)
    rng = np.random.default_rng(seed)
    bc = rng.choice(control, (n_boot, len(control))).mean(axis=1)
    bt = rng.choice(treatment, (n_boot, len(treatment))).mean(axis=1)
    diffs = bt - bc
    ci = t.confidence_interval(1 - alpha)
    return {"control": float(control.mean()), "treatment": float(treatment.mean()),
            "abs_diff": float(treatment.mean() - control.mean()),
            "rel_lift": float(treatment.mean() / control.mean() - 1),
            "welch_ci": [float(ci.low), float(ci.high)],
            "bootstrap_ci": [float(np.quantile(diffs, alpha / 2)),
                             float(np.quantile(diffs, 1 - alpha / 2))],
            "p_value": float(t.pvalue)}


def holm(p_values: list[float], alpha: float = 0.05) -> tuple[list[bool], list[float]]:
    """Holm step-down correction. Returns (reject, adjusted p-values)."""
    reject, adj, _, _ = multipletests(p_values, alpha=alpha, method="holm")
    return [bool(r) for r in reject], [float(a) for a in adj]
