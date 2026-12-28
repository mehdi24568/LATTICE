# Printed PLA lattice beams in three-point bending

**Real measurements, made and published by others.** An excerpt of

> Marcelo Tapia, Universidad de Talca (2026). *Experimental and numerical data for FDM-printed PLA and TPU cellular structures
> under compression and bending.* Mendeley Data, version 1. [doi:10.17632/dbzdkz95f8.1](https://doi.org/10.17632/dbzdkz95f8.1).
> Licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The authors are not connected with LATTICE and have not reviewed this use.

| File | Specimens | Role in LATTICE |
|---|---|---|
| `solid-bars-X.csv`, `-Y`, `-Z` | 7 each | Set the material stiffness |
| `beams-cubic.csv` | 6 | Compared with the prediction |
| `beams-bcc.csv` | 6 | Compared with the prediction |
| `beams-auxetic.csv` | 6 | Shown only. LATTICE has no model for this cell. |

**Changes made.** Displacement and force were copied from the original workbooks to CSV. All samples were kept, with nothing
filtered or smoothed. `experiment.json` lists units, dimensions, checksums of the originals and known issues, among them a
contradiction about the support span. [scripts/extract_talca.py](../../../scripts/extract_talca.py) repeats the extraction.

Results and limits are in [docs/EXPERIMENTAL_VALIDATION.md](../../../docs/EXPERIMENTAL_VALIDATION.md).
