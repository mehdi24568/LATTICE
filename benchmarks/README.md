# Benchmarks

Measured results as plain tables, so they can be checked or plotted without installing LATTICE. All of them come from the
composite panel study in [examples/composite-panel](../examples/composite-panel/README.md). A test fails if a table and
the study disagree.

| Table | Kind of evidence | Contents |
|---|---|---|
| [solver_verification.csv](solver_verification.csv) | Numerical verification | 26 cases with a known answer: closed forms, a published laminate, plate theory and an independent 3D solid model |
| [model_comparison.csv](model_comparison.csv) | Cross-model comparison | Twelve models scored against the frame solver |
| [pareto_candidates.csv](pareto_candidates.csv) | Synthetic benchmark | The designs the search proposed, with the frame solver's results |

None of this is experimental validation. The reference in the second and third table is LATTICE's own solver.

**Columns of the model comparison.** Errors are mean relative errors, so 0.01 means 1%. *Validation* chose the model used
for each output. *Test* is on designs whose combination of cell counts appears nowhere else. *Out of range* is on designs
beyond the training ranges. *Coverage* is the share of solver results inside the nominal 90% interval.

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

The study itself is calculated by [build_study.py](../examples/composite-panel/build_study.py).
