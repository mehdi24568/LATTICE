# Audit before adding models

Written before any new model was trained, from the original workbooks and drawings and from the code at commit `870cc3a`.
It answers three questions: what has really been measured, what has already been looked at, and what works.

## Findings that change something

1. **There are 84 specimens but only 24 designs** in the measured benchmark. For the question "how good is the model on a
   design it has not seen", the sample size is 24.
2. **The "density" in that benchmark is not a relative density.** It is the nominal infill set in the printer software.
   Eleven of the 24 designs are stiffer than a section of that density can be. Earlier LATTICE documents called it density. They
   are corrected.
3. **No untouched measurement is left.** Every measured curve that LATTICE can use has been inspected. Results on them are
   cross-validation or comparison, never a blind test.
4. **Measurements cannot train a correction of the frame model yet.** Only two lattice designs have both a measurement and a
   physical model.
5. **The solid model's 41 to 49% excess on cubic beams is not caused by a misread drawing.** The modelled dimensions agree with the
   published STL files.
6. **All panel data is NUMERICAL.** Every surrogate in LATTICE imitates its own frame solver. No panel has been tested.

## 1. Measurements

### Sources

| | A | B |
|---|---|---|
| Record | [dbzdkz95f8](https://doi.org/10.17632/dbzdkz95f8.1), Tapia, Universidad de Talca, CC BY 4.0 | [nvzrft8c7d](https://doi.org/10.17632/nvzrft8c7d.1), Leon, Universidad Industrial de Santander, CC BY 4.0 |
| Lattice or infill specimens | 72 | 84 with a nominal infill, 12 honeycomb specimens without one |
| Distinct designs | 12 (3 cores × 2 materials × 2 tests) | 24 |
| Specimens per design | 6 | 2 to 5 |
| Solid specimens | 42 PLA bars, 40 TPU bars | 4 bars |
| Patterns | Cubic, BCC, auxetic | Grid, triangle, hexagon, rectangle |
| Strut size | 1.2 mm drawn. As-printed size not reported. | Not reported |
| Relative density | 0.135 to 0.284, from the drawings | Not reported |
| Loading | Three-point bending, compression, tension of bars | Compression, two tension series |
| Measurement uncertainty | Not reported | Not reported |

A third record, [wpb6dbpkfn](https://data.mendeley.com/datasets/wpb6dbpkfn), contains foam-filled crushing tests and is not usable here.

### The experimental unit

A curve holds hundreds of samples of force and displacement, but it is **one** observation: one specimen, loaded once.
Specimens of the same design are replicates. They tell how much printing and testing vary. They do not tell how a model behaves
on another design.

- **B:** 84 names, 84 different force records, no duplicates. The specimens are independent. The designs number 24:
  9 in compression (35 specimens), 7 in tension series A (26), 8 in tension series B (23).
- **A:** some sheets are copies or averages of others, and one contains the author's own simulated curve. LATTICE uses the
  original specimen sheets only.

### Problems in data set B

| Problem | Evidence | Consequence |
|---|---|---|
| Nominal infill is not relative density | 11 of 24 designs exceed the rule-of-mixtures bound, infill × 2130 MPa of the solid bars. Three exceed the solid itself. | The label describes the printer setting. Solid walls carry load too. |
| Solid walls | The author's own sheet for tension series B computes `(E − 825) / 0.625`, which treats 37.5% of the section as solid | In that series, infill hardly matters: triangle specimens reach 1278, 1269, 1251 and 1331 MPa at 28, 37, 46 and 55% |
| Two sections for one series | Tension A curves use 26 mm², the summary's peak stress uses 39 mm² | Moduli of that series could be a factor 1.5 off. They are used as published. |
| Section differs within a design | Specimen G62A uses 875 mm², its replicates 625 mm² | One specimen is about a third lower. It is kept. |
| Two strain measurements disagree | Solid bars: 2130 MPa from the machine, 2850 MPa from the extensometer | Machine flexibility is included in the published moduli |

Nothing was removed or corrected. A model that predicts this table predicts published moduli, not material truth.

### What a specimen can be used for

| Data | Physical model exists | Use |
|---|---|---|
| A, 21 PLA bars in bending | Yes | Calibration of the material |
| A, cubic and BCC beams in bending (12 specimens, 2 designs) | Yes | Comparison |
| A, auxetic beams | No | None yet |
| A, compression | No: machine flexibility is included | Shape of curves only |
| A, TPU | No: rubber-like | None |
| B | Only the rule of mixtures | Statistics, grouped by design |

## 2. What has already been looked at

| Data | Training | Calibration | Model comparison | Inspected | May be called |
|---|---|---|---|---|---|
| A, PLA bars in bending | | Yes | | Yes | Calibration only |
| A, cubic and BCC beams | | | Yes, frame against solid | Yes | Experimentally compared |
| A, auxetic beams | | | | Yes | Inspected, no model |
| A, everything else | | | | Yes, in this audit | Inspected |
| B, 84 specimens | Yes, in turn | | Yes, 8 models | Yes | Cross-validated |
| Aluminium study, 300 + 60 panels | Yes | Yes | Yes, 12 models | Yes | Numerically evaluated |
| Composite study, 300 + 60 panels | Yes | Yes | Yes, over 20 splits | Yes | Numerically evaluated |

The first published figures of the composite study came from one split and were too good. They were corrected with 20 splits
([BENCHMARK.md](BENCHMARK.md)). New panels cost only computing time, so an untouched *numerical* test set can always be made.
An untouched *experimental* one cannot.

Previous results are kept as they were published, with their class from the last column.

## 3. Models

| Component | Works | Supported by measurements | Needs work |
|---|---|---|---|
| Plate theory | Yes. The frame converges to it within 0.13%. | No panel tested | 4% off in deflection at practical cell counts, 101% off for buckling outside the range |
| Timoshenko frame | Yes, 26 benchmarks | Stiffness of two beam designs, +3.0% and +9.9%, the first partly by cancelling errors | Joints are points. Sensitivity to joint stiffness was never measured. |
| 3D solid model | Yes, converges | **No.** 41 to 49% too stiff on the only comparison. | Not a reference for truth |
| Gaussian process, alone and on plate theory | Best for most outputs | No | Intervals too narrow in some splits |
| Tree ensembles | Weak on these smooth problems | No | Fixed settings, never tuned |
| Neural network | Best for buckling in 13 of 20 splits | No | Varies by a factor of 1.5 to 1.8 between seeds |
| PINN | Solves the plate equation within 0.22% | No | Of no use where a formula exists |
| Conformal intervals | Coverage 83 to 93% in the median | No | Down to 66% on unseen cell counts, because replicates of a group are treated as independent |
| NSGA-II | Finds two known fronts, every candidate is solved again | No | Does not know how close the nearest training design is |
| Features | Six dimensions, one lattice pattern per model | | Cannot describe the pattern or a missing strut |

Two kinds of learning really happen in the PINN: the loss contains the plate equation, the material law and the moment equilibrium,
and the supports are built into the network. The two "+ GP" models are hybrids: a physical result multiplied by a learned factor.

## 4. What this permits

| Idea | Decision | Why |
|---|---|---|
| Graph network on panels | **Try it** | Struts and joints are a graph. A table cannot describe patterns or missing struts, and training data can be computed. |
| Correction learned from measured lattices | **Not possible** | Two designs. A correction with one free number would already use up half of the evidence. |
| Hybrid on data set B | Try it, with grouped validation | 24 designs, and the rule of mixtures as physics |
| Frame corrected towards the solid model | Try it, as model-to-model difference | Both are numerical. The solid model is not the truth. |
| Neural operators (FNO, DeepONet) | **Not now** | The input is six numbers and the plate has an exact series. There are no field measurements. |
| Voxel or mesh networks | **Not now** | Struts are thin: a voxel model of a 0.8 m panel with 4 mm struts needs millions of cells to hold what a graph holds in a few hundred |
| Planning of the next experiment | **Try it** | It addresses the open question directly: which test separates strut size from joint stiffness? |
