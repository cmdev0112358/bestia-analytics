# Scientific audit of Bestia final_campaign_02

## Scope and reproducibility

This is an offline audit of the completed 23 December 2026 design. No draws were generated and no simulation tests were run. All outputs live under audit/. From the project root, using the existing virtual environment, the following commands reproduce the numerical deliverables and checks. The two Markdown documents are human interpretations of this snapshot.

```powershell
.\.venv\Scripts\python.exe -B -m audit.verify
.\.venv\Scripts\python.exe -B -m audit.boundaries
.\.venv\Scripts\python.exe -B -m audit.analyze
.\.venv\Scripts\python.exe -B -m audit.review
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider audit
.\.venv\Scripts\python.exe -B -m ruff check --no-cache audit
```

The verifier uses up to four local workers for reading and arithmetic. It imports the launcher's configuration builder and read-only decompressor, never its execution or recovery routines that could write files. Matching Python and source versions are required for exact export comparison. The first step writes compact derived batch summaries under verified/ with hashes in integrity.json. A discrepancy stops execution with a diagnostic. Only consume outputs after successful completion of all steps. boundaries.json reports literal numerical excursions. audit_summary.json includes the checks, exact weights, both decision scopes, numerical distributions, costs and selected extremes. The CSV files support independent analysis. No dashboard code is included.

## Chain of evidence and design

The index references campaign SHA-256 `22528248c0ce683744ce436fa3a7a5ab241c303fbc3f87e3de5508dedef03479`. All 180 expected directories, their exact inventories, launcher digest, reconstructed metadata including listed source fingerprints, index entries, completion records and four file hashes per batch agree. All 37,800 compressed class checkpoints pass decompression, payload digest, stage allocation, mode and history checks. No missing or extra batches, duplicate export keys, incomplete files or corrupted records were detected. These are consistency checks. Local hashes alone cannot prove provenance or the chronological order of past events.

The grid covers N from 5 through 10, all 45 (N, declaration position) pairs, dealer 0, evaluated seat position modulo N, usual, high, mixed and mixed_high. All lineups use H4 for trick play. The fixed table seed 2026122312 gives the prefix of baseline, cautious, cautious, aggressive, aggressive, cautious, cautious, aggressive, baseline, baseline by seat. Mixed profiles use those types. Styles are not independently redrawn at each table. Adaptive extras are zero throughout, despite generic wording about a possible top-up in metadata. Each of the 105 class weights agrees with independent combinatorial counts over the 40 indicators. Their sum is 40 times C(39,3) = 365,560. Classes pool exact hands.

### What the counters mean

| Quantity | Training | Independent validation | Total |
|---|---:|---:|---:|
| Class allocations per stage | 18,900 | 18,900 | 37,800 stage files |
| Draws per allocation | 250 | 2,500 | 2,750 |
| Profile-specific draws | 4,725,000 | 47,250,000 | 51,975,000 |
| Mode-specific observations | 9,450,000 | 94,500,000 | 103,950,000 |
| Plan outcomes including cancellations | 42,525,000 | 425,250,000 | 467,775,000 |
| Canceled outcomes | 598,707 | 5,954,459 | 6,553,166 |
| Played outcomes | 41,926,293 | 419,295,541 | 461,221,834 |
| Evaluated player active | 25,590,664 | 255,905,949 | 281,496,613 |
| Within-mode paired differences | 75,600,000 | 756,000,000 | 831,600,000 |

Each draw contributes four Mode A outcomes (fold, few, redeal, keep) and five Mode B outcomes (those four plus H3). The factor nine accounts for the earlier round estimate exactly. Each draw also supplies C(4,2) + C(5,2) = 16 dependent differences. Only played outcomes have three tricks. The number of evaluated arms is fixed even when no one declares or different plans lead to the same decision.

Training seed 2026122321 and validation seed 2026122322 are distinct. The stream identifier includes stage, table, dealer, evaluated seat, hand class, fixed cards, 64-draw block, stream kind and relevant seat. This supports independent held-out sampling under the pseudorandom model. The same cards, deal and seat uniforms are shared across modes, plans and all four profiles. There are 12,993,750 base trial addresses after removing the profile multiplier. These are not guaranteed unique physical deals. There is no independent replication across profiles. Counts reconcile to the schedule and checkpoint moments. Without a trial ledger, individual historical random draws and actual execution order cannot be independently authenticated.

