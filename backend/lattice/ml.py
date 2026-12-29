"""Surrogate registry, common training protocol, metrics, conformal intervals and OOD detection.

Protocol, identical for every learned model:
  * inputs: log of the six design variables, standardized on the training split only;
  * targets: log of each output, one independent model per output;
  * fit on `train`; `val` only chooses between models; settings that need choosing are chosen inside `train`;
  * interval widths come from `calib` and from designs of `train` predicted by a copy that never saw their cell counts;
  * scored on `test` (unseen cell-count groups) and `ood` (outside the training box), in physical units.
Physics-prior models learn log(output / prior), where the prior uses design inputs only.
"""
from __future__ import annotations

import importlib.util
import pickle
import time
import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import (ExtraTreesRegressor, GradientBoostingRegressor,
                              HistGradientBoostingRegressor, RandomForestRegressor)
from sklearn.exceptions import ConvergenceWarning
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, WhiteKernel
from sklearn.linear_model import Ridge
from sklearn.model_selection import GridSearchCV, GroupKFold
from sklearn.neighbors import NearestNeighbors
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import PolynomialFeatures, StandardScaler
from sklearn.svm import SVR

from . import pinn as pinn_mod
from .data import INTEGER, TARGETS, VARIABLES, in_box

PINN_TARGETS = ("deflection", "compliance")
PRIOR_TARGETS = ("mass", "deflection", "compliance", "frequency", "buckling_load")


@dataclass(frozen=True)
class ModelSpec:
    id: str
    name: str
    family: str
    description: str
    prior: str | None = None  # None, "plate" or "pinn"
    learned: bool = True


def _gp(seed):
    k = ConstantKernel(1.0, (1e-3, 1e7)) * Matern(np.ones(len(VARIABLES)), (1e-2, 1e3), nu=2.5) \
        + WhiteKernel(1e-5, (1e-10, 1e-1))
    return GaussianProcessRegressor(k, normalize_y=True, n_restarts_optimizer=3, random_state=seed)


def _xgb(seed):
    from xgboost import XGBRegressor
    return XGBRegressor(n_estimators=500, max_depth=3, learning_rate=0.05, subsample=0.8,
                        random_state=seed, n_jobs=2)


def _net(seed):
    return MLPRegressor(hidden_layer_sizes=(48, 48), activation="tanh", solver="lbfgs", alpha=1e-3, max_iter=1500, random_state=seed)


class NetEnsemble:
    """Equal networks from different random starts. The mean is steadier than one network, and the spread between them shows
    where they were not told the answer. The spread is not a probability: the conformal step turns it into an interval."""

    def __init__(self, seed, members=5):
        self.estimators_ = [_net(1000 * seed + k) for k in range(members)]

    def fit(self, x, y):
        for e in self.estimators_:
            e.fit(x, y)
        self.typical = float(np.median(self._each(x).std(0)))
        return self

    def _each(self, x):
        return np.stack([e.predict(x) for e in self.estimators_])

    def predict(self, x):
        return self._each(x).mean(0)

    def spread(self, x):
        return np.hypot(self._each(x).std(0), self.typical)


