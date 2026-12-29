# Do the learned models work on designs they have not seen?

Every model is judged on whole designs that were kept away from it. The result depends strongly on **what** is unseen, so this page is ordered by
that question. Tables and commands: [benchmarks](../benchmarks/README.md). What the data is and who has looked at it: [audit](ENGINEERING_INTELLIGENCE_AUDIT.md).

## Verdict

- **Against the solver, on unseen cell counts: yes.** Plate theory with a learned correction is off by 0.18% in deflection, 22 times less than plate theory alone, in all 20 splits.
- **On new lattice patterns: no.** Neither the graph network nor the tables beat plate theory reliably.
- **Outside the range: not reliably.** Some learned models are worse than the formula.
- **Against measurements: poorly.** The best model is off by 16% on a printed design it has not seen, and no model can predict a new pattern. No panel has ever been tested.
- **Deep learning wins two places**: an ensemble of networks for buckling, and a graph network for panels with missing struts. Both only against calculated results.
- **The largest gain comes from physics, not from the choice of algorithm.** With 15 training panels, plate theory cuts the deflection error of a Gaussian process by a factor of 17.

## How leakage is prevented

| Risk | Rule | Check |
|---|---|---|
| Samples of one curve in training and test | A curve is one observation | One number per specimen enters any statistic |
| Specimens of one design on both sides | Whole designs are left out | The benchmark stops if a design is shared |
| Panels with equal cell counts on both sides | Cell-count pairs stay together | `test_splits_do_not_share_cell_counts` |
| Scaling fitted on test data | Scaling is part of the model and is fitted on training designs | `test_models_only_see_training_data` |
| Settings chosen on test data | Settings are chosen by grouped cross-validation inside the training part | `measured_stiffness.py`, `ml.py` |
| Interval widths from designs the model knew | Copies of the model that never saw the cell counts in question | `test_cross_fitted_scores_never_come_from_a_model_that_saw_the_group` |
| Planning from the test part | Cell counts of the test, validation and calibration parts are never proposed | `test_simulations_are_proposed_approved_and_added` |

No untouched **measured** test set exists. All measured results below are cross-validation on data that people had seen.

## 1. Measured specimens (EXPERIMENTAL)