Per phase the 37,800 all-history mode and class cells give 170,100 action estimates and 302,400 pair estimates before subdivisions. Prior counts partition each cell. The theoretical 168,000 history slots include unobserved counts, since position p permits counts 0 through p-1. Position 1 duplicates the all-history data at prior 0. None of these summaries adds draws. There are 152,988 observed training history cells and 161,970 validation cells. The exports also contain 1,944 training and 1,956 validation population summaries across both modes, including all-history rows. In total 394,458 summaries produce 1,775,061 action rows and 3,155,664 pair rows. The campaign occupies 4,168,545,945 bytes including 226,653,435 bytes of checkpoints.

## Numerical and logical audit

For every history bucket the verifier checks positive integer counters, legal plan sets, matching mode counts, prior and final declaration bounds, first caller and leader feasibility, active seats, no single active player, cancellations, redeal outcomes, exchange counts, H3 discard labels and aggregate card conservation. The pool begins at 39 - 3N and loses exchange cards and three or four cards per accepted redeal. Unavailable opportunities are distinct from refusals. Cancellation or nonparticipation contributes zero. The active trick histogram determines integer thirds of payoff (-3, 1, 2, 3). The audit checks first and second moments of every difference, integrality, nonnegative variance and covariance bounds.

The audit reuses the production summary and selection functions to reconstruct every CSV field, including event dictionaries, nulls, order, original paired screens, inherited choices and flags. It separately reconstructs metric means and SEs from counts and pair moments. This checks the arithmetic independently of the export path. EV = mean tricks / 3 minus unconditional bestia risk. Risk = participation times active risk. The four active trick probabilities sum to one where defined. Conditional means require participation. A singleton has no estimated SE. A population measure is a ratio of sums weighted by physical class size times eligible fraction, with residual variance across independent strata. The row counts themselves are unweighted. No nonfinite values, invalid probabilities, negative SEs, illegal plan labels, unexplained integer discrepancies or inconsistent frozen choices were detected. No confidence interval endpoints were stored in the campaign. The audit checks its own interval construction.

Literal boundary checks found 3,085 EV and 4,045 active EV excursions, 7 trick and 23 active trick excursions and one paired difference excursion. These 7,161 fields exceed a limit by at most 4.45e-16. The exact integer moments are admissible. There are also 60 positive SE fields below 1e-12, all at effective size below 100. In n10_p09_high and n10_p10_high, two equal outcomes in separate strata exposed cancellation error in the audit's first independent variance expression. Its apparent SE reached 4.06e-8. Rewriting the residual numerator as n(mQ-S squared) + (n-m)(S-m mu) squared, divided by m for eligible count m > 0, avoids the subtraction of nearly equal floating point terms. The full recheck passed. Original values remain untouched. Treat these excursions as representation effects and flag tiny samples regardless of SE.

Checks cover what is recorded. An aggregate cannot establish card uniqueness on each deal, legal overtaking on each trick, actual private information boundaries, individual opponents' settlements, exact discard optimality, or pot and dealer transitions. No claim is made that every individual play was independently verified.
## Statistical design and classification

We evaluate two different frozen maps. The all-history map knows the hand class and scenario but ignores the count of earlier declarations. The conditional map additionally knows that count. Of 168,000 conditional slots, 152,784 occur in both stages, 9,186 only in validation, 204 only in training and 5,826 in neither. Validation-only histories inherit the all-history training decision. They account for 0.059% of estimated play opportunities. No validation evidence exists for 6,030 slots. The missing slots are explicitly retained with zero observed frequency and no EV. Zero observed frequency does not prove impossibility.

The 250 and 2,500 samples apply to each class allocation **before** splitting by history. Across observed validation history cells, median training and validation counts are 49 and 487. Their fifth percentiles are zero and six. Only 1.37% of estimated opportunity mass has fewer than 100 validation observations, yet 56.23% has fewer than 100 training examples. Sparse histories are a selection problem even where validation is reasonably precise.