FACTORY = {
    "ridge": lambda s: make_pipeline(PolynomialFeatures(2, include_bias=False), StandardScaler(), Ridge(1e-2)),
    "random_forest": lambda s: RandomForestRegressor(300, random_state=s, n_jobs=2),
    "extra_trees": lambda s: ExtraTreesRegressor(300, random_state=s, n_jobs=2),
    "gradient_boosting": lambda s: GradientBoostingRegressor(n_estimators=500, max_depth=3, learning_rate=0.05,
                                                             subsample=0.8, random_state=s),
    "hist_gradient_boosting": lambda s: HistGradientBoostingRegressor(max_iter=400, learning_rate=0.05,
                                                                      min_samples_leaf=8, random_state=s),
    "xgboost": _xgb,
    "mlp": _net, "mlp_ensemble": NetEnsemble,
    "svr": lambda s: SVR(epsilon=0.01, C=10.0, gamma=0.1),
    "gp": _gp, "plate_gp": _gp, "pinn_gp": _gp,
}
# Settings chosen by cross-validation over whole cell-count groups inside the training part
GRIDS = {"svr": {"C": [1, 10, 100, 1000], "gamma": [0.01, 0.03, 0.1, 0.3]}}
SPECS = {m.id: m for m in (
    ModelSpec("ridge", "Quadratic ridge", "linear", "Ridge on quadratic log-features; exact for pure power laws"),
    ModelSpec("random_forest", "Random forest", "trees", "300 bagged trees"),
    ModelSpec("extra_trees", "Extra trees", "trees", "300 randomized trees"),
    ModelSpec("gradient_boosting", "Gradient boosting", "trees", "500 depth-3 trees"),
    ModelSpec("hist_gradient_boosting", "Histogram boosting", "trees", "400 iterations"),
    ModelSpec("xgboost", "XGBoost", "trees", "500 depth-3 trees (optional dependency)"),
    ModelSpec("svr", "Support vectors", "kernel", "Radial kernel; C and width chosen by grouped cross-validation inside the training part"),
    ModelSpec("mlp", "Neural network", "neural", "2 x 48 tanh, L-BFGS"),
    ModelSpec("mlp_ensemble", "Network ensemble", "neural", "Mean of 5 neural networks with different random starts"),
    ModelSpec("gp", "Gaussian process", "kernel", "Matern 5/2 with one length scale per input"),
    ModelSpec("plate", "Plate theory", "physics", "Closed-form homogenized plate; nothing is fitted",
              "plate", False),
    ModelSpec("pinn", "PINN", "physics", "Plate PDE solved by the network; no simulation labels", "pinn", False),
    ModelSpec("plate_gp", "Plate prior + GP", "hybrid", "GP on log(frame result / plate theory)", "plate"),
    ModelSpec("pinn_gp", "PINN prior + GP", "hybrid", "GP on log(frame result / PINN)", "pinn"),
)}


def available_models():
    return [m for m in SPECS if m != "xgboost" or importlib.util.find_spec("xgboost")]


def supported_targets(model_id):
    p = SPECS[model_id].prior
    return list(PINN_TARGETS if p == "pinn" else PRIOR_TARGETS if p == "plate" else TARGETS)


def add_pinn_prior(df, net, pressure):
    """PINN predictions of deflection and compliance from the design's plate numbers."""
    df = df.copy()
    ok = df.plate_S.notna()
    c, m = pinn_mod.plate_response(net, df.alpha1[ok].to_numpy(), df.alpha2[ok].to_numpy())
    df.loc[ok, "pinn_deflection"] = pressure / df.plate_S[ok] * c
    df.loc[ok, "pinn_compliance"] = pressure**2 * df.length[ok] * df.width[ok] / df.plate_S[ok] * m
    return df


def metrics(y, p) -> dict:
    e = p - y
    ss = float(np.sum((y - y.mean())**2))
    return {"mae": float(np.abs(e).mean()), "rmse": float(np.sqrt((e**2).mean())),
            "r2": 1 - float((e**2).sum()) / ss if ss > 0 else None, "max_abs": float(np.abs(e).max()),
            "p95_abs": float(np.quantile(np.abs(e), 0.95)), "mape": float(np.abs(e / y).mean()),
            "bias": float((e / y).mean()), "n": len(y)}


def cell_groups(df):
    """Designs with the same cell counts are close relatives: they stay together in every division of the data."""
    return df.nx.astype(int).to_numpy() * 1000 + df.ny.astype(int).to_numpy()


def weighted_quantile(scores, groups, level):
    """Conformal quantile for data that comes in groups. Every group counts the same, whatever its size, and one more group
    is reserved for the design that is asked about (hierarchical conformal prediction, Lee, Barber and Willett 2023,
    arXiv:2306.06342). With one design per group this is the ordinary split-conformal quantile. Infinite if there are too
    few groups for the level."""
    names, inv, size = np.unique(groups, return_inverse=True, return_counts=True)
    order = np.argsort(scores)
    total = np.cumsum((1 / size[inv] / (len(names) + 1))[order])
    k = np.searchsorted(total, level - 1e-9)
    return float(np.asarray(scores)[order][k]) if k < len(order) else np.inf


