import json
from pathlib import Path

import pytest

from src.whatif import with_risk_limit

RESULTS = Path(__file__).resolve().parents[1] / "reports" / "results.json"


@pytest.fixture(scope="module")
def results():
    if not RESULTS.exists():
        pytest.skip("run `make analyse` first")
    return json.loads(RESULTS.read_text())


def test_original_limit_reproduces_decision(results):
    r = with_risk_limit(results, results["guardrails"]["late_repayment_rate"]["ceiling"])
    assert r["decision"] == results["decision"]


def test_does_not_mutate_input(results):
    before = json.dumps(results, sort_keys=True)
    with_risk_limit(results, 0.10)
    assert json.dumps(results, sort_keys=True) == before


def test_looser_limit_ships_to_everyone(results):
    upper = results["guardrails"]["late_repayment_rate"]["upper_95"]
    assert with_risk_limit(results, upper + 0.001)["decision"]["decision"] == "ship"


def test_stricter_limit_blocks_everyone(results):
    lowest = min(s["late_upper_95"] for s in results["segments"])
    assert with_risk_limit(results, lowest - 0.001)["decision"]["decision"] == "dont_ship_rework"