### Estimands and intervals

For a frozen winner and a rival, let D be the payoff difference on a matched trial. The audit uses the stored first and second moments of D. Its SE is the sample standard deviation of D divided by sqrt(n), including the covariance term. Neither independent marginal errors nor overlap of marginal intervals are used for decisions. Mean differences in the CSV are oriented in favor of the frozen choice. The challenger is the highest validation EV among distinct rivals. The descriptive top two validation plans can include aliases. Their selection on these data precludes treating their ordinary interval as confirmatory.

For class-level held-out EV and tricks the audit reports pointwise normal 95% limits at mean plus or minus 1.96 SE when SE is positive. These can extend beyond support, are illustrative in sparse cells and are omitted with zero or missing SE. Risk has a pointwise Wilson interval using the full eligible count. A generic Wilson upper endpoint for zero events in 2,500 is 0.00153. Fold risk and EV are exactly zero by rule. Conditional active metrics use the active denominator. A narrow or zero estimated SE cannot exclude rare unobserved events. No Wilson interval for a stratified population ratio is implied.

Among all-history plans with any participation, the median and 95th percentile SEs are 0.01237 and 0.01464 pot for EV, 0.00916 and 0.00998 for risk, and 0.01228 and 0.01683 tricks. Typical pointwise half-widths are about 0.0243 pot, 1.79 percentage points and 0.0241 tricks. The winner's median EV SE is zero because fold is common. Its 95th percentile is 0.01344 versus 0.04235 in training. For the frozen choice versus its observed challenger, the median paired SE is 0.00802 before and 0.02265 after conditioning. The observed top-two median gap falls from 0.08813 to 0.02656. These summaries include sample ties and correlated cells.

### Rules for the audit labels

The original training winner, pass/declare candidates and screens are retained. The audit labels measure evidence **for** the frozen choice among tested plans. We collapse only rule-proven equivalents. With at least three prior declarations, few and fold coincide. If prior plus remaining callers is at most two, few and redeal coincide. Last to act with no earlier call, all pass plans cancel. If trumps and non-trump Assi and Tre occupy all three slots, H3 cannot change the hand and is identical to keep. Sample ties alone do not establish equivalence. The entry grade compares the same frozen plan only to opposite-side rivals. It is not a test of the best reselected action in each family.

For k distinct contrasts against the frozen plan, d denotes its sample advantage, s the paired SE, and R the width of the support of D. Use R = 2 against a deterministic zero or R = 4 otherwise. Under the assumed independent trials within a class and conditional history, a two-sided empirical Bernstein radius is

```
L = log(4k / 0.05)
h = sqrt(2L) s + 7 R L / (3(n-1))
```

This applies the bounded sample-variance inequality of Maurer and Pontil (2009, Theorem 4) to both signs with a union bound. Training independence permits treating the plan as fixed. Conditioning on the number of eligible trials leaves IID draws from that history under the model. The same argument does not justify treating repeated profiles or overlapping summaries as independent.

1. **INSUFFICIENT INFORMATION** applies below 100 observed validation draws, including unseen histories. This is a reporting threshold inherited from the project.
2. **HIGH CONFIDENCE** requires d > h against every distinct rival. This is a conservative simultaneous 95% within-cell screen.
3. **MODERATE CONFIDENCE** requires every d to exceed the two-sided normal Bonferroni threshold z(1 - 0.025/k) s, with positive SE and at least ten nonzero pairs guaranteed by sum(D squared) / (R/2) squared. The support guard is a heuristic. This grade relies on approximate normality.
4. **LOW CONFIDENCE** clears every ordinary 1.96 positive SE threshold but fails stronger screens.
5. **STATISTICALLY INCONCLUSIVE** is the remaining lack of support for superiority. Importantly, check regret_lower before interpreting this as a tie. A strictly positive lower bound flags evidence **against** the recommendation. There are 109 such all-history and 460 conditional cells. They should show an explicit warning.

