"""Reproducible experiment generation, dataset inspection and leakage-safe splits."""
from __future__ import annotations

import hashlib
import json
import os
import time
import warnings as _w
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd
from scipy.stats import qmc

from . import SOLVER_VERSION
from .core.geometry import GeometryError, PanelGeometry
from .core.materials import Material
from .core.panel import OUTPUTS, LoadCase, analyze
from .core.plate import homogenize

VARIABLES = ["length", "width", "nx", "ny", "strut_width", "depth"]
INTEGER = {"nx", "ny"}
UNITS = {"length": "m", "width": "m", "nx": "-", "ny": "-", "strut_width": "m", "depth": "m",
         **{k: v[0] for k, v in OUTPUTS.items()}}
TARGETS = list(OUTPUTS)
DEFAULT_BOUNDS = {"length": (0.5, 0.9), "width": (0.4, 0.8), "nx": (4, 10), "ny": (4, 10),
                  "strut_width": (0.003, 0.008), "depth": (0.008, 0.020)}


@dataclass(frozen=True)
class DatasetConfig:
    topology: str = "orthogrid"
    material: dict = field(default_factory=dict)
    pressure: float = 2000.0
    samples: int = 300
    ood_samples: int = 60
    method: str = "lhs"
    seed: int = 7
    bounds: dict = field(default_factory=lambda: dict(DEFAULT_BOUNDS))
    ood_margin: float = 0.25  # the OOD box extends each range by this fraction on both sides
    split: dict = field(default_factory=lambda: {"train": 0.6, "val": 0.1, "calib": 0.15, "test": 0.15})

    def __post_init__(self):
        if self.method not in ("lhs", "sobol"):
            raise ValueError("method must be lhs or sobol")
        if not 20 <= self.samples <= 5000 or not 0 <= self.ood_samples <= 2000:
            raise ValueError("samples must be 20-5000 and ood_samples 0-2000")
        if set(self.bounds) != set(VARIABLES) or any(not lo < hi for lo, hi in self.bounds.values()):
            raise ValueError(f"bounds need low < high for each of {VARIABLES}")
        if abs(sum(self.split.values()) - 1) > 1e-9 or set(self.split) != {"train", "val", "calib", "test"}:
            raise ValueError("split fractions for train, val, calib, test must sum to 1")


def _unit(method, n, d, seed):
    if method == "lhs":
        return qmc.LatinHypercube(d, rng=np.random.default_rng(seed)).random(n)
    with _w.catch_warnings():
        _w.simplefilter("ignore")  # balance warning for n not a power of two
        return qmc.Sobol(d, scramble=True, rng=np.random.default_rng(seed)).random(n)


def _scale(u, bounds):
    out = {}
    for j, k in enumerate(VARIABLES):
        lo, hi = bounds[k]
        out[k] = np.minimum(lo + np.floor(u[:, j] * (hi - lo + 1)), hi).astype(int) if k in INTEGER \
            else lo + u[:, j] * (hi - lo)
    return pd.DataFrame(out)


def in_box(df, bounds):
    return np.all([(df[k] >= lo) & (df[k] <= hi) for k, (lo, hi) in bounds.items()], axis=0)


def ood_bounds(cfg: DatasetConfig):
    out = {}
    for k, (lo, hi) in cfg.bounds.items():
        m = cfg.ood_margin * (hi - lo)
        out[k] = (max(2, lo - max(1, round(m))), hi + max(1, round(m))) if k in INTEGER \
            else (max(lo - m, lo * 0.5), hi + m)
    return out


