<h1 align="center">LATTICE</h1>

<p align="center"><b>Physics-Informed Surrogate &amp; Structural Optimization Studio</b></p>

<p align="center">
Design a lattice panel, solve it, teach fast models to predict it, find out where those models fail,<br>
optimize it with every finalist solved again, and compare predictions with real tests. All on your own computer.
</p>

<p align="center">
<a href="https://github.com/mehdi24568/LATTICE/actions/workflows/tests.yml"><img alt="Clean install and tests" src="https://github.com/mehdi24568/LATTICE/actions/workflows/tests.yml/badge.svg"></a>
<img alt="Status: research prototype" src="https://img.shields.io/badge/status-research%20prototype-b07a1e">
<a href="LICENSE"><img alt="Licence: Apache 2.0" src="https://img.shields.io/badge/licence-Apache%202.0-0e3b43"></a>
<img alt="Platform: Windows" src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0e3b43">
<img alt="Python 3.13" src="https://img.shields.io/badge/Python-3.13-0090a0?logo=python&logoColor=white">
<img alt="PyTorch 2.16" src="https://img.shields.io/badge/PyTorch-2.16-0090a0?logo=pytorch&logoColor=white">
<img alt="React 19" src="https://img.shields.io/badge/React-19-4f58b0?logo=react&logoColor=white">
</p>

<p align="center">
<a href="#try-the-demo">Try the demo</a> ·
<a href="#results">Results</a> ·
<a href="docs/METHODS.md">Methods</a> ·
<a href="docs/EXPERIMENTAL_VALIDATION.md">Experiments</a> ·
<a href="docs/VALIDATION.md">Validation</a> ·
<a href="docs/ARCHITECTURE.md">Architecture</a> ·
<a href="#limitations">Limitations</a>
</p>

![The guided demo: inspecting the lattice, solving it, testing the predictions, replaying the search and comparing candidates](docs/media/lattice-demo.gif)

<p align="center"><a href="#screens">Watch the full demo video</a>, recorded from the running application</p>

