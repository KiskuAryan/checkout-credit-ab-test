# Does "Pay in 3" at checkout lift sales without raising credit risk?

An end-to-end A/B test analysis for a fictional mobile wallet: from pre-registration and power analysis,
through finding a logging bug that broke the experiment, to a one-page recommendation for a product manager.
AI tools did the first pass on the code; every output was checked by tests, and every mistake caught is
written down in [AI_LOG.md](AI_LOG.md).

**Python · SQL (DuckDB) · scipy / statsmodels · pandas · matplotlib · Streamlit · pytest**

## The answer

| | Control | Pay in 3 | Result |
|---|---|---|---|
| Checkout conversion | 12.32% | 13.99% | **+13.5%** relative lift (95% CI +7.8% to +19.5%), p = 1.3e-6 |
| Late repayment | – | 5.73% | **Fails** the 5% risk limit (upper bound 7.25%) |
| …returning users only | | | +12.6% lift, 2.5% late (upper bound 3.9%): **passes** |
| …new users only | | | +16.0% lift, 11.9% late: **fails** |

**Recommendation: ship Pay in 3 to returning users now; redesign the offer for new users and re-test.**
Read it the way a PM would: [the one-page decision memo (PDF)](docs/decision_memo.pdf).

![Lift and late repayment by segment](reports/figures/03_segment_lift.png)

## The interesting part: the experiment was broken, and the analysis caught it

Before reading any result, the analysis checks that the two groups are the planned 50/50 size.
They weren't (p = 1.6 × 10⁻⁸), so the code **refused to report any metrics**.

![Daily split showing the logging bug](reports/figures/01_daily_split.png)

The investigation traced it to one Android release (4.12.0, live 14–17 Jan) that never logged the
checkout visit for the Pay in 3 group. 1,602 treatment users vanished from the denominator, and
229 of them had still bought something. Left in, this would have inflated the result.
The root cause and fix were written up as a dated
[amendment to the pre-registration](docs/01_preregistration.md#amendments) *before* looking at results,
and the decision was confirmed under a second, more conservative exclusion rule.

## What this project demonstrates

| Skill | Where to look |
|---|---|
| **Experiment design** | [Pre-registration](docs/01_preregistration.md): hypothesis, metrics, guardrails, power analysis (18,604 users/group), decision rule fixed in advance |
| **SQL** | [sql/](sql/): deduplication, test-account removal, user-level metrics, segment tables, split diagnostics |
| **Statistics** | [src/stats.py](src/stats.py): z-tests, CIs for relative lift, Wilson bounds, Welch + bootstrap, Holm correction, sample-ratio-mismatch check |
| **Judgement** | Segment trade-off (lift vs. credit risk), handling a broken experiment, sensitivity analysis |
| **Communication** | [Decision memo](docs/decision_memo.md) for non-data readers; [notebook](notebooks/analysis.ipynb) that reads top to bottom |
| **Dashboarding** | [Streamlit app](app/dashboard.py) with a what-if slider: "what if Risk accepted a 6% limit?" |
| **Working with AI critically** | [AI_LOG.md](AI_LOG.md): 14 entries, each with what the AI produced, what was wrong and how it was caught |
| **Reproducibility** | One command rebuilds everything; 82 tests; CI on every push |

## How do we know the analysis is right?

The data is **synthetic with planted "true" effects** ([config/ground_truth.yaml](config/ground_truth.yaml)),
because real lending data isn't public. That turns out to be a strength: it lets the project *prove* the
analysis works. The analysis code never reads the answer key; [a separate test](tests/test_recovery.py) checks
that every 95% confidence interval contains the planted value. They all do.

Other checks:
- Every SQL table is re-computed independently in pandas and must match **for every user** ([tests/test_sql.py](tests/test_sql.py)).
  The tests were themselves checked by planting mistakes in the SQL and confirming they fail.
- Statistical functions are checked against textbook values and simulations (e.g. the relative-lift CI covers the truth ~95% of the time).
- Every number in the hand-written memo is checked against the results file ([tests/test_memo.py](tests/test_memo.py)).

## Run it

Requires Python 3.12 (Chrome only for the PDF export).

```bash
make setup   # virtual environment + dependencies
make all     # power analysis → data → SQL → analysis → charts → notebook → 82 tests
make app     # dashboard at http://localhost:8501
```

<details>
<summary>All commands</summary>

| Command | What it does |
|---|---|
| `make power` | Sample size from the pre-registered design → `reports/power_analysis.json` |
| `make data` | Generates ~42k users across 5 tables (seeded, ~2 s) |
| `make sql` | Runs `sql/*.sql` in DuckDB → `data/experiment.duckdb` |
| `make diagnose` | Prints the split diagnostics used in the investigation |
| `make analyse` | Split check first, then primary, guardrails, segments, decision → `reports/results.json` |
| `make report` | Charts → `reports/figures/` |
| `make notebook` | Executes `notebooks/analysis.ipynb` top to bottom |
| `make memo` | Memo → one-page PDF (fails if it runs over a page) |
| `make test` | All tests |
</details>

## Project layout

```
config/       experiment.yaml (design, metrics, exclusions) · ground_truth.yaml (answer key; tests only)
docs/         pre-registration + amendment · data dictionary · decision memo (md + pdf)
sql/          01_clean → 02_metrics → 03_segments → 04_diagnostics
src/          generate_data · warehouse (runs SQL) · stats · analyse · report (charts) · whatif · export_memo
notebooks/    analysis.ipynb, the full story with outputs
app/          dashboard.py (Streamlit)
tests/        82 tests: power, generator, SQL vs pandas, stats, ground-truth recovery, charts, memo, dashboard
reports/      results.json · power_analysis.json · figures/
```

## Limitations

- Synthetic data: the planted effects are simple (e.g. no country or platform effects; one bug).
- 30-day repayment window only; long-run default behaviour and novelty effects are out of scope.
- The refund guardrail is tested per order; orders cluster within users, so its p-value is slightly optimistic.
- Segment estimates are wide (~6k users per group for new users): the new-user lift is estimated at +16% vs. a true +22%, inside its CI.

---
<sub>Product name ("Kopi Pay") and all data are fictional. See [PLAN.md](PLAN.md) for how the project was scoped.</sub>