def sample_designs(cfg: DatasetConfig) -> pd.DataFrame:
    """Designs with a region label. Infeasible geometry is kept and marked `rejected`."""
    a = _scale(_unit(cfg.method, cfg.samples, 6, cfg.seed), cfg.bounds)
    a["region"] = "domain"
    parts = [a]
    if cfg.ood_samples:
        wide = _scale(_unit(cfg.method, cfg.ood_samples * 4, 6, cfg.seed + 1), ood_bounds(cfg))
        wide = wide[~in_box(wide, cfg.bounds)].head(cfg.ood_samples)
        parts.append(wide.assign(region="ood"))
    df = pd.concat(parts, ignore_index=True)
    df.insert(0, "design_id", [f"D{i:05d}" for i in range(len(df))])
    status, error = [], []
    for row in df.to_dict("records"):
        try:
            PanelGeometry(cfg.topology, **{k: row[k] for k in VARIABLES})
            status.append("pending"); error.append("")
        except GeometryError as e:
            status.append("rejected"); error.append(str(e))
    return df.assign(status=status, error=error)


def plate_prior(geometry: PanelGeometry, material: Material, pressure: float) -> dict:
    """Closed-form homogenized-plate features; they use design inputs only, never solver output."""
    solid = geometry.footprint().area
    r = material.rigidity(geometry.strut_width, geometry.depth)
    p = homogenize(geometry, r)
    a1, a2 = p.alphas
    return {"alpha1": a1, "alpha2": a2, "plate_S": p.S,
            "prior_mass": solid * geometry.depth * material.density,
            "prior_deflection": p.deflection_max(pressure), "prior_compliance": p.compliance(pressure),
            "prior_frequency": p.frequency(), "prior_buckling_load": p.buckling_nx()}


def run_one(args) -> dict:
    topology, material, pressure, row = args
    t = time.perf_counter()
    try:
        g = PanelGeometry(topology, **{k: row[k] for k in VARIABLES})
        m = Material.from_dict(material)
        r = analyze(g, m, LoadCase(pressure))
        if not all(np.isfinite(v) and v > 0 for v in r["outputs"].values()):
            raise ArithmeticError("non-finite or non-positive output")
        return {**r["outputs"], **plate_prior(g, m, pressure), "status": "ok", "error": "",
                "residual": r["diagnostics"]["relative_residual"],
                "equilibrium_error": r["diagnostics"]["equilibrium_error"],
                "converged": r["diagnostics"]["converged"], "warnings": "; ".join(r["warnings"]),
                "duration_s": time.perf_counter() - t}
    except Exception as e:  # a failed run is a recorded result, not a crash
        return {"status": "failed", "error": f"{type(e).__name__}: {e}", "converged": False,
                "duration_s": time.perf_counter() - t}


class Cancelled(Exception):
    pass


