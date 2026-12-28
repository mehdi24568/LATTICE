# Contributing

Bug reports, questions about the methods and evidence that a result is wrong are all welcome as issues. The most useful
contribution is **test data of real lattice panels**, with measured dimensions.

Code contributions are welcome too. Open an issue before a large change. Under section 5 of the [licence](LICENSE), anything
you submit for inclusion is offered under Apache-2.0 unless you state otherwise.

## Reporting a problem

Include:

- what you did, what you expected and what happened
- the LATTICE version and packages, from the Settings page
- the last lines of `%USERPROFILE%\.lattice\data\lattice.log`, after removing anything private

For a wrong engineering result, add the geometry, material, load and support, and the reference you compared with.

## Development setup

Follow [docs/INSTALL.md](docs/INSTALL.md) without `-NoOptional`, since the tests need the optional packages.

| Task | Command |
|---|---|
| Run all tests | `& "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" -m pytest -n 4` |
| Run one file | `& "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" -m pytest backend\tests\test_frame.py` |
| Record the screenshots, video and GIF again | `powershell -ExecutionPolicy Bypass -File scripts\record.ps1` |
| Rebuild the interface, with type check | `powershell -ExecutionPolicy Bypass -File scripts\build.ps1` |

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) explains where things are.

## Rules for changes

1. **Correctness first.** A change to the mechanics needs a test against a closed-form, published or independent result.
2. **No invented values.** Material data needs a source. Anything assumed must be labelled as assumed.
3. **No leakage.** Test and out-of-range designs must never influence training or model choice.
4. **Claims follow evidence.** If a change moves a published number, update [docs/VALIDATION.md](docs/VALIDATION.md) and
   [docs/CLAIMS_REGISTER.md](docs/CLAIMS_REGISTER.md) in the same change, including when the number gets worse.
5. **Solver changes need a new solver version.** Change `SOLVER_VERSION` in `backend/lattice/__init__.py`, because it is
   part of every dataset's identity. Then calculate the demo study again with
   `examples/composite-panel/build_study.py`; a test fails until its numbers match the solver.
6. **Keep the page isolated.** The interface must not gain access to files, commands or Node.js.
7. **Commit no results.** Datasets, databases, trained models and personal paths stay out of the repository. The exceptions are
   the demo study in `examples/composite-panel` and published measurements in `examples/experiments`, each written only by its
   script.
8. **Measured means measured.** Never label calculated data as experimental. Published measurements need a licence that
   allows sharing, their source, and a list of known issues.

## Branches

`main` is always in a working state. Work happens on short branches named after their purpose, such as `fix/clamped-edges`
or `docs/install`, and is merged when all tests pass.

## Scope

LATTICE is for benign structural engineering. Flight control, propulsion and weapons applications are out of scope.
