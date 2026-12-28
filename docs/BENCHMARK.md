# Which model should be used?

Three comparisons with three different references. A model that wins one of them has not won the others.

## 1. Against the frame solver (synthetic)

Deflection of composite panels, 49 unseen designs and 60 outside the training range. Full tables in
[benchmarks](../benchmarks/README.md).

| Model | Unseen | Outside |
|---|---|---|
| Plate theory + Gaussian process | 0.09% | 2.3% |
| PINN + Gaussian process | 0.10% | 2.5% |
| Gaussian process | 0.44% | 11% |
| Plate theory alone | 3.8% | 5.1% |
| PINN alone | 3.9% | 5.1% |
| Tree ensembles, lowest of five | 15% | 48% |

The PINN needs training to reach the accuracy of a formula that takes microseconds. **For this problem it has no practical
justification.** It would need a problem without an exact solution, such as clamped or variable-stiffness plates.

## 2. Measured stiffness of printed specimens

Reference: 84 tested specimens in 24 groups, published by Juan Sebastian Leon, Universidad Industrial de Santander
([Mendeley Data nvzrft8c7d](https://doi.org/10.17632/nvzrft8c7d.1), CC BY 4.0). The task is to predict the stiffness of a density that
was not tested. Each group is left out in turn with **all** its replicates.

Specimens of the same design scatter by 6.8%, so no model can be expected to do better than that on a single specimen.

| Model | Mean error | 95% interval | Between tested densities | Beyond them |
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
- **Between tested densities**, the simplest models are as good as the learned ones.
- **Beyond them**, every model is poor. A mean error of 23% is not usable for design.
- Errors here are a hundred times larger than in section 1. That is the difference between learning a solver and predicting a
  measurement.
- **No PINN and no frame model**, because the data set does not state cell sizes or wall widths. Without geometry there is no
  equation to solve.

Limits: one laboratory, units partly inferred, published moduli used as given, untuned models, 24 groups.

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
| Hundreds of designs, inside the sampled range | Plate theory + Gaussian process, with finalists solved again |
| Outside the sampled range | The frame solver |
| Stocky struts, thicker than a fifth of their spacing | A 3D solid model |
| Printed parts | A measurement. Dimensions and bonding matter more than the choice of model. |
