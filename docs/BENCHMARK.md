# Which model should be used?

Three comparisons with three different references. A model that wins one of them has not won the others.

## 1. Against the frame solver (synthetic)

360 composite panels, all solved by the frame model. The 300 inside the ranges were divided 20 times into training,
validation, calibration and test designs, each time with whole cell-count pairs kept together and new random seeds. Every
model was fitted again with the same fixed settings. The 60 designs outside the ranges are always the same.

Mean relative error on **unseen designs** (41 to 49 per split): median, and the range of the middle 80% of splits.

| Model | Deflection | Compliance | Strength | Frequency | Buckling |
|---|---|---|---|---|---|
| Plate theory + GP | 0.18% (0.12 to 0.47) | 0.053% (0.038 to 0.084) |  | 0.019% (0.015 to 0.023) | 4.9% (3.5 to 5.9) |
| PINN + GP | 0.20% (0.11 to 0.45) | 0.060% (0.043 to 0.086) |  |  |  |
| Gaussian process | 0.60% (0.35 to 0.87) | 0.26% (0.19 to 0.36) | 2.4% (2.0 to 3.0) | 0.14% (0.099 to 0.17) | 5.8% (4.6 to 6.5) |
| Neural network | 1.7% (1.3 to 2.2) | 1.6% (1.2 to 2.4) | 2.7% (2.1 to 3.4) | 0.60% (0.47 to 0.96) | 4.7% (3.3 to 5.1) |
| Quadratic ridge | 1.9% (1.4 to 2.3) | 1.8% (1.5 to 2.2) | 4.3% (3.7 to 5.1) | 0.98% (0.79 to 1.2) | 11% (9.7 to 12) |
| Plate theory alone | 3.9% (3.4 to 4.7) | 8.6% (7.8 to 10) |  | 1.7% (1.5 to 2.0) | 22% (18 to 37) |
| PINN alone | 4.0% (3.5 to 4.8) | 8.8% (8.0 to 10) |  |  |  |
| Tree ensembles, lowest of five | 18% (15 to 21) | 21% (18 to 24) | 14% (12 to 16) | 6.2% (5.6 to 7.2) | 20% (17 to 24) |

**Outside** the training range:

| Model | Deflection | Compliance | Strength | Frequency | Buckling |
|---|---|---|---|---|---|
| Plate theory + GP | 2.9% (2.4 to 3.3) | 0.74% (0.55 to 0.90) |  | 0.14% (0.12 to 0.15) | 24% (20 to 30) |
| PINN + GP | 3.0% (2.5 to 3.5) | 0.82% (0.64 to 0.97) |  |  |  |
| Gaussian process | 7.7% (3.8 to 11) | 1.8% (1.7 to 2.1) | 7.8% (6.8 to 9.4) | 1.0% (0.82 to 1.2) | 24% (18 to 27) |
| Neural network | 10% (8.2 to 13) | 10% (8.4 to 13) | 10% (8.2 to 13) | 4.0% (3.4 to 4.7) | 20% (13 to 24) |
| Quadratic ridge | 4.5% (3.8 to 5.1) | 4.1% (3.6 to 4.6) | 12% (9.6 to 14) | 2.3% (1.9 to 2.8) | 20% (19 to 23) |
| Plate theory alone | 5.1% | 11% |  | 1.8% | 101% |
| PINN alone | 5.1% | 11% |  |  |  |
| Tree ensembles, lowest of five | 52% (50 to 54) | 63% (57 to 65) | 38% (36 to 40) | 18% (17 to 19) | 160% (149 to 171) |

For the trees, the best of the five is taken in every split, which favours them. A single value means that nothing is
fitted, so the error on the same 60 designs cannot change.

**What changed against the single split published before** (split seed 7, still in
[model_comparison.csv](../benchmarks/model_comparison.csv) and in the demo):

| Published | With 20 splits |
|---|---|
| Deflection error of 0.09% for plate theory + GP | **Too good.** Median 0.18%, and the lowest of the 20 is 0.11%. |
| Plate theory + GP is best for buckling | **Does not hold.** The neural network is best in 13 splits, plate theory + GP in 6, the plain GP in 1. Outside the range, plate theory + GP is never best. |
| Neural network marginally best for strength, GP chosen | **Undecided.** GP best in 12 splits, neural network in 8. Outside the range the GP is better in 18. |
| PINN + GP marginally best for compliance | **Reversed, and small.** Plate theory + GP is better in 15 of 20 for compliance and for deflection, by 5 to 7%. |
| Quadratic ridge ahead of the neural network for deflection and compliance | **Reversed on unseen designs** in 13 and 12 splits. Outside the range ridge is better in all 20. |
| Plate theory + GP beats the plain GP for deflection, compliance and frequency | Holds in all 20 splits, inside and outside the range |
| Plate theory + GP is best for frequency | Holds in all 20 |
| Tree ensembles are weakest | Holds in all 20, except for buckling, where the best of them beats plate theory alone in 15 |
| With 15 training designs, plate theory cuts compliance error from 17% to 0.55% | Holds in all 20, with medians of 12% and 0.63% |

