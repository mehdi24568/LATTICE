# Roadmap

Ordered by how much each item would raise confidence in the results or remove an obstacle to using them. Nothing listed as
planned is implemented. Day counts start when work resumes and are targets, not promises.

## Product flow

| Step | State | Largest gap |
|---|---|---|
| Project | Works, with revision history and backup | Single user |
| Design | Works for four planar lattices | No import of geometry |
| Material | Works, with source of every value | Own materials cannot be linked to test data |
| Model and simulate | Works | No second solver |
| Experiment | Works for curves of force or pressure | No panel measurements exist |
| Validate | Works | Laminates and quarter-point deflections are not supported |
| Optimize | Works, finalists solved again | Scatter values are assumed |
| Report | Works, with measured, calculated, predicted and assumed values kept apart | |

## Software only

| When | Item | Done when |
|---|---|---|
| 30 days | Repeated splits for the aluminium study; done for the composite one | Every ranking is published with its spread |
| 30 days | Python dependencies locked with checksums | Setup refuses a changed package |
| 30 days | Source for the assumed material values | Every value has a primary source, or is removed |
| 60 days | Comparison with CalculiX | The sample panel is reproduced for all four lattices, with the differences published |
| 60 days | Joint stiffness in the frame model | The 3D solid check of orthogrids falls below 2% without tuning |
| 60 days | Measured scatter in the robustness study | Values come from an imported data set, with its name in the report |
| 90 days | Laminate panels in the Validation Lab | An imported laminate panel can be compared |
| 90 days | A Python package with a documented interface | `pip install` works and the main functions are described |
| 90 days | A smaller edition without PyTorch and the CAD kernel | Setup takes under two minutes |

**On CalculiX.** It is free under the GPL and can run as a separate program, so its licence does not reach LATTICE. Its value is
independence: today, every reference is either a formula or part of this project. Solid elements should be used for the
comparison, since users report [limitations of its beam elements](https://calculix.discourse.group/t/calculix-for-windows/2878).
LATTICE currently only detects whether CalculiX is installed.

## Needs specimens, a laboratory or partners

| When | Item | Needs |
|---|---|---|
| 30 days | Prediction for the first test registered in this repository | A decision on the specimen |
| 60 days | Stage 1 of the [test programme](TEST_PROGRAMME.md): five printed panels | A printer, a simple fixture, five dial gauges |
| 90 days | Results published, whatever they are | Stage 1 |
| Later | Machined aluminium panels | A workshop, ideally a university laboratory |
| Later | Laminate panels | A composites partner and funding |

## Later

| Item | Condition |
|---|---|
| Signed installer | Users outside the project ask for it. See [DEPLOYMENT.md](DEPLOYMENT.md#signed-installer). |
| Server edition for a team | A named team asks for it |
| Import of STL or STEP geometry | A use is found that does not need lattice recognition |
| GPU training | Someone tests it. The code path has never been run. |
| Clamped datasets, variable-stiffness plates | Would give the PINN a fair test |

## Not planned

- Certified design checks or code compliance
- Fatigue, fracture and delamination
- Flight control, propulsion or weapons applications
- Cloud services or accounts
