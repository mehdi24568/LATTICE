# Roadmap

None of the items below is implemented. They are ordered by how much they would raise confidence in the results, not by
how visible they are. There are no dates.

## Next

| Item | Why | Done when |
|---|---|---|
| Continuous integration | Tests have only run on the development computer | Tests and benchmarks run on a clean Windows machine for every change |
| Physical panel test | Nothing has been compared with reality | One panel of measured dimensions and material is loaded, and measured deflection is published beside the prediction with both uncertainties |
| Comparison with an established solver | The current 3D check is part of this project | CalculiX, or a similar solver, reproduces the sample panel for all four lattices |
| Confirmed material values | Poisson's ratio of 6061-T6 and laminate G13 and G23 are assumed | Every value has a primary source |

## Later

| Item | Why |
|---|---|
| Installer package | Setup needs Python, Node.js and a script. An installer must also ship the licence texts of everything it bundles. |
| GPU validation | The code path has never been run |
| Datasets with clamped edges | The frame model supports them, the learning workflow does not |
| Repeated splits and seeds | Rankings come from one split. Repetition would show how stable they are. |
| A problem without a closed-form solution | Clamped or variable-stiffness plates would be a fairer test of whether the PINN is worth its cost |

## Not planned

- Certified design checks or code compliance
- Fatigue, fracture and delamination
- Flight control, propulsion or weapons applications
- Cloud services or accounts
