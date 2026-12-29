"""Does a cheap calculation help to learn an expensive one? Two pairs: plate theory to frame, and frame to solid.

    $env:PYTHONPATH = "backend"; python benchmarks\\multi_fidelity.py

Everything here is calculated (ANALYTICAL plate theory, NUMERICAL frame and solid models). No level is taken as the truth
about a real panel. The solid model disagrees with tests of printed cubic beams for reasons nobody has settled yet, so "error"
below means distance from the more expensive calculation, and nothing else.

plate to frame   the 360 panels of the composite study, 10 splits, 10 to 60 training panels, unseen cell counts. Models:
    alone        Gaussian process on log(frame)
    ratio        Gaussian process on log(frame / plate), which is LATTICE's "Plate prior + GP"
    scaled       log(frame) = rho log(plate) + Gaussian process, rho by maximum likelihood (Kennedy and O'Hagan 2000)
frame to solid   30 small aluminium orthogrids, solved by both models. Leave out whole cell-count pairs in turn. Models:
    frame as it is, one constant factor, Gaussian process on log(solid) alone, and on log(solid / frame)
Fixed before any result was seen. Writes multi_fidelity.csv and frame_solid_panels.csv.
"""
import csv
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

if __name__ == "__main__":
    os.environ.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
from repeated_splits import HERE, load  # noqa: E402

SEEDS, SIZES, OUTPUTS = range(101, 111), (10, 15, 30, 60), ("deflection", "compliance", "buckling_load")
RHO, PANELS = np.linspace(0.7, 1.3, 13), 30


def scaled(train, test, t, seed):
    """Autoregressive model of Kennedy and O'Hagan in logarithms; the scale that makes the training data most likely wins."""
    from sklearn.preprocessing import StandardScaler

    from lattice.data import VARIABLES
    from lattice.ml import FACTORY
    s = StandardScaler().fit(np.log(train[VARIABLES]))
    y, q, p = (np.log(d.to_numpy(float)) for d in (train[t], train[f"prior_{t}"], test[f"prior_{t}"]))
    best = None
    for rho in RHO:
        r = y - rho * q
        g = FACTORY["gp"](seed).set_params(n_restarts_optimizer=0, normalize_y=False)
        m, d = r.mean(), r.std()
        g.fit(s.transform(np.log(train[VARIABLES])), (r - m) / d)
        like = g.log_marginal_likelihood_value_ - len(y) * np.log(d)
        if best is None or like > best[0]:
            best = like, rho, m + d * g.predict(s.transform(np.log(test[VARIABLES]))) + rho * p
    return np.exp(best[2]), float(best[1])


def plate_frame(seed):
    import warnings

    from lattice import ml
    from lattice.data import assign_splits
    warnings.filterwarnings("ignore")
    df, fractions = load()
    df = df.assign(split=assign_splits(df, fractions, seed))
    df = df[df.status == "ok"]
    train, test, rows = df[df.split == "train"], df[df.split == "test"], []
    err = lambda p, t: ml.metrics(test[t].to_numpy(float), np.asarray(p))["mape"]
    for t in OUTPUTS:
        rows.append(["plate to frame", seed, 0, t, "plate as it is", err(test[f"prior_{t}"], t), ""])
        for n in SIZES:
            part = train.sample(n, random_state=seed)
            for name, model in (("alone", "gp"), ("ratio", "plate_gp")):
                rows.append(["plate to frame", seed, n, t, name, err(ml.OutputModel(model, t, seed).fit(part).predict(test), t), ""])
            p, rho = scaled(part, test, t, seed)
            rows.append(["plate to frame", seed, n, t, "scaled", err(p, t), rho])
    return rows


def both(r):
    """One small panel in the frame and the solid model."""
    from lattice.core import solid
    from lattice.core.geometry import PanelGeometry
    from lattice.core.materials import LIBRARY
    from lattice.core.panel import LoadCase, analyze
    g, m, load_ = PanelGeometry("orthogrid", **r), LIBRARY["al6061t6"], LoadCase()
    t0 = time.perf_counter()
    f = analyze(g, m, load_, buckling=False)["outputs"]
    t1 = time.perf_counter()
    s = solid.solve_orthogrid(g, m, load_)
    return {**r, "frame_deflection": f["deflection"], "solid_deflection": s["deflection"], "frame_compliance": f["compliance"], "solid_compliance": s["compliance"],
            "unknowns": s["dofs"], "frame_seconds": t1 - t0, "solid_seconds": time.perf_counter() - t1}


