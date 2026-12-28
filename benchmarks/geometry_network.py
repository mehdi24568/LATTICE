"""Does a graph network predict panels better than plate theory and tabular models?

    $env:PYTHONPATH = "backend"; python benchmarks\\geometry_network.py

All panels are solved by the frame model, so every error here is an error against a NUMERICAL result, not a measurement.
Aluminium 6061-T6, 2 kPa, simply supported, the default design ranges, four lattice patterns.

Questions, fixed before any result was seen:
  cells     patterns seen in training, cell counts not seen: intact panels
  pattern   one lattice pattern left out completely (each in turn): intact panels
  missing   patterns seen, cell counts not seen: panels with 1 strut to 8% of the inner struts missing

Rivals: plate theory of the intact panel; Gaussian process on log(frame / plate) with the six dimensions and the pattern
("table"); the same with one further input, the share of plate bending energy in the missing struts ("table + energy");
gradient boosting on the same inputs; the network without any plate theory ("network, no physics").
Every model gets the same training panels. Network size was fixed in advance; the validation part only picks the best epoch.
Each question is repeated over several splits. All runs are written to geometry_network_runs.csv.
"""
import csv
import os
import sys
import time
from pathlib import Path

if __name__ == "__main__":
    os.environ.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

HERE = Path(__file__).resolve().parent
CACHE = Path(os.environ.get("LATTICE_RESEARCH") or Path.home() / ".lattice" / "research")
PATTERNS = ("orthogrid", "diagrid", "trigrid", "xgrid")
PER_PATTERN, SPLITS, PRESSURE = 150, (1, 2, 3), 2000.0
HEAD = ["question", "case", "split", "model", "output", "training_panels", "test_panels", "mape", "median_ape", "p95_ape", "worst_ape", "bias", "fit_seconds"]


def panels(per_pattern=PER_PATTERN, workers=3):
    """The solved panels: intact and with missing struts. Kept outside the repository because they can be made again."""
    from lattice import SOLVER_VERSION, graph
    from lattice import data as D
    from lattice.core.geometry import PanelGeometry
    from lattice.core.materials import LIBRARY
    f = CACHE / f"panels-{per_pattern}-{SOLVER_VERSION}.pkl"
    if f.exists():
        return pd.read_pickle(f)
    material, jobs = LIBRARY["al6061t6"].to_dict(), []
    for i, t in enumerate(PATTERNS):
        for k, missing in enumerate((False, True)):
            cfg = D.DatasetConfig(topology=t, material=material, samples=per_pattern, ood_samples=0, seed=1000 + 10 * i + k)
            rng = np.random.default_rng(cfg.seed)
            for r in D.sample_designs(cfg).query("status == 'pending'")[D.VARIABLES].to_dict("records"):
                g = PanelGeometry(t, **r)
                inner = int((~g.mesh(1)[2]).sum())
                gone = graph.random_missing(g, int(rng.integers(1, max(2, round(0.08 * inner) + 1))), rng) if missing else []
                jobs.append((t, r, gone, material, PRESSURE))
    t0 = time.perf_counter()
    df = pd.DataFrame(graph.solve_many(jobs, workers))
    df["group"] = df.nx.astype(int).astype(str) + "x" + df.ny.astype(int).astype(str)
    df["broken"] = df.removed.map(len) > 0
    CACHE.mkdir(parents=True, exist_ok=True)
    df.to_pickle(f)
    print(f"{len(df)} panels solved in {time.perf_counter() - t0:.0f} s", flush=True)
    return df


def graphs_of(df, physics):
    from lattice import graph
    from lattice.core.geometry import PanelGeometry
    from lattice.core.materials import LIBRARY
    from lattice.data import VARIABLES
    m = LIBRARY["al6061t6"]
    return [graph.panel_graph(PanelGeometry(r["topology"], **{k: r[k] for k in VARIABLES}), m, r["removed"], physics) for r in df.to_dict("records")]


def table(df, energy, G):
    """Tabular inputs: logs of the six dimensions, pattern, and optionally the energy share and number of missing struts."""
    from lattice.data import VARIABLES
    X = [np.log(df[VARIABLES].to_numpy(float)), np.column_stack([df.topology == p for p in PATTERNS]).astype(float)]
    if energy:
        X.append(np.stack([g["whole"][1:] for g in G]).astype(float))
    return np.column_stack(X)


def gaussian(X, y, Z):
    from sklearn.gaussian_process import GaussianProcessRegressor
    from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel
    from sklearn.preprocessing import StandardScaler
    s = StandardScaler().fit(X)
    k = ConstantKernel(1.0, (1e-3, 1e5)) * Matern(np.ones(X.shape[1]), (1e-2, 1e3), nu=2.5) + WhiteKernel(1e-4, (1e-9, 1))
    return GaussianProcessRegressor(k, normalize_y=True, n_restarts_optimizer=0, random_state=0).fit(s.transform(X), y).predict(s.transform(Z))


