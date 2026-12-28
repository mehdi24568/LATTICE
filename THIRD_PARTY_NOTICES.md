# Third-party notices

LATTICE itself is licensed under the [Apache License 2.0](LICENSE). This page covers the software it depends on.

This repository contains no third-party source code or binaries. The setup script downloads the packages below from their
official sources to the user's computer, where each remains under its own licence. Licences were read from the metadata of
the installed packages.

## Direct dependencies

| Package | Version | Licence | Used for |
|---|---|---|---|
| NumPy | 2.5.5 | BSD-3-Clause and other permissive licences | numerics |
| SciPy | 1.18.1 | BSD | sparse solvers, statistics |
| scikit-learn | 1.10.0 | BSD-3-Clause | surrogates |
| PyTorch (CPU) | 2.16.0 | BSD-3-Clause, Apache-2.0 and other permissive licences | PINN |
| pandas | 3.1.2 | BSD-3-Clause | datasets |
| PyArrow | 27.0.0 | Apache-2.0 | Parquet files |
| Shapely | 2.2.0 | BSD-3-Clause | geometry |
| FastAPI | 0.169.0 | MIT | local service |
| Uvicorn | 0.58.0 | BSD-3-Clause | local service |
| Pydantic | 2.14.4 | MIT | input validation |
| python-calamine | 0.11.0 | MIT | reading XLSX files |
| psutil | 7.2.2 | BSD-3-Clause | system information |
| build123d (optional) | 0.15.0 | Apache-2.0 | STEP export |
| scikit-fem (optional) | 13.0.0 | BSD | 3D solid check |
| XGBoost (optional) | 3.5.0 | Apache-2.0 | surrogate |
| Pillow (optional, installed with build123d) | 13.0.0 | MIT-CMU | documentation images |
| pytest, pytest-xdist (optional) | 9.2.0, 3.9.0 | MIT | tests |
| HTTPX (optional) | 0.29.0 | BSD-3-Clause | tests |
| React, React DOM | 19.3.1 | MIT | interface |
| three.js | 0.188.0 | MIT | 3D view |
| Electron | 45.8.2 | MIT | desktop window |
| Vite, @vitejs/plugin-react | 8.4.6, 6.4.0 | MIT | build |
| TypeScript | 7.1.2 | Apache-2.0 | build |
| DefinitelyTyped type definitions | see `package-lock.json` | MIT | build |

## Indirect dependencies with additional conditions

| Package | Licence | Note |
|---|---|---|
| nanocct, used by build123d | Apache-2.0, LGPL-2.1 with the Open CASCADE exception, and others | Contains the Open CASCADE geometry kernel |
| Shapely wheels | contain GEOS, LGPL-2.1 | Geometry engine |
| certifi | MPL-2.0 | Certificate list, unmodified |
| lightningcss | MPL-2.0 | Build tool, not part of the interface |
| Electron runtime | contains Chromium and FFmpeg under their own licences | Licence files are installed with the runtime |

All other installed packages use permissive licences.

## If you redistribute

Using these packages through the setup script places no condition on LATTICE itself. Shipping them does. An installer, or
an archive that includes the built interface or a Python environment, must carry the licence texts of everything inside
it, and must meet the LGPL conditions for Open CASCADE, GEOS and FFmpeg.

## Data

`examples/experiments/talca-pla-beams` contains an excerpt of *Experimental and numerical data for FDM-printed PLA and TPU
cellular structures under compression and bending* by Marcelo Tapia, Universidad de Talca, Mendeley Data, version 1,
[doi:10.17632/dbzdkz95f8.1](https://doi.org/10.17632/dbzdkz95f8.1), licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Two columns of each test were copied to CSV. **These files stay
under CC BY 4.0** and are not covered by LATTICE's licence.

Material values are individual facts taken from the sources cited in [docs/METHODS.md](docs/METHODS.md#3-materials). No
tables or text were copied. Ollama and its language models are optional, not included, and have their own licences.
