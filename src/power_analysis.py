"""Pre-experiment power analysis. Reads config/experiment.yaml only.

Run:  python -m src.power_analysis
Writes reports/power_analysis.json (numbers quoted in docs/01_preregistration.md).
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from src.stats import days_needed, minimum_detectable_effect, sample_size_two_proportions

ROOT = Path(__file__).resolve().parents[1]


def main() -> dict:
    cfg = yaml.safe_load((ROOT / "config" / "experiment.yaml").read_text())
    d, e = cfg["design"], cfg["experiment"]

    res = sample_size_two_proportions(
        d["baseline_conversion"], d["mde_relative"], d["alpha"], d["power"]
    )
    per_day = e["expected_eligible_users_per_day"]
    planned_total = per_day * e["duration_days"]
    planned_per_arm = planned_total // 2

    out = {
        "baseline_conversion": res.baseline,
        "target_conversion": round(res.target, 5),
        "mde_relative": d["mde_relative"],
        "alpha": res.alpha,
        "power": res.power,
        "required_users_per_arm": res.n_per_arm,
        "required_users_total": res.n_total,
        "users_per_day": per_day,
        "min_days_needed": days_needed(res.n_total, per_day),
        "planned_days": e["duration_days"],
        "planned_users_total": planned_total,
        "mde_at_planned_size": round(
            minimum_detectable_effect(res.baseline, planned_per_arm, res.alpha, res.power), 4
        ),
    }

    reports = ROOT / "reports"
    reports.mkdir(exist_ok=True)
    (reports / "power_analysis.json").write_text(json.dumps(out, indent=2))

    print(f"Baseline {out['baseline_conversion']:.1%} -> target {out['target_conversion']:.2%} "
          f"(+{out['mde_relative']:.0%} relative)")
    print(f"Required: {out['required_users_per_arm']:,} per arm, "
          f"{out['required_users_total']:,} total")
    print(f"At {per_day:,}/day: minimum {out['min_days_needed']} days; "
          f"planned {out['planned_days']} days ({planned_total:,} users)")
    print(f"MDE at planned size: +{out['mde_at_planned_size']:.1%} relative")
    return out


if __name__ == "__main__":
    main()
