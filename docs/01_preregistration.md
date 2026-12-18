# Pre-registration: EXP-001 "Pay in 3" at checkout

> Written **before** any experiment data was generated or analysed. After the test starts, this file
> may only gain an "Amendments" section at the bottom, with dates and reasons. Nothing above it changes.
>
> Numbers come from `config/experiment.yaml` and `reports/power_analysis.json` (`make power`).

## 1. Background
Kopi Pay is a fictional mobile wallet in Malaysia, Singapore and Indonesia. Many users reach
checkout and leave, especially on larger orders. Product wants to know whether offering
**"Pay in 3" (three 0%-interest instalments)** at checkout gets more people to complete a purchase.
The risk team's worry is that easier credit brings more missed repayments.

## 2. Hypothesis
- **H0:** Pay in 3 does not change checkout conversion.
- **H1:** Pay in 3 changes checkout conversion. The test is two-sided, but we only ship on an increase.

## 3. Design
| Item | Value |
|---|---|
| Unit of randomisation | User (a user always sees the same version) |
| Who is eligible | Users who view checkout during the test window |
| Split | 50% control / 50% treatment |
| Start | 2026-01-05 (Monday) |
| Length | 28 days, four full weeks, so each weekday appears four times |
| Significance level | α = 0.05, two-sided |
| Power | 80% |

## 4. Metrics
| Type | Metric | Definition | Test |
|---|---|---|---|
| **Primary** | Checkout conversion | users with ≥1 purchase ÷ users who viewed checkout | Two-proportion z-test, 95% CI on the difference |
| Secondary | Average order value | mean order amount among purchasers | Welch's t-test (bootstrap CI as a check, since spend is skewed) |
| Secondary | Pay in 3 uptake | treatment purchasers using Pay in 3 ÷ treatment purchasers | Descriptive, 95% CI |
| **Guardrail** | Late repayment rate | Pay in 3 users with ≥1 instalment that was due within 30 days of their first Pay in 3 order and still unpaid at the data snapshot (test end + 30 days) ÷ Pay in 3 users. Instalments not yet due do **not** count as missed. | Upper bound of one-sided 95% Wilson interval must be **< 5%** |
| Guardrail | Refund rate | refunded orders ÷ orders | Treatment must not be significantly higher (α = 0.05) |

Secondary metrics help explain the result. They cannot turn a failed primary into a "ship".

## 5. Sample size
- Baseline conversion: **12.0%** (8 weeks before the test)
- Smallest lift worth shipping: **+8% relative** (12.0% → 12.96%)
- Required: **18,604 users per arm, 37,208 total**
- Expected traffic: about 1,500 new eligible users per day, so at least **25 days**
- Planned: 28 days, about 42,000 users. At this size the smallest detectable lift is **+7.5%** relative.

We do **not** stop early on a good-looking result, and we do not peek at significance before day 28.

## 6. Checks before reading any result
1. **Data quality:** remove duplicate events, internal test accounts and events outside the test window.
2. **Sample ratio mismatch (SRM):** chi-square test of users per arm against 50/50. If p < 0.001,
   **stop and investigate before reading any metric**. Look for the cause by day, platform and app version.
   Excluding data is allowed only with a written root cause, recorded under Amendments.
3. **Balance:** pre-test spend and the new-user share should be similar between arms.

## 7. Segments (planned in advance)
New vs. returning users, iOS vs. Android, country (MY / SG / ID).
These help explain the result but cannot rescue a failed overall test. P-values are adjusted with the
**Holm** correction across all segment tests.

## 8. Decision rule
| Outcome | Decision |
|---|---|
| Conversion up significantly **and** both guardrails pass | **Ship** to everyone |
| Conversion up significantly, late-repayment guardrail **fails** overall but passes in a planned segment | **Ship to that segment only**, and redesign for the rest (e.g. lower limit) |
| Conversion up significantly, guardrail fails everywhere | **Don't ship**. Rework the risk controls and test again |
| No significant change in conversion | **Don't ship**. Report the confidence interval so we know what effect sizes are ruled out |
| Conversion down significantly | **Don't ship** |

## 9. What this test cannot tell us
- Long-term repayment behaviour beyond 30 days
- Novelty effects that fade after the first month
- The effect on users who never reach checkout

## Amendments

### Amendment 1 (2026-12-18): logging bug on Android 4.12.0, exclusion of that app version
**Written after the split check failed and before any metric was looked at.**

**What happened.** The split check on analysed users failed: control 20,748 vs treatment 19,612,
χ² = 31.97, **p = 1.6 × 10⁻⁸** (threshold 0.001). The analysis script stopped without reporting metrics.

**Investigation** (`python -m src.analyse --diagnose`):
| Evidence | Finding |
|---|---|
| Split by stage | Assignment log is balanced (p = 0.03, above threshold). All 1,602 missing treatment users drop out between *assigned* and *viewed checkout*. Control loses none. |
| Split by day | Treatment share is ~32% on **Jan 14–17** only. Every other day is 48–54%. |
| Split by app version | **Android 4.12.0**: 1,602 treatment users assigned, **0** with a checkout view. Control on 4.12.0: 1,667 of 1,667. Every other version is balanced at every stage. |
| Purchases without a view | 229 users, **all** treatment + Android 4.12.0. They did reach checkout and buy, so the view event was lost, not the user. |

**Root cause.** App version 4.12.0 (rolled out Jan 14, replaced by hotfix 4.12.1 on Jan 18) does not
send the `checkout_view` event for users in the treatment group. Because exposure is defined by that
event, those users silently left the denominator. Conversion for treatment would look inflated.

**Decision.** Exclude **all users on Android 4.12.0, in both groups** (`config/experiment.yaml →
analysis.exclusions.app_versions`). App version is fixed before a user sees the test, so it cannot
be affected by the treatment, and removing it from both groups keeps the comparison fair.
This removes 1,667 control users and leaves ~38,700 users, **above** the 37,208 required.

**Alternative considered.** Exclude everyone assigned Jan 14–17 (both groups). This is more
conservative but drops ~5,500 users (below the required sample). It is run as a **sensitivity check**.
The conclusion is only trusted if both give the same decision.

**Effect on the plan.** Metrics, tests, segments and the decision rule are unchanged.

**Result of the split check after exclusion.** p = 0.007, above the 0.001 threshold, so the analysis
proceeds. The remaining imbalance is already present in the server-side assignment log (treatment
+466 users, p = 0.02), with no pattern by day, platform or app version, so it is treated as chance.
Pre-treatment balance is fine: spend before the test p = 0.73, new-user share p = 0.67, Android share p = 0.27.