84 printed specimens of 24 designs, published by Leon ([nvzrft8c7d](https://doi.org/10.17632/nvzrft8c7d.1), CC BY 4.0). The task is the stiffness of a specimen. The
only physics available is the rule of mixtures, because the data set gives no cell size or wall width.

Mean relative error, each design counted once. In brackets the 95% interval from resampling designs.

| Model | Random specimens left out (**leaky**) | A design left out | An infill level left out | A pattern left out |
|---|---|---|---|---|
| Rule of mixtures, nothing fitted | 170% | 170% (54 to 323) | 170% | 170% |
| Mean of the same pattern | 33% | 44% (24 to 69) | 44% | 86% (38 to 149) |
| Power law | 26% | 33% (21 to 51) | 33% | **43%** (29 to 62) |
| Regularised linear | 10% | 19% (14 to 25) | 19% | 116% (62 to 189) |
| Support vectors | 7.8% | 27% (16 to 40) | 26% | 85% (34 to 159) |
| Gaussian process | 8.1% | 19% (13 to 27) | 19% | 54% (34 to 80) |
| Rule of mixtures + Gaussian process | 7.8% | **16%** (11 to 22) | **17%** (12 to 23) | 75% (35 to 128) |
| Extra trees | 11% | 31% (21 to 41) | 31% | 85% (48 to 136) |
| Random forest | 11% | 43% (29 to 61) | 42% | 81% (41 to 134) |
| Gradient boosting | 26% | 45% (32 to 61) | 48% | 67% (39 to 106) |
| Model chosen inside the training part | 7.7% | 24% (16 to 34) | 27% | 86% (35 to 160) |

In engineering units, for a design left out: the hybrid has a mean absolute error of 121 MPa and a bias of +0.5%, the Gaussian process 148 MPa and −1.1%, the power law
182 MPa and +11%. The worst single specimens are off by 65%, 84% and 208%.

- **A leaky split makes the error look half as large or less.** Support vectors go from 7.8% to 27%.
- **The hybrid has the lowest error, but it is not proven best.** Its interval overlaps those of the linear model and the plain Gaussian process, and an honest automatic
  choice picks it in only 7 of 24 parts and ends at 24%.
- **Nothing predicts an unseen pattern.** The simplest learned model loses least, and 43% is no basis for design.
- Equal specimens scatter by 6.8%. That part cannot be predicted by any model.

**Intervals** for specimens of an unseen design, nominal 90%:

| Model | Designs as units: coverage, width | Specimens as units: coverage, width |
|---|---|---|
| Rule of mixtures + Gaussian process | 92%, 98% | 66%, 37% |
| Gaussian process | 91%, 123% | **59%**, 37% |
| Power law | 92%, 259% | 92%, 186% |

Treating replicates as independent gives narrow intervals that are wrong. The honest ones are as wide as the prediction itself. That is what 24 designs support.

## 2. Panels, unseen cell counts (NUMERICAL)

The reference is the frame model. Composite study, 300 designs, 20 splits. The published twelve models are in [BENCHMARK.md](BENCHMARK.md). This table adds the models that came
later, on the same splits. Median of the mean relative error.

| Model | Deflection | Compliance | Strength | Frequency | Buckling |
|---|---|---|---|---|---|
| Plate theory + GP | **0.18%** | **0.05%** | | **0.02%** | 4.9% |
| Gaussian process | 0.60% | 0.26% | **2.4%** | 0.14% | 5.8% |
| Ensemble of five networks, new | 1.4% | 1.4% | 2.7% | 0.55% | **3.9%** |
| Single network | 1.7% | 1.6% | 2.8% | 0.60% | 4.7% |
| Support vectors, new | 1.3% | 1.4% | 3.6% | 0.49% | 7.0% |
| Quadratic ridge | 1.9% | 1.8% | 4.3% | 0.98% | 11% |
| Gradient boosting, tuned | 17% | | 14% | | 20% |
| Extra trees, tuned | 28% | | 21% | | 24% |

- The ensemble is best for buckling in 14 of 20 splits and beats the single network in 16.
- Plate theory + GP is best for deflection, compliance and frequency in all 20.
- For strength no model is reliably best: GP in 9 splits, single network in 8, ensemble in 3.
- Tuning does not rescue the trees (five splits). Their problem is the shape of the function, not the settings.

**In engineering units.** Median over the 20 splits. Bias is the mean of prediction minus frame result. A group is a pair of cell counts. All measures with their spread are in
[panel_errors.csv](../benchmarks/panel_errors.csv).

| Output (mean value) | Model | Mean absolute error | RMSE | Bias | Median error | Worst panel | Worst group |
|---|---|---|---|---|---|---|---|
| Deflection (2.56 mm) | Plate theory + GP | 0.006 mm | 0.012 | +0.001 | 0.001 | 0.054 | 0.019 |
| | Gaussian process | 0.018 mm | 0.035 | −0.001 | 0.004 | 0.15 | 0.060 |
| | Plate theory | 0.12 mm | 0.23 | **+0.12** | 0.047 | 0.88 | 0.29 |
| Strength index (0.051) | Gaussian process | 0.0012 | 0.0021 | +0.0001 | 0.0007 | 0.008 | 0.003 |
| Frequency (194 Hz) | Plate theory + GP | 0.04 Hz | 0.07 | −0.002 | 0.02 | 0.27 | 0.09 |
| | Plate theory | 3.0 Hz | 3.8 | **−2.8** | 2.6 | 10 | 6.3 |
| Buckling (311 kN/m) | Ensemble of five networks | 12 kN/m | 21 | +1.0 | 5.2 | 79 | 21 |
| | Plate theory + GP | 14 kN/m | 25 | +1.2 | 6.4 | 95 | 27 |
| | Plate theory | 51 kN/m | 123 | **+37** | 12 | 638 | 143 |

Plate theory has a systematic error: panels look too flexible, and too strong against buckling. The learned models remove it.

## 3. Panels outside the range (NUMERICAL)

60 panels with at least one dimension beyond the training range, by up to a quarter of its width.

| Model | Deflection | Compliance | Strength | Frequency | Buckling |
|---|---|---|---|---|---|
| Plate theory + GP | **2.9%** | **0.74%** | | **0.14%** | 24% |
| Gaussian process | 7.7% | 1.8% | **7.8%** | 1.0% | 24% |
| Ensemble of five networks | 9.2% | 10% | 10% | 3.7% | **19%** |
| Support vectors | 7.6% | 9.4% | 13% | 2.4% | 24% |
| Quadratic ridge | 4.5% | 4.1% | 12% | 2.3% | 20% |
| Gradient boosting, tuned | 46% | | 36% | | 126% |

Errors grow by 2 to 16 times. LATTICE therefore strikes the interval through and asks for a frame solution.

In millimetres the picture is harsher, because a few very flexible panels dominate: the mean absolute error of deflection is 0.31 mm for plate theory + GP, 0.62 mm for plate theory alone, 0.76 mm for the plain
Gaussian process and 1.3 mm for the ensemble. **Outside the range, two of the learned models are worse than the formula**, and the worst panels are off by 9 to 31 mm.

## 4. Intervals for panels

Nominal 90%, five outputs, 20 splits. *Old* treats every calibration design as independent. *New* counts equal cell counts as one group and also uses training designs, predicted by
copies of the model that never saw their cell counts ([Lee, Barber and Willett, 2023](https://arxiv.org/abs/2306.06342)).

| Model | Mean coverage, old → new | Lowest, old → new | Mean width, old → new | Outside the range, new |
|---|---|---|---|---|
| Plate theory + GP | 88.8 → 91.0% | 66 → 66% | 6.6 → 6.6% | 89% |
| Gaussian process | 91.3 → 90.7% | 70 → 73% | 8.6 → 8.2% | 93% |
| Ensemble of five networks | 90.5 → 92.7% | 70 → 81% | 9.3 → 10.0% | 80% |
| Single network | 91.3 → 94.9% | 65 → 78% | 12 → 15% | 52% |
| Support vectors | 90.3 → 93.6% | 67 → 80% | 15 → 16% | 49% |
| Quadratic ridge | 91.9 → 93.1% | 74 → 76% | 21 → 21% | 69% |

Cases below 80% coverage fell from 8.4% to 3.3% of 580. The new calibration is now used for every newly trained model. Earlier models keep the intervals they were stored with.

**It is not a guarantee.** One split still covers only 66%, and outside the range the promise does not hold for any model whose spread does not grow with distance. Models
without a spread of their own (single network, support vectors, ridge) are the worst there.

## 5. Unseen patterns and missing struts: the graph network (NUMERICAL)

1200 aluminium panels of four lattices, half of them with 1 strut to 8% of the inner struts missing, all solved by the frame model. The questions, the size of the network and the rivals were fixed
before any result. Mean relative error. Every model has the same training panels.

**Missing struts** (three splits, unseen cell counts, median). A table of six dimensions cannot say *which* strut is missing. The rivals get the best single number for it, the share of plate bending
energy in the missing struts.

| Model | Deflection | Compliance | Strength | Frequency | Worst deflection |
|---|---|---|---|---|---|
| **Graph network on plate theory** | **2.2%** | **1.7%** | **8.7%** | **0.9%** | 22% |
| Boosting on plate theory, with energy share | 3.2% | 2.4% | 9.6% | 1.1% | 38% |
| Gaussian process on plate theory, with energy share | 4.4% | 2.2% | 10.6% | 1.4% | 41% |
| Gaussian process on plate theory, dimensions only | 5.9% | 5.5% | 15% | 1.7% | 40% |
| Plate theory of the intact panel | 6.2% | 8.7% | 21% | 2.9% | 39% |
| Graph network without physics | 12% | 26% | 12% | 8.8% | 51% |

The network is best in all three splits and all four outputs.

**Intact panels, unseen cell counts** (three splits, median).

| Model | Deflection | Compliance | Strength | Frequency |
|---|---|---|---|---|
| Graph network on plate theory | **0.70%** | 0.48% | **2.0%** | 0.17% |
| Gaussian process on plate theory | 1.1% | **0.11%** | 2.4% | **0.05%** |
| Plate theory | 8.1% | 14% | 4.0% | 3.7% |
| Graph network without physics | 15% | 32% | 9.4% | 11% |

**A lattice pattern never seen** (each left out once).

| Deflection error for | Orthogrid | Diagrid | Trigrid | X-braced |
|---|---|---|---|---|
| Plate theory, nothing fitted | **6.4%** | 16% | 8.1% | **1.8%** |
| Gaussian process on plate theory | 9.9% | **9.2%** | **3.6%** | 6.7% |
| Graph network on plate theory | 12% | 11% | 6.9% | 6.8% |
| Either of them without physics | 53 to 91% | 77% | 13 to 69% | 21 to 51% |

- **The network earns its place in one situation: damaged panels.** There the arrangement of the struts matters, and only a graph contains it.
- **It does not carry over to a new pattern.** On average it is no better than plate theory for deflection and compliance, and for two of the four patterns learning makes deflection worse than the
  formula. Only for frequency is it best on all four. Three patterns in training are too few to learn what a pattern is.
- **Without physics the network fails** on this amount of data. Its accuracy comes from the correction of plate theory.
- Its answers do not change when a panel is moved, turned, mirrored or renumbered. That is built in and tested, not learned.

**Decision: not part of the application.** The frame model solves a damaged panel directly. The network saves a factor of 3.3 for one panel and 5.1 in a batch, leaves single panels wrong by 22%, and needs about an hour of training
on 760 solved panels. That is a poor trade for an engineer with one panel to judge. The module `graph.py`, its tests and the study stay, because the trade changes when thousands of damage cases have to
be screened, or when the exact solution is slow, as with solid models. What would change the decision: an error below 1% on damaged panels with trustworthy intervals, or a slower reference.

## 6. Physics together with learning

**Plate theory to frame.** Ten splits of the composite study, few training panels. Median of the mean error.

| Output | Training panels | Plate alone | GP alone | GP on the ratio | GP with a learned scale |
|---|---|---|---|---|---|
| Deflection | 15 | 4.0% | 12% | **0.73%** | 0.73% |
| | 60 | 4.0% | 1.2% | **0.38%** | 0.45% |
| Compliance | 15 | 9.0% | 12% | **0.66%** | 0.66% |
| | 60 | 9.0% | 0.79% | **0.15%** | 0.15% |
| Buckling | 15 | 23% | 27% | 20% | **19%** |
| | 60 | 23% | 10% | 9.5% | **9.1%** |

**Frame to solid model.** 30 small aluminium orthogrids with 5 to 16 strut widths per cell, whole cell-count pairs left out. A solid solution takes 58 s against 0.08 s.

| Correction | Deflection: mean, worst | Compliance: mean, worst |
|---|---|---|
| Frame as it is | 7.7%, 17% | 8.0%, 19% |
| One constant factor | 2.7%, 9.5% | 2.7%, 11% |
| GP on the solid result alone | 13%, 36% | 8.1%, 22% |
| **GP on solid / frame** | **1.2%, 3.6%** | **0.45%, 1.2%** |

- Combining physics and learning is a genuine improvement for deflection and compliance, largest when data is scarce.
- It hardly helps for buckling, where plate theory does not know which mode governs.
- The learned scale of Kennedy and O'Hagan comes out as 1.0 almost everywhere. The simple ratio is kept.
- The solid model is a finer calculation, not the truth. It is 41 to 49% too stiff on printed cubic beams, and that disagreement is
  [unresolved](EXPERIMENTAL_VALIDATION.md#results). LATTICE therefore does not apply this correction to its results.
- No correction from **measurements** is offered. Two lattice designs are not enough to fit one and test it.

## 7. Physical consistency

Aluminium orthogrid study: 177 training panels, then 200 new designs inside the range. One dimension grows by 2%, and the prediction must move in the physical direction. No reaction
at all also counts as broken. For the mirror rule, length and width are exchanged, which must change nothing.

| Model | Deeper must deflect less | Wider struts must deflect less | Wider struts must raise buckling | Mirrored panel, median change of deflection |
|---|---|---|---|---|
| Plate theory | 0% | 0% | 0% | 0% |
| Plate theory + GP | 0% | 0% | 0% | 0.3% |
| Gaussian process | 0% | 0% | 0% | 0.4% |
| Quadratic ridge | 0% | 0% | 0% | 0.5% |
| Support vectors | 0% | 0% | 0% | 0.7% |
| Networks, single and ensemble | 0% | 0% | 0% | 1.0%, 0.9% |
| Random forest | 12% | 22% | 26% | 7.1% |
| Extra trees | 6% | 12% | 15% | 7.8% |
| Three kinds of boosting | 15 to 18% | 32 to 34% | 31 to 37% | 7.3 to 10% |

All models keep outputs positive, by construction, and none breaks the energy rule. The smooth models learned the right directions from data, without being forced. Model Studio repeats this count for the user's own models and marks a prediction that is negative or breaks the energy rule
with "do not use".

## 8. Does planned sampling beat random sampling?

Replay with solved panels, 10 splits, from 20 to 70 training panels. The labels were known to the script but not to the strategy.

| Strategy | Deflection error against random | Better in | Strength error against random | Better in |
|---|---|---|---|---|
| Lowest expected variance (used by LATTICE) | ×0.95 | 6 of 10 | ×0.82 | 10 of 10 |
| Largest uncertainty | ×0.94 | 7 of 10 | ×0.85 | 9 of 10 |
| Even coverage, no model | ×0.98 | 5 of 10 | ×0.82 | 9 of 10 |

The gain is modest: about a fifth for strength, not established for deflection. **Spreading the points evenly is just as good.** What the planner adds is the reason for each
proposal and respect for ranges and test groups, not a large saving.

## 9. Cost

All times on one laptop (Intel i5-1135G7, four cores, no graphics card) with no other calculation running. The task is a panel given by its six dimensions. Preparation, which is plate theory and the exact
strut area, is **part** of the time. The frame solver needs 181 ms for the same panels and all outputs.

| Model | Fit | Interval widths | Stored size | One panel | Per panel in 200 | Faster, one | Faster, 200 | Pays off from |
|---|---|---|---|---|---|---|---|---|
| Plate theory | none |  | 19 kB | 15 ms | 9.4 ms | 12× | 19× | at once |
| Quadratic ridge | 0.057 s | 0.66 s | 33 kB | 28 ms | 11 ms | 6.4× | 17× | 241 designs |
| Support vectors | 11 s | 6.5 s | 64 kB | 23 ms | 10 ms | 7.9× | 18× | 336 designs |
| Gaussian process | 18 s | 0.49 s | 1.6 MB | 24 ms | 10 ms | 7.7× | 18× | 341 designs |
| **Plate theory + GP** | 12 s | 0.43 s | 1.4 MB | 29 ms | 11 ms | 6.2× | 17× | 309 designs |
| Ensemble of five networks | 6.7 s | 48 s | 1.5 MB | 30 ms | 9.6 ms | 6.1× | 19× | 554 designs |
| XGBoost | 6 s | 50 s | 3.5 MB | 38 ms | 9.6 ms | 4.8× | 19× | 562 designs |
| Random forest | 3.9 s | 38 s | 42 MB | 272 ms | 11 ms | 0.67× | 16× | 482 designs |
| Graph network, damaged panels | about 1 h | | 598 kB | 60 ms | 39 ms | 3.3× | 5.1× | not computed |

*Pays off from*: number of designs beyond which solving 222 training and calibration panels, fitting and predicting takes less time than solving every design. Validation and test panels would come on top.

- **The honest speed-up is 6.2 times for one panel and 17 times in a batch.** Timing only the learned part would give 2500 times, a number that leaves out nearly all the work.
- For fewer than about 310 designs, solving them all is faster than training. An optimisation evaluates thousands, and there a surrogate pays off.
- Forests are **slower** than the solver for a single panel.
- Peak memory of a prediction for 200 panels is below 2 MB of arrays for every model. PyTorch and XGBoost use further memory that this measurement does not see. No GPU was used or tested.
- The fit time of the graph network stored for the damaged panels includes four hours in which the computer slept. The hour comes from the network without physics, which has the same size.

Table: [performance.csv](../benchmarks/performance.csv).

## Conclusion for each model

| Model | Beats plate theory? | Repeatable? | Unseen cell counts | Outside the range | Useful intervals? | Worth its complexity? |
|---|---|---|---|---|---|---|
| Plate theory | It is the baseline | Yes, no fit | 4% deflection | 5% deflection, 101% buckling | None | **Yes**, always computed first |
| Plate theory + GP | Yes, all outputs it supports | 20 of 20 for three outputs | Best for deflection, compliance, frequency | Best for the same three | Mostly. One split at 66%. | **Yes, the default choice** |
| Gaussian process | Yes | 20 of 20 | Best or level for strength | Worse than the formula for deflection in 15 of 20 splits | Mostly | Yes, for strength |
| Ensemble of five networks | Yes | 20 of 20, best for buckling in 14 | Best for buckling | Worse than the formula for deflection in all 20 | Yes inside, 80% outside | For buckling only |
| Single network | Yes | Depends on the seed | Middle | Poor | Too narrow outside | No, the ensemble replaces it |
| Support vectors | Yes | 20 of 20 | Behind the GP everywhere | Worse than the formula for deflection in all 20 | Too narrow outside | No, kept for comparison |
| Quadratic ridge | Yes | 20 of 20 | 2% deflection | Better than the plain GP for deflection | Too narrow outside | Yes, as a fast check |
| Tree ensembles | Only for buckling, and only in 4 to 14 of 20 splits | Yes, always weak | 17 to 31% deflection | Useless, 46% and more | Not studied | **No** for these problems |
| PINN | No, equals plate theory | One seed studied | As plate theory | As plate theory | None | **No** while a formula exists |
| Graph network | Yes for damaged and intact panels, **no for new patterns** | 3 of 3 splits | Best for damaged panels | Not studied | Not calibrated | Not yet, see section 5 |
| Rule of mixtures + GP, on measurements | Yes, against the rule alone | Overlaps with two rivals | 16% on unseen designs | 75% on unseen patterns | 92%, but as wide as the value | For interpolation between tested designs |

## What this does not show

- That any model agrees with a real panel. None has been tested.
- That the ranking holds for other laminates, loads or supports. Section 2 covers one lattice and one laminate.
- That splits are independent experiments. They divide the same 300 designs, so the ranges are not confidence intervals.
