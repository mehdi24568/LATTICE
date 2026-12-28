# Research log

Decisions, experiments and failures, newest section last. Numbers are quoted from the files named beside them.

## December 2026: engineering intelligence branch

### Decisions made before results

- **Audit first** ([audit](ENGINEERING_INTELLIGENCE_AUDIT.md)). It changed the plan: no correction can be learned from two measured lattice designs.
- **Graph network, questions fixed in advance**: unseen cell counts, missing struts, and one lattice pattern left out completely. Network size (32 channels, 3 layers,
  40 epochs, 3 members) was fixed before any result. The validation part only picks the epoch.
- **Buckling left out of the graph network.** It depends on the direction of the edge load. The network treats all directions alike.
- **The published benchmark keeps its 12 models.** New models are tested in separate files, so old numbers do not move.

### Mistakes found and corrected

| What | How it was found | Correction |
|---|---|---|
| The load of a missing strut was spread over the whole panel, and compliance fell | Removing material must not stiffen a panel | The load goes to the two end joints. A test covers it. |
| Panel-level inputs of the graph network were not standardised. It could not see how much load-carrying energy was missing, while the tabular rivals got the same input standardised. | A test asked it to tell panels apart that differ in one strut. It learned nothing. | All inputs are standardised on the training part. In that test the compliance error fell from 1.03% to 0.31%. The study was stopped **unread** and started again. |
| Nominal infill was called density in earlier documents | Comparison with the rule of mixtures | Corrected in three documents |
| Joint stiffness was differentiated by solving three times | Too slow to plan tests | One solution gives all sensitivities through its strain energy. Differences agree within 0.1%. |
