# Changelog

The project follows [Semantic Versioning](https://semver.org/). Versions below 1.0 may change file formats and interfaces.
The solver has its own version, currently `frame-1.0.0`, which is part of every dataset's identity.

## 0.1.0 (unreleased)

First public version, released under the Apache License 2.0.

- 3D frame solver for four lattice families: deflection, strength, natural frequencies and buckling
- Metals and laminates, with the origin of material values shown
- Dataset generation with grouped splits and an out-of-range set
- Physics-informed network for simply supported plates, trained without simulation data
- Comparison of twelve surrogate models, calibrated intervals and training-range warnings
- Multi-objective optimization in which every candidate is solved again, and robustness studies
- STL, STEP and JSON geometry export; HTML, Markdown and PDF reports
- Optional local AI analyst with checked numbers (experimental)
- Windows desktop application and command line
- Guided demo in six steps, with its own workspace, a stored composite panel study and a reset
- Side-by-side comparison of optimized candidates, in the demo and in reports
- Launcher that offers to set up LATTICE on first use

Known limitations are listed in [docs/VALIDATION.md](docs/VALIDATION.md#7-known-limitations).