class OutputModel:
    """One output of one model, with its preprocessing, prior and conformal calibration."""

    def __init__(self, model_id, target, seed=0):
        self.model_id, self.target, self.seed = model_id, target, seed
        self.spec = SPECS[model_id]
        self.estimator = None
        self.scores = None  # calibration scores, sorted if `groups` is None
        self.groups = None  # cell-count group of every score

    def _prior(self, df):
        if self.spec.prior is None:
            return np.zeros(len(df))
        col = f"{'pinn' if self.spec.prior == 'pinn' else 'prior'}_{self.target}"
        return np.log(df[col].to_numpy(float))

    def _x(self, df):
        return self.scaler.transform(np.log(df[VARIABLES].to_numpy(float)))

    def fit(self, df, kernel=None, settings=None):
        """`kernel`: log kernel parameters from an earlier fit; the Gaussian process then skips its search.
        `settings`: values chosen in an earlier fit; the choice is then not repeated."""
        if self.spec.learned:
            self.scaler = StandardScaler().fit(np.log(df[VARIABLES].to_numpy(float)))
            r = np.log(df[self.target].to_numpy(float)) - self._prior(df)
            self.mu, self.sd = r.mean(), max(r.std(), 1e-12)
            self.estimator = FACTORY[self.model_id](self.seed)
            if kernel is not None:
                self.estimator.set_params(kernel=self.estimator.kernel.clone_with_theta(np.array(kernel, float)), optimizer=None)
            x, z, self.settings = self._x(df), (r - self.mu) / self.sd, settings
            if self.model_id in GRIDS and settings is None:
                g = cell_groups(df)
                n = min(4, len(np.unique(g)))
                self.settings = {} if n < 2 else GridSearchCV(
                    self.estimator, GRIDS[self.model_id], cv=GroupKFold(n), scoring="neg_mean_squared_error").fit(x, z, groups=g).best_params_
            if self.settings:
                self.estimator.set_params(**self.settings)
            with warnings.catch_warnings(record=True) as w:
                warnings.simplefilter("always", ConvergenceWarning)
                self.estimator.fit(x, z)
            self.notes = sorted({str(x.message).split("\n")[0][:160] for x in w})
        else:
            self.notes = []
        return self

    def raw(self, df):
        """(log prediction, dispersion in log units). Dispersion is not a calibrated uncertainty."""
        p = self._prior(df)
        if not self.spec.learned:
            return p, np.ones(len(df))
        x, e = self._x(df), self.estimator
        if isinstance(e, GaussianProcessRegressor):
            m, s = e.predict(x, return_std=True)
        elif isinstance(e, (RandomForestRegressor, ExtraTreesRegressor)):
            t = np.stack([k.predict(x) for k in e.estimators_])
            m, s = t.mean(0), t.std(0)
        elif isinstance(e, NetEnsemble):
            m, s = e.predict(x), e.spread(x)
        else:
            m, s = np.asarray(e.predict(x), float), np.full(len(df), 1.0)
        return p + self.mu + self.sd * m, np.maximum(self.sd * s, 1e-9)

    def predict(self, df):
        return np.exp(self.raw(df)[0])

    def _scores(self, df):
        m, s = self.raw(df)
        return np.abs(np.log(df[self.target].to_numpy(float)) - m) / s

    def calibrate(self, df):
        """Split-conformal scores that treat every design as independent."""
        self.scores, self.groups = np.sort(self._scores(df)), None
        return self

    def calibrate_groups(self, df, train, folds=8, seed=0):
        """Scores for designs whose cell counts were not seen: those of `df`, and those of `train` from copies of this model
        fitted without the cell counts they are asked about. The copies have fewer designs, so the widths lean to the safe side."""
        scores, groups = [self._scores(df)], [cell_groups(df)]
        g = cell_groups(train)
        names = np.random.default_rng(seed).permutation(np.unique(g))
        for part in np.array_split(names, min(folds, len(names))) if len(names) > 1 else []:
            out, m = np.isin(g, part), self
            if self.spec.learned:
                theta = self.estimator.kernel_.theta if isinstance(self.estimator, GaussianProcessRegressor) else None
                m = OutputModel(self.model_id, self.target, self.seed).fit(train[~out], theta, self.settings)
            scores.append(m._scores(train[out]))
            groups.append(g[out])
        self.scores, self.groups = np.concatenate(scores), np.concatenate(groups)
        return self

    def half_width(self, level):
        """Conformal multiplier: finite-sample quantile of the calibration scores."""
        if getattr(self, "groups", None) is not None:  # models stored by earlier versions have no groups
            return weighted_quantile(self.scores, self.groups, level)
        k = int(np.ceil((len(self.scores) + 1) * level))
        return np.inf if k > len(self.scores) else self.scores[k - 1]

    def interval(self, df, level=0.9):
        m, s = self.raw(df)
        q = self.half_width(level)
        return np.exp(m), np.exp(m - q * s), np.exp(m + q * s)

    def importance(self, df, seed=0):
        """Permutation importance: increase in RMS log error when one design variable is shuffled.

        Only the learned part sees the shuffle; the physics prior stays fixed.
        """
        if not self.spec.learned:
            return None
        rng, y = np.random.default_rng(seed), np.log(df[self.target].to_numpy(float))
        err = lambda d, pr: np.sqrt(np.mean((pr + self.mu + self.sd * np.asarray(
            self.estimator.predict(self._x(d)), float) - y)**2))
        pr = self._prior(df)
        base = err(df, pr)
        out = {}
        for v in VARIABLES:
            d, vals = df.copy(), []
            for _ in range(5):
                d[v] = rng.permutation(df[v].to_numpy())
                vals.append(err(d, pr) - base)
            out[v] = float(max(np.mean(vals), 0))
        return out


