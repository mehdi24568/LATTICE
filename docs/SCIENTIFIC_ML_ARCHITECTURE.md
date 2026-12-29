# Architecture of the learning part

How LATTICE keeps physics, learned models and measurements connected without mixing them up. The reasons come from the
[audit](ENGINEERING_INTELLIGENCE_AUDIT.md), the results are in the [generalisation audit](MODEL_GENERALISATION_AUDIT.md), and the decisions and
failures are in the [research log](RESEARCH_LOG.md).

## Rules

1. Every number carries its class: **EXPERIMENTAL**, **ANALYTICAL**, **NUMERICAL** or **SYNTHETIC**. The class belongs to the record, not to the screen.
2. A learned model never replaces a physical result silently. Final designs are solved by the frame model.
3. Records are added, not changed. Training again creates a new version.
4. Whole designs, not rows or curves, are kept together when data is divided.
5. No component may call anything validated. The state of a model is computed from records, and only a person can approve a test or a design.
6. Everything runs on the processor of one computer, without an account or a paid service.

## Parts

| Part | Module | Responsibility |
|---|---|---|
| Measured data | `experiments.py` | Import, units, quality checks, checksums, evidence class |
| Panel data | `data.py` | Sampling, solving, whole-group splits, content hash |
| Geometry as numbers | `data.py` | Six dimensions and plate theory |
| Geometry as a graph | `graph.py` | Joints, struts, supports, missing struts |
| Physics | `core/` | Plate series, frame, 3D solid, printed beams |
| Physics-informed network | `pinn.py` | Plate equation without labels |
| Learned models | `ml.py`, `graph.py` | Fit, predict, spread, conformal intervals, domain |
| Model cards and states | `registry.py` | Contract, versions, credibility state |
| Next simulation or test | `planner.py` | Ranks and explains, never executes |
| Design search | `optimize.py` | NSGA-II, constraints, domain guard, frame check |
| Comparison with tests | `validation.py` | Applicability, calibration, errors |
| Storage | `store.py` | Records with references to what they were made from |
| Services | `services.py`, `research.py` | One function per action, used by the interface, the HTTP API and the tests |

There is no plug-in system and no abstract base class. A new tabular model needs one entry in two tables of `ml.py`.

## One interface for all models

`fit(designs)`, `predict(designs)` in SI units, and `interval(designs, level)`. Every model predicts the logarithm of a positive output, so negative
stiffness or mass cannot occur.

Each trained model has a card with the same fields: inputs, outputs, physics it needs, training data and its hash, settings, seed, version, range,
limits, kind of uncertainty, evaluation against plate theory on the same designs, cost, and state.

### States

| State | Criterion | Who sets it |
|---|---|---|
| Experimental development | No result on unseen data is stored | Computed |
| Numerically evaluated | Tested on unseen designs that a solver calculated | Computed |
| Calibration only | Measurements set the model, none tested it | Computed |
| Experimentally compared | Compared with measurements that did not set it, but had been inspected | Computed |
| Cross-validated | Measurements took turns, whole designs left out | Computed |
| Independently evaluated | Measurements declared unseen before the comparison | A person. LATTICE has no such case. |
| External validation | The same, by another group on its own specimens | A person. LATTICE has no such case. |
| Out of domain | The question lies outside the range of the data | Computed for each prediction |
| Unresolved | Compared, and the disagreement has no established cause | Computed |

"Independently validated" is not a state.

## Which models, and why

