# Claims register

Every quantitative or comparative claim made about LATTICE, with its evidence and its limits. A claim that is not listed
here should not be made.

**Evidence levels**

| Level | Meaning |
|---|---|
| Tested | An automated test fails if the claim stops being true |
| Measured | Observed in the documented sample study on one computer, reproducible with the command given |
| Observed | Seen in a single trial |

**Commands.** *Workflow* is `python -m lattice workflow`, *verify* is `python -m lattice verify`, both run as shown in the
[README](../README.md#tests). Measured values come from dataset version `989875503a6a` with fixed seeds, except in the
section on the demo study, which uses `568f09bc97a4`. Another processor or library version may change late digits.

## Solver

| ID | Claim | Level | Evidence | Limits |
|---|---|---|---|---|
| S1 | 26 of 26 numerical benchmarks pass | Tested | verify; `test_published_benchmarks` | Tolerances range from 1e-9 to 10%. The two direct 3D solid comparisons use 10%. |
| S2 | All four lattices converge to plate theory within 0.13% | Tested, tolerance 0.3% | verify, group Convergence | Value extrapolated to infinitely many cells. A panel with 8 cells per side differs by 5%. |
| S3 | The laminate stiffness matches a published example within 0.03% | Tested, tolerance 0.1% | verify, group Laminate | One layup from Kaw, *Mechanics of Composite Materials* |
| S4 | The frame deflects 4.0 to 7.6% more than a 3D solid model | Tested, tolerance 10% | verify, group 3D solid | Orthogrids only. The solid model is also numerical, not a measurement. |
| S5 | Clamped panels approach the classical clamped-plate deflection (ratio 0.998) | Tested | `test_clamped_edges_reach_the_classical_plate_value` | Triangular grid, extrapolated |
| S6 | Geometry exports are read back and match the design | Tested | `test_exports_are_read_back_and_match` | Volume and overall size are compared |

## Physics-informed network

| ID | Claim | Level | Evidence | Limits |
|---|---|---|---|---|
| P1 | Relative L2 error of 0.22% median and 1.54% worst against the exact plate solution | Measured | workflow | 24 stiffness pairs, one seed |
| P2 | Training uses no simulation results | Tested | `test_training_learns_without_labels_and_is_reproducible` | The option to add data exists and is off by default |
| P3 | It gives no material accuracy gain over closed-form plate theory | Measured | [VALIDATION.md](VALIDATION.md#2-physics-informed-network) | For this plate problem, which has an exact solution |
| P4 | 6.2% mean deflection error against the frame model | Measured | workflow | Caused by the plate approximation, which has the same error |

## Surrogates and reliability

| ID | Claim | Level | Evidence | Limits |
|---|---|---|---|---|
| M1 | Best deflection model: 0.65% mean error on unseen designs, 3.6% outside the range | Measured | workflow | 49 and 60 designs, untuned models. **One split:** in the demo study such a figure proved too good (D2). |
| M2 | With 15 training designs, plate theory cuts compliance error from 8.7% to 1.0% | Measured | workflow, learning curve | Compliance only. For deflection at full data size the plain Gaussian process is better. |
| M3 | Tree models: 15 to 23% deflection error, 54 to 68% outside the range | Measured | workflow | Untuned, 177 training designs. Not a general statement about tree models. |
| M4 | No cell-count pair is shared between splits | Tested | `test_splits_do_not_share_cell_counts` | |
| M5 | Test and out-of-range scores never influence model choice | Tested for training data; by design for selection | `test_models_only_see_training_data`, `ml.py` | |
| M6 | Nominal 90% intervals of the chosen models cover 94 to 100% of unseen designs | Measured | [VALIDATION.md](VALIDATION.md#4-intervals) | 49 designs, one split. Does not hold in general: see D11. Mass, which plate theory gives exactly, is left out. |
| M7 | Outside the training range, coverage falls to 50% for buckling | Measured | same | 60 designs |

## Optimization

| ID | Claim | Level | Evidence | Limits |
|---|---|---|---|---|
| O1 | Every reported candidate is solved again by the frame model | Tested | `test_every_reported_design_is_checked_by_the_frame_model` | |
| O2 | All 24 candidates of the sample study stayed feasible | Measured | workflow | Not general: in a quick run with 48 training designs, 2 of 8 were rejected |
| O3 | The front covers 1.11 times the objective area of 60 sampled designs | Measured | workflow | Not an equal-cost comparison: the surrogate was trained on 177 simulations |
| O4 | The search finds known fronts of two standard problems | Tested | `test_search_on_problems_with_known_fronts` | ZDT1 and Binh-Korn |
| O5 | One candidate stayed feasible in 60 of 60 varied panels (95% interval 94 to 100%) | Measured | workflow | The scatter values are assumptions, not manufacturing data |

## Demo study

Evidence: [VALIDATION.md](VALIDATION.md#6-composite-study-of-the-guided-demo) and the [tables](../benchmarks/README.md).

| ID | Claim | Level | Evidence | Limits |
|---|---|---|---|---|
| D1 | Shipped results equal what the current solver gives | Tested, tolerance 1e-6 | `test_shipped_numbers_are_what_the_solver_gives_now` | The start design, every sixth candidate and four dataset rows are solved again |
| D2 | Best deflection model, plate theory + Gaussian process: 0.18% error on unseen designs, 2.9% outside the range | Measured | repeated_splits.csv | Medians of 20 splits; the middle 80% span 0.12 to 0.47% and 2.4 to 3.3%. Corrected: 0.09% was claimed from one split, and none of the 20 is that good. Untuned models. |
| D3 | With 15 training designs, plate theory cuts compliance error from 12% to 0.63% | Measured | repeated_splits.csv | Medians of 20 splits, better in all of them. Compliance only. Corrected from 17% and 0.55%, one split. |
| D4 | All 24 candidates held every limit when solved by the frame model | Measured | pareto_candidates.csv | One search, one seed |
| D5 | The front covers 1.13 times the objective area of 60 sampled designs | Measured | optimization record | Not an equal-cost comparison: the surrogate was trained on 177 simulations |
| D6 | The lightest design holds in 47% of varied copies, two heavier ones in 100% | Measured | robustness records | 60 copies each. The scatter values are assumptions. |
| D7 | A prediction takes about 24 ms, a frame solution about 590 ms | Measured | optimization record | One computer, other programs running. **On a quiet one the ratio is smaller**, see G14. Most of the 24 ms computes the exact strut area. |
| D8 | The demo never changes the user's workspace, apart from *Copy to my workspace* | Tested | `test_user_workspace_is_untouched_by_starting_using_and_resetting` | |
| D9 | The demo works without a network | Tested | `test_whole_demo_runs_without_a_network` | After setup. The test blocks every connection of the service that leaves the computer. |
| D10 | The best model depends on the split for buckling (neural network 13, plate theory + GP 6, GP 1 of 20) and strength (GP 12, neural network 8) | Measured | repeated_splits.csv | Replaces the claim that plate theory + GP is best for buckling. The splits share the same 300 designs. |
| D11 | Nominal 90% intervals of the chosen models covered as few as 66% of unseen designs and 42% of designs outside the range | Measured | repeated_splits_runs.csv | Lowest of 20 splits and five outputs. Medians on unseen designs are 83 to 93%. |
| D12 | Plate theory + GP beats the plain Gaussian process for deflection, compliance and frequency in all 20 splits | Measured | repeated_splits_runs.csv | One lattice, laminate and load. In the aluminium study it does not hold for deflection. |

## Comparison with experiments

Evidence: [EXPERIMENTAL_VALIDATION.md](EXPERIMENTAL_VALIDATION.md) and `python -m lattice validate --solid`.

| ID | Claim | Level | Evidence | Limits |
|---|---|---|---|---|
| E1 | The frame predicts the initial stiffness of six printed cubic PLA beams 3.0% too high | Tested | `test_published_beams_from_import_to_report` | **Never quote alone.** The more detailed solid model is 41 to 49% off, so the small error is partly a coincidence. |
| E2 | For six BCC beams it is 9.9% too high | Tested | same | Within the uncertainty only because of an assumed strut tolerance |
| E3 | Specimens used for the material value are never counted as tests | Tested | `test_roles_never_overlap_and_uncertainty_is_reported` | |
| E4 | Imported originals are kept unchanged, with checksums | Tested | `test_user_file_needs_accepted_warnings_and_stays_unchanged` | |
| E5 | On measured stiffness of printed specimens, no learned model is clearly best | Measured | [BENCHMARK.md](BENCHMARK.md), measured_stiffness.csv | 24 designs from one laboratory. Holds with settings chosen inside the training part as well. |
| E6 | Rigid joints would raise the frame stiffness of the cubic beam by 31%, which is less than its 37 to 45% distance to the solid model | Measured | joint_sensitivity.csv | Calculated with assumed changes. The cause of the disagreement with the tests stays unresolved. |

## Learning and planning

Evidence: [MODEL_GENERALISATION_AUDIT.md](MODEL_GENERALISATION_AUDIT.md) and the [tables](../benchmarks/README.md).

| ID | Claim | Level | Evidence | Limits |
|---|---|---|---|---|
| G1 | On a measured design it has not seen, the best model is off by 16% (95% interval 11 to 22%). With other specimens of the design in training, the same model seems to be off by 8%. | Measured | measured_stiffness.csv | Cross-validation on data that had been inspected. 24 designs. Best of ten models. |
| G2 | No model predicts an infill pattern it has not seen: the lowest mean error is 43% | Measured | measured_stiffness.csv | Eight combinations of pattern and series |
| G3 | 90% intervals that count designs cover 91 to 92% of specimens of an unseen design. Intervals that count specimens cover 59 to 66%. | Measured | measured_stiffness_intervals.csv | The Gaussian process, alone and on the rule of mixtures. The honest intervals are about as wide as the prediction. |
| G4 | With 15 training panels, plate theory cuts the deflection error of a Gaussian process from 12% to 0.73% | Measured | multi_fidelity.csv | Median of 10 splits, against the frame model |
| G5 | A learned factor on the frame result brings the mean distance to the solid model from 7.7% to 1.2% in deflection | Measured | multi_fidelity.csv | 30 small orthogrids. The solid model is not the truth. Not part of the application. |
| G6 | Counting cell-count groups in the calibration cuts the cases with less than 80% coverage from 8.4% to 3.3% | Measured | interval_coverage.csv | 580 cases of six models, unseen designs. The lowest case stays at 66%. |
| G7 | Five networks together predict buckling best in 14 of 20 splits, with 3.9% median error | Measured | added_models.csv | Among six models. One lattice, one laminate. |
| G8 | Planned simulations reach 0.82 times the strength error of random ones. Evenly spread ones do as well. | Measured | active_learning.csv | 10 splits, 20 to 70 panels. For deflection no gain is established. |
| G9 | Smooth models moved in the physical direction for 99.5% or more of the designs, tree models for 60 to 95% | Measured | physical_rules.csv | 200 designs, aluminium orthogrid. No reaction counts as wrong. |
| G10 | The graph network gives the same answer when a panel is moved, turned, mirrored or renumbered | Tested | `test_research.py` | Within rounding |
| G11 | Proposals and designs need a decision by a person, stored with a note | Tested | `test_research.py` | LATTICE cannot check who decides |
| G12 | For panels with missing struts, the graph network has the lowest error in all three splits: 2.2% in deflection against 3.2% for the best table model | Measured | geometry_network_runs.csv | Median of three splits, frame model as reference. Worst panel 22%. Not part of the application. |
| G13 | On a lattice pattern left out of training, the graph network is no better than plate theory for deflection and compliance | Measured | geometry_network_runs.csv | Four patterns, one split each |
| G14 | A surrogate is 6 times faster than the frame solver for one panel and 17 times in batches, preparation included | Measured | performance.csv | Plate theory + GP, one laptop. It pays off from about 310 designs. |

## Application

| ID | Claim | Level | Evidence | Limits |
|---|---|---|---|---|
| A1 | The service refuses foreign hosts, foreign origins and missing tokens | Tested | `test_only_the_local_page_with_the_token_gets_in` | Not reviewed by a security specialist |
| A2 | The page has no Node.js access and only two actions outside the sandbox | Tested | `test_desktop_shell` | |
| A3 | The AI analyst shows only claims whose numbers match stored values | Tested | `test_analyst_accepts_only_checkable_claims` | Numbers only. A small model was observed making up comparisons around correct numbers. |
| A4 | The full sample study takes about six minutes | Measured | workflow, 385 s | Intel i5-1135G7, no graphics card, other programs running |
| A5 | A fresh clone can be set up and run with the documented commands | Observed | `LATTICE.cmd demo` in a fresh clone, then all tests and the quick study, 28 December 2026 | On the development computer with an empty home folder and empty download caches. Setup, tests and benchmarks also passed on a [new GitHub machine](https://github.com/mehdi24568/LATTICE/actions/runs/52238525141). Python and Node.js were already installed on both. Repeated the same day with the Validation Lab included: setup in 14 minutes, all 93 tests passed. Repeated on 29 December 2026 with Model Studio and the Experiment Planner: `scripts\setup.ps1` in 8 minutes, then all 111 tests and all 26 benchmarks passed. The research branch has not run on a GitHub machine. |

## Claims LATTICE does not make

- That any result agrees with a real panel
- That the PLA beam comparison validates composites, panels, other lattices or the surrogate models
- That a design is safe, certified or ready to manufacture
- That an optimized design is the global optimum
- That the uncertainty intervals hold outside the training range
- That the model ranking applies to other problems, or that one split is enough to establish it
- That any model is validated. LATTICE has no such state.
- That it is the first or only program to join physics and machine learning
- That material values are suitable for design. Some are assumed; see [METHODS.md](METHODS.md#3-materials).
- That GPU training works
