# Validation

Three questions are kept apart throughout.

| Question | Status |
|---|---|
| Does the solver solve its equations correctly? | Verified, section 1 |
| Do surrogates reproduce the solver? | Measured, sections 2 to 4 |
| Does any of it match a real panel? | **Not tested. No physical experiment was made.** |

Conditions: sample project (orthogrid, aluminium 6061-T6, 2 kPa, simply supported), dataset version `989875503a6a`,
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

## 6. Known limitations

- Linear elastic, small displacements, perfect geometry and rigid joints. No local stress concentration at joints.
- No fatigue, fracture, delamination, interlaminar stress, residual stress, temperature or contact.
- Buckling is linear and assumes free in-plane edges. Imperfections lower real buckling loads.
- Laminate struts are homogeneous along their length. Fibre paths through joints are not modelled.
- Surrogates cover one lattice, material, pressure and support type at a time. Datasets are always simply supported.
- Dataset results above half the depth in deflection or above yield are kept but flagged, since linear theory
  overestimates there.
- Six variables and a few hundred designs is a small problem. Nothing here shows how the methods scale to more.
- CalculiX was not available, so no comparison with a general-purpose solver was made.
- Tested on one Windows 11 computer. A fresh clone was set up there with an empty home folder, and setup, the quick sample
  study, all tests and the desktop application worked. Python, Node.js and download caches were already present, so this
  is not a clean-machine test.
- The PINN supports CUDA in code, but that path has not been run.
