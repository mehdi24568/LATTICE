# Benchmarks

Measured results as plain tables, so they can be checked or plotted without installing LATTICE. All of them come from the
composite panel study in [examples/composite-panel](../examples/composite-panel/README.md). A test fails if a table and
the study disagree, or if a run is missing from the repeated splits.

| Table | Kind of evidence | Contents |
|---|---|---|
| [solver_verification.csv](solver_verification.csv) | Numerical verification | 26 cases with a known answer: closed forms, a published laminate, plate theory and an independent 3D solid model |
| [model_comparison.csv](model_comparison.csv) | Cross-model comparison | Twelve models scored against the frame solver on **one** split. Do not quote it without the repeated splits. |
| [repeated_splits.csv](repeated_splits.csv) | Cross-model comparison | The same models over 20 other data splits: median, spread, coverage and how often each was best |
| [repeated_splits_runs.csv](repeated_splits_runs.csv) | Cross-model comparison | Every single run behind that summary |
| [pareto_candidates.csv](pareto_candidates.csv) | Synthetic benchmark | The designs the search proposed, with the frame solver's results |

None of this is experimental validation. The reference in all tables but the first is LATTICE's own solver.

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

The study itself is calculated by [build_study.py](../examples/composite-panel/build_study.py).