| Model | Needs | Uncertainty | Cost to install | Decision |
|---|---|---|---|---|
| Plate theory | Nothing | None of its own | None | Baseline for every comparison |
| Ridge, forests, boosting | 100+ designs | Spread of trees, or none | Present | Kept |
| Support vectors | 100+ designs, settings chosen inside the training part | None | Present | Added |
| Gaussian process, alone or on plate theory | 15+ designs | Variance | Present | Kept |
| Network, and an ensemble of five | 100+ designs | Spread | Present | Ensemble added |
| Graph network | Hundreds of panels | Spread of members | None: plain PyTorch, no extra library | Studied, **not in the application**: best for missing struts, no gain on new patterns ([results](MODEL_GENERALISATION_AUDIT.md#5-unseen-patterns-and-missing-struts-the-graph-network-numerical)) |
| PINN | An equation | None | Present | Kept. A formula is better for this plate. |
| FNO, DeepONet | Thousands of fields | None of their own | More | **Not built.** Six numbers go in, and an exact series exists. |
| Voxel or mesh networks | Millions of cells for thin struts | None of their own | More | **Not built** |
| Bayesian networks, Monte Carlo dropout | As the network | Approximate | Present | **Not built.** Ensembles are simpler and need no change of the network. |
| ONNX export | | | One more library | **Not built.** Prediction takes milliseconds already. |

## Graph network

Joints are nodes and struts are edges, with messages in both directions. Each joint carries plain numbers and vectors in the plane of the panel. Vectors are
only added, scaled by plain numbers and multiplied with each other as dot products, so the output cannot change when the panel is moved, turned,
mirrored or renumbered. This is the message passing of PaiNN ([Schütt, Unke and Gastegger, 2021](https://arxiv.org/abs/2102.03150)), written again for two
dimensions. It predicts log(frame result / plate theory of the intact panel). Pressure and stiffness enter through the plate result, so deflection is
proportional to pressure and compliance to its square, exactly.

Graph networks for lattices are not new. [Grega et al., 2024](https://arxiv.org/abs/2401.16914) predict the elasticity of unit cells with equivariant networks. LATTICE
applies the idea to finite supported panels, and its question is narrower: does a graph help where a table cannot describe the design?

## Physics together with learning

| Combination | Form | Labels |
|---|---|---|
| Correction of plate theory | log y = log y_plate + g(x) | NUMERICAL |
| Correction with a learned scale | log y = ρ log y_plate + g(x) ([Kennedy and O'Hagan, 2000](https://doi.org/10.1093/biomet/87.1.1); [Le Gratiet, 2012](https://arxiv.org/abs/1210.0686)) | NUMERICAL |
| Frame corrected towards the solid model | log y_solid = log y_frame + g(x) | NUMERICAL. Neither is the truth. |
| Rule of mixtures corrected by measurements | log E = log(infill × E_solid) + g(x) | EXPERIMENTAL, 24 designs |
| Frame corrected by measurements | Not possible with two designs | |

## Uncertainty

| Kind | Where it appears |
|---|---|
| Scatter between equal specimens | Validation Lab: spread of the calibration bars and of the replicates |
| Lack of data | Variance or spread of a model, distance to the training designs |
| Inputs | Modulus, Poisson's ratio and strut tolerance in the Validation Lab. Assumed scatter in the robustness study. |
| Form of the model | Never inside an interval. It is what a comparison with measurements shows. |
| Discretisation | Mesh study and verification suite |

A spread is not a probability. It becomes an interval by conformal calibration ([Lee, Barber and Willett, 2023](https://arxiv.org/abs/2306.06342) for grouped data). An
interval is offered only inside the range of the training data.

## Planning the next step

**Simulations.** A Gaussian process knows how uncertain it will be before a design is solved. The next design is the one that lowers the mean variance over the
whole range most ([Cohn, 1993](https://papers.nips.cc/paper_files/paper/1993/hash/d840cc5d906c3e9c84374c8919d2074e-Abstract.html)).

**Tests.** The unknowns are the modulus, the error of the strut size and the stiffness of the joints. The value of a test is the information it gives about them
([Chaloner and Verdinelli, 1995](https://doi.org/10.1214/ss/1177009939)).

A proposal is a record with the state *proposed*. A person approves or rejects it with a note. Approved simulations create a new dataset and leave the old one as it is.
Approved tests produce a specimen sheet. Nothing is ordered.

## Design search with a guard

The search keeps away from regions with few training designs, and constraints are judged at the unfavourable end of each interval. Every design on the front is
solved again by the frame model. The result states how many predictions held inside their interval, and marks candidates that lie in sparse regions. A
person can approve a design only if it meets every constraint in the frame model. The approval is stored with a note and is called a decision, not a
certificate.

## Physical rules

| Rule | Form | In the model or checked |
|---|---|---|
| Positive outputs | y > 0 | Built in, because log y is predicted |
| Proportional to pressure | w ~ p, C ~ p² | Built in for plate-theory hybrids and the graph network |
| Energy | 0 < C ≤ p L W w, since the mean deflection cannot exceed the largest | Checked |
| Monotonic | More strut width or depth never lowers stiffness | Checked |
| Mirror | Swapping length and width, with their cells, changes nothing for an orthogrid | Checked. Built into the graph network. |

A model that breaks a rule for the panel in question is shown with the rule and the words "do not use". The figure is not removed, because the engineer should see it.

## The seven roles

Each is an ordinary function with stored inputs and outputs, not a chat persona. A language model may only rephrase stored findings.

| Role | Function |
|---|---|
| Geometry analyst | `PanelGeometry.properties`, `panel_graph` |
| Physics analyst | `analyze` with its checks, `verification.run` |
| Model researcher | `train_models`, `compare`, `registry.card` |
| Uncertainty analyst | `Domain.assess`, conformal calibration, coverage, `consistency` |
| Optimisation engine | `optimize.run` |
| Experiment planner | `rank_designs`, `plan_tests` |
| Validation auditor | `validation.run`, `credibility`, `registry.state` |
