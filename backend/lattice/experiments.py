"""Measured data: reading, unit conversion, quality checks and the experiment registry.

Rules kept here:
* the original file is stored unchanged, read-only, with its SHA-256;
* every conversion and exclusion is written to `processing`;
* a problem is flagged, counted and reported, never silently removed;
* the evidence category travels with the record.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import stat
import time
from pathlib import Path

import numpy as np
import pandas as pd

from .core.coupons import SPECIMENS, describe, specimen

EVIDENCE = {
    "SYNTHETIC_DEMO": "Calculated by LATTICE. Not a measurement.",
    "PUBLIC_EXPERIMENTAL": "Measured by others and published. Not measured or checked by LATTICE.",
    "USER_EXPERIMENTAL": "Measured or supplied by the user of this workspace.",
}
UNITS = {
    "force": {"N": 1.0, "kN": 1e3, "mN": 1e-3, "lbf": 4.4482216152605, "kgf": 9.80665},
    "displacement": {"mm": 1e-3, "m": 1.0, "cm": 1e-2, "um": 1e-6, "in": 0.0254},
    "extension": {"mm": 1e-3, "m": 1.0, "cm": 1e-2, "um": 1e-6, "in": 0.0254},
    "time": {"s": 1.0, "ms": 1e-3, "min": 60.0, "h": 3600.0},
    "strain": {"-": 1.0, "mm/mm": 1.0, "%": 1e-2, "um/m": 1e-6},
    "stress": {"MPa": 1e6, "Pa": 1.0, "kPa": 1e3, "GPa": 1e9, "psi": 6894.757293168},
    "pressure": {"kPa": 1e3, "Pa": 1.0, "MPa": 1e6, "mbar": 1e2, "bar": 1e5, "psi": 6894.757293168},
}
SI = {"force": "N", "displacement": "m", "extension": "m", "time": "s", "strain": "-", "stress": "Pa", "pressure": "Pa"}
ALIASES = {"n": "N", "kn": "kN", "µm": "um", "μm": "um", "inch": "in", "lb": "lbf", "sec": "s", "mpa": "MPa",
           "kpa": "kPa", "gpa": "GPa", "pa": "Pa", "mm": "mm", "m/m": "-", "microstrain": "um/m"}
# Which quantity a unit implies when a file states one; names decide only when the unit does not
BY_UNIT = {"N": "force", "kN": "force", "lbf": "force", "kgf": "force", "mm": "displacement", "um": "displacement",
           "in": "displacement", "s": "time", "ms": "time", "min": "time", "%": "strain", "mm/mm": "strain", "um/m": "strain",
           "MPa": "stress", "GPa": "stress", "kPa": "pressure", "bar": "pressure", "mbar": "pressure", "Pa": "pressure"}
BY_NAME = (("time", r"\btime|tiempo|zeit|temps"), ("extension", r"extensom|\bext\b|gauge"), ("strain", r"strain|deformaci[oó]n unit|dehnung"),
           ("stress", r"stress|esfuerzo|spannung|contrainte"), ("pressure", r"pressure|presi[oó]n|druck|pression"),
           ("force", r"force|load|fuerza|carga|kraft|effort"),
           ("displacement", r"displac|deflect|deform|stroke|crosshead|travel|desplaz|flecha|weg\b|d[ée]placement"))
REGISTRY = ("title", "source_url", "authors", "institution", "publication_date", "version", "licence", "download_date",
            "measurement_method", "description", "known_issues", "changes")
MAX_BYTES, MAX_CELLS = 200_000_000, 20_000_000


# ---------------------------------------------------------------- reading
def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _number(v):
    """Number or NaN; decimal commas are accepted. Text never becomes a number by accident."""
    if isinstance(v, bool) or v is None:
        return np.nan
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("\u2212", "-")
    if re.fullmatch(r"[+-]?\d+,\d+(e[+-]?\d+)?", s, re.I):
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return np.nan


def read_sheets(path: Path) -> tuple[dict[str, list[list]], list[str]]:
    """{sheet: rows of cells} and reading notes."""
    path, notes = Path(path), []
    if path.stat().st_size > MAX_BYTES:
        raise ValueError(f"files are limited to {MAX_BYTES // 10**6} MB")
    kind = path.suffix.lower()
    if kind == ".xlsx":
        from python_calamine import CalamineWorkbook
        try:
            wb = CalamineWorkbook.from_path(str(path))
            out = {n: wb.get_sheet_by_name(n).to_python(skip_empty_area=False) for n in wb.sheet_names}
        except Exception as e:
            raise ValueError(f"this workbook cannot be read: {e}") from None
    elif kind in (".csv", ".txt", ".tsv"):
        data = path.read_bytes()
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("latin-1")
            notes.append("text is not UTF-8 and was read as Latin-1; check accented characters")
        first = [ln for ln in text.splitlines()[:60] if ln.strip()]
        if not first:
            raise ValueError("the file is empty")
        # The separator that splits the first lines most evenly; ';' and tab win over ',' (decimal commas)
        score = {d: float(np.median([ln.count(d) for ln in first])) for d in (";", "\t", "|", ",")}
        sep = next((d for d in (";", "\t", "|", ",") if score[d] >= 1), ",")
        out = {"": [list(r) for r in csv.reader(io.StringIO(text), delimiter=sep)]}
    else:
        raise ValueError("supported measurement files are .csv, .tsv, .txt and .xlsx")
    if sum(len(r) for s in out.values() for r in s) > MAX_CELLS:
        raise ValueError("the file has more cells than LATTICE can import; split it")
    return out, notes


def _unit(cell):
    s = str(cell).strip().strip("[]()").strip()
    s = ALIASES.get(s, ALIASES.get(s.lower(), s))
    return s if any(s in u for u in UNITS.values()) else None


def _layout(rows):
    """(first data row, columns with a guessed quantity and unit) or None when a sheet holds no measurement table."""
    n = min(len(rows), 80)
    grid = [[_number(c) for c in r] for r in rows[:n]]
    first = next((i for i in range(n - 2) if all(np.isfinite(grid[k]).sum() >= 2 for k in range(i, i + 3))), None)
    if first is None:
        return None
    cols = []
    for j in range(max(len(r) for r in rows[first:first + 3])):
        if not sum(j < len(rows[k]) and np.isfinite(grid[k][j]) for k in range(first, first + 3)) >= 2:
            continue
        head = [str(rows[i][j]).strip() for i in range(max(0, first - 3), first) if j < len(rows[i]) and str(rows[i][j]).strip()]
        unit = next((u for h in reversed(head) if (u := _unit(h))), None)
        if unit is None:
            unit = next((u for h in head for m in re.findall(r"[\[(]([^\])]+)[\])]|_([A-Za-z%]+)$", h) if (u := _unit(m[0] or m[1]))), None)
        name = " ".join(h for h in head if _unit(h) is None) or f"Column {j + 1}"
        by_name = next((q for q, p in BY_NAME if re.search(p, name, re.I)), None)
        q = by_name if by_name and (unit is None or unit in UNITS[by_name]) else BY_UNIT.get(unit) if unit else None
        cols.append({"index": j, "name": name, "unit": unit, "quantity": q})
    return first, cols


def inspect(path: Path) -> dict:
    """What a file contains, with a suggested column mapping. Nothing is imported."""
    sheets, notes = read_sheets(path)
    out = []
    for name, rows in sheets.items():
        lay = _layout(rows)
        s = {"name": name, "rows": len(rows), "columns": [], "first_row": None,
             "preview": [[c if isinstance(c, (int, float)) else str(c)[:40] for c in r[:12]] for r in rows[:8]]}
        if lay:
            s["first_row"], s["columns"] = lay[0], lay[1]
            text = [j for j in range(max(map(len, rows[lay[0]:lay[0] + 3])))
                    if np.mean([j < len(r) and bool(str(r[j]).strip()) and not np.isfinite(_number(r[j])) for r in rows[lay[0]:]]) > 0.9]  # notes beside a table are not names
            s["label_columns"] = [{"index": j, "name": str(rows[lay[0] - 1][j]) if lay[0] and j < len(rows[lay[0] - 1]) else f"Column {j + 1}"} for j in text]
        first = {}
        for c in s["columns"]:
            first.setdefault(c["quantity"], (c["index"], c["unit"]))
        load = first.get("force") or first.get("pressure")
        s["pairs"], s["layout"] = 0, None
        if lay and load and "displacement" in first:
            i, j = first["displacement"][0], load[0]
            s["pairs"] = sum(max(i, j) < len(r) and np.isfinite(_number(r[i])) and np.isfinite(_number(r[j])) for r in rows[lay[0]:])
            s["layout"] = (first["displacement"], load)
        out.append(s)
    # Machine exports mix test records with result and summary sheets. The records are the largest group with one layout.
    size = {}
    for s in out:
        if s["pairs"] >= 10:
            size[s["layout"]] = size.get(s["layout"], 0) + s["pairs"]
    best = max(size, key=size.get, default=None)
    for s in out:
        s["measurement"] = best is not None and s["layout"] == best and s["pairs"] >= 10
        del s["layout"]
    return {"sheets": out, "notes": notes}


# ---------------------------------------------------------------- extraction
def extract(path: Path, series: dict) -> tuple[dict[str, pd.DataFrame], list[str]]:
    """{specimen id: table in SI units with the source row of every sample} and the processing steps applied."""
    sheets, notes = read_sheets(path)
    steps = [n for n in notes]
    columns = series.get("columns") or {}
    bad = set(columns) - set(UNITS)
    if bad:
        raise ValueError(f"unknown quantity {sorted(bad)[0]!r}")
    for q, c in columns.items():
        if c.get("unit") not in UNITS[q]:
            raise ValueError(f"unit {c.get('unit')!r} is not a unit of {q}; use one of {', '.join(UNITS[q])}")
    names = series.get("sheets")
    if names is None:
        names = [s["name"] for s in inspect(path)["sheets"] if s["measurement"]]
    if not names:
        raise ValueError("no sheet with a measurement table was selected")
    out, label = {}, series.get("specimen_column")
    for n in names:
        if n not in sheets:
            raise ValueError(f"sheet {n!r} does not exist in {path.name}")
        rows = sheets[n]
        lay = _layout(rows)
        first = series.get("first_row")
        first = lay[0] if first is None and lay else first
        if first is None:
            raise ValueError(f"sheet {n!r} has no numeric table")
        body = rows[int(first):]
        cell = lambda r, j: r[j] if j < len(r) else None
        df = pd.DataFrame({q: np.array([_number(cell(r, int(c["index"]))) for r in body], float) * UNITS[q][c["unit"]]
                           * (-1.0 if c.get("invert") else 1.0) for q, c in columns.items()})
        df.insert(0, "row", np.arange(len(body)) + int(first) + 1)  # 1-based, as a spreadsheet shows it
        # Cells with text where a number belongs are reported; wholly empty trailing rows are not data
        used = np.array([any(str(cell(r, int(c["index"])) if cell(r, int(c["index"])) is not None else "").strip()
                             for c in columns.values()) for r in body])
        df["text"] = [any(str(v := cell(r, int(c["index"]))).strip() not in ("", "None") and not np.isfinite(_number(v))
                          for c in columns.values()) for r in body]
        if label is None:
            groups = {n or Path(series.get("name") or path.name).stem: used}
        else:
            ids = np.array([str(cell(r, int(label)) if cell(r, int(label)) is not None else "").strip() for r in body])
            groups = {i or "(no specimen name)": used & (ids == i) for i in dict.fromkeys(ids[used])}
        for g, m in groups.items():
            if g in out:
                raise ValueError(f"specimen {g!r} appears twice")
            if m.any():
                out[g] = df[m].reset_index(drop=True)
    for q, c in columns.items():
        steps.append(f"{q}: column {int(c['index']) + 1}, {c['unit']} to {SI[q]} (multiplied by {UNITS[q][c['unit']]:g})"
                     + (", sign inverted" if c.get("invert") else ""))
    return out, steps


def quality(df: pd.DataFrame, x="displacement", y="force") -> dict:
    """Flags per sample (added to `df` as columns) and counts. Flagged samples stay in the table."""
    a, b = df[x].to_numpy(), df[y].to_numpy()
    ok = np.isfinite(a) & np.isfinite(b)
    df["missing"] = ~ok
    channels = [c for c in SI if c in df]
    df["duplicate"] = df.duplicated(channels, keep="first").to_numpy() & ok
    back = np.zeros(len(df), bool)
    i = np.where(ok)[0]
    span = float(np.ptp(a[i])) if len(i) else 0.0
    if len(i) > 1:
        # A reversal counts only beyond 0.1% of travel, so sensor noise around zero is not reported as motion
        back[i] = np.maximum.accumulate(a[i]) - a[i] > 1e-3 * span
    df["reversal"] = back
    out = np.zeros(len(df), bool)
    if len(i) >= 15:
        s = pd.Series(b[i])
        r = (s - s.rolling(9, center=True, min_periods=3).median()).abs().to_numpy()
        mad = np.median(r)
        out[i] = r > max(12 * 1.4826 * mad, 0.02 * float(np.ptp(b[i])))
    df["outlier"] = out
    n = lambda k: int(df[k].sum())
    res = {"samples": len(df), "usable": int(ok.sum()), "missing": n("missing"), "text_cells": n("text") if "text" in df else 0,
           "duplicates": n("duplicate"), "reversals": n("reversal"), "outliers": n("outlier"),
           "travel": span, "peak": float(np.max(b[i])) if len(i) else None}
    err, warn = [], []
    if res["usable"] < 10:
        err.append(f"only {res['usable']} samples have both {x} and {y}")
    elif span <= 0:
        err.append(f"{x} never changes")
    elif not np.any(b[i] > 0) or np.max(b[i]) < abs(np.min(b[i])):
        err.append(f"{y} is mostly negative: invert its sign if the machine records compression as negative")
    for k, t in (("missing", "samples lack a value"), ("text_cells", "samples contain text instead of a number"),
                 ("duplicates", "samples repeat an earlier one exactly"), ("outliers", f"{y} samples jump away from their neighbours")):
        if res[k]:
            warn.append(f"{res[k]} {t}")
    if res["reversals"]:
        warn.append(f"{x} moves backwards in {res['reversals']} samples (unloading, a pause, or a sorting fault)")
    if len(i) and not err and b[i[0]] > 0.05 * np.max(b[i]):
        warn.append(f"the record starts at {100 * b[i[0]] / np.max(b[i]):.0f}% of the peak {y}: preload or a cut-off start")
    if "time" in df:
        t = df["time"].to_numpy()[i]
        if np.any(np.diff(t) < 0):
            warn.append("time runs backwards")
    return {**res, "errors": err, "warnings": warn}


# ---------------------------------------------------------------- registry
def _metadata(m: dict, evidence: str) -> tuple[dict, list[str]]:
    out = {k: m.get(k) for k in REGISTRY}
    if not (out["title"] or "").strip():
        raise ValueError("a title is required")
    if evidence == "PUBLIC_EXPERIMENTAL":
        for k in ("source_url", "authors", "licence"):
            if not out[k]:
                raise ValueError(f"public data needs its {k.replace('_', ' ')}")
    if out["source_url"] and not re.match(r"https?://", str(out["source_url"])):
        raise ValueError("the source must be an http(s) address")
    gaps = [k.replace("_", " ") for k in ("measurement_method", "licence", "institution") if not out[k]]
    return out, [f"not recorded: {', '.join(gaps)}"] if gaps else []


def prepare(payload: dict, resolve) -> dict:
    """Read and check an import without saving it. `resolve(file entry)` gives the path of the stored original."""
    ev = payload.get("evidence")
    if ev not in ("PUBLIC_EXPERIMENTAL", "USER_EXPERIMENTAL"):
        raise ValueError("measured data must be marked PUBLIC_EXPERIMENTAL or USER_EXPERIMENTAL")
    if not payload.get("series"):
        raise ValueError("add at least one test series")
    meta, warnings = _metadata(payload.get("metadata") or {}, ev)
    files, series, specimens, tables, errors, seen = {}, [], [], {}, [], set()
    for k, s in enumerate(payload["series"]):
        path = Path(resolve(s))
        sid, name = f"S{k + 1}", (s.get("name") or Path(s.get("filename") or path.name).stem).strip()[:120]
        model = specimen(s.get("model"), s.get("geometry") or {}) if s.get("model") else None
        x, y = "displacement", model.quantity if model else ("force" if "force" in (s.get("columns") or {}) else "pressure")
        for q in (x, y):
            if q not in (s.get("columns") or {}):
                raise ValueError(f"series {name!r}: choose the {q} column")
        got, steps = extract(path, {**s, "name": name})
        if not got:
            raise ValueError(f"series {name!r} has no samples")
        digest = sha256(path)
        if s.get("sha256") and s["sha256"] != digest:
            raise ValueError(f"{path.name} does not match its recorded checksum")
        files[digest] = {"name": s.get("filename") or path.name, "sha256": digest, "bytes": path.stat().st_size, "path": str(path),
                         "derived_from": s.get("derived_from")}
        if model is None:
            warnings.append(f"series {name!r} has no LATTICE model: {s.get('no_model_reason') or 'its geometry was not described'}. "
                            "It can be viewed, not predicted")
        own = s.get("per_specimen") or {}
        unknown = set(own) - set(got)
        if unknown:
            raise ValueError(f"series {name!r}: no specimen called {sorted(unknown)[0]!r}")
        for g, df in got.items():
            q = quality(df, x, y)
            ref = g if g not in seen else f"{sid} {g}"
            seen.add(ref)
            geo = {**(s.get("geometry") or {}), **(own.get(g) or {})} if model else None
            if model:
                specimen(s["model"], geo)
            specimens.append({"id": ref, "label": g, "series": sid, "geometry": geo, "quality": q})
            tables[ref] = df
            errors += [f"{ref}: {e}" for e in q["errors"]]
            warnings += [f"{ref}: {w}" for w in q["warnings"]]
        series.append({"id": sid, "name": name, "file": digest, "filename": s.get("filename") or path.name, "x": x, "y": y,
                       "sheets": s.get("sheets"), "columns": s["columns"], "specimen_column": s.get("specimen_column"),
                       "first_row": s.get("first_row"), "model": s.get("model") or None,
                       "description": describe(model) if model else None, "no_model_reason": s.get("no_model_reason"),
                       **{f: s.get(f) for f in ("material", "manufacturing", "orientation", "loading", "notes")},
                       "specimens": [p["id"] for p in specimens if p["series"] == sid], "processing": steps})
    return {"evidence": ev, "metadata": meta, "files": list(files.values()), "series": series, "specimens": specimens,
            "tables": tables, "errors": errors, "warnings": warnings}


def thin(df: pd.DataFrame, x, y, n=240) -> dict:
    """At most n points for drawing; calculations always use every sample."""
    d = df[~df["missing"]]
    i = np.unique(np.linspace(0, len(d) - 1, min(n, len(d))).astype(int)) if len(d) else []
    return {"x": d[x].to_numpy()[i].tolist(), "y": d[y].to_numpy()[i].tolist(), "of": len(d)}


def report(p: dict) -> dict:
    """The import quality report shown before anything is accepted."""
    total = {k: sum(s["quality"][k] for s in p["specimens"])
             for k in ("samples", "usable", "missing", "text_cells", "duplicates", "reversals", "outliers")}
    y = {s["id"]: (s["x"], s["y"]) for s in p["series"]}
    return {"evidence": p["evidence"], "metadata": p["metadata"], "series": p["series"], "total": total, "errors": p["errors"],
            "warnings": p["warnings"], "files": [{k: v for k, v in f.items() if k != "path"} for f in p["files"]],
            "specimens": [{**s, "curve": thin(p["tables"][s["id"]], *y[s["series"]])} for s in p["specimens"]]}


def save(store, p: dict, project=None, name=None, extra=None) -> str:
    """Store the originals unchanged and read-only, then the converted table with its flags."""
    if p["errors"]:
        raise ValueError("this import has errors: " + "; ".join(p["errors"][:4]))
    rid = store.new_id("experiment")
    f = store.folder(rid)
    (f / "original").mkdir(exist_ok=True)
    files = []
    for e in p["files"]:
        to = f / "original" / f"{e['sha256'][:12]}-{re.sub(r'[^A-Za-z0-9._ +-]', '_', Path(e['name']).name)[-80:]}"
        to.write_bytes(Path(e["path"]).read_bytes())
        if sha256(to) != e["sha256"]:
            raise OSError("the stored copy of the measurement file is damaged")
        to.chmod(stat.S_IREAD)
        files.append({**{k: v for k, v in e.items() if k != "path"}, "stored": to.name})
    pd.concat([t.assign(specimen=s) for s, t in p["tables"].items()], ignore_index=True).to_parquet(f / "measurements.parquet", index=False)
    body = {k: p[k] for k in ("metadata", "series", "specimens", "warnings")} | {"files": files, "imported": time.strftime("%Y-%m-%d %H:%M")}
    store.put("experiment", (name or p["metadata"]["title"])[:160], {
        "evidence": p["evidence"], "specimens": len(p["specimens"]), "series": [s["name"] for s in p["series"]],
        "samples": sum(s["quality"]["samples"] for s in p["specimens"]), "warnings": len(p["warnings"]),
        "source": p["metadata"]["source_url"], "licence": p["metadata"]["licence"],
        "version": hashlib.sha256("".join(sorted(e["sha256"] for e in files)).encode()).hexdigest()[:12], **(extra or {})},
        project, body=body, rid=rid)
    return rid


def integrity(store, rid) -> list[dict]:
    """Re-hash every stored original."""
    rec, f = store.get(rid, "experiment", body=True), store.folder(rid) / "original"
    return [{"name": e["name"], "sha256": e["sha256"], "intact": (f / e["stored"]).exists() and sha256(f / e["stored"]) == e["sha256"]}
            for e in rec["body"]["files"]]


MODELS = {k: {"title": c.title, "theory": c.theory, "quantity": c.quantity} for k, c in SPECIMENS.items()}