**Intervals.** Coverage of the nominal 90% interval of the model chosen in each split:

| Output | Unseen, median | Unseen, lowest | Outside, median | Outside, lowest |
|---|---|---|---|---|
| Deflection | 89% | 66% | 88% | 75% |
| Compliance | 83% | 67% | 80% | 53% |
| Strength index | 93% | 78% | 92% | 47% |
| Frequency | 92% | 84% | 87% | 80% |
| Buckling load | 89% | 79% | 60% | 42% |

These figures belong to the calibration used up to that study. Models trained since then count whole groups of cell counts, which removes most of the low cases but not all
([comparison](MODEL_GENERALISATION_AUDIT.md#4-intervals-for-panels)).

The method promises 90% on average for designs that resemble the calibration designs. Test panels have cell counts the
calibration set does not contain, so the promise does not strictly apply, and single splits fall well below it.

**Seeds alone.** On the published split with ten other model seeds, the Gaussian process results do not change, except
that the plain one's deflection error rose from 0.44% to 0.81% with 4 of the 10. The neural network's errors vary by a factor of 1.5 to 1.8 between the best and worst seed, enough to decide the buckling and strength rankings.

**Reading the spread.** The splits reuse the same 300 designs, so they are not independent experiments, and the ranges are
not confidence intervals. They show how much a result depends on the division of the data, for one lattice, one laminate
and one load. Every run is in [repeated_splits_runs.csv](../benchmarks/repeated_splits_runs.csv).

The PINN needs training to reach the accuracy of a formula that takes microseconds. **For this problem it has no practical
justification.** It would need a problem without an exact solution, such as clamped or variable-stiffness plates.

## 2. Measured stiffness of printed specimens

Reference: 84 tested specimens in 24 groups, published by Juan Sebastian Leon, Universidad Industrial de Santander
([Mendeley Data nvzrft8c7d](https://doi.org/10.17632/nvzrft8c7d.1), CC BY 4.0). The task is to predict the stiffness at a nominal infill
that was not tested. Each group is left out in turn with **all** its replicates.

**Correction.** Earlier versions called the infill a density. It is a printer setting, not a relative density: 11 of the 24 designs are
stiffer than a section of that density could be ([audit](ENGINEERING_INTELLIGENCE_AUDIT.md#problems-in-data-set-b)). The numbers are unchanged.

Specimens of the same design scatter by 6.8%, so no model can be expected to do better than that on a single specimen.

| Model | Mean error | 95% interval | Between tested infills | Beyond them |
|---|---|---|---|---|
| Gaussian process | 19.3% | 11.4 to 28.5% | 11.5% | 23.1% |
| Ridge | 21.7% | 14.8 to 29.7% | 12.4% | 26.4% |
| Power law, one shared exponent | 31.1% | 18.0 to 47.4% | 18.2% | 37.6% |
| Power law + Gaussian process | 31.7% | 18.6 to 47.3% | 14.9% | 40.1% |
| Gradient boosting | 35.5% | 24.4 to 47.5% | 23.2% | 41.7% |
| Random forest | 39.3% | 26.1 to 54.2% | 20.9% | 48.5% |
| Power law, own exponent per pattern | 43.5% | 18.7 to 79.4% | 9.8% | 60.3% |
| Mean of the same pattern | 43.5% | 23.6 to 68.6% | 11.1% | 59.6% |

- **No clear winner.** The intervals overlap widely. Only ridge is separated from the shared power law in a paired comparison,
  and with eight models compared, one such result is weak evidence.
- **Between tested infills**, the simplest models are as good as the learned ones.
- **Beyond them**, every model is poor. A mean error of 23% is not usable for design.
- Errors here are a hundred times larger than in section 1. That is the difference between learning a solver and predicting a
  measurement.
- **No PINN and no frame model**, because the data set does not state cell sizes or wall widths. Without geometry there is no
  equation to solve.

Limits: one laboratory, units partly inferred, published moduli used as given, untuned models, 24 groups.

**Repeated with settings chosen inside the training part**, four ways to split and honest intervals: [generalisation audit](MODEL_GENERALISATION_AUDIT.md#1-measured-specimens-experimental).
The conclusion stays the same. It also shows what a leaky split would have claimed.

The data is not part of this repository. Download it from the publisher, then:

```powershell
& "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" scripts\benchmark_density.py "<folder with the three workbooks>"
```

## 3. Physical models against measured beams

| Model | Cubic beams | BCC beams |
|---|---|---|
| Timoshenko frame | +3.0% | +9.9% |
| 3D solid elements | +41 to +49%, depending on the mesh | not available |

The simpler model is closer, for a [reason that does it no credit](EXPERIMENTAL_VALIDATION.md#results).

## Recommendation

| Situation | Use |
|---|---|
| A few designs | The frame solver. It takes under a second. |
| Hundreds of designs, inside the sampled range | Plate theory + Gaussian process, with finalists solved again. For buckling, compare it with the network ensemble on your data. |
| Outside the sampled range | The frame solver |
| Stocky struts, thicker than a fifth of their spacing | A 3D solid model |
| Printed parts | A measurement. Dimensions and bonding matter more than the choice of model. |