> [!IMPORTANT]
> LATTICE is a research and design-exploration tool. **No lattice panel has been tested, and nothing it produces is a
> certified engineering analysis.** Its one [comparison with experiments](#compared-with-real-tests) is on small printed
> beams. See [Limitations](#limitations).

## The problem

Improving a structure means solving many variants of it. A learned model can stand in for most of those solutions: in the
demo study it was about 25 times faster than the solver. It also raises a harder question: **when can you believe it?**

LATTICE answers with measurements. Every model is scored on designs it never saw and again outside the range it was
trained on. Every prediction carries an interval and a warning when it leaves tested ground. No optimized design is
reported until the solver has confirmed it.

```mermaid
flowchart LR
  A[01 Design] --> B[02 Simulate] --> C[03 Learn] --> D[04 Validate] --> E[05 Optimize] --> F[06 Export]
  E -. "every finalist solved again" .-> B
```

## Try the demo

You need Windows 10 or 11 (64-bit), about 3 GB of disk space, and an internet connection for the first setup. LATTICE
uses [Python 3.13](https://www.python.org/downloads/) and [Node.js](https://nodejs.org/) 22.12 or newer. If one is
missing, setup offers to install it.

Download or clone this repository, open PowerShell in its folder, and run:

```powershell
.\LATTICE.cmd demo
```

The first run offers to set everything up, which takes 7 to 15 minutes, depending on
the connection. After that the demo opens in seconds and needs
no internet connection, account or AI model. Details and fixes are in [INSTALL.md](docs/INSTALL.md).

**The task:** a 700 x 600 mm carbon-fibre lattice panel carries 5 kPa, about 214 kg. It may bend 2.4 mm at most. The
first guess bends 3.8 mm.

| Step | What you do |
|---|---|
| **01 Design** | Turn the lattice in 3D, see its load, supports and laminate, change its struts |
| **02 Simulate** | Solve it on your computer and see bending, strength, vibration and buckling |
| **03 Learn** | Compare twelve models trained on 360 solved panels |
| **04 Validate** | Push a prediction out of its tested range and compare it with the solver |
| **05 Optimize** | Replay the search, pick designs from the Pareto front, compare them side by side |
| **06 Export** | Build an engineering report, save checked STEP or STL geometry |

The dataset, trained models and search are precomputed so that you do not have to wait. Each one is labelled
*Precomputed* with its date, and has a button that runs the real calculation on your computer. Single simulations always
run live. The demo has its own workspace, can be reset at any time, and never touches your projects.

## Results

### The demo study

Composite triangular grid, 360 solved panels, four-core laptop processor without a graphics card.

| Design | Mass | Deflection (limit 2.4 mm) | Varied copies that hold every limit |
|---|---|---|---|
| Starting design | 1.00 kg | 3.77 mm, fails | |
| Lightest found | 0.98 kg | 2.36 mm | 47% |
| Recommended, with margin | 1.16 kg | 1.83 mm | 100% |
| Stiffer option | 2.23 kg | 0.90 mm | 100% |

The lightest design meets every limit on paper, and more than half of its slightly varied copies break one. Finding that
out is the point of the exercise. All 24 designs proposed by the search held every limit when the solver checked them.
Their front covers 1.13 times the objective area of 60 sampled designs.

"Varied copies" are 60 solver runs with stiffness, load and strut size scattered by assumed amounts, not by measured
manufacturing data.

### Which model predicts best

Mean relative error of the deflection against the solver. Each value is the median of 20 different data splits, with the
range that holds the middle 80% of them:

| Model | Unseen designs | Outside the training range |
|---|---|---|
| Plate theory corrected by a Gaussian process | 0.18% (0.12 to 0.47) | 2.9% (2.4 to 3.3) |
| Physics-informed network corrected by a Gaussian process | 0.20% (0.11 to 0.45) | 3.0% (2.5 to 3.5) |
| Gaussian process | 0.60% (0.35 to 0.87) | 7.7% (3.8 to 11) |
| Neural network | 1.7% (1.3 to 2.2) | 10% (8.2 to 13) |
| Quadratic ridge | 1.9% (1.4 to 2.3) | 4.5% (3.8 to 5.1) |
| Plate theory alone | 3.9% (3.4 to 4.7) | 5.1% |
| Physics-informed network alone | 4.0% (3.5 to 4.8) | 5.1% |
| Tree ensembles (lowest of five) | 18% (15 to 21) | 52% (50 to 54) |

The first two are too close to separate. For buckling, the neural network was the most accurate in 13 of 20 splits and the
corrected plate theory in 6. Models are untuned. An earlier version of this page gave 0.09% from a single split; none of
the 20 was that good. Details are in the [benchmark](docs/BENCHMARK.md#1-against-the-frame-solver-synthetic).

### What else was measured

| Question | Result |
|---|---|
| Is the solver right? | 26 of 26 numerical benchmarks pass. All four lattices converge to plate theory within 0.13%. |
| Does the physics-informed network work? | Yes. Without simulation data it matches the exact plate solution to 0.22% (median) and 1.54% (worst). |
| Is it better than conventional methods? | **No.** This plate problem has an exact formula, which is the practical choice. The network demonstrates the method. |
| Does physics help the other models? | Most when data is scarce. With 15 training designs it cuts compliance error from 12% to 0.63% (medians of 20 splits). |
| Do the rankings generalize? | Not fully. The best model for buckling and strength changes with the data split. In a second study with aluminium orthogrids, the plain Gaussian process predicts deflection best. |
| Do uncertainty intervals always hold? | No. Nominal 90% intervals of the chosen models caught as few as 66% of deflections on unseen designs, and 42% of buckling results outside the training range. |

Every statement is traced to its evidence in the [claims register](docs/CLAIMS_REGISTER.md).

### Compared with real tests

![Validation Lab: measured load curves of printed beams, with the prediction, its interval and a written verdict](docs/images/09-validation-lab.png)

The **Validation Lab** imports measured curves, predicts the specimen from separately measured material, and shows the
difference. It ships with published bending tests of 3D-printed PLA beams (Marcelo Tapia, Universidad de Talca,
[CC BY 4.0](examples/experiments/talca-pla-beams/README.md)).

| Beam | Measured stiffness | Frame model | 3D solid model |
|---|---|---|---|
| Cubic core | 41.35 N/mm | +3.0% | +41 to +49% |
| BCC core | 466.9 N/mm | +9.9% | not available |

The 3% looks good and should not be trusted. The more detailed model shows that two errors partly cancel: point-like joints
make the frame too flexible, and the printed part is more flexible than its drawing. This result is about thick-strutted PLA
beams. **It does not validate panels, composites or the learned models.** Details are in
[EXPERIMENTAL_VALIDATION.md](docs/EXPERIMENTAL_VALIDATION.md).

## Screens

The whole demo in 91 seconds, recorded from the running application:

https://github.com/user-attachments/assets/0804e932-f03c-4134-b84b-c7f16fafe723

| | |
|:---:|:---:|
| ![Lattice panel in 3D with load arrows, supports, requirements and laminate](docs/images/02-geometry.png) **Geometry, load and supports** | ![Deflected panel with its results against the requirements](docs/images/03-simulation.png) **Simulation** |
| ![Twelve models ranked inside and outside the training range](docs/images/04-surrogates.png) **Model comparison** | ![Prediction leaving the tested range, with the interval struck through](docs/images/05-uncertainty.png) **Uncertainty and validation** |
| ![Pareto front of mass against deflection with three selected designs](docs/images/06-pareto.png) **Pareto optimization** | ![Four designs side by side with the share of each limit they use](docs/images/07-candidates.png) **Candidate comparison** |
| ![Generated engineering report and export options](docs/images/08-report.png) **Report and export** | ![Overview page of the full application](docs/images/01-overview.png) **Full application** |

All images are captures of the running application, reduced in size.

## Capabilities

**Implemented and covered by tests**

| Area | Details |
|---|---|
| Structural model | 3D Timoshenko frame elements, natural frequencies, linear buckling, strength index, equilibrium checks |
| Lattices | Orthogrid, diagrid, triangular grid, X-braced grid; simply supported or clamped edges |
| Materials | Isotropic metals and symmetric, balanced laminates; classical lamination theory with Tsai-Hill failure |
| Datasets | Latin hypercube or Sobol sampling, splits without shared cell counts, content hash, CSV and Parquet |
| Model Studio | Fourteen models on identical inputs and splits, including hybrids that correct plate theory. One panel through every model beside the physics. Model cards with version, data, limits and state. Counts of broken physical rules. |
| Physics-informed network | One network for all simply supported panels, trained on the governing equations only |
| Reliability | Split-conformal intervals, measured coverage, training-range warnings |
| Optimization | NSGA-II with constraints or a wanted value, kept near the training designs, solver check of every candidate, sampling baseline, robustness study, recorded approval by a person |
| Experiment Planner | Ranks the next specimens and the next simulations by what they would teach, with reasons and assumptions. A person approves or rejects. |
| Comparison with tests | CSV and XLSX import with quality report and unchanged originals; separate calibration and test specimens; error, uncertainty and applicability |
| Credibility | The state of every model is computed from stored comparisons. No state is called validated. |
| Projects | Design revisions, lineage of every result, backup and restore |
| Output | STL, STEP and JSON geometry, read back and checked; HTML, Markdown and PDF reports with full provenance |
| Desktop | Electron window with a sandboxed page and a token-protected local service, light and dark theme |

**Experimental:** an optional local AI analyst, which needs Ollama. Its numbers are checked against stored results, its
reasoning is not. GPU training exists in code and has never been run.

**Not available:** installer package, external solvers, datasets with clamped edges, macOS and Linux setup.

## Methods in brief

- **Solver.** Every strut is a chain of 3D beam elements with bending, shear, torsion and stretching. Linear statics,
  free vibration and linear buckling. Joints are rigid and counted once in the mass.
- **Supports and load.** Uniform pressure on the struts. Edges are held vertically and free to rotate and to move in plane.
- **Data.** 60% of the designs train the models, 10% choose between them, 15% set the intervals and 15% score them.
  Designs with the same cell counts never appear in two groups. A separate set lies outside the design range.
- **Intervals.** Split-conformal, at a nominal 90%. The coverage actually achieved is measured and shown.
- **Search.** NSGA-II minimizes mass and deflection under explicit limits. It is a heuristic, so its results are the best
  designs found and not proven optima.

Equations, material sources, assumptions and the benchmark protocol are in [METHODS.md](docs/METHODS.md).

## Limitations

- **No physical validation of panels.** No panel has been built or tested. Agreement with theory and with another numerical
  model is not agreement with reality. The one comparison with experiments covers printed PLA beams in bending.
- **No certification.** Do not use LATTICE to approve a structure.
- **Idealized mechanics.** Linear elasticity, small displacements, rigid and perfect joints, perfect geometry. No fatigue,
  fracture, delamination or stress concentration at joints. Real buckling loads are lower than ideal ones.
- **Some material values are assumed.** The Poisson's ratio of aluminium 6061-T6 and two shear moduli of each laminate
  were not confirmed in a source. The application shows the origin of every material.
- **No comparison with an established solver.** The independent 3D solid check covers orthogrids only.
- **Narrow learning problem.** Six variables, one lattice, one material and one load at a time.
- **Limited platforms.** Tested on one Windows 11 computer and on GitHub's Windows machines. There is no installer package.

The full discussion is in [VALIDATION.md](docs/VALIDATION.md#7-known-limitations).

## How it is built

An Electron window shows a React and three.js interface, which talks to a Python service on the same computer. The
service holds all calculations and stores results in SQLite and plain files. The [architecture](docs/ARCHITECTURE.md)
document has the diagram, data schema and security design.

| Layer | Technologies |
|---|---|
| Numerics | NumPy 2.5, SciPy 1.18, Shapely 2.2 |
| Learning | PyTorch 2.16 (CPU), scikit-learn 1.10, XGBoost 3.5 (optional) |
| Data and service | pandas 3.1, PyArrow 27, SQLite, FastAPI 0.169, Pydantic 2.14 |
| Interface | React 19.3, TypeScript 7.1, three.js 0.188, Vite 8.4, Electron 45.8 |
| Checks and export | scikit-fem 13 (3D solid), build123d 0.15 (STEP), pytest 9.2 |

## Tests

111 automated tests cover the mechanics, data leakage, calibration, network derivatives, optimization, the import and
comparison of measurements, the HTTP interface, the guided demo and the real desktop window. They take about five minutes.

```powershell
& "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" -m pytest -n 4
```

The 26 numerical benchmarks can also be run alone:

```powershell
$env:PYTHONPATH = "backend"; & "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" -m lattice verify
```

This recalculates the second study, with aluminium orthogrids, into your own workspace in about six minutes. Add
`--quick` for a one to two minute version with fewer designs and therefore different numbers.

```powershell
$env:PYTHONPATH = "backend"; & "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" -m lattice workflow
```

## Repository

| Path | Contents |
|---|---|
| [backend](backend) | calculations, learning, service and tests |
| [ui](ui), [desktop](desktop) | interface and desktop window |
| [examples](examples/composite-panel/README.md) | the demo study with its script, and the [published PLA tests](examples/experiments/talca-pla-beams/README.md) |
| [benchmarks](benchmarks/README.md) | measured results as tables |
| [docs](docs) | **Science:** [methods](docs/METHODS.md), [validation](docs/VALIDATION.md), [experiments](docs/EXPERIMENTAL_VALIDATION.md), [model benchmark](docs/BENCHMARK.md), [claims](docs/CLAIMS_REGISTER.md), [capability audit](docs/AUDIT.md)<br>**Learning:** [audit of data and models](docs/ENGINEERING_INTELLIGENCE_AUDIT.md), [architecture](docs/SCIENTIFIC_ML_ARCHITECTURE.md), [generalisation](docs/MODEL_GENERALISATION_AUDIT.md), [research log](docs/RESEARCH_LOG.md)<br>**Use:** [installation](docs/INSTALL.md), [architecture](docs/ARCHITECTURE.md), [deployment and security](docs/DEPLOYMENT.md)<br>**Plans:** [roadmap](docs/ROADMAP.md), [test programme](docs/TEST_PROGRAMME.md), [research](docs/RESEARCH_PLAN.md) |

## Roadmap

The next steps are those that would raise confidence most: a [measured panel](docs/TEST_PROGRAMME.md), a comparison with an
established solver, and confirmed material values. See [ROADMAP.md](docs/ROADMAP.md) and the [changelog](CHANGELOG.md).

## Contributing, citation and licence

Bug reports, technical criticism and test data are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). To cite LATTICE, use
[CITATION.cff](CITATION.cff).

Copyright 2026 Mehdi Majd. Licensed under the [Apache License 2.0](LICENSE): you may use, change and redistribute LATTICE,
including commercially, if you keep the licence and the [notice](NOTICE). It comes without warranty. Dependencies keep
their own licences, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