For maximum possible advantage of a rival over the frozen plan, take the largest of zero and -d plus or minus h across rivals, respecting payoff support. The lower and upper values form the regret interval. This is not an interval for the EV of the observed runner-up. The 0.01 pot threshold is an audit convention for economic relevance, unrelated to the 5% statistical threshold. A change of 0.01 corresponds to one cent per euro of pot. It is not a bankroll or utility model.

### Evidence by scope

| Plan support | All-history cells | Cell % | Physical % | Conditional slots | Slot % | Physical % |
|---|---:|---:|---:|---:|---:|---:|
| High | 30,255 | 80.04 | 75.33 | 84,186 | 50.11 | 69.68 |
| Moderate | 4,036 | 10.68 | 13.34 | 21,062 | 12.54 | 16.15 |
| Low | 560 | 1.48 | 2.00 | 4,496 | 2.68 | 3.74 |
| Inconclusive or opposed | 2,949 | 7.80 | 9.33 | 15,874 | 9.45 | 9.05 |
| Insufficient | 0 | 0 | 0 | 42,382 | 25.23 | 1.37 |

High plus moderate covers 34,291 of 37,800 and 105,248 of 168,000, or 88.67% and 85.83% by physical mass. For entry alone the corresponding counts are 36,625 and 117,211, covering 98.69% and 96.40% of mass. See reliability_by_group.csv for counts, raw percentages and physical percentages by N, position, position within N, hand, mode, opponent profile, prior and action. The original unadjusted screens both pass 31,278 and 69,610 cells. They treat zero-SE ties differently.

These grades do not guarantee simultaneous correctness of thousands of recommendations. Replacing L by log(4k times 205800 / 0.05) for a conservative family-wide plan check leaves 22,533 and 48,986 passes. That check covers plan comparisons only. No independence across cells is required by the union bound. Scenario rankings, selected examples and refinement targets are exploratory.

The frozen choice reaches the observed best set in 36,422 all-history and 147,263 observed conditional cells, or 95.70% and 95.46% by mass. This is agreement on one holdout, not the probability of selecting the true optimum. A validation rival beats it by more than 0.01 in 617 and 12,821 cells, covering 1.47% and 2.84% of mass. In 56 and 351 cells the conservative lower loss bound exceeds 0.01, covering only 0.091% and 0.157%. The upper loss bound is at most 0.01 for 84.71% and 73.53% of mass. The observed top two differ by at most 0.01 for 14.09% and 30.08% of mass. Very small differences and genuine uncertainty must be displayed separately.
## Strategic interpretation

### Weights and selection

Within each of 360 table-position-profile-mode combinations use W / 365560 for each hand. For conditional decisions multiply by observed validation frequency n / 2500. Average the 360 combinations equally. Larger tables have more positions and thus more weight. The mix is a design convention, not a measured distribution of games. Equal-cell comparisons give every observed label the same weight. In the JSON, counts contain sums for continuous measures, equal divides by all grid slots and weighted uses normalized physical mass. Use strategy_by_group.csv for equal means restricted to observed slots. H3 and exchange statistics there use only Mode B. Interpret each dimension separately.

The all-history map has mean validation EV 0.12311 per equally weighted class cell but 0.05527 with physical hands. The conditional map gives 0.10582 across observed cells versus 0.05419 with physical hands and histories. The common no-trump class without outside Asso or Tre alone weighs 22.15%. Averaging broadly over rare strong classes gives a misleading view of actual opportunities.

Physical training EV of the all-history winner is 0.05592, about 0.00065 above validation. Conditional training minus validation using matched histories at validation weights contributes 0.00291, excluding the 0.059% of mass with no training match. Both are consistent with winner selection optimism. A single training split cannot estimate repeat-selection probabilities or decompose all model and sampling errors. Maximizing again on validation would inflate estimated performance. The descriptive gain of the validation maximum over the frozen choice is 0.00043 and 0.00180 by mass.