def small_panels(count=PANELS, seed=5):
    """Latin hypercube over panels with few cells and slender to stocky struts (5 to 16 strut widths a cell). Cells start at 60 mm: at 50 mm some sampled panels were narrower than the 100 mm LATTICE allows, and the first attempt stopped there."""
    from scipy.stats import qmc
    u, out = qmc.LatinHypercube(6, seed=seed).random(count), []
    for a, b, c, d, e, f in u:
        nx, ny, cell = 2 + int(3 * a), 2 + int(3 * b), 0.06 + 0.04 * c
        w = cell / (5 + 11 * d)
        out.append({"length": nx * cell, "width": ny * cell * (0.85 + 0.3 * f), "nx": nx, "ny": ny, "strut_width": w, "depth": w * (1.0 + 2.0 * e)})
    return out


def frame_solid(df):
    from sklearn.gaussian_process import GaussianProcessRegressor
    from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel
    from sklearn.preprocessing import StandardScaler
    X = np.log(np.column_stack([df.length / df.nx / df.strut_width, df.width / df.ny / df.strut_width, df.depth / df.strut_width, df.nx, df.ny, df.strut_width]))
    group, rows = (df.nx * 10 + df.ny).to_numpy(), []

    def gp(A, y, B):
        s = StandardScaler().fit(A)
        k = ConstantKernel(1.0, (1e-3, 1e5)) * Matern(np.ones(A.shape[1]), (1e-1, 1e3), nu=2.5) + WhiteKernel(1e-4, (1e-8, 1))
        return GaussianProcessRegressor(k, normalize_y=True, n_restarts_optimizer=2, random_state=0).fit(s.transform(A), y).predict(s.transform(B))
    for t in ("deflection", "compliance"):
        f, y = np.log(df[f"frame_{t}"].to_numpy(float)), np.log(df[f"solid_{t}"].to_numpy(float))
        p = {k: np.zeros(len(df)) for k in ("frame as it is", "one factor", "alone", "ratio")}
        for g in np.unique(group):
            o, i = group == g, group != g
            p["frame as it is"][o], p["one factor"][o] = f[o], f[o] + (y - f)[i].mean()
            p["alone"][o], p["ratio"][o] = gp(X[i], y[i], X[o]), f[o] + gp(X[i], (y - f)[i], X[o])
        for k, v in p.items():
            e = np.exp(v - y) - 1
            rows.append(["frame to solid", "", len(df), t, k, float(np.abs(e).mean()), float(np.abs(e).max())])
    return rows


def main():
    import warnings

    import pandas as pd
    warnings.filterwarnings("ignore")
    t0, store = time.perf_counter(), HERE / "frame_solid_panels.csv"
    if "--panel" in sys.argv:  # time one solid model before running all
        print(both(small_panels()[0]))
        return
    if store.exists():
        df = pd.read_csv(store)
    else:
        with ProcessPoolExecutor(2) as ex:
            df = pd.DataFrame(list(ex.map(both, small_panels())))
        df.to_csv(store, index=False, float_format="%.6g", lineterminator="\n")
        print(f"solid models: {time.perf_counter() - t0:.0f} s", flush=True)
    r = df.solid_deflection / df.frame_deflection
    print(f"solid over frame deflection: {r.min():.3f} to {r.max():.3f}, median {r.median():.3f}; seconds {df.frame_seconds.median():.3f} frame, {df.solid_seconds.median():.1f} solid")
    rows = frame_solid(df)
    with ProcessPoolExecutor(3) as ex:
        rows += [q for one in ex.map(plate_frame, SEEDS) for q in one]
    head = ["pair", "split_seed", "training_panels", "output", "model", "mean_error", "worst_error_or_scale"]
    with open(HERE / "multi_fidelity.csv", "w", newline="", encoding="utf-8") as h:
        csv.writer(h, lineterminator="\n").writerows([head, *[[f"{v:.6g}" if isinstance(v, float) else v for v in q] for q in rows]])
    d = pd.DataFrame(rows, columns=head)
    print(d[d.pair == "frame to solid"][head[3:]].to_string(index=False))
    a = d[d.pair == "plate to frame"]
    print(a.pivot_table(index=["output", "training_panels"], columns="model", values="mean_error", aggfunc="median").mul(100).round(2).to_string())
    print("scale:", a[a.model == "scaled"].assign(s=lambda x: x.worst_error_or_scale.astype(float)).groupby(["output", "training_panels"]).s.median().to_dict())
    print(f"{time.perf_counter() - t0:.0f} s")


if __name__ == "__main__":
    main()