class Domain:
    """Applicability domain: training box plus distance to the nearest training designs."""

    def __init__(self, train, bounds, k=5):
        self.bounds, self.k = bounds, k
        x = self._u(train)
        self.nn = NearestNeighbors(n_neighbors=k).fit(x)
        d = self.nn.kneighbors(x, n_neighbors=k + 1)[0][:, 1:].mean(1)
        self.limit = float(np.quantile(d, 0.95))

    def _u(self, df):
        return np.column_stack([(df[v].to_numpy(float) - lo) / (hi - lo) for v, (lo, hi) in self.bounds.items()])

    def assess(self, df):
        """inside / sparse (in the box, but far from data) / outside, with the reasons."""
        d = self.nn.kneighbors(self._u(df))[0].mean(1) / self.limit
        box = in_box(df, self.bounds)
        status = np.where(~box, "outside", np.where(d > 1, "sparse", "inside"))
        why = []
        for i, (_, r) in enumerate(df[VARIABLES].iterrows()):
            bad = []
            for v, (lo, hi) in self.bounds.items():
                if not lo <= r[v] <= hi:
                    k, u = (1, " cells") if v in INTEGER else (1e3, " mm")
                    name = {"nx": "cells along length", "ny": "cells along width"}.get(v, v.replace("_", " "))
                    bad.append(f"{name} {r[v]*k:.4g}{u} is outside {lo*k:.4g} to {hi*k:.4g}{u}")
            why.append("; ".join(bad) or ("few training designs nearby" if status[i] == "sparse" else ""))
        return status, d, why


