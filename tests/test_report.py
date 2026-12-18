"""Smoke tests: every chart renders from a fresh analysis without errors."""
import matplotlib.pyplot as plt
import pytest

from src import report
from src.analyse import run
from src.generate_data import load_configs, simulate, write_tables
from src.warehouse import build, load_config


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    exp, truth = load_configs()
    d = tmp_path_factory.mktemp("data")
    write_tables(simulate(exp, truth), d)
    cfg = load_config()
    con = build(d, cfg=cfg)
    r = run(con, cfg)
    sbd = con.execute("SELECT * FROM split_by_day").df()
    con.close()
    return r, sbd, cfg


@pytest.mark.parametrize("name", ["conversion", "segment_lift", "late_repayment"])
def test_result_charts_render(ctx, name, tmp_path):
    fig = getattr(report, name)(ctx[0])
    fig.savefig(tmp_path / f"{name}.png")
    assert (tmp_path / f"{name}.png").stat().st_size > 10_000
    plt.close(fig)


def test_daily_split_renders(ctx, tmp_path):
    fig = report.daily_split(ctx[1], ctx[2]["analysis"]["sensitivity_exclusions"]["assignment_dates"])
    fig.savefig(tmp_path / "d.png")
    assert len(fig.axes[0].lines) >= 2  # data line + 50% reference
    plt.close(fig)
