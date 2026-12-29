# Architecture

LATTICE is a desktop window around a local calculation service. Everything runs on one computer.

```mermaid
flowchart TB
  subgraph Desktop["Electron desktop application (desktop/)"]
    Main["Main process<br/>starts and stops the service"]
    Page["React interface, sandboxed<br/>three.js 3D view (ui/)"]
  end
  subgraph Service["Python service on 127.0.0.1 (backend/lattice)"]
    API["FastAPI (api.py)<br/>validation, token, host check"]
    Jobs["Job queue (store.py)<br/>one worker"]
    Svc["Operations (services.py)"]
    subgraph Engines["Scientific engines"]
      Mech["Mechanics (core/)<br/>frame, laminate, plate, solid"]
      Data["Datasets (data.py)"]
      Learn["PINN and surrogates<br/>(pinn.py, ml.py)"]
      Opt["Optimization<br/>(optimize.py)"]
      Exp["Measured data and comparison<br/>(experiments.py, validation.py)"]
      Plan["Model cards and planning<br/>(registry.py, planner.py, research.py)"]
      Ver["Benchmarks<br/>(verification.py)"]
    end
    subgraph Exports["Export pipeline"]
      Geo["Geometry (core/export.py)<br/>STL, STEP, JSON, read back and checked"]
      Rep["Reports (report.py)<br/>HTML, Markdown"]
    end
    Ana["Analyst (analyst.py)"]
  end
  DB[("SQLite<br/>records and jobs")]
  Files[("Result files<br/>arrays, models, CSV, Parquet")]
  PDF["PDF file"]
  Ollama["Ollama on localhost<br/>optional"]

  Main -- "random port and token" --> API
  Page -- "HTTP with token" --> API
  Page -. "show file, save PDF" .-> Main
  API --> Svc
  API --> Jobs --> Svc
  Svc --> Engines
  Svc --> Exports
  Svc --> Ana
  Data --> Mech
  Learn --> Data
  Opt --> Learn
  Opt -- "solves every candidate again" --> Mech
  Ver --> Mech
  Exp --> Mech
  Plan --> Learn
  Plan --> Exp
  Svc --> DB
  Svc --> Files
  Rep --> Main
  Main --> PDF
  Ana -.-> Ollama
```

The command line, the tests and the interface all call `Services`, so they run the same calculations. The interface
contains no engineering formulas; it only formats and draws what the service returns.

## Guided demo

The demo is the same service working on a second, separate workspace.

| | Your workspace | Demo workspace |
|---|---|---|
| Folder | `%USERPROFILE%\.lattice\data` | `%USERPROFILE%\.lattice\data\demo` |
| Database | its own | its own |
| Address prefix | `/api` | `/api/demo/workspace` |
| Starts with | nothing | the study in `examples/composite-panel` |
| Reset | not possible | restores the study, keeps exported files |

Both prefixes are served by the same routes, so the demo has no calculation code of its own (`demo.py`). The stored study
holds results as JSON, the dataset as CSV and network weights. It contains no pickled models, because loading those would
run code from the repository. The models it uses for predictions are fitted again on your computer from the stored designs
and kernel parameters, and their test errors are compared with the stored ones.

Before the study is loaded, its dataset must match its recorded content hash. Every stored result carries the date,
computer and versions that produced it, and the interface labels it *Precomputed*. Results calculated on your computer
are labelled *Calculated on this computer*. The first kind never gets the second label.

## Storage

Every result is a record with a permanent identifier such as `sim-261227-f9abcb`, a summary, and references to the
records it was made from. Large content is stored as files under `artifacts/<identifier>`.

| Kind | Files |
|---|---|
| project, material | none |
| simulation, verification, curve, optimization, robustness | `body.json` |
| dataset | `data.csv`, `data.parquet`, `manifest.json`, `body.json` |
| pinn | `model.pt`, `body.json` |
| model | `model.pkl`, `body.json` |
| report | `report.html`, `report.md` |
| experiment | the unchanged original files (read-only), `measurements.parquet` in SI units, `body.json` |
| validation | `body.json` |
| revision | none |

Trained models are Python pickles. LATTICE only opens files it wrote itself and has no import function for them. Do not
copy model files from other people into the results folder.

## Dataset schema

One row per design. The manifest repeats the units, configuration, solver version and content hash.

| Column | Unit | Meaning |
|---|---|---|
| `design_id` | | D00000 upward |
| `length`, `width`, `strut_width`, `depth` | m | design inputs |
| `nx`, `ny` | | cells along length and width |
| `region` | | `domain` (inside the ranges) or `ood` (outside) |
| `mass` | kg | output |
| `deflection` | m | output |
| `compliance` | J | output |
| `strength_index` | | output, failure at 1 |
| `frequency` | Hz | output |
| `buckling_load` | N/m | output |
| `alpha1`, `alpha2`, `plate_S` | -, -, N/m³ | plate numbers, from inputs only |
| `prior_*` | as output | plate-theory prediction, from inputs only |
| `residual`, `equilibrium_error`, `converged` | | solver checks |
| `warnings`, `duration_s` | -, s | validity warnings, solution time |
| `status`, `error` | | `ok`, `failed` or `rejected`, and why |
| `group`, `split` | | cell-count pair; `train`, `val`, `calib`, `test`, `ood` or `unused` |

## Jobs

Long calculations run one at a time in a background thread, reporting progress and checking for cancellation. Dataset
generation uses up to four processes. Jobs that were running when the application closed are marked interrupted at the
next start.

## Security

- The service listens on 127.0.0.1 only. The desktop shell gives it a random port and a new random token at each start.
- Requests with a foreign host name, a foreign origin or no token are refused.
- The page runs with context isolation and sandboxing, without Node.js. It can reach two actions in the main process:
  show a file inside the results folder, and save a report as PDF. Neither accepts commands or outside paths.
- Navigation to other sites, new windows and all browser permissions are blocked. A content security policy allows only
  the application's own scripts. Reports are shown in a frame without scripts.
- When the window closes, or crashes, its pipe to the service closes and the service stops.
- Running `python -m lattice serve` by hand uses no token unless `LATTICE_TOKEN` is set. Any program on the computer can
  then use the service.

## Folders

| Folder | Contents |
|---|---|
| `backend/lattice` | calculations, learning, service |
| `backend/tests` | tests |
| `ui/src` | interface |
| `desktop` | Electron shell, its smoke test and the demo recorder |
| `scripts` | setup, build and media |
| `examples` | the demo study with the script that calculates it, and the description of the aluminium dataset |
| `benchmarks` | measured results as tables |
| `docs` | documentation, with screenshots in `docs/images` |

Python packages, Node packages and results live in `%USERPROFILE%\.lattice`. This keeps the project folder small, which
matters if it is synchronized to a cloud drive.
