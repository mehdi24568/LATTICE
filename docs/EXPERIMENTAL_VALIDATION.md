# Comparison with experiments

LATTICE has been compared with **one** set of published measurements: small 3D-printed PLA beams with lattice cores, bent at
three points. This page says what was compared, what came out, and what it does not show.

> [!IMPORTANT]
> This is not a validation of lattice panels, of fibre composites, or of the surrogate models. No panel has been tested.

## Kinds of evidence

| Label | Meaning |
|---|---|
| `SYNTHETIC_DEMO` | Calculated by LATTICE. Every generated data set and the demo study. |
| `PUBLIC_EXPERIMENTAL` | Measured and published by others |
| `USER_EXPERIMENTAL` | Imported by the user, who vouches for it |

The label is stored with the data and shown wherever the data appears. It cannot be changed after import.

## Public data sets examined

All were downloaded from Mendeley Data, checked against the publisher's checksums, and opened file by file. All are licensed
CC BY 4.0.

| | A | B | C |
|---|---|---|---|
| Record | [dbzdkz95f8](https://doi.org/10.17632/dbzdkz95f8.1) | [nvzrft8c7d](https://doi.org/10.17632/nvzrft8c7d.1) | [wpb6dbpkfn](https://data.mendeley.com/datasets/wpb6dbpkfn) |
| Author | Marcelo Tapia, Universidad de Talca, 2026 | Juan Sebastian Leon, Universidad Industrial de Santander, 2021 | Prajapati et al., National Taiwan University of Science and Technology, 2022 |
| Material and process | PLA and TPU, filament printing | Printed polymer infill patterns | Foam-filled printed cells |
| Orientation | Three directions for solid bars; not stated for lattices | Not stated | |
| Architecture | Cubic, BCC and auxetic, with and without skins | Grid, triangle, hexagon, rectangle | Closed shapes with foam |
| Relative density | 0.135 to 0.284 | Not reported. Nominal infill 0.2 to 0.75, a printer setting | |
| Dimensions | Complete | Cell size and wall width not stated | |
| Tests | Bending and compression | Compression and tension | Crushing |
| Supports | Rollers, span 64 mm; one sheet says 100.79 mm | Not stated | |
| Speed, equipment | Not stated | Speed not stated; MTS Bionix 370 | |
| Replicates | 6 per lattice, 7 per bar direction | 2 to 5 | Summary only |
| Units | Stated | Missing in several headers | |
| Material stiffness | Measured on separate bars | Solid specimens included | |
| Measurement uncertainty | Not stated | Not stated | |

## Compatibility

| Class | Meaning |
|---|---|
| 1 | Directly compatible with a LATTICE panel model |
| 2 | Useful for testing a limited part of the physics |
| 3 | Useful for the import, or for statistics without physics |
| 4 | Not compatible |

| Data | Class | Reason |
|---|---|---|
| **None found** | **1** | No public data set has a strut panel under pressure with known geometry and material |
| A, solid PLA bars in bending | 2 | Gives the material stiffness |
| A, cubic and BCC PLA beams in bending | 2 | Strut structures with known geometry. Only the initial stiffness, because everything later is non-linear. |
| A, auxetic beams | 3 | LATTICE has no model for the cell |
| A, compression | 3 | Displacement appears to include the machine's own flexibility, which hides the stiffness of the specimen |
| A, TPU | 4 | Rubber-like, large strain |
| B | 3 | Geometry is not described, so no physical model can be built. Used for the [infill benchmark](BENCHMARK.md#2-measured-stiffness-of-printed-specimens). |
| C | 4 | Foam-filled crushing. Raw curves are in a proprietary format. |

One more record was found but not examined: [8crtg79jt7](https://doi.org/10.17632/8crtg79jt7.1) (Fuyuan Liu, Xi'an
Jiaotong-Liverpool University, 2022) has bending curves and STL models of four lattices, one of them BCC. Its page states no
material, span or strut size.

## Method

The order is fixed so that the answer cannot influence the prediction.

1. **Material.** The modulus comes from the 21 solid bars. It is the mean of all bars, and its uncertainty is the scatter
   between them.
2. **Prediction.** Stiffness of each lattice beam from that modulus and the nominal dimensions. The interval contains the
   uncertainty of the modulus, of Poisson's ratio, and an assumed ± 0.05 mm on the strut size.
3. **Comparison.** Only then are the lattice curves read.

A specimen is used for calibration or for testing, never both. The number of observations is the number of specimens, not the
number of samples in a curve. Nothing is tuned to the test results.

**Reading a curve.** The stiffness is the slope between 20% and 40% of the peak load. The soft start of the curve, where
specimen and rollers settle, is removed by shifting the origin to where that line meets zero load. The straight part ends
where the curve stays more than 5% away from the line.

**Measures**

| Measure | Why it is there |
|---|---|
| Stiffness error | The main result. A linear model claims exactly this. |
| Displacement error | The same information in terms of a deflection limit |
| MAE, RMSE | Load error along the straight part, in newtons |
| Relative RMSE | Comparable between specimens |
| Curve-shape error | Departure from a straight line, whatever the stiffness |
| Energy error | Work up to the end of the straight part. Not the energy absorbed in crushing. |
| Interval coverage | Share of specimens inside the predicted 90% interval |
| Error against combined uncertainty | Whether the error is larger than inputs and scatter can explain, following the idea of ASME V&V 20 |

Peak load is measured and shown, but never predicted, because LATTICE has no strength model for these parts.

## Results

Modulus from the bars: **3.02 GPa** (3.09, 3.10 and 2.87 GPa in the three print directions).

| Beam | Measured stiffness | Frame model | Error | 3D solid model | Specimens inside the interval |
|---|---|---|---|---|---|
| Cubic, 6 specimens | 41.35 N/mm | 42.6 N/mm | +3.0% | +49%, or +41% with a fine mesh | 6 of 6 |
| BCC, 6 specimens | 466.9 N/mm | 513.2 N/mm | +9.9% | not available | 5 of 6 |
| Auxetic, 6 specimens | measured | no model, no prediction | | | |

**The 3% is not a success.** The frame treats joints as points, which makes it too flexible for struts this thick (spacing 6.9
times the width). The solid model has the joints and is much stiffer than the printed part. So the part is more flexible
than its drawing, and the frame's own error happens to cancel most of that. Possible causes are thinner struts than drawn, weak
bonding between layers, and a lower modulus in thin printed struts than in solid bars. The data set has no measured strut
sizes, so this cannot be settled.

**Mesh of the solid model.** Stiffness still falls slightly with refinement, so the converged value is a little below the last
row. The conclusion does not depend on it.

| Unknowns | Stiffness | Error |
|---|---|---|
| 31,779 (used in the application, 15 s) | 61.6 N/mm | +49% |
| 97,155 | 59.8 N/mm | +45% |
| 145,215 (9 minutes) | 58.4 N/mm | +41% |

**What could explain it.** Each line changes one thing in the calculation. All changes are **assumed**, because the data set reports neither
printed strut sizes nor anything about joints. Table: [joint_sensitivity.csv](../benchmarks/joint_sensitivity.csv).

| Assumed change | Cubic beam | BCC beam |
|---|---|---|
| Struts 0.1 mm thinner than drawn | −23% | −13% |
| Struts 0.05 mm thicker | +13% | +7% |
| Joints ten times as flexible | −53% | −49% |
| Perfectly rigid joints | +31% | +14% |
| Span 1 mm longer | −3% | −1% |
| Poisson's ratio 0.30 or 0.40 instead of 0.35 | 0.2% | 0.1% |
| Solid model, roller contact half as wide | −0.2% | |
| Solid model, struts 0.1 mm thinner | −25%, which leaves it 12% above the tests | |

- Missing joint stiffness in the frame accounts for up to 31% of the 37 to 45% between frame and solid model. The rest is not explained.
- The width of the roller contact and Poisson's ratio do not matter.
- With rigid joints, the frame meets both tests if struts are 0.10 mm (cubic) and 0.14 mm (BCC) thinner than drawn. With ordinary joints it needs
  0.01 and 0.07 mm. **Stiffness alone cannot tell these stories apart.** Measured strut sizes can, which is what the
  [test programme](TEST_PROGRAMME.md) and the Experiment Planner ask for.

The disagreement stays **unresolved**.

**The BCC result needs a caveat.** Its error lies within the uncertainty only because of the assumed strut tolerance. Without that
assumption, the error is larger than the uncertainty.

**Range.** The cubic beams leave the straight part at 62% of their peak load, the BCC beams at 98%. Everything after that is
outside the model.

## What this changes

| Question | Answer |
|---|---|
| Is the frame model valid for stocky printed lattices? | **Not shown.** Its error partly cancels another. |
| Is it valid for panels with slender struts? | Unknown. Needs the [test programme](TEST_PROGRAMME.md). |
| Do the surrogates agree with experiments? | Not testable here. They were trained on panels under pressure, another structure. |
| Did the comparison find something useful? | Yes. A single small error can mislead, and joint stiffness and as-built dimensions matter more than surrogate accuracy. |

## Repeat it

In the application: **Validation Lab**, *Open the published tests*, *Predict and compare*. Or from PowerShell:

```powershell
$env:PYTHONPATH = "backend"; & "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" -m lattice validate --solid
```

The bundled files are an unmodified excerpt, described in
[examples/experiments/talca-pla-beams](../examples/experiments/talca-pla-beams/README.md).

## Using your own tests

Import CSV or XLSX files with displacement and force, or displacement and pressure. LATTICE proposes which column is which.
You confirm the units, describe the specimen, and see a quality report before anything is saved. It lists missing values, text
in number columns, repeated samples, reversals and outliers. Nothing is removed or smoothed. The original file is kept
read-only with its checksum, and every conversion is listed.

Models are available for solid bars and skinned cubic or BCC beams in three-point bending, and for lattice panels under
pressure. For anything else the data can be stored and viewed, and LATTICE states that it makes no prediction. Panels of
laminate cannot be compared in the Validation Lab yet.
