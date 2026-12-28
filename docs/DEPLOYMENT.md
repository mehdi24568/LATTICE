# Deployment and security review

What an engineering organization would ask before installing LATTICE, and the honest answer. This is a self-assessment by the
project, not an independent audit.

| Topic | State |
|---|---|
| Where calculations run | Entirely on the user's computer |
| Data sent elsewhere | **None.** No account, telemetry or update check. The network is used during setup only. The optional AI analyst talks to Ollama on the same computer. |
| Data at rest | Plain files and SQLite under `%USERPROFILE%\.lattice`. Not encrypted by LATTICE; use disk encryption. |
| Users and permissions | Single user. No roles or approval. |
| Backup and recovery | One command or button writes one file; restore refuses to overwrite existing results. Not scheduled. |
| Traceability | Every result has a permanent identifier, inputs, solver version, seeds and package versions. Imported originals are kept read-only with checksums. |
| Interfaces | CSV, Parquet, JSON, STL, STEP, HTML, Markdown and PDF out. CSV, XLSX and JSON in. |
| Installation | A script that needs internet access, Python and Node.js. No installer, no silent mode, no administrator rights needed. |
| Platforms | Windows 10 and 11, 64-bit |
| Support | None promised. Issues on GitHub are answered as time allows. |

## Backup and restore

```powershell
$env:PYTHONPATH = "backend"; & "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" -m lattice backup "$env:USERPROFILE\Documents\lattice-backup.zip"
```

```powershell
$env:PYTHONPATH = "backend"; & "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" -m lattice restore "$env:USERPROFILE\Documents\lattice-backup.zip" "$env:USERPROFILE\.lattice\restored"
```

Restore writes into a new folder and never into an existing workspace. To use it, start LATTICE with `LATTICE_HOME` set to
that folder. A backup contains trained models, which are Python pickles: **restore only backups you made yourself.**

## Dependencies

[scripts/sbom.py](../scripts/sbom.py) lists everything installed, as a CycloneDX file. With `--check` it asks
[osv.dev](https://osv.dev) for known vulnerabilities, sending package names and versions only.

```powershell
& "$env:USERPROFILE\.lattice\venv\Scripts\python.exe" scripts\sbom.py sbom.json --check
```

Result on 28 December 2026: 182 components.

- **One known vulnerability.** Pillow 13.0.0, `GHSA-rr9w-vmjp-9cg9`: a crafted image can crash a program that uses the
  ImageMath function. No fixed version was listed. LATTICE does not use that function, and only the script that prepares
  documentation images imports Pillow at all. Exposure is judged negligible. Update when a fix appears.
- **Licences.** Permissive, apart from Open CASCADE and GEOS (LGPL-2.1), and certifi and lightningcss (MPL-2.0). One package,
  ocpsvg, states no licence in its metadata but ships the Apache-2.0 text. None prevents commercial use through the setup
  script. Redistribution adds duties; see [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

## Risks that remain

| Risk | Rating | What would fix it |
|---|---|---|
| Setup downloads packages without pinned checksums | Medium | A lock file with hashes for Python, as npm already has |
| Unsigned scripts trigger Windows warnings | Medium | A signed installer |
| Trained models are pickles, which can run code when opened | Medium | A plain-number format, already used in the demo study. Until then LATTICE opens only its own files. |
| Imported spreadsheets are parsed by a third-party library | Low | The parser reads values only and runs no macros. Size limits apply. |
| No independent security review | Medium | A review by someone outside the project |
| One maintainer | High for an organization | More contributors |

## Signed installer

An installer would remove the largest obstacle to adoption, but it is not only a packaging task:

1. **Size.** The Python environment is about 2 GB unpacked, mostly PyTorch and the CAD kernel. An edition without them would
   be far smaller and lose the PINN and STEP export.
2. **Licences.** Bundling means shipping every licence text and meeting the LGPL terms.
3. **Signing.** An unsigned installer is met with a Windows warning. Microsoft sells signing as a service, at
   [9.99 US dollars a month](https://azure.microsoft.com/en-us/pricing/details/artifact-signing/) for the basic plan. Answers
   on Microsoft's forum say that individuals outside the USA and Canada
   [cannot use it at present](https://learn.microsoft.com/en-us/answers/questions/5915697/can-an-irish-sole-trader-(non-incorporated)-qualif).
   This has not been confirmed with Microsoft. Nothing has been bought.
4. **Updates.** Automatic updates need a signed channel and a way back. Until then, updates stay manual.

## Running it for a team

Not supported today. The service binds to one computer on purpose, runs one calculation at a time and has no user accounts.
Opening it to a network by changing the address would expose every project to everyone who can reach it. **Do not do that.**
A server edition would need sign-in, roles, an activity log, a real job queue and a review of every file operation. It should be
considered only after a team has asked for it.
