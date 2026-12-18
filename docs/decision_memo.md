# Decision memo: "Pay in 3" at checkout

**To:** Product, Risk · **Experiment:** EXP-001, 5 Jan – 1 Feb 2026 · **Users analysed:** 38,693

## Recommendation
**Turn on Pay in 3 for returning users now. Hold it for new users** until the offer is redesigned
and re-tested. Rolling it out to everyone would breach the risk team's 5% late-repayment limit.

## What we tested
Half of the users who reached checkout were offered "Pay in 3" (three 0%-interest instalments). The other
half saw the normal checkout. We measured how many went on to buy, and how many Pay in 3 users missed a repayment.

## What we found
1. **More people buy.** Checkout conversion rose from **12.3% to 14.0%**, a **+13.5%** relative lift
   (likely range +8% to +19%). Order values also rose about **6%** (MYR 85 → 90). Refunds did not change.
2. **Almost 3 in 10 buyers used it.** 28.7% of treatment buyers chose Pay in 3.
3. **But repayment risk is too high overall.** 5.7% of Pay in 3 users missed a repayment within 30 days.
   Allowing for chance, it could be as high as 7.2%, above the 5% limit.
4. **The risk is almost all from new users.**

| | Lift in buyers | Missed a repayment | Worst case* | Within 5% limit? |
|---|---|---|---|---|
| **Returning users** (70% of traffic) | **+12.6%** | **2.5%** (13 of 517) | 3.9% | **Yes** |
| New users (30% of traffic) | +16.0% | 11.9% (32 of 269) | 15.5% | No |
| Everyone | +13.5% | 5.7% (45 of 786) | 7.2% | No |

<small>*Upper end of a one-sided 95% confidence bound. We only pass a segment if we are confident it is under 5%.</small>

## What it's worth (estimate)
For returning users alone, about **1,050 people reach checkout each day**. A +1.7 percentage-point lift means
roughly **500 extra buyers a month** (range ~250–800), or **~MYR 45k extra sales a month** at today's order value.
At their 2.5% rate, about **30 Pay in 3 users a month** would miss a repayment.

## Next steps
1. **Product:** enable Pay in 3 for returning users (account older than 30 days).
2. **Risk + Product:** redesign for new users. Options: a lower first limit, ID verification, or
   unlocking after a first normal purchase. Then run a new test with the same 5% limit.
3. **Analytics:** monitor late repayments for returning users weekly. Alert if they pass 4%.

## How much to trust this
- **A tracking bug was found and fixed before any result was read.** Android app 4.12.0 (live 14–17 Jan) did
  not record checkout visits for the Pay in 3 group. Those users were removed from *both* groups. The result
  is the same if those four days are dropped entirely.
- Results were judged against rules written down **before** the test (see the pre-registration).
- **Not covered:** repayments beyond 30 days, whether the lift fades once the feature is no longer new, and the
  effect on users who never reach checkout.

<small>Full analysis: `notebooks/analysis.ipynb` · Numbers: `reports/results.json` · Plan: `docs/01_preregistration.md`</small>
