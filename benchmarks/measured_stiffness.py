"""Measured stiffness of printed specimens: who predicts a design that was never tested, and are the intervals honest?

    $env:PYTHONPATH = "backend"; python benchmarks\\measured_stiffness.py "<folder with the three workbooks>"

Data: Leon, Universidad Industrial de Santander, Mendeley Data nvzrft8c7d version 1, CC BY 4.0 (EXPERIMENTAL, published by
others, not part of this repository). `scripts/benchmark_density.py` is the first benchmark on the same data and stays as it was.

These specimens were inspected and used for model comparison before. This is cross-validation, not a test on untouched data.

A design is one test series, pattern and nominal infill, with 2 to 5 specimens. Four ways to split:
  specimen   random specimens left out. LEAKY on purpose: other specimens of the same design stay in training.
  design     one design left out with all its specimens
  infill     one nominal infill level left out in all series
  pattern    one pattern of one test series left out
Settings are chosen by grouped cross-validation inside the training part only (nested). `chosen inside` lets that inner
cross-validation pick the model as well.
"""
import csv
import importlib.util
import os
import sys
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

if __name__ == "__main__":
    os.environ.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")

import numpy as np  # noqa: E402
from sklearn.ensemble import ExtraTreesRegressor, GradientBoostingRegressor, RandomForestRegressor  # noqa: E402
from sklearn.gaussian_process import GaussianProcessRegressor  # noqa: E402
from sklearn.gaussian_process.kernels import RBF, ConstantKernel, WhiteKernel  # noqa: E402
from sklearn.linear_model import Ridge  # noqa: E402
from sklearn.svm import SVR  # noqa: E402

HERE = Path(__file__).resolve().parent
SOLID = 2130.0  # MPa, mean of the four solid bars of tension series A (crosshead), same publication
SHELL = {"tension B": 0.375}  # solid share of the section implied by the author's own sheet formula (E - 825) / 0.625
HEAD = ["split", "model", "designs", "specimens", "mae_MPa", "rmse_MPa", "bias_pct", "median_ape_pct", "mean_ape_pct", "mean_ape_low", "mean_ape_high", "worst_ape_pct"]


