# Validation

Four kinds of evidence are kept apart throughout. Only the last one says anything about reality, and LATTICE has very little
of it.

| Kind | Question | Status |
|---|---|---|
| Numerical verification | Does the solver solve its equations correctly? | Done, section 1 |
| Cross-model comparison | Do the surrogates and the network reproduce the solver? | Measured, sections 2 to 4 |
| Synthetic benchmark | Does the search find good designs, judged by the solver? | Measured, section 5 |
| Comparison with experiments | Does any of it match a real part? | **Panels: not done.** Printed PLA beams in bending: one published data set, in [EXPERIMENTAL_VALIDATION.md](EXPERIMENTAL_VALIDATION.md). |

Two studies are reported. Sections 1 to 5 describe the aluminium orthogrid study. Section 6 describes the composite
triangular-grid study that ships with the guided demo. The model rankings of the two differ in places, and some change with
the data split alone, so a single ranking says little. Only the composite study was repeated over
[20 splits](BENCHMARK.md#1-against-the-frame-solver-synthetic); the aluminium figures come from one.

Conditions of sections 1 to 5: sample project (orthogrid, aluminium 6061-T6, 2 kPa, simply supported), dataset version `989875503a6a`,
fixed seeds, Intel i5-1135G7 with four cores, 16 GB memory, Windows 11, no graphics card. Other programs were running,
so times are indicative.

## 1. Solver verification

`python -m lattice verify` runs 26 benchmarks. All pass.

| Group | Reference | Largest error | Tolerance |
|---|---|---|---|
| Beams (4) | closed form, including shear, Euler load and torsion | 0.03% | 0.1% |
| Laminate (3) | Kaw, Example 4.2, [A], [B] and [D] of [0/30/-45] | 0.03% | 0.1% |
| Scaling laws (3) | stiffness, load and size | below 0.0001% | 0.0001% |
| Square plate (1) | published centre-deflection coefficient | 0.06% | 0.1% |
| Four lattices against plate theory (12) | deflection, compliance, frequency, extrapolated to infinitely many cells | 0.13% | 0.3% |
| 3D solid model (3) | hexahedral finite elements, independent code | see below | |

**Finite cell counts matter.** An orthogrid with 4, 8 and 16 cells per side differs from its plate by 10.7%, 5.0% and
2.4%. The difference is first order in cell size.

**3D solid check.** The frame deflects 7.6% more than the solid when struts are 8% as wide as the cells, and 4.0% more
at 4%. The difference tends to 0.5% for slender struts. The cause is joint stiffness that a centre-line model omits. The
frame is therefore slightly soft for stocky struts, which is conservative for deflection. Only orthogrids were checked
this way.

**Clamped edges.** A clamped equilateral triangular grid tends to 0.998 of the classical clamped-plate deflection.

**Mesh.** Going from two to four elements per strut changes deflection and frequency by less than 0.01% and the buckling
load by 0.16%.

## 2. Physics-informed network

| | Median | Worst |
|---|---|---|
| PINN, relative L2 error against the exact series | 0.22% | 1.54% |
| One-term solution (baseline) | 3.21% | 10.33% |

24 stiffness pairs, no simulation labels, 84 s of training on the processor. The largest centre-deflection error is
1.25%. The largest errors occur where α₁ or α₂ is 0.02, the smallest value tested.

Against the frame model the network has 6.2% mean deflection error, the same as exact plate theory (6.2%). Its own error
is negligible beside the plate approximation. As a prior for a Gaussian process it performs like the closed form. The
network is a correct solver of a problem that also has an exact solution.

## 3. Surrogates

177 training designs. Mean relative error against the frame model: test set (49 designs, unseen cell-count pairs) | outside
the training range (60 designs).

| Model | Deflection | Compliance | Strength | Frequency | Buckling |
|---|---|---|---|---|---|
| Gaussian process | **0.65 \| 3.6%** | 0.19 \| 2.2% | **2.1 \| 6.7%** | 0.09 \| 0.7% | 5.9 \| 34% |
| Quadratic ridge | 0.85 \| 4.4% | 0.56 \| 3.9% | 5.3 \| 11% | 0.27 \| 1.8% | 7.1 \| 17% |
| Neural network | 1.6 \| 9.6% | 1.9 \| 13% | 2.9 \| 11% | 0.52 \| 3.4% | **2.9 \| 25%** |
| Plate prior + GP | 1.3 \| 5.8% | **0.04 \| 1.4%** | | **0.01 \| 0.2%** | 5.6 \| 37% |
| PINN prior + GP | 1.3 \| 4.7% | **0.04 \| 1.4%** | | | |
| Plate theory | 6.2 \| 8.3% | 9.4 \| 13% | | 3.2 \| 2.6% | 34 \| 186% |
| PINN | 6.2 \| 8.2% | 9.4 \| 13% | | | |
| XGBoost | 15 \| 56% | 17 \| 66% | 12 \| 40% | 4.3 \| 17% | 21 \| 198% |
| Gradient boosting | 16 \| 54% | 18 \| 63% | 13 \| 39% | 4.4 \| 17% | 25 \| 175% |
| Histogram boosting | 19 \| 54% | 20 \| 66% | 17 \| 45% | 4.4 \| 17% | 28 \| 178% |
| Extra trees | 20 \| 67% | 23 \| 78% | 16 \| 50% | 5.2 \| 19% | 26 \| 225% |
| Random forest | 23 \| 68% | 25 \| 81% | 21 \| 53% | 6.4 \| 20% | 35 \| 257% |

- The physics is close to a power law, which is linear in logarithms. Smooth models exploit that. Trees predict
  constants per region and cannot extrapolate.
- Physics priors help compliance and frequency greatly. For deflection they do not beat the plain Gaussian process at this
  data size. The cause was not established. Odd against even cell counts was tested as an explanation and accounts for
  little of the scatter.
- Buckling is hardest because the governing mode switches between out of plane and in plane.
- Mass is exact for physics models, because the strut-union area is known before any simulation.
- These are untuned models on one lattice, one material and one split. The ranking may change with tuning or more data.

**Data efficiency**, compliance, mean test error:

| Training designs | 15 | 30 | 60 | 120 | 177 |
|---|---|---|---|---|---|
| Plate prior + GP | 1.04% | 0.41% | 0.11% | 0.06% | 0.04% |
| Gaussian process | 8.7% | 1.9% | 0.55% | 0.25% | 0.19% |
| Neural network | 14% | 7.7% | 6.4% | 2.1% | 1.9% |
| Gradient boosting | 94% | 43% | 31% | 20% | 18% |

## 4. Intervals

Measured with the calibration used at the time. The current one counts whole groups of cell counts
([comparison](MODEL_GENERALISATION_AUDIT.md#4-intervals-for-panels)).

Share of true values inside the nominal 90% interval, for the model chosen for each output:

| Output | Model | Test | Outside range |
|---|---|---|---|
| Deflection | Gaussian process | 98% | 95% |
| Compliance | PINN prior + GP | 100% | 82% |
| Strength index | Gaussian process | 94% | 93% |
| Frequency | Plate prior + GP | 100% | 83% |
| Buckling load | Neural network | 96% | **50%** |

Across all models and outputs, test coverage ranges from 84% to 100% and OOD coverage from 32% to 100%. With 49 test
designs, a true 90% rate would scatter by about 4 percentage points, so 98% and 94% are consistent with it or slightly
cautious. Outside the training range the intervals are not reliable, and the interface says so.

## 5. Optimization

Minimize mass and deflection of a 0.7 × 0.6 m panel, with strength index at most 0.5, deflection at most 4 mm, frequency
at least 40 Hz and buckling load at least 10 kN/m.

| | |
|---|---|
| Surrogate evaluations | 3,660 in 22.8 s |
| Candidates solved by the frame model | 24 in 4.4 s, none rejected |
| Hypervolume against 60 sampled designs | 1.11 times |
| Robustness of a middle candidate | 60 of 60 varied panels feasible (95% interval 94% to 100%) |

The baseline used 60 frame solutions while the surrogate was trained on 177, so this is not an equal-cost comparison.
The search method itself is tested on two problems with known fronts (ZDT1 and Binh-Korn).

A quick run with only 48 training designs had 2 of 8 candidates rejected by the frame model. Checking every candidate
is necessary, not decoration.

## 6. Composite study of the guided demo

Triangular grid, carbon/epoxy laminate `cfrp_mix`, 5 kPa, simply supported, dataset version `568f09bc97a4`: 300 designs
inside the ranges and 60 outside, all solved. Splits: 177 train, 29 validation, 45 calibration, 49 test. The files and the
script are in [examples/composite-panel](../examples/composite-panel/README.md), and the complete tables in
[benchmarks](../benchmarks/README.md).

**Surrogates.** Mean relative error against the frame model, test | outside the range. This is the one split stored with the
demo. **Over 20 other splits the deflection error of the best model is 0.18%, not 0.09%, and the buckling ranking does not
hold**: see the [repeated benchmark](BENCHMARK.md#1-against-the-frame-solver-synthetic).

| Model | Deflection | Compliance | Strength | Frequency | Buckling |
|---|---|---|---|---|---|
| Plate prior + GP | **0.09 \| 2.3%** | **0.07 \| 0.6%** | | **0.02 \| 0.1%** | **3.8 \| 26%** |
| PINN prior + GP | 0.10 \| 2.5% | 0.07 \| 0.7% | | | |
| Gaussian process | 0.44 \| 11% | 0.29 \| 1.8% | **3.0 \| 8.4%** | 0.15 \| 0.9% | 5.0 \| 21% |
| Quadratic ridge | 1.9 \| 4.7% | 1.7 \| 4.3% | 3.6 \| 13% | 0.91 \| 2.5% | 9.7 \| 19% |
| Neural network | 2.2 \| 12% | 2.1 \| 12% | 2.9 \| 8.4% | 0.75 \| 4.9% | 6.2 \| 24% |
| Plate theory | 3.8 \| 5.1% | 8.8 \| 11% | | 1.7 \| 1.8% | 19 \| 101% |
| PINN | 3.9 \| 5.1% | 9.0 \| 11% | | | |
| Tree ensembles, lowest of five | 15 \| 48% | 18 \| 55% | 12 \| 37% | 5.5 \| 19% | 18 \| 165% |

Bold marks the model chosen on validation error. Here the plate prior is best for deflection, while for the aluminium
orthogrids the plain Gaussian process was. With 15 training designs the plate prior cuts compliance error from 16.9% to
0.55% here, and from 12% to 0.63% in the median of 20 splits.

**Intervals.** Coverage of the nominal 90% interval of the chosen models:

| Output | Test | Outside range |
|---|---|---|
| Deflection | 98% | 98% |
| Compliance | 100% | 97% |
| Strength index | 88% | 87% |
| Frequency | 92% | 93% |
| Buckling load | 98% | 88% |

In this split the chosen intervals happened to hold, outside the range as well. That cannot be relied on: over 20 splits the
coverage of the chosen models fell as low as 66% on unseen designs and 42% outside the range. The interface therefore strikes every interval through
outside the range.

**Optimization.** Minimize mass and deflection of the 0.7 × 0.6 m panel with deflection at most 2.4 mm, strength index at
most 0.25, frequency at least 100 Hz, buckling load at least 60 kN/m and depth 8 to 16 mm.

| | |
|---|---|
| Surrogate evaluations | 3,660 in 86 s, about 24 ms each |
| Candidates solved by the frame model | 24 in 14 s, about 590 ms each, none rejected |
| Hypervolume against 60 sampled designs | 1.13 times |

| Design | Mass | Deflection | Buckling load | Varied copies that hold (95% interval) |
|---|---|---|---|---|
| Starting design | 1.00 kg | 3.77 mm, fails | 107 kN/m | |
| C00, lightest | 0.98 kg | 2.36 mm | 68 kN/m | 47% (35 to 59%) |
| C04, at most 85% of every limit used | 1.16 kg | 1.83 mm | 91 kN/m | 100% (94 to 100%) |
| C12, middle of the front | 2.23 kg | 0.90 mm | 437 kN/m | 100% (94 to 100%) |

Almost every candidate uses the full 16 mm of depth, as beam theory suggests. The starting design was a first guess, so
comparisons with it describe this example and not a general saving.

## 7. Known limitations

- Linear elastic, small displacements, perfect geometry and rigid joints. No local stress concentration at joints.
- No fatigue, fracture, delamination, interlaminar stress, residual stress, temperature or contact.
- Buckling is linear and assumes free in-plane edges. Imperfections lower real buckling loads.
- Laminate struts are homogeneous along their length. Fibre paths through joints are not modelled.
- Surrogates cover one lattice, material, pressure and support type at a time. Datasets are always simply supported.
- Dataset results above half the depth in deflection or above yield are kept but flagged, since linear theory
  overestimates there.
- The only comparison with measurements covers small printed beams with stocky struts, a different structure and material.
- Both studies are synthetic: training data and reference come from the same frame model.
- Six variables and a few hundred designs is a small problem. Nothing here shows how the methods scale to more.
- CalculiX was not available, so no comparison with a general-purpose solver was made.
- Tested on one Windows 11 computer and on GitHub's Windows machines. On the computer, a fresh clone was set up there through `LATTICE.cmd demo`, with an empty home folder
  and empty download caches. Setup took 7 minutes, the demo opened, and all tests and the quick aluminium study passed.
  Python and Node.js were already installed there. On a [new GitHub machine](https://github.com/mehdi24568/LATTICE/actions/runs/52238525141), setup, all tests and all 26 benchmarks
  passed as well. The winget step of setup has not been run anywhere.
- The PINN supports CUDA in code, but that path has not been run.
