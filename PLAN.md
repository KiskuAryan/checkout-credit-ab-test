# PLAN: Checkout Credit A/B Test Analysis

> Status: **complete** (all 7 milestones). Kept as the original scoping document; see the README for results.

## 1. One-line pitch

> A digital wallet tested a "Pay in 3" option at checkout. I designed the test, checked the data,
> analysed the results and wrote a ship / don't-ship recommendation that someone outside the data
> team can act on. I used AI for the first pass and logged every mistake I caught.

## 2. Why this project (what it proves)

| Skill employers ask for | Where the project proves it |
|---|---|
| SQL | All metrics are defined and computed in SQL (DuckDB) |
| Python | Data generator, stats, tests, dashboard |
| Statistics and hypothesis testing | Power analysis, z-tests, confidence intervals, multiple-testing correction |
| A/B testing judgement | Pre-registration, sample ratio mismatch check, guardrails, a segment trade-off |
| Working with AI tools | `AI_LOG.md`: what the AI wrote, what was wrong, how it was caught |
| Communication | One-page decision memo for a product manager |
| Visualisation tool | A small Streamlit dashboard |
| Domain interest (fintech) | Buy-now-pay-later scenario with a credit-risk guardrail |

**Roles it fits:** data analyst, product analyst, business analyst, analytics intern, junior data scientist.
**Company types:** fintech, banks, e-commerce, delivery and ride-hailing apps, any consumer app.
None of it mentions a real company, so the same repo works for every application.

## 3. Right-sized scope

**Target effort:** roughly 2–3 weeks part-time. A reviewer should understand it from the README in 2 minutes.

**In scope**
- One experiment, two arms (control vs. treatment)
- Synthetic data with known "true" effects, so we can prove the analysis recovers them
- Local SQL (DuckDB). No cloud, no accounts, runs with `make all`
- Classical (frequentist) statistics only
- One dashboard page, one memo, one notebook