policy_comparison.csv recombines integer first and second moments for the two frozen maps within each hand, summing over disjoint prior counts. It also recombines their paired differences from the corresponding within-history plan pairs. Each class contributes its sample variance divided by 2,500 times squared physical weight. The median SE of the EV difference across designs is 0.000192. Conditional minus all-history averages -0.001082 pot, with 275 negative, 37 positive and 48 zero differences. In 246 designs the negative difference exceeds 1.96 paired SEs, versus 13 positive. These are pointwise diagnostics, with overlapping random inputs across designs. Extra information can help, but the fitted split policy often pays for estimating more choices from the same small training sample. This does not show that public information is intrinsically harmful.

### What changes the decision

| Scenario | Frozen all-history EV | Plan supported by physical mass | Entry supported by physical mass |
|---|---:|---:|---:|
| 5 players | 0.07801 | 97.61% | 97.64% |
| 6 | 0.06586 | 97.87% | 98.11% |
| 7 | 0.05819 | 98.63% | 98.68% |
| 8 | 0.05220 | 98.43% | 98.96% |
| 9 | 0.04777 | 89.05% | 99.04% |
| 10 | 0.04470 | 63.58% | 99.04% |
| Mode A | 0.05840 | 94.79% | 98.76% |
| Mode B | 0.05214 | 82.56% | 98.62% |
| usual | 0.05198 | 81.47% | 98.82% |
| high | 0.05708 | 94.13% | 98.75% |
| mixed | 0.05367 | 84.72% | 98.58% |
| mixed_high | 0.05834 | 94.38% | 98.61% |

- **Position.** Last position exceeds first in every table-size mean. At five players the change is 0.06883 to 0.08668. At ten it is 0.03684 to 0.05289. Seat order, opponent composition, initiative and finite card availability can all change together. No causal effect is isolated.
- **Hand strength.** Comparing keep throughout, three trumps headed by Asso average 0.88262 pot and 2.648 tricks. Two trumps headed by Asso plus a side Asso average 0.75022. No trump and no side Asso or Tre averages -0.94502 on keep and approximately -0.00040 under the frozen choices. Two trumps headed by Re with an outside Tre fall from 0.44147 to 0.11344 across table sizes. See sensitivity.json.
- **Extremes.** The strongest frozen all-history result is 0.96053 for three trumps headed by Asso, N=5, position 5, mixed_high, A. The lowest is -0.14160 for one Cavallo trump, side Asso and Tre, N=5, position 4, usual, A, on keep. Folding would have paid zero. The largest observed all-history reversal is 0.15000 at N=6, position 5, mixed, A, two trumps headed by Sei and a side Tre, frozen fold. Extremes selected across many cells are vulnerable to selection bias.
- **Plan frequencies.** The all-history frequencies by physical mass are fold 82.22%, few 3.24%, redeal 0%, keep 9.06%, H3 5.47%. Conditional frequencies are 82.57%, 2.72%, 0.084%, 9.31%, 5.32%. Actual participation is 14.60% and 14.86%. Unconditional bestia risk is 1.256% and 1.408%, mean tricks 0.20349 and 0.20481. The risk among participating trials is approximately 8.60% and 9.48%, calculated as a ratio of weighted totals.
- **Pass and redeal.** Fold is supported in 23,210 all-history cells, including three side Assi without trump at N=8, position 4, high, A. Few requests only with one or two final declarers when eligible. At large tables this can make few observationally close to fold. Only 18 of 715 all-history few selections have positive validation EV. The strongest observed conditional few advantage over a distinct rival with at least 100 draws is 0.03768 with SE 0.02357 at N=9, position 9, mixed_high, B, prior 1, one Cinque trump and outside Asso and Tre. Only 10 of 115 trials participate. No frozen few or redeal choice clears high or moderate plan support. Requesting whenever possible has mean EV -0.47665 across physical opportunities. This is not a proof against every redeal given additional information at request time.
- **Exchanges.** The Mode B H3 plan discards zero, one and two cards in 22.15%, 45.35% and 32.50% of physically weighted opportunities when evaluated throughout. It replaces weak non-trumps below Fante subject to capacity. At N=5, position 5, mixed_high, B, one Tre trump without side Asso or Tre gives 0.14533 on H3 with high support. On opportunities where training selects H3, validation EV averages 0.36155 against keep at 0.29359. The campaign never tested every possible fixed discard. Event counts alone cannot rank exact exchanges. H7 handles the separate four-card redeal discard.
- **Profiles and modes.** High generally lowers opponents' declaration and request probabilities relative to usual. It is not a higher-aggression setting. Mixed variants tilt interior probabilities down or up by 20% of the distance to the endpoint for cautious or aggressive seats. The frozen plan changes across profiles in 845 of 9,450 matched all-history groups and entry side in 335. Two trumps headed by Fante and one outside Asso have the largest mean profile EV range, 0.06467. Entry changes across modes in 1,544 of 18,900 allocations. Exchange opportunities affect opponents too. No saved cross-profile or cross-mode products support a paired SE for those differences. These patterns depend on assumed behavior, H4, and the particular lineup.