def train_model(df, model_id, seed=0, kernels=None):
    """Fit all supported outputs; return (models, report). `kernels`: {output: log kernel parameters} to reuse."""
    ok = df[df.status == "ok"]
    part = {s: ok[ok.split == s] for s in ("train", "val", "calib", "test", "ood")}
    if min(len(part[s]) for s in ("train", "calib", "test")) < 3:
        raise ValueError("the dataset is too small: train, calib and test each need at least 3 designs")
    models, rep, preds = {}, {}, {}
    t0 = time.perf_counter()
    for t in supported_targets(model_id):
        models[t] = OutputModel(model_id, t, seed).fit(part["train"], (kernels or {}).get(t))
    fit_s = time.perf_counter() - t0
    for t, m in models.items():
        m.calibrate_groups(part["calib"], part["train"])
        rep[t] = {s: metrics(part[s][t].to_numpy(float), m.predict(part[s])) for s in part if len(part[s]) > 1}
        cov = {}
        for s in ("test", "ood"):
            if len(part[s]):
                rows = []
                for lv in (0.5, 0.6, 0.7, 0.8, 0.9):
                    _, lo, hi = m.interval(part[s], lv)
                    y = part[s][t].to_numpy(float)
                    rows.append({"level": lv, "coverage": float(((y >= lo) & (y <= hi)).mean()),
                                 "median_width": float(np.median(hi / lo - 1)) if np.isfinite(hi).all() else None})
                cov[s] = rows
        rep[t]["coverage"] = cov
        rep[t]["importance"] = m.importance(part["test"])
        rep[t]["notes"] = m.notes
        if isinstance(m.estimator, GaussianProcessRegressor):
            rep[t]["kernel"] = m.estimator.kernel_.theta.tolist()
        both = pd.concat([part["test"], part["ood"]])
        p, lo, hi = m.interval(both, 0.9)
        fin = lambda a: [float(v) if np.isfinite(v) else None for v in a]
        preds[t] = {"design_id": both.design_id.tolist(), "split": both.split.tolist(),
                    "actual": both[t].tolist(), "predicted": p.tolist(), "lo": fin(lo), "hi": fin(hi)}
    one = part["test"].iloc[:1]
    first = next(iter(models.values()))
    first.predict(one)
    n = 20
    t1 = time.perf_counter()
    for _ in range(n):
        for m in models.values():
            m.predict(one)
    return models, {"model": model_id, "targets": rep, "predictions": preds, "fit_seconds": fit_s,
                    "latency_ms": (time.perf_counter() - t1) / n * 1e3,
                    "size_bytes": len(pickle.dumps(models)), "seed": seed,
                    "sizes": {s: len(p) for s, p in part.items()}}


def learning_curve(df, model_ids, target="deflection", sizes=(15, 30, 60, 120), repeats=3, seed=0,
                   progress=lambda d, t, note="": None):
    """Error against training-set size, on the fixed test and OOD splits."""
    ok = df[df.status == "ok"]
    tr, te, od = (ok[ok.split == s] for s in ("train", "test", "ood"))
    sizes = sorted({min(s, len(tr)) for s in sizes} | {len(tr)})
    rows, n = [], 0
    for m in model_ids:
        for s in sizes:
            e_t, e_o = [], []
            for r in range(repeats if s < len(tr) and SPECS[m].learned else 1):
                sub = tr.sample(s, random_state=seed + r)
                om = OutputModel(m, target, seed + r).fit(sub)
                e_t.append(metrics(te[target].to_numpy(float), om.predict(te))["mape"])
                if len(od):
                    e_o.append(metrics(od[target].to_numpy(float), om.predict(od))["mape"])
            rows.append({"model": m, "n": s, "test_mape": float(np.mean(e_t)), "test_min": float(min(e_t)),
                         "test_max": float(max(e_t)), "ood_mape": float(np.mean(e_o)) if e_o else None})
            n += 1
            progress(n, len(model_ids) * len(sizes), f"{SPECS[m].name}, {s} designs")
    return rows


def predict_designs(models, domain, df, level=0.9):
    status, dist, why = domain.assess(df)
    out = []
    pr = {t: m.interval(df, level) for t, m in models.items()}
    for i in range(len(df)):
        fin = lambda v: float(v) if np.isfinite(v) else None
        out.append({"domain": status[i], "distance": float(dist[i]), "reason": why[i],
                    "interval_valid": bool(status[i] == "inside"),
                    "outputs": {t: {"value": float(p[i]), "lo": fin(lo[i]), "hi": fin(hi[i])}
                                for t, (p, lo, hi) in pr.items()}})
    return out
