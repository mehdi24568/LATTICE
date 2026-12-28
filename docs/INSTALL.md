# Installation and troubleshooting

## Requirements

- Windows 10 or 11, 64-bit
- Python 3.13, 64-bit, from python.org. The packages also accept 3.12, but LATTICE has not been tested with it.
- Node.js 22.12 or newer, from nodejs.org (only for the desktop window)
- About 3 GB of disk space. No graphics card is needed.

## Setup

Double-click `LATTICE.cmd`, or run it from PowerShell in the project folder:

```powershell
.\LATTICE.cmd
```

The first time it offers to run the setup. If Python or Node.js is missing, setup offers to install it with winget, the
Windows package manager, and asks before it does. Installing them yourself first works just as well.

To run the setup directly, for example with options:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

The script creates `%USERPROFILE%\.lattice\venv`, installs the Python packages, builds the interface and downloads the
Electron runtime from its official GitHub releases (about 150 MB, checksum verified). Apart from
Python and Node.js, it installs nothing system-wide.
The first run takes about ten minutes, depending on the connection. The window needs up to half a minute the first time it
opens, and a few seconds after that.

- `-NoOptional` skips STEP export, the 3D solid check, XGBoost and the test tools. The Settings page lists what is
  missing, and everything else works.
- `-NoDesktop` skips Node.js and Electron. The command line works without them.

## Guided demo

![Welcome screen with the buttons Start demo and Open an empty workspace](images/00-welcome.png)

A new installation opens on a welcome screen with **Start demo**. To open the demo directly:

```powershell
.\LATTICE.cmd demo
```

The demo needs no internet connection, account or AI model. It has its own workspace in
`%USERPROFILE%\.lattice\data\demo`, so it never touches your projects. **Reset**, at the top of the demo, restores the
original study and keeps files you exported.

## Without the desktop window

```powershell
$env:PYTHONPATH = "backend"; & "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" -m lattice serve
```

Then open http://localhost:8765. This needs a built interface (`scripts\build.ps1`).

Other commands: `workflow` runs the aluminium study into your own workspace (about six minutes, or one to two with
`--quick`), and `verify` runs the numerical benchmarks. `validate` compares predictions with the published PLA beam tests, and
adding `--solid` includes the 3D solid model. `backup` and `restore` are described in
[DEPLOYMENT.md](DEPLOYMENT.md#backup-and-restore).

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
| Windows warns about `LATTICE.cmd` | The file came from the internet and is not signed. Read it first; it is short. Then choose *More info*, *Run anyway*. |
| "running scripts is disabled on this system" | Use the commands above. They allow the setup script for that one run and change no system setting. |
| Setup stops during a download | It tries three times by itself. If it still fails, run it again: finished downloads are kept. |
| Setup or the window fails after moving the project folder | Run `scripts\setup.ps1` again from the new place. |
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
