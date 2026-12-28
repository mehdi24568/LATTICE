# Capability audit

State of every part of LATTICE on 28 December 2026, judged from the code and its tests, not from the documentation.

| Class | Meaning |
|---|---|
| **A** | Implemented and verified against an independent reference |
| **B** | Implemented, but validated too little for the claims a user might make with it |
| **C** | Partly implemented |
| **D** | Experimental or research use only |
| **E** | Not implemented |

"Verified" means numerically correct. It never means confirmed by a physical test unless the row says so.

## Mechanics

| Part | Class | Evidence | What is missing |
|---|---|---|---|
| Timoshenko frame: statics | A | Closed-form beams within 0.03%, plate limit within 0.13%, equilibrium checked on every run | Joints are points. Against a 3D solid the frame is 4 to 8% too flexible for panels, and far more for stocky printed lattices ([results](EXPERIMENTAL_VALIDATION.md#results)). |
| Frame: vibration and linear buckling | A | Closed forms and plate limit | No imperfections or mode interaction. No comparison with a test. |
| Laminate theory | A | One published example within 0.03% | Symmetric, balanced layups only. No interlaminar stress. |
| Laminate strength (Tsai-Hill, first ply) | B | Formula tests | No comparison with coupon tests. Stress concentration at joints is ignored. |
| Homogenized plate | A | Exact series solution, limit of the frame model | Ignores transverse shear and finite cell counts |
| 3D solid check, orthogrid panels | A | Independent finite element library | Orthogrids up to 16 cells |
| 3D solid check, cubic beams | B | Mesh study on one specimen | Cubic cores with even cell counts only |

## Geometry, materials and loads

| Part | Class | Evidence | What is missing |
|---|---|---|---|
| Four planar lattices | A | Stiffness limits and exact planform areas are tested | Flat rectangular panels only |
| Cubic and BCC beams with skins | B | Used in the Validation Lab only | Not available for design, datasets or optimization |
| Auxetic, hexagonal, gyroid and other cells | E | | No model. The Validation Lab says so instead of predicting. |
| Metals | B | Values from standards and public data | Poisson's ratio of 6061-T6 is not confirmed in a source |
| Laminates | B | Ply values from a textbook | G13 and G23 are assumed |
| Uniform pressure, edge compression, simple and clamped edges | A | Tested against theory | No point loads, cut-outs, elastic supports, thermal or combined loads |

## Learning

| Part | Class | Evidence | What is missing |
|---|---|---|---|
| Dataset generation and grouped splits | A | Leakage tests | One lattice, one material and one load per dataset; simply supported only |
| Gaussian process, with and without plate theory | B | With plate theory, lowest median error for deflection, compliance and frequency over [20 splits](BENCHMARK.md#1-against-the-frame-solver-synthetic) of the composite study | Not reliably best for buckling and strength. The aluminium study has one split. Scores measure agreement with the frame model. |
| Ridge and neural network | B | Same 20 splits; the neural network is best for buckling in 13 | Untuned. The neural network depends on its random seed. |
| Tree models | B | Same; clearly the weakest | Cannot extrapolate |
| Physics-informed network | D | 0.22% median error against the exact plate solution | **Gives no accuracy advantage.** The problem has an exact formula. |
| Conformal intervals | B | Coverage is measured on test designs | Cover the surrogate's error only, not model error or manufacturing scatter. Single splits fell to 66% on unseen designs and 42% outside the range. |
| Training-range warning | A | Tested | |

## Decisions and output

| Part | Class | Evidence | What is missing |
|---|---|---|---|
| Multi-objective search | A | Two standard problems with known fronts; every finalist solved again | A heuristic. No proof of optimality. |
| Robustness study | B | Solver runs with varied inputs | The scatter values are assumptions, not manufacturing data |
| Geometry export (STL, STEP, JSON) | A | Every file is read back and compared | |
| Geometry import | E | | |
| Reports (HTML, Markdown, PDF) | A | Tested content and provenance | |
| Local AI analyst | D | Numbers are checked against stored values | Reasoning is not checked |

## Experiments

| Part | Class | Evidence | What is missing |
|---|---|---|---|
| Import of measured curves (CSV, XLSX, JSON description) | A | Six original published workbooks give the same curves as the bundled extract | Force and displacement, or stress and strain. No image or video formats. |
| Validation Lab | B | Full path tested, from import to report | One published data set, polymer beams in bending |
| Agreement with a tested **panel** | E | | **No panel has been tested. No public data set was found that matches a pressure-loaded lattice panel.** |

## Projects and data

| Part | Class | Evidence | What is missing |
|---|---|---|---|
| Records with permanent identifiers and lineage | A | Tested | |
| Design revision history | A | Tested | Older projects start their history at the next change |
| Backup and restore | A | Round trip tested | Manual, not scheduled |
| Several users, roles, approval | E | | Single-user desktop program |

## Where documents, interface and code disagreed

| Found | Correction |
|---|---|
| The project history listed results but not how a design changed | Every saved design is now a revision |
| Synthetic data sets carried no marking that they are synthetic | Every data set now shows its kind of evidence |
| Documentation said that nothing had been compared with experiments | Still true for panels. It now says what has been compared, and that this does not carry over. |
| Links pointed to the old repository name | Updated |

## Supported domain

LATTICE can be used to explore and compare designs that are all of the following:

- flat rectangular panels made of straight rectangular struts, spacing at least five times the strut size
- isotropic metals, or symmetric and balanced laminates, in their linear range
- uniform pressure or edge compression, with simply supported or clamped edges
- deflection below about half the panel depth

Within that domain the results are numerically correct. Whether they match a real panel is unknown. Outside it, treat every
number as unsupported.