def generate(cfg: DatasetConfig, progress=lambda done, total, note="": None, cancelled=lambda: False,
             workers: int | None = None):
    """Run every feasible design. Returns (table, manifest); results do not depend on `workers`."""
    t0 = time.perf_counter()
    df = sample_designs(cfg)
    todo = df.index[df.status == "pending"].tolist()
    jobs = [(cfg.topology, cfg.material, cfg.pressure, r) for r in df.loc[todo, VARIABLES].to_dict("records")]
    workers = workers or max(1, min(4, (os.cpu_count() or 2) // 2))
    results = {}
    if workers == 1:
        for n, (i, j) in enumerate(zip(todo, jobs)):
            if cancelled():
                raise Cancelled
            results[i] = run_one(j)
            progress(n + 1, len(todo))
    else:
        from concurrent.futures import as_completed
        old = {k: os.environ.get(k) for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS")}
        os.environ.update(dict.fromkeys(old, "1"))  # one BLAS thread per worker process
        ex = ProcessPoolExecutor(workers)
        try:
            fut = {ex.submit(run_one, j): i for i, j in zip(todo, jobs)}
            for n, f in enumerate(as_completed(fut)):
                results[fut[f]] = f.result()
                progress(n + 1, len(todo))
                if cancelled():
                    raise Cancelled
        finally:
            ex.shutdown(wait=True, cancel_futures=True)
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    res = pd.DataFrame.from_dict(results, orient="index").sort_index()
    df = df.drop(columns=["status", "error"]).join(res.drop(columns=["status", "error"])) \
        .assign(status=df.status, error=df.error)
    df.loc[res.index, ["status", "error"]] = res[["status", "error"]]
    df["group"] = df.nx.astype(int).astype(str) + "x" + df.ny.astype(int).astype(str)
    df["split"] = assign_splits(df, cfg.split, cfg.seed)
    dt = time.perf_counter() - t0
    manifest = {"config": asdict(cfg), "solver_version": SOLVER_VERSION, "units": UNITS,
                "variables": VARIABLES, "targets": TARGETS, "ood_bounds": ood_bounds(cfg),
                "counts": {k: int(v) for k, v in df.status.value_counts().items()},
                "splits": {k: int(v) for k, v in df.split.value_counts().items()},
                "version": fingerprint(df, cfg), "duration_s": dt, "workers": workers,
                "designs_per_second": len(todo) / dt}
    return df, manifest


def fingerprint(df, cfg) -> str:
    """Content hash of configuration, designs and results (timings excluded)."""
    cols = ["design_id", *VARIABLES, "status", "split", *[t for t in TARGETS if t in df]]
    text = json.dumps(asdict(cfg), sort_keys=True, default=str) + SOLVER_VERSION \
        + df[cols].to_csv(index=False, float_format="%.7g")
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def assign_splits(df, fractions, seed) -> pd.Series:
    """Whole (nx, ny) groups go to one split, so test panels have unseen cell-count pairs."""
    out = pd.Series("unused", index=df.index)
    ok = df.status == "ok"
    out[ok & (df.region == "ood")] = "ood"
    dom = df[ok & (df.region == "domain")]
    sizes = dom.groupby("group").size()
    order = np.random.default_rng(seed).permutation(sort_groups(sizes.index))
    filled = dict.fromkeys(fractions, 0)
    for g in order:  # give each group to the split furthest below its target
        s = max(fractions, key=lambda k: fractions[k] - filled[k] / max(len(dom), 1))
        out[dom.index[dom.group == g]] = s
        filled[s] += int(sizes[g])
    return out


def sort_groups(names):
    return np.array(sorted(names))


def inspect(df: pd.DataFrame, bounds: dict) -> dict:
    ok = df[df.status == "ok"]
    cols = VARIABLES + TARGETS
    hist = lambda s: dict(zip(("counts", "edges"), (a.tolist() for a in np.histogram(s, bins=16))))
    logs = np.log(ok[TARGETS])
    med, iqr = logs.median(), logs.quantile(.75) - logs.quantile(.25)
    out = ((logs - med).abs() > 3 * iqr).any(axis=1)
    dom = ok[ok.region == "domain"]
    u = np.column_stack([(dom[k] - bounds[k][0]) / (bounds[k][1] - bounds[k][0]) for k in VARIABLES])
    groups = {s: set(ok[ok.split == s].group) for s in ("train", "val", "calib", "test")}
    names = list(groups)
    shared = {f"{a}/{b}": len(groups[a] & groups[b]) for i, a in enumerate(names) for b in names[i + 1:]}
    return {
        "rows": len(df), "ok": len(ok), "failed": int((df.status == "failed").sum()),
        "rejected": int((df.status == "rejected").sum()),
        "missing": int(ok[cols].isna().sum().sum()),
        "invalid_outputs": int((~(ok[TARGETS] > 0)).sum().sum()),
        "duplicates": int(ok.duplicated(VARIABLES).sum()),
        "outliers": ok.design_id[out].tolist(),
        "histograms": {c: hist(ok[c]) for c in cols},
        "summary": {c: {"min": float(ok[c].min()), "median": float(ok[c].median()), "max": float(ok[c].max())}
                    for c in cols},
        "correlation": {"columns": cols, "method": "Spearman rank",
                        "matrix": ok[cols].corr("spearman").fillna(0).round(4).values.tolist()},
        "coverage": {"centered_discrepancy": float(qmc.discrepancy(np.clip(u, 0, 1))) if len(u) else None,
                     "groups": int(dom.group.nunique())},
        "group_leakage": shared,
        "warned": int((ok.warnings != "").sum()),
        "errors": df[df.status.isin(["failed", "rejected"])][["design_id", "status", "error"]]
        .head(50).to_dict("records"),
    }