## Further work and cost

No new simulation is needed for an exploratory dashboard. Targeted review is justified before turning the output into prescriptive advice. Costs below scale the supplied wall time 59,771 seconds by additional profile-specific draws divided by 51,975,000. The implied throughput is about 870 draws per second across the original machine. Assume all nine arms, similar hardware and occupancy. Subset overhead, table mix and absent tooling for selective continuation can change elapsed time. These are compute estimates, not launch instructions.

| Option | Estimated time | Expected benefit or limitation |
|---|---:|---|
| Keep current data | 0 | Suitable for most entry and many plan comparisons with warnings |
| Add 750 training draws in 100 class allocations | 1 min 26 s | Four times training would halve fixed-contrast training SE. Changed choices require fresh validation |
| Fresh 2,500 validation draws in 100 allocations | 4 min 48 s | Independent check of selected cases at comparable precision |
| Add 7,500 validation draws in 100 allocations | 14 min 23 s | Pooled 10,000 would halve SE under fixed sampling. A separate 7,500-only holdout gives about 0.58 times the current SE |
| Fresh 1,000 training and 10,000 validation in 100 or 500 allocations | 21 min 05 s or 1 h 45 min 25 s | Approximately half both fixed-comparison SEs with a clean split |
| Add 7,500 validation everywhere | 45 h 17 min | Expensive, leaves noisy training choices unchanged |
| Fresh 1,000 and 10,000 throughout | 66 h 24 min 44 s | Four times total cost, unlikely to resolve structural ties or model uncertainty |

refinement_candidates.csv ranks 6,974 distinct allocations showing an unsupported frozen choice with observed loss over 0.01. Priority is estimated opportunity mass times excess observed loss. Keep only the largest trigger per allocation because both modes and all histories would be collected together. The first 100 and 500 account for 30.0% and 59.7% of summed scores. This is a ranking, not an estimate of recoverable EV. A low training count or positive lower loss bound suggests training review. Other cases warrant checking the frozen choice. The leading example is N=5, position 5, mixed_high, A, no trump, no Asso and one Tre, prior 1. Training selected few in 60 examples. Validation on 667 gives -0.25737 versus fold, paired SE 0.03020 and lower loss bound 0.12558.

uncertainty_candidates.csv separately ranks 7,046 allocations where the frozen plan is still at least tied in the sample but lacks high or moderate support, n >= 100 and upper loss exceeds 0.01. It uses mass times excess upper loss. A wide bound is not expected loss. The first case is N=10, position 9, usual, A, no trump or outside Asso or Tre, prior 2. Few leads fold by only 0.00269 with paired SE 0.01597. Lists can overlap by allocation. Deduplicate across lists. Extremely rare histories may remain sparse even with four times as many draws.

Predeclare a small target set, outcomes, practical thresholds and correction family before any future run. For retraining use fresh independent seeds and freeze choices before a new validation stage. Do not select on the present validation outcomes and then treat pooled estimates as a new independent confirmation. Doubling precision is a square-root scaling expectation for fixed contrasts, not a guarantee of twice as many reliable decisions.

**Recommendation: READY FOR DASHBOARD WITH UNCERTAINTY WARNINGS.** Use the decision-level grades, separate entry and plan evidence, flag contradicted plans and rare histories, and keep the original estimates immutable. See DASHBOARD_READINESS.md for the loading and presentation contract.

