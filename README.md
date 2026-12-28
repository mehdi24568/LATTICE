<h1 align="center">LATTICE</h1>

<p align="center"><b>Physics-Informed Surrogate &amp; Structural Optimization Studio</b></p>

<p align="center">
A local desktop application that simulates lattice panels, learns fast predictors from the results,<br>
measures where those predictors stop being reliable, and checks every optimized design with the original solver.
</p>

<p align="center">
<img alt="Status: research prototype" src="https://img.shields.io/badge/status-research%20prototype-b07a1e">
<a href="LICENSE"><img alt="Licence: Apache 2.0" src="https://img.shields.io/badge/licence-Apache%202.0-0e3b43"></a>
<img alt="Platform: Windows" src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0e3b43">
<img alt="Python 3.13" src="https://img.shields.io/badge/Python-3.13-0090a0?logo=python&logoColor=white">
<img alt="PyTorch 2.16" src="https://img.shields.io/badge/PyTorch-2.16-0090a0?logo=pytorch&logoColor=white">
<img alt="React 19" src="https://img.shields.io/badge/React-19-4f58b0?logo=react&logoColor=white">
<img alt="Electron 45" src="https://img.shields.io/badge/Electron-45-4f58b0?logo=electron&logoColor=white">
</p>

<p align="center">
<a href="#install">Install</a> ·
<a href="#first-demonstration">First demonstration</a> ·
<a href="docs/ARCHITECTURE.md">Architecture</a> ·
<a href="docs/METHODS.md">Methods</a> ·
<a href="docs/VALIDATION.md">Validation</a> ·
<a href="#limitations">Limitations</a>
</p>

![LATTICE showing the calculated deflection of a 7 by 6 orthogrid panel](docs/images/simulation.png)

