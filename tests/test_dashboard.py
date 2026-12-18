"""Runs the Streamlit app headlessly and checks what a stakeholder would see."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "app" / "dashboard.py")


@pytest.fixture
def app():
    for p in ["reports/results.json", "data/experiment.duckdb"]:
        if not (ROOT / p).exists():
            pytest.skip("run `make all` first")
    return AppTest.from_file(APP, default_timeout=60).run()


def banners(at):
    return [b.body for b in list(at.success) + list(at.warning) + list(at.error)]


def test_runs_without_exceptions(app):
    assert not app.exception


def test_default_decision_is_returning_users_only(app):
    assert any("Ship to returning users only" in b for b in banners(app))
    assert not app.sidebar.info  # no what-if notice at the official limit


def test_metrics_present(app):
    labels = [m.label for m in app.metric]
    assert labels == ["Conversion", "Relative lift", "Late repayment", "Pay in 3 uptake"]


@pytest.mark.parametrize("limit,expected", [(8.0, "Ship to everyone"),
                                            (3.5, "Don't ship")])
def test_what_if_slider_changes_decision(app, limit, expected):
    app.sidebar.slider[0].set_value(limit).run()
    assert any(expected in b for b in banners(app))
    assert app.sidebar.info  # what-if notice shown


def test_segment_filter(app):
    app.sidebar.multiselect[0].set_value(["country"]).run()
    table = app.dataframe[0].value
    assert set(table["Segment"]) == {"Country"} and len(table) == 3