def boosting(X, y, Z):
    from sklearn.ensemble import HistGradientBoostingRegressor
    return HistGradientBoostingRegressor(max_iter=400, learning_rate=0.05, min_samples_leaf=8, random_state=0).fit(X, y).predict(Z)


def score(p, y):
    e = np.exp(p - y) - 1
    a = np.abs(e)
    return [a.mean(), np.median(a), np.quantile(a, 0.95), a.max(), e.mean()]


def parts(df, question, case, split):
    """(training, validation, test) row numbers. No cell-count pair is shared; in `pattern` the left-out pattern is unseen too."""
    rng = np.random.default_rng(split)
    names = rng.permutation(np.array(sorted(df.group.unique())))
    a, b = int(0.65 * len(names)), int(0.75 * len(names))
    pick = lambda s: df.group.isin(names[s]).to_numpy()
    tr, va, te = pick(slice(0, a)), pick(slice(a, b)), pick(slice(b, None))
    use = np.ones(len(df), bool) if question == "missing" else ~df.broken.to_numpy()
    seen = (df.topology != case).to_numpy() if question == "pattern" else np.ones(len(df), bool)
    goal = ~seen if question == "pattern" else df.broken.to_numpy() if question == "missing" else use
    return [np.where(m)[0] for m in (tr & use & seen, va & use & seen, te & use & goal)]


def run(job):
    question, case, split = job
    import torch
    from lattice import graph
    torch.set_num_threads(1)
    df = panels()
    T = graph.GRAPH_TARGETS
    y = np.log(df[list(T)].to_numpy(float))
    prior = np.log(df[[f"prior_{t}" for t in T]].to_numpy(float))
    tr, va, te = parts(df, question, case, split)
    used = np.r_[tr, va, te]
    G = {i: g for i, g in zip(used, graphs_of(df.iloc[used], True))}
    N = {i: g for i, g in zip(used, graphs_of(df.iloc[used], False))}
    rows = []

    def add(name, p, seconds):
        for j, t in enumerate(T):
            rows.append([question, case, split, name, t, len(tr), len(te), *score(p[:, j], y[te, j]), seconds])
    add("plate theory", prior[te], 0.0)
    fit = np.r_[tr, va]  # models without early stopping may use the validation panels too
    for name, energy, f, physics in (("table: GP", False, gaussian, True), ("table + energy: GP", True, gaussian, True),
                                     ("table + energy: boosting", True, boosting, True), ("table: GP, no physics", False, gaussian, False)):
        if energy and question != "missing":
            continue
        X = table(df.iloc[used], energy, [G[i] for i in used])
        at = {i: k for k, i in enumerate(used)}
        A, B = X[[at[i] for i in fit]], X[[at[i] for i in te]]
        q = prior if physics else np.zeros_like(prior)
        t0 = time.perf_counter()
        p = np.column_stack([q[te, j] + f(A, y[fit, j] - q[fit, j], B) for j in range(len(T))])
        add(name, p, time.perf_counter() - t0)
    for name, H, physics in (("network", G, True), ("network, no physics", N, False)):
        e = graph.GraphEnsemble(graph.NetConfig(physics=physics, seed=split))
        q = prior if physics else np.zeros_like(prior)
        e.fit([H[i] for i in tr], y[tr], q[tr], ([H[i] for i in va], y[va], q[va]))
        add(name, e.predict([H[i] for i in te], q[te])[0], e.seconds)
    return rows


def save(rows):
    with open(HERE / "geometry_network_runs.csv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f, lineterminator="\n").writerows([HEAD, *[[f"{v:.6g}" if isinstance(v, float) else v for v in r] for r in rows]])


def main():
    from concurrent.futures import ProcessPoolExecutor, as_completed
    t0 = time.perf_counter()
    panels()
    quick = "--quick" in sys.argv
    jobs = [("cells", "all", s) for s in SPLITS] + [("missing", "all", s) for s in SPLITS] + [("pattern", p, s) for p in PATTERNS for s in SPLITS[:1]]
    if quick:
        jobs = [("cells", "all", 1), ("missing", "all", 1), ("pattern", "trigrid", 1)]
    done = {}
    with ProcessPoolExecutor(3) as ex:
        todo = {ex.submit(run, j): i for i, j in enumerate(jobs)}
        for f in as_completed(todo):
            done[todo[f]] = f.result()
            print(f"{len(done)} of {len(jobs)}, {time.perf_counter() - t0:.0f} s", flush=True)
            if not quick:
                save([r for i in sorted(done) for r in done[i]])  # kept from the first job on
    rows = [r for i in sorted(done) for r in done[i]]
    d = pd.DataFrame(rows, columns=HEAD)
    print(d.pivot_table(index=["question", "case", "model"], columns="output", values="mape", aggfunc="median").mul(100).round(2).to_string())
    print(d.groupby(["question", "model"]).fit_seconds.median().round(1).to_string())


if __name__ == "__main__":
    main()
