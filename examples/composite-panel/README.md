# Composite panel study

The study behind the guided demo: a light carbon-fibre lattice panel, 700 x 600 mm, that carries 5 kPa on four simply
supported edges and must meet four limits.

| Requirement | Value | Origin |
|---|---|---|
| Deflection | at most 2.4 mm | 1/250 of the 600 mm span |
| Strength index | at most 0.25 | example value |
| Lowest frequency | at least 100 Hz | example value |
| Buckling load | at least 60 kN/m | example value |
| Depth | 8 to 16 mm | example value |

The load and limits are chosen for this example and do not come from a design code. The material constants come from
Kaw, *Mechanics of Composite Materials*. The shear moduli G13 and G23 are assumed. See [METHODS.md](../../docs/METHODS.md#3-materials).

## Contents

| File | Contents |
|---|---|
| `study.json` | the problem, a summary of every result, and when and with which versions it was calculated |
| `dataset.csv` | 360 solved panels, described in [ARCHITECTURE.md](../../docs/ARCHITECTURE.md#dataset-schema) |
| `records/` | the full results as JSON |
| `pinn.pt` | weights of the physics-informed network, loaded without running code |
| `build_study.py` | the script that calculated all of it |

Everything here is **calculated, not measured**. No panel has been built or tested.

## Calculate it again

The script takes about twelve minutes on a four-core laptop and replaces the files in this folder. Give it an empty
folder for its working files. If it is interrupted, run it again with the same folder to continue.

```powershell
$env:PYTHONPATH = "backend"; & "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" examples\composite-panel\build_study.py "$env:TEMP\lattice-study"
```

Seeds are fixed. The dataset should come out identical, with the version stated in `study.json`. Another processor or
library version may change late digits and therefore the version. Update the [tables](../../benchmarks/README.md)
afterwards.
