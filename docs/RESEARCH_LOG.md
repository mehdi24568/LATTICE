# Research log

Decisions, experiments and failures, newest section last. Numbers are quoted from the files named beside them.

## December 2026: engineering intelligence branch

### Decisions made before results

- **Audit first** ([audit](ENGINEERING_INTELLIGENCE_AUDIT.md)). It changed the plan: no correction can be learned from two measured lattice designs.
- **Graph network, questions fixed in advance**: unseen cell counts, missing struts, and one lattice pattern left out completely. Network size (32 channels, 3 layers,
  40 epochs, 3 members) was fixed before any result. The validation part only picks the epoch.
- **Buckling left out of the graph network.** It depends on the direction of the edge load. The network treats all directions alike.
- **The published benchmark keeps its 12 models.** New models are tested in separate files, so old numbers do not move.

### Results, including the negative ones

| Question | Result | Table |
|---|---|---|
| Does a hybrid of the rule of mixtures and learning predict measured prints best? | Lowest error, 16% on unseen designs, but its interval overlaps those of two other models. Not established. | measured_stiffness.csv |
| Can a model choose itself on 24 designs? | No. The inner choice ends at 24%, worse than three models fixed in advance. | measured_stiffness.csv |
| Does any model carry over to an unseen infill pattern? | **No** | measured_stiffness.csv |
| Does plate theory help the frame surrogate? | Yes for deflection and compliance, most with little data. Hardly for buckling. | multi_fidelity.csv |
| Is a learned scale better than a simple ratio? | **No.** It comes out as 1.0. The simple form is kept. | multi_fidelity.csv |
| Can the frame learn to follow the solid model? | Yes, 7.7% to 1.2%. Not used in the application, because the solid model itself disagrees with tests. | multi_fidelity.csv |
| Do grouped scores repair the intervals? | Mostly. They became the default. One split stays at 66%. | interval_coverage.csv |
| Does tuning rescue the tree models? | **No.** 17 to 28% deflection error. | added_models.csv |
| Does planned sampling beat random sampling? | For strength by a fifth. For deflection not established. **Even spreading is as good.** | active_learning.csv |
| Do joints explain the solid model's excess? | Only in part: up to 31%. Contact width and Poisson's ratio do not matter. Unresolved. | joint_sensitivity.csv |
| Does a graph network beat tables of numbers? | For missing struts yes, 2.2% against 3.2%. For intact panels a little in deflection, not in compliance or frequency. **For a new pattern no.** | geometry_network_runs.csv |
| Can the network work without physics? | **No.** 12 to 15% where the version on plate theory reaches 1 to 2%. | geometry_network_runs.csv |
| How much time does a surrogate save? | 6 times for one panel, 17 in batches. The learned part alone is 2500 times faster, which would be a misleading figure. | performance.csv |
| Do unconstrained models respect physics? | Smooth ones do, trees often do not. A constraint inside the smooth models would have nothing to correct, so none was added. | physical_rules.csv |

### How the network study was run

The study ran in two parts on one laptop. Six jobs came from the main script. The four jobs with a left-out pattern came from a second process that called the same function with the same seeds, and the main run was
stopped before it would have repeated them. The computer slept for four hours in between, so the stored fit times of the missing-strut jobs are too long. Errors are not affected.

### Mistakes found and corrected

| What | How it was found | Correction |
|---|---|---|
| The load of a missing strut was spread over the whole panel, and compliance fell | Removing material must not stiffen a panel | The load goes to the two end joints. A test covers it. |
| Panel-level inputs of the graph network were not standardised. It could not see how much load-carrying energy was missing, while the tabular rivals got the same input standardised. | A test asked it to tell panels apart that differ in one strut. It learned nothing. | All inputs are standardised on the training part. In that test the compliance error fell from 1.03% to 0.31%. The study was stopped **unread** and started again. |
| Nominal infill was called density in earlier documents | Comparison with the rule of mixtures | Corrected in three documents |
| The Experiment Planner trusted the modulus of the PLA bars to 0.8% | It ignored that bars printed in different directions differ | It now uses the larger of the two scatters, 4.4% |
| Reports and model cards failed for datasets of earlier versions, which carry no evidence class | The full test run | Missing classes are read as synthetic, which is what those datasets are. A test covers it. |
| The study with the solid model stopped at a panel narrower than the 100 mm LATTICE allows | It failed before any result | Cells of the sample now start at 60 mm |
| Joint stiffness was differentiated by solving three times | Too slow to plan tests | One solution gives all sensitivities through its strain energy. Differences agree within 0.1%. |