def source():
    spec = importlib.util.spec_from_file_location("benchmark_density", HERE.parent / "scripts" / "benchmark_density.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def mixture(series, infill):
    """Rule of mixtures (Voigt), an upper bound for the axial modulus of the section, with nothing fitted."""
    s = SHELL.get(series, 0.0)
    return SOLID * (s + (1 - s) * infill)


class Table:
    def __init__(self, rows):
        self.series = np.array([r[0] for r in rows])
        self.pattern = np.array([r[1] for r in rows])
        self.infill = np.array([r[2] for r in rows]) / 100
        self.y = np.log([r[3] for r in rows])
        self.design = np.array([f"{r[0]}|{r[1]}|{r[2]}" for r in rows])
        self.cell = np.array([f"{r[0]}|{r[1]}" for r in rows])
        one = lambda v: (v[:, None] == np.unique(v)).astype(float)
        self.base = np.log([mixture(s, d) for s, d in zip(self.series, self.infill)])
        self.X = np.column_stack([one(self.series), one(self.pattern), np.log(self.infill)])
        self.X2 = np.column_stack([self.X, one(self.cell), one(self.cell) * np.log(self.infill)[:, None]])


# ---- models: f(table, train, test, setting) -> log modulus
def mean(t, a, b, _):
    out = []
    for i in b:
        for key in (t.cell, t.series, np.zeros(len(t.y))):
            m = a[key[a] == key[i]]
            if len(m):
                out.append(t.y[m].mean())
                break
    return np.array(out)


def physics(t, a, b, _):
    return t.base[b]


def power(t, a, b, _):
    return Ridge(1e-6).fit(t.X[a], t.y[a]).predict(t.X[b])


def linear(t, a, b, alpha):
    return Ridge(alpha).fit(t.X2[a], t.y[a]).predict(t.X2[b])


def svr(t, a, b, s):
    return SVR(C=s[0], epsilon=0.02, gamma=s[1]).fit(t.X[a], t.y[a] - (m := t.y[a].mean())).predict(t.X[b]) + m


def _gp(X, y, Z):
    k = ConstantKernel(1.0, (1e-3, 1e3)) * RBF(np.ones(X.shape[1]), (0.05, 50)) + WhiteKernel(0.01, (1e-5, 1))
    return GaussianProcessRegressor(k, normalize_y=True, random_state=0).fit(X, y).predict(Z)


def gp(t, a, b, _):
    return _gp(t.X[a], t.y[a], t.X[b])


def residual(t, a, b, _):
    return t.base[b] + _gp(t.X[a], t.y[a] - t.base[a], t.X[b])


def extra(t, a, b, leaf):
    return ExtraTreesRegressor(100, min_samples_leaf=leaf, random_state=0).fit(t.X[a], t.y[a]).predict(t.X[b])


def forest(t, a, b, leaf):
    return RandomForestRegressor(100, min_samples_leaf=leaf, random_state=0).fit(t.X[a], t.y[a]).predict(t.X[b])


def boost(t, a, b, depth):
    return GradientBoostingRegressor(n_estimators=100, max_depth=depth, random_state=0).fit(t.X[a], t.y[a]).predict(t.X[b])


MODELS = {"rule of mixtures, nothing fitted": (physics, [None]), "mean of the same pattern": (mean, [None]), "power law": (power, [None]),
          "regularised linear": (linear, [0.01, 0.1, 1, 10]), "support vectors": (svr, [(c, g) for c in (1, 10) for g in (0.1, 0.5)]),
          "Gaussian process": (gp, [None]), "mixtures + Gaussian process": (residual, [None]), "extra trees": (extra, [1, 3]),
          "random forest": (forest, [1, 3]), "gradient boosting": (boost, [1, 3])}


def folds(groups, a, k, seed=0):
    """At most k parts of the rows `a`; a group is never divided."""
    names = np.random.default_rng(seed).permutation(np.unique(groups[a]))
    for part in np.array_split(names, min(k, len(names))):
        m = np.isin(groups[a], part)
        yield a[~m], a[m]


def inner(t, a, f, s, k=4):
    """Errors of a setting by cross-validation over whole designs of the training part, one value per design."""
    e = {}
    for u, v in folds(t.design, a, k):
        for i, d in zip(v, np.abs(f(t, u, v, s) - t.y[v])):
            e.setdefault(t.design[i], []).append(d)
    return e


def fitted(t, a, b, name):
    """(inner error, prediction): settings chosen without looking at `b`."""
    f, grid = MODELS[name]
    err = {i: np.mean([np.mean(v) for v in inner(t, a, f, s).values()]) for i, s in enumerate(grid)}
    best = min(err, key=err.get)
    return err[best], f(t, a, b, grid[best]), grid[best]


def group_quantile(scores, level):
    """Conformal quantile when specimens come in designs: every design has the same total weight, whatever its size
    (hierarchical conformal prediction, Lee, Barber and Willett 2023, arXiv:2306.06342). Infinite with too few designs."""
    v = np.concatenate([np.asarray(s) for s in scores])
    w = np.concatenate([np.full(len(s), 1 / len(s) / (len(scores) + 1)) for s in scores])
    o = np.argsort(v)
    c = np.cumsum(w[o])
    k = np.searchsorted(c, level - 1e-12)
    return float(v[o][k]) if k < len(v) else np.inf


def score(t, p, groups, rng):
    e = np.exp(p - t.y) - 1
    E, P = np.exp(t.y), np.exp(p)
    names = np.unique(groups)
    per = np.array([np.abs(e[groups == n]).mean() for n in names])
    boot = per[rng.integers(0, len(per), (4000, len(per)))].mean(1)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    return [np.abs(P - E).mean(), np.sqrt(((P - E)**2).mean()), 100 * e.mean(), 100 * np.median(np.abs(e)), 100 * per.mean(), 100 * lo, 100 * hi, 100 * np.abs(e).max()]


_t = None


def use(rows):
    """Runs once in every worker process."""
    global _t
    warnings.filterwarnings("ignore")
    _t = Table(rows)


def one_part(part):
    """Every model on one training/test division: (predictions, name of the model chosen inside the training part)."""
    a, b = part
    r = {m: fitted(_t, a, b, m) for m in MODELS}
    return {m: v[1] for m, v in r.items()}, min(r, key=lambda m: r[m][0])


INTERVAL_MODELS = ("power law", "Gaussian process", "mixtures + Gaussian process")
KINDS = ("design weights", "specimens treated as independent")


def one_quantile(job):
    """Log half-width of the 90% interval from the training part alone."""
    (a, _), m, kind = job
    f = MODELS[m][0]
    if kind == KINDS[0]:
        return group_quantile(list(inner(_t, a, f, None, 10).values()), 0.9)
    r = np.concatenate([np.abs(f(_t, u, v, None) - _t.y[v]) for u, v in folds(np.arange(len(_t.y)), a, 10)])  # replicates taken for independent designs
    return np.sort(r)[min(len(r), int(np.ceil(0.9 * (len(r) + 1)))) - 1]


def main(folder, workers=3):
    rows, _ = source().load(folder)
    use(rows)
    t = _t
    n, everything = len(t.y), np.arange(len(t.y))
    print(f"{n} specimens, {len({(r[0], r[4]) for r in rows})} different names, {len(np.unique(t.design))} designs")
    over = [d for d in np.unique(t.design) if np.exp(t.y[t.design == d]).mean() > SOLID * float(d.split("|")[2]) / 100]
    print(f"{len(over)} designs are stiffer than nominal infill x solid modulus allows: the label is not the relative density of the section")

    rng = np.random.default_rng(0)
    splits = {"specimen": [(np.setdiff1d(everything, p), np.sort(p)) for p in np.array_split(rng.permutation(n), 12)]}
    for name, g in (("design", t.design), ("infill", (t.infill * 100).round().astype(int).astype(str)), ("pattern", t.cell)):
        splits[name] = [(np.where(g != u)[0], np.where(g == u)[0]) for u in np.unique(g)]
    for split, parts in splits.items():
        for a, b in parts:
            assert split == "specimen" or not set(t.design[a]) & set(t.design[b]), "a design is shared between training and test"
    jobs = [(part, m, kind) for m in INTERVAL_MODELS for kind in KINDS for part in splits["design"]]
    with ProcessPoolExecutor(workers, initializer=use, initargs=(rows,)) as ex:
        quantiles = ex.map(one_quantile, jobs, chunksize=4)
        done = {split: ex.map(one_part, parts) for split, parts in splits.items()}
        done, quantiles = {s: list(v) for s, v in done.items()}, list(quantiles)

    out, keep = [], {}
    for split, parts in splits.items():
        P = {m: np.zeros(n) for m in [*MODELS, "chosen inside"]}
        for (_, b), (p, best) in zip(parts, done[split]):
            for m in MODELS:
                P[m][b] = p[m]
            P["chosen inside"][b] = p[best]
        picked = [best for _, best in done[split]]
        for m, p in P.items():
            out.append([split, m, len(np.unique(t.design)), n, *score(t, p, t.design, np.random.default_rng(0))])
        print(f"\n{split}: {len(parts)} parts; chosen inside: { {m: picked.count(m) for m in dict.fromkeys(picked)} }")
        for r in out[-len(P):]:
            print(f"  {r[1]:34s} mean {r[8]:5.1f}% ({r[9]:.1f} to {r[10]:.1f}), median {r[7]:.1f}%, worst {r[11]:.0f}%, bias {r[6]:+.1f}%, MAE {r[4]:.0f} MPa")
        keep[split] = P

    print("\n90% intervals for specimens of an unseen design (design left out):")
    cover = []
    for m in INTERVAL_MODELS:
        for kind in KINDS:
            mine = [(j[0][1], q) for j, q in zip(jobs, quantiles) if j[1:] == (m, kind)]
            hit = [(np.abs(keep["design"][m][b] - t.y[b]) <= q).mean() for b, q in mine]
            cover.append([m, kind, 100 * np.mean(hit), float(np.median([100 * (np.exp(q) - np.exp(-q)) for _, q in mine]))])
            print(f"  {m:30s} {kind:34s} coverage {cover[-1][2]:.0f}%, width {cover[-1][3]:.0f}% of the prediction")
    f6 = lambda v: f"{v:.4g}" if isinstance(v, float) else v
    for name, rows_ in (("measured_stiffness.csv", [HEAD, *out]), ("measured_stiffness_intervals.csv", [["model", "scores", "coverage_pct", "median_width_pct"], *cover])):
        with open(HERE / name, "w", newline="", encoding="utf-8") as h:
            csv.writer(h, lineterminator="\n").writerows([[f6(float(v)) if isinstance(v, np.floating) else f6(v) for v in r] for r in rows_])


if __name__ == "__main__":
    main(sys.argv[1])
