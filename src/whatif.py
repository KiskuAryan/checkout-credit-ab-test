"""What-if: re-apply the pre-registered decision rule under a different risk limit.

Used by the dashboard. The data and the statistics do not change; only the late-repayment
ceiling that each one-sided 95% upper bound is compared against.
"""
from __future__ import annotations

import copy

from src.analyse import decide


def with_risk_limit(results: dict, ceiling: float) -> dict:
    r = copy.deepcopy(results)
    late = r["guardrails"]["late_repayment_rate"]
    late["ceiling"] = ceiling
    late["passed"] = late["upper_95"] < ceiling
    for s in r["segments"]:
        s["late_passed"] = s["late_upper_95"] is not None and s["late_upper_95"] < ceiling
    r["decision"] = decide(r["primary"], r["guardrails"], r["segments"])
    return r