> [!IMPORTANT]
> LATTICE is a research and design-exploration tool. **No result has been compared with a physical panel, and nothing
> it produces is a certified engineering analysis.** See [Limitations](#limitations).

## Why it exists

Exploring an engineering design means running many similar simulations. A learned model can replace most of them, but it
raises a harder question: when can you believe it?

LATTICE puts structural analysis, surrogate modelling, uncertainty evaluation and multi-objective optimization into one
workflow, and answers that question with measurements. Models are scored on unseen designs and again outside their
training range. Final designs go back to the solver before they are called feasible.

```mermaid
flowchart LR
  A[Design] --> B[Simulate] --> C[Generate data] --> D[Train] --> E[Validate] --> F[Optimize] --> G[Explain]
  F -. "every candidate solved again" .-> B
```

| Step | What happens |
|---|---|
| **Design** | Choose one of four lattice families, its dimensions and a metal or fibre laminate |
| **Simulate** | Solve a 3D frame model for deflection, strength, vibration and buckling |
| **Generate data** | Sample and solve hundreds of designs in parallel |
| **Train** | Fit surrogates, and a neural network that learns the plate equations without simulation data |
| **Validate** | Score every model on unseen designs, inside and outside the training range |
| **Optimize** | Search for trade-offs, then solve each candidate again with the frame model |
| **Explain** | Build a report that labels each section as calculated, predicted, assumed or AI-written |

## What it found

Measured on the sample study: 360 aluminium orthogrid panels, on a four-core laptop processor without a graphics card.

| Question | Result |
|---|---|
| Is the solver right? | 26 of 26 numerical benchmarks pass. All four lattices converge to plate theory within 0.13%. |
| How good are the surrogates? | The best deflection model has 0.65% mean error on unseen designs and 3.6% outside the training range. |
| Does the physics-informed network work? | Yes. With no simulation data it matches the exact plate solution to 0.22% (median) and 1.54% (worst). |
| Does physics help the other models? | Most when data is scarce. With 15 training designs, plate theory cuts compliance error from 8.7% to 1.0%. |
| Do the optimized designs hold up? | All 24 candidates stayed feasible when the frame model solved them again. |

Three results are less flattering, and just as useful:

- **The neural network adds no real accuracy over plate theory.** This plate problem has an exact series solution, which
  is the practical choice. The network demonstrates the method.
- **Popular tree models fail here.** Random forests and boosting have 15 to 23% deflection error, and 54 to 68% outside
  the training range.
- **Uncertainty intervals break down outside the training range.** For buckling, nominal 90% intervals cover only 50% of
  true values there. The application warns about it and strikes them through.

Each statement is traced to its evidence in the [claims register](docs/CLAIMS_REGISTER.md).

## Capabilities

**Implemented and covered by tests**

| Area | Details |
|---|---|
| Structural model | 3D Timoshenko frame elements, natural frequencies, linear buckling, strength index, equilibrium checks |
| Lattices | Orthogrid, diagrid, triangular grid, X-braced grid; simply supported or clamped edges |
| Materials | Isotropic metals and symmetric, balanced laminates; classical lamination theory with Tsai-Hill failure |
| Datasets | Latin hypercube or Sobol sampling, splits without shared cell counts, content hash, CSV and Parquet |
| Surrogates | Twelve models compared on identical inputs and splits, including hybrids that correct plate theory |
| PINN | One network for all simply supported panels, trained on the governing equations only |
| Reliability | Split-conformal intervals, measured coverage, training-range warnings |
| Optimization | NSGA-II with constraints, frame solution of every candidate, sampling baseline, robustness study |
| Output | Checked STL, STEP and JSON geometry; HTML, Markdown and PDF reports |
| Desktop | Electron shell with a sandboxed page and a token-protected local service |

**Experimental**

| Area | State |
|---|---|
| Local AI analyst | Optional, needs Ollama. Its numbers are checked against stored results, its reasoning is not. In a trial, a small model made up comparisons. |
| GPU training | The code path exists and has never been run. |

**Not available**: installer package, CalculiX or other external solvers, datasets with clamped edges, macOS and Linux
setup. See the [roadmap](docs/ROADMAP.md).

## Screens

| | |
|:---:|:---:|
| ![Overview page with projects and benchmark results](docs/images/overview.png) **Overview** | ![Geometry page with a 3D lattice and material data](docs/images/geometry.png) **Geometry and material** |
| ![Bar charts of twelve models ranked by error](docs/images/surrogate.png) **Model comparison** | ![PINN training curves and accuracy](docs/images/physics.png) **Physics-informed network** |
| ![Predictions with intervals and training range](docs/images/reliability.png) **Reliability** | ![Pareto front of mass against deflection](docs/images/optimization.png) **Optimization** |
| ![Dataset page with design space and splits](docs/images/dataset.png) **Dataset** | ![Generated engineering report](docs/images/reports.png) **Generated report** |

All images are unedited captures of the running application showing the sample study.

## Install

You need Windows 10 or 11, [Python 3.13](https://www.python.org/downloads/) (64-bit),
[Node.js](https://nodejs.org/) 22.12 or newer, and about 3 GB of disk space.

Download or clone this repository, open PowerShell in its folder, and run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

```powershell
.\LATTICE.cmd
```

Setup takes about ten minutes. It downloads packages from PyPI, PyTorch, npm and the Electron releases on GitHub.
Everything goes into `%USERPROFILE%\.lattice`; nothing is installed system-wide. Options and fixes are in
[INSTALL.md](docs/INSTALL.md).

## First demonstration

Results are not stored in the repository, so a new installation starts empty. One command calculates the sample study.
The quick version takes one to two minutes. It uses fewer designs and skips the 3D solid check, so its numbers differ
from those above. Without `--quick` the full study takes about six minutes and gives the numbers above.

```powershell
$env:PYTHONPATH = "backend"; & "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" -m lattice workflow --quick
```

Then start LATTICE, choose **Open sample project** on the Overview page, and look at:

1. **Simulation**: the deflected panel. Switch to Strength or a vibration mode.
2. **Surrogates**: the ranking of the models, inside and outside the training range.
3. **Reliability**: set the depth to 25 mm. The design leaves the training range and the intervals are struck through.
4. **Optimization**: select a point on the front to see its margins, then open it in Geometry.
5. **Reports**: the generated report, ready to save as PDF.

## Limitations

- **No physical validation.** No panel has been built or tested. Agreement with theory and with another numerical model is
  not agreement with reality.
- **No certification.** Do not use LATTICE to approve a structure.
- **Idealized mechanics.** Linear elasticity, small displacements, rigid and perfect joints, perfect geometry. No fatigue,
  fracture, delamination or stress concentration at joints. Real buckling loads are lower than ideal ones.
- **Some material values are assumed.** The Poisson's ratio of aluminium 6061-T6 and two shear moduli of each laminate
  were not confirmed in a source. The application shows the origin of every material.
- **No comparison with an established solver.** CalculiX is not integrated. The 3D solid check covers orthogrids only.
- **Narrow learning problem.** Six variables, one lattice, one material and one load at a time. Other problems may rank the
  models differently.
- **Limited platforms.** Developed and tested on one Windows 11 computer. There is no installer package, and the GPU path
  has not been validated.

The full discussion is in [VALIDATION.md](docs/VALIDATION.md).

## How it is built

An Electron window shows a React interface, which talks to a Python service on the same computer. The service holds all
calculations and stores results in SQLite and plain files. The [architecture document](docs/ARCHITECTURE.md) has the
diagram, the data schema and the security design.

| Layer | Technologies |
|---|---|
| Numerics | NumPy 2.5, SciPy 1.18, Shapely 2.2 |
| Learning | PyTorch 2.16 (CPU), scikit-learn 1.10, XGBoost 3.5 (optional) |
| Data | pandas 3.1, PyArrow 27, SQLite |
| Service | Python 3.13, FastAPI 0.169, Pydantic 2.14, Uvicorn 0.58 |
| Interface | React 19.3, TypeScript 7.1, three.js 0.188, Vite 8.4 |
| Desktop | Electron 45.8 |
| Checks and export | scikit-fem 13 (3D solid), build123d 0.15 (STEP), pytest 9.2 |

## Tests

65 automated tests cover the mechanics, data leakage, calibration, network derivatives, optimization, the HTTP interface,
the complete workflow and the real desktop window. They take two to three minutes.

```powershell
& "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" -m pytest -n 4
```

The 26 numerical benchmarks can also be run alone:

```powershell
$env:PYTHONPATH = "backend"; & "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" -m lattice verify
```

## Documentation

| Document | Contents |
|---|---|
| [Methods](docs/METHODS.md) | Equations, solver assumptions, materials, PINN, benchmark protocol, optimization |
| [Validation](docs/VALIDATION.md) | Measured evidence and known limitations |
| [Claims register](docs/CLAIMS_REGISTER.md) | Every claim, its evidence and how to reproduce it |
| [Architecture](docs/ARCHITECTURE.md) | Components, data schema, security |
| [Installation](docs/INSTALL.md) | Setup options, settings, troubleshooting |
| [Roadmap](docs/ROADMAP.md) | What is missing and what comes next |
| [Changelog](CHANGELOG.md) | Release history |

## Contributing, citation and licence

Bug reports and technical criticism are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). To cite LATTICE, use
[CITATION.cff](CITATION.cff).

Copyright 2026 Mehdi Majd. Licensed under the [Apache License 2.0](LICENSE): you may use, change and redistribute LATTICE,
including commercially, if you keep the licence and the [notice](NOTICE). It comes without warranty. Dependencies keep
their own licences, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
