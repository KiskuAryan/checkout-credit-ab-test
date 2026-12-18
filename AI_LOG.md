# AI Log

How I used an AI coding assistant (Claude, via Claude Code) on this project, and how I checked its work.
The assistant wrote first drafts of code, SQL and documents; I directed the design, reviewed the output, and
kept only what passed an independent check.
Rule: **nothing the AI writes is trusted until a test or an independent calculation agrees with it.**

| # | Milestone | Task given to AI | What it produced | Problem found | How I caught it | Fix |
|---|---|---|---|---|---|---|
| 1 | 1 – Power | Write a two-proportion sample size function | Fleiss normal-approximation formula | None found | Textbook value (3,841/arm for 10% vs 12%) + 2,000-run Monte Carlo power simulation (~80% significant, as designed) | – |
| 2 | 2 – Data | Generate users with an email domain, some marked as internal test accounts | Fixed-width NumPy string array | Test-account domain silently cut to `qa.kopipay.` (11 chars), so test accounts could not be filtered | `test_test_accounts_present` failed | Cast to object dtype before assigning |
| 3 | 2 – Data | Plant a logging bug that the SRM check should catch | Bug dropped ~460 treatment users over 2 days | A chance imbalance in the random split (+459 treatment) cancelled the bug out: viewer split was 20,765 vs 20,764 and SRM passed | Manual check of split before / after bug | Made the bug 4 days long and checked SRM fires on 8 different seeds |
| 4 | 2 – Data | Count users who missed a repayment | `paid_at IS NULL` | 40 of 81 "missed" instalments were simply not due yet at the data snapshot (6.7% late rate vs 2.5% planted) | `test_late_repayment_rates` failed against ground truth | Tightened the metric definition (due within 30 days of first Pay in 3 order, before snapshot), before any analysis |
| 5 | 3 – SQL | Write tests that query DuckDB | `con.sql(...).fetchone()` | Method removed in DuckDB 2.0 (AI's knowledge was of an older API); 8 tests crashed | Test run | Use `con.execute(...)` |
| 6 | 3 – SQL | Check the SQL tests actually catch mistakes | 16 tests passed first time, which is suspicious | Planted 4 mistakes on purpose (no dedup, orders after test end, no 30-day window, no snapshot rule). 3 were caught; the snapshot one wasn't | Mutation testing | Proved the snapshot rule is implied by the 30-day rule (latest due date = test end + 29 days < snapshot), kept it as a commented safety net |
| 7 | 4 – Stats | Confidence interval for relative lift | Delta method on log(p_t/p_c) | None found | 1,000-run simulation: interval contained the true lift ~95% of the time; hand-calculated z-test example | – |
| 8 | 4 – Stats | Full analysis end to end | `src/analyse.py` | None found, but it was checked rather than assumed | `tests/test_recovery.py`: every 95% CI contains the planted true value, decision matches the planted story | – |
| 9 | 5 – Charts | Plot late repayment by segment | Matplotlib chart with percent axis | Axis ticks at 2.5% / 7.5% were rounded to "2%" / "8%", so the 2.5% dot looked like 2% | Looked at the rendered image, not just the code | Ticks at whole 5% steps |
| 10 | 5 – Charts | Same chart | "risk limit 5%" label | Collided with the subtitle | Looked at the rendered image | Moved label below the last row |
| 11 | 6 – Dashboard | Chart titles for the what-if slider | Titles hard-coded to the 5% story | At an 8% limit the chart still said "only returning users repay safely"; a first fix said "all users repay within the limit" while new users still failed | Moved the slider in the browser and read the chart | Titles generated from the data; wording only claims what passes |
| 12 | 6 – Dashboard | Metric cards | Late-repayment card with default delta arrow | Showed a green-style "up" arrow next to FAIL, reading as good news | Looked at the running app | Arrow off, status as text |
| 13 | 6 – Memo | Write the one-page memo from results | Hand-written numbers | Double rounding: CI upper 19.496% written as +20%, upper bound 7.246% written as 7.3% | `tests/test_memo.py` checks every memo number against results.json | Corrected to +19% and 7.2% |
| 14 | 7 – Polish | Make the project reproducible from a fresh clone | Seeded bootstrap | Bootstrap CI changed between runs (2.32 vs 2.31): DuckDB returns rows in parallel order and the bootstrap resamples by position | Ran `make all` on a fresh copy and diffed `results.json` against the original | Sort rows by user before analysis; test asserts 3 runs are identical (fails 3/3 without the fix) |

## Common AI mistakes to watch for in this project
- Counting **events** instead of **users** in conversion (the unit of randomisation is the user)
- Using purchasers instead of checkout viewers as the denominator
- Forgetting to remove duplicate events and test accounts
- Reading results before running the SRM check
- Running many segment tests without a multiple-testing correction
