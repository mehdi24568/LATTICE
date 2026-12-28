# Installation and troubleshooting

## Requirements

- Windows 10 or 11, 64-bit
- Python 3.13, 64-bit, from python.org. The packages also accept 3.12, but LATTICE has not been tested with it.
- Node.js 22.12 or newer, from nodejs.org (only for the desktop window)
- About 3 GB of disk space. No graphics card is needed.

## Setup

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

The script creates `%USERPROFILE%\.lattice\venv`, installs the Python packages, builds the interface and downloads the
Electron runtime from its official GitHub releases (about 150 MB, checksum verified). It installs nothing system-wide.
The first run takes about ten minutes, depending on the connection.

- `-NoOptional` skips STEP export, the 3D solid check, XGBoost and the test tools. The Settings page lists what is
  missing, and everything else works.
- `-NoDesktop` skips Node.js and Electron. The command line works without them.

Start the application:

```powershell
.\LATTICE.cmd
```

A new installation contains no results. To fill it with the sample study, follow the
[first demonstration](../README.md#first-demonstration).

## Without the desktop window

```powershell
$env:PYTHONPATH = "backend"; & "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" -m lattice serve
```

Then open http://localhost:8765. This needs a built interface (`scripts\build.ps1`).

Other commands: `workflow` runs the complete sample study (about six minutes, or one to two with `--quick`), and `verify`
runs the numerical benchmarks.

## Optional local language model

Install Ollama and pull a small model. LATTICE finds it on the Analyst and Reports pages. It never downloads models.
Answers take one to three minutes on a laptop processor.

## Settings

| Variable | Effect |
|---|---|
| `LATTICE_HOME` | results folder instead of `%USERPROFILE%\.lattice\data` |
| `LATTICE_PYTHON` | a different Python program for the desktop window |

## Troubleshooting

| Problem | What to do |
|---|---|
| "The LATTICE Python environment is missing" | Run `scripts\setup.ps1`. |
| "The calculation service did not start" | The first start after installation can be slow while antivirus software scans the packages. Try again. If it fails twice, run the `serve` command above to see the error. |
| A command ends with "nanobind: leaked ... instances" | Harmless. The CAD library used for STEP export prints this when Python exits. Results are not affected. |
| STEP export or 3D solid check is unavailable | Run the setup without `-NoOptional`. |
| A dataset has failed or rejected designs | Open *Designs without results* on the Dataset page. Rejected usually means the struts are too wide for the cells. |
| The strength index is 1 or more | The panel is predicted to yield or lose a ply. Linear results no longer apply. |
| The optimizer finds no feasible design | Relax a limit, or generate a dataset with wider ranges. |
| The analyst withholds every claim | The local model cited its facts wrongly. The rule-based findings are still shown. |
| The interface looks old after a change | Run `scripts\build.ps1`. |
| "The Node packages need an update. Close LATTICE" | Close the LATTICE window and run the script again. |

The log is `%USERPROFILE%\.lattice\data\lattice.log`.

## Uninstall

Delete the project folder and `%USERPROFILE%\.lattice`. The second one contains your results.
