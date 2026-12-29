# Benchmarks

Measured results as plain tables, so they can be checked or plotted without installing LATTICE. The first five come from the
composite panel study in [examples/composite-panel](../examples/composite-panel/README.md). A test fails if a table and
the study disagree, or if a run is missing from the repeated splits.

| Table | Kind of evidence | Contents |
|---|---|---|
| [solver_verification.csv](solver_verification.csv) | Numerical verification | 26 cases with a known answer: closed forms, a published laminate, plate theory and an independent 3D solid model |
| [model_comparison.csv](model_comparison.csv) | Cross-model comparison | Twelve models scored against the frame solver on **one** split. Do not quote it without the repeated splits. |
| [repeated_splits.csv](repeated_splits.csv) | Cross-model comparison | The same models over 20 other data splits: median, spread, coverage and how often each was best |
| [repeated_splits_runs.csv](repeated_splits_runs.csv) | Cross-model comparison | Every single run behind that summary |
| [pareto_candidates.csv](pareto_candidates.csv) | Synthetic benchmark | The designs the search proposed, with the frame solver's results |

### Studies of the learning part

What follows from them is in the [generalisation audit](../docs/MODEL_GENERALISATION_AUDIT.md).

| Table | Script | Reference | Contents |
|---|---|---|---|
| [measured_stiffness.csv](measured_stiffness.csv), [intervals](measured_stiffness_intervals.csv) | `measured_stiffness.py` | **Measured**, published by others | Ten models, four ways to split 84 specimens of 24 designs |
| [geometry_network_runs.csv](geometry_network_runs.csv) | `geometry_network.py` | Frame model | Graph network against tables of numbers: unseen cell counts, missing struts, unseen lattice |
| [added_models.csv](added_models.csv), [interval_coverage.csv](interval_coverage.csv) | `interval_coverage.py` | Frame model | Models added later, and two ways to calibrate intervals, over the 20 splits |
| [panel_errors.csv](panel_errors.csv) | `panel_errors.py` | Frame model | Errors in millimetres, millijoules, hertz and kilonewtons per metre, with bias and worst cases |
| [multi_fidelity.csv](multi_fidelity.csv), [panels](frame_solid_panels.csv) | `multi_fidelity.py` | Frame model, solid model | What a cheap calculation adds to a learned one |
| [active_learning.csv](active_learning.csv) | `active_learning.py` | Frame model | Planned against random sampling, replayed |
| [physical_rules.csv](physical_rules.csv) | `physical_rules.py` | None needed | How often predictions move against physics |
| [joint_sensitivity.csv](joint_sensitivity.csv) | `joint_sensitivity.py` | Measured beams | Assumed changes of struts, joints and contact |
| [performance.csv](performance.csv) | `performance.py` | Frame model | Time, memory, size and honest speed-up |

Only the rows marked **measured** contain physical measurements. The others compare calculations with calculations, which is not experimental validation.

**Columns of the model comparison.** Errors are mean relative errors, so 0.01 means 1%. *Validation* chose the model used
for each output. *Test* is on designs whose combination of cell counts appears nowhere else. *Out of range* is on designs
beyond the training ranges. *Coverage* is the share of solver results inside the nominal 90% interval.

**Sets in the repeated splits.** *splits*: 20 new divisions of the data, each with its own model seed. *training*: the published
division with ten model seeds. *scarce*: the 20 divisions with 15 training designs. *p10* and *p90* enclose the middle 80% of
runs. What follows from them is in [BENCHMARK.md](../docs/BENCHMARK.md#1-against-the-frame-solver-synthetic).

**Units** are SI: metres, kilograms, joules, hertz, newtons per metre. The strength index has no unit and failure is at 1.

## Reproduce them

Calculate the 26 benchmark cases again and print the errors, in about a minute:

```powershell
$env:PYTHONPATH = "backend"; & "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" -m lattice verify
```

Write the tables again from the stored study:

```powershell
$env:PYTHONPATH = "backend"; & "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" benchmarks\tables.py
```

Repeat the model comparison over all splits. This first checks that the published split gives the published table, and took
21 minutes on a four-core laptop:

```powershell
$env:PYTHONPATH = "backend"; & "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" benchmarks\repeated_splits.py
```

XGBoost gives other results with another number of threads, even with the same seed. The script therefore fixes two, as in the
study.

The studies of the learning part all start the same way. Each takes between three minutes and several hours, as noted in its first lines or its last output:

```powershell
$env:PYTHONPATH = "backend"; & "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" benchmarks\multi_fidelity.py
```

`measured_stiffness.py` needs the folder with the three workbooks of [nvzrft8c7d](https://doi.org/10.17632/nvzrft8c7d.1) as an argument. They are not part of this repository.

The study itself is calculated by [build_study.py](../examples/composite-panel/build_study.py).
