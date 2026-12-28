# Changelog

The project follows [Semantic Versioning](https://semver.org/). Versions below 1.0 may change file formats and interfaces.
The solver has its own version, currently `frame-1.0.0`, which is part of every dataset's identity.

## Unreleased

- Validation Lab: import of measured curves with a quality report, prediction from separately measured material, comparison,
  applicability and saved results
- Published bending tests of printed PLA beams as an example, under CC BY 4.0
- Frame models of cubic and BCC beams with skins, and a 3D solid check for the cubic one
- Every data set shows whether it is calculated, published or imported by the user
- Design revisions, lineage of results, backup and restore
- Commands `validate`, `backup` and `restore`; `scripts/sbom.py` lists dependencies, licences and known vulnerabilities
- Setup tries again when a download is interrupted
- Model comparison repeated over 20 data splits. **Corrected:** the best deflection error is 0.18%, not 0.09%, and no model is
  reliably best for buckling or strength
- Capability audit, model benchmark on measured data, test programme, deployment review and research plan

The panel solver gives the same results as before and keeps its version, `frame-1.0.0`.

## 0.1.0 (2026-12-28)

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