**Explicitly out of scope** (a fresher project doesn't need these, and they distract)
- Machine learning or credit-scoring models
- Cloud warehouses, Airflow, dbt, pipelines (the hotel project already shows this)
- Bayesian A/B testing, multi-armed bandits, sequential testing
- Real-time anything
- More than one experiment

**Optional stretch** (only if everything else is done and polished)
- CUPED variance reduction using pre-experiment spend
- A short "what happens if you peek every day" simulation

## 4. The scenario

**Product:** a generic mobile wallet in Southeast Asia (fictional name, e.g. "Kopi Pay"). Currency and market are set in one config file so they can be swapped.

**Change being tested:** at checkout, the treatment group sees a "Pay in 3, 0% interest" option. Control sees the normal checkout.

**Hypothesis:** offering instalments raises checkout conversion, without an unacceptable rise in late repayments.

### Metrics (defined before looking at results)

| Type | Metric | Definition |
|---|---|---|
| **Primary** | Checkout conversion | Users who complete ≥1 purchase ÷ users who reached checkout |
| Secondary | Average order value | Mean order value among purchasers |
| Secondary | Pay-in-3 uptake | Treatment purchasers who chose Pay in 3 ÷ treatment purchasers |
| **Guardrail** | 30-day late repayment rate | Pay-in-3 users with a missed instalment ÷ Pay-in-3 users |
| Guardrail | Refund rate | Refunded orders ÷ orders |

**Decision rule (pre-registered):** ship if conversion lift is significant at α = 0.05 **and** the late repayment rate stays below 5%, the risk team's ceiling.

## 5. Data design (synthetic, with planted truth)

**Why synthetic:** real lending data isn't public. Planting known effects lets us *prove* the analysis is right. That is a stronger story than "I downloaded a Kaggle CSV."

**Size:** ~40,000 users, 4-week test, ~20,000 per arm. This comes from the power analysis: 12% baseline conversion, 8% relative minimum detectable effect, 80% power → ~18,600 per arm.

**Tables**
- `users`: user_id, signup_date, country, platform (iOS/Android), is_new_user, pre_period_spend
- `assignments`: user_id, variant, assigned_at
- `checkout_events`: event_id, user_id, event_time, event_type (view_checkout / purchase), app_version
- `orders`: order_id, user_id, order_time, amount, payment_method, refunded
- `repayments`: order_id, instalment_no, due_date, paid_date (null = missed)

**Planted effects (the "answer key", kept in `config/ground_truth.yaml`)**
1. **Overall:** conversion 12.0% → ~13.6% (+13% relative).
2. **Segment trade-off:** the biggest lift (+22%) comes from **new users**, and they are also the ones with high late repayment (~10%). Returning users get a smaller but still significant lift (+10%) and stay safe (~2.5%). Overall late rate ~5.3% fails the 5% ceiling.
   → The right answer is not just "ship". It is "ship to returning users, iterate for new users (e.g. lower limit)".
3. **Data bug:** on 2 days, one Android app version fails to log treatment checkout views. The sample ratio mismatch check should catch it, and we exclude those days with a written reason.
4. **Noise:** a few duplicate events and some test accounts, to be cleaned in SQL.

## 6. Analysis plan (the steps, in order)

1. **Pre-registration** (`docs/01_preregistration.md`, written *before* analysis): hypothesis, metrics, power calculation, decision rule.
2. **Data quality checks** (SQL): duplicates, nulls, test accounts, events outside the test window.
3. **Sanity checks:** sample ratio mismatch (chi-square), pre-period balance between arms. Find and handle the planted bug.
4. **Primary result:** two-proportion z-test, absolute and relative lift, 95% confidence interval.
5. **Secondary and guardrails:** Welch's t-test or bootstrap for order value; late repayment rate vs. the 5% ceiling.
6. **Segments:** new vs. returning, platform, country, with Holm correction because we test several segments.
7. **Ground-truth check:** compare our estimates with the planted values. Did we recover them?
8. **Recommendation:** decision memo.

## 7. AI-first workflow (core feature, not decoration)

- An AI assistant takes the first pass at each SQL query and stats function.
- Every AI output is checked by (a) an independent pandas calculation in `tests/` and (b) the planted ground truth.
- `AI_LOG.md` records each case: the task, what the AI produced, what was wrong (e.g. wrong denominator, counting events instead of users, forgetting to dedupe), and how it was caught.
- Interview line: *"The AI got the conversion denominator wrong in 2 of 6 queries. Here's how my tests caught it."*

## 8. Deliverables

| File | Audience | What it is |
|---|---|---|
| `README.md` | Recruiter (2 min) | Headline result, one chart, links |
| `docs/decision_memo.md` (+ PDF) | Product manager | One page, no jargon: what we tested, what happened, what to do, risks |
| `notebooks/analysis.ipynb` | Analyst / interviewer | Full analysis, readable top to bottom |
| `app/dashboard.py` | Stakeholder | Streamlit page: metrics, CIs, segment table, guardrail status |
| `AI_LOG.md` | Hiring manager | Evidence of working with AI critically |

## 9. Tech stack

Python 3.11 · DuckDB (SQL) · pandas · scipy + statsmodels · matplotlib/plotly · Streamlit · pytest · Makefile.
Everything is free, local and installs with `pip install -r requirements.txt`.

## 10. Repo layout

```
checkout-credit-ab-test/
├── README.md
├── PLAN.md
├── AI_LOG.md
├── Makefile                 # make data / make analyse / make test / make app
├── requirements.txt
├── config/
│   ├── experiment.yaml      # product name, currency, dates, alpha, MDE
│   └── ground_truth.yaml    # planted effects (the answer key)
├── src/
│   ├── generate_data.py     # synthetic data → data/*.parquet
│   ├── stats.py             # power, z-test, CI, SRM, Holm
│   └── report.py            # writes results.json + charts
├── sql/
│   ├── 01_clean.sql
│   ├── 02_metrics.sql
│   └── 03_segments.sql
├── notebooks/analysis.ipynb
├── app/dashboard.py
├── tests/                   # SQL vs pandas, stats vs known answers, ground-truth recovery
└── docs/
    ├── 01_preregistration.md
    └── decision_memo.md
```

## 11. Milestones

| # | Milestone | Done when |
|---|---|---|
| 1 | Setup + pre-registration | Config files and pre-registration written; power calc in code |
| 2 | Data generator | `make data` produces all tables; planted effects verified by a test |
| 3 | SQL layer | Clean + metric queries match pandas in tests |
| 4 | Stats + sanity checks | SRM catches the bug; primary/guardrail/segment results in `results.json` |
| 5 | Notebook + charts | Notebook runs top to bottom with no errors |
| 6 | Memo + dashboard | Memo fits one page; dashboard runs locally |
| 7 | Polish | README with headline + chart, AI_LOG filled, fresh-clone `make all` works, pushed to GitHub |

## 12. Reusing it for different roles

- **Data / product analyst:** lead with the decision memo and segment trade-off.
- **Fintech / banking:** lead with the repayment guardrail and risk ceiling.
- **Data science:** lead with power analysis, multiple testing, ground-truth recovery (+ CUPED stretch).
- **AI-focused teams:** lead with `AI_LOG.md` and the verification tests.

The product name, currency and market live in `config/experiment.yaml`, so the story can be re-skinned (e.g. "free delivery threshold" for e-commerce) without touching the analysis code.

## 13. Open decisions

- Fictional product name (default: "Kopi Pay")
- Dashboard tool: Streamlit (default) vs. Looker Studio / Tableau Public
- Whether to attempt the CUPED stretch goal
