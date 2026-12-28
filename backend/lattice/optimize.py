"""Constrained multi-objective design: NSGA-II search, then frame re-analysis of every candidate.

NSGA-II follows Deb et al. (2002): constrained domination, fast non-dominated sorting, crowding
distance, simulated binary crossover and polynomial mutation. Integers are rounded on evaluation.

A surrogate may not choose where it knows little. The ranges of the training data bound the search, and with `stay_inside` a design
whose neighbours are farther away than usual counts as a violation. Every reported candidate carries its distance, the interval
that was predicted for it, and whether the frame result fell inside.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

from .core.geometry import GeometryError, PanelGeometry
from .core.materials import Material
from .core.panel import OUTPUTS, LoadCase, analyze
from .data import INTEGER, TARGETS, VARIABLES, plate_prior

OBJECTIVES = {"mass": +1, "deflection": +1, "compliance": +1, "frequency": -1, "buckling_load": -1}


# ---------------------------------------------------------------- generic algorithm

def dominates_matrix(F, cv):
    """D[i, j]: i constrained-dominates j. cv is the total constraint violation (0 = feasible)."""
    better = (F[:, None] <= F[None]).all(2) & (F[:, None] < F[None]).any(2)
    fi, fj = cv[:, None] <= 0, cv[None] <= 0
    return np.where(fi & fj, better, np.where(fi != fj, fi, cv[:, None] < cv[None]))


def nondominated_sort(F, cv=None):
    cv = np.zeros(len(F)) if cv is None else np.asarray(cv, float)
    D = dominates_matrix(np.asarray(F, float), cv)
    count, rank, left, r = D.sum(0), np.full(len(F), -1), np.ones(len(F), bool), 0
    while left.any():
        front = left & (count == 0)
        rank[front] = r
        left &= ~front
        count = count - D[front].sum(0)
        r += 1
    return rank


def crowding(F):
    n, d = len(F), np.zeros(len(F))
    if n <= 2:
        return np.full(n, np.inf)
    for j in range(F.shape[1]):
        o = np.argsort(F[:, j], kind="stable")
        span = F[o[-1], j] - F[o[0], j]
        d[o[0]] = d[o[-1]] = np.inf
        if span > 0:
            d[o[1:-1]] += (F[o[2:], j] - F[o[:-2], j]) / span
    return d


def nsga2(evaluate, lo, hi, pop=60, generations=60, seed=0, eta_c=15, eta_m=20, on_generation=None):
    """evaluate(X) -> (F, cv). Minimizes F. Returns the final population (X, F, cv)."""
    rng, lo, hi = np.random.default_rng(seed), np.asarray(lo, float), np.asarray(hi, float)
    d, pop = len(lo), pop + pop % 2
    from scipy.stats import qmc
    X = lo + qmc.LatinHypercube(d, rng=rng).random(pop) * (hi - lo)
    F, cv = evaluate(X)

    def rank_crowd(F, cv):
        rk, cd = nondominated_sort(F, cv), np.zeros(len(F))
        for r in np.unique(rk):
            cd[rk == r] = crowding(F[rk == r])
        return rk, cd

    rk, cd = rank_crowd(F, cv)
    for g in range(generations):
        a, b = rng.integers(pop, size=(2, pop))
        win = np.where((rk[a] < rk[b]) | ((rk[a] == rk[b]) & (cd[a] > cd[b])), a, b)
        P1, P2 = X[win[::2]], X[win[1::2]]
        u = rng.random(P1.shape)
        beta = np.where(u <= 0.5, (2*u)**(1/(eta_c+1)), (1/(2*(1-u)))**(1/(eta_c+1)))
        beta = np.where(rng.random(P1.shape) < 0.5, beta, 1.0)
        beta[rng.random(len(P1)) > 0.9] = 1.0
        C = np.vstack([(1+beta)*P1 + (1-beta)*P2, (1-beta)*P1 + (1+beta)*P2]) / 2
        u = rng.random(C.shape)
        delta = np.where(u < 0.5, (2*u)**(1/(eta_m+1)) - 1, 1 - (2*(1-u))**(1/(eta_m+1)))
        C = np.clip(C + (rng.random(C.shape) < 1/d) * delta * (hi - lo), lo, hi)
        Fc, cc = evaluate(C)
        X, F, cv = np.vstack([X, C]), np.vstack([F, Fc]), np.concatenate([cv, cc])
        rk, cd = rank_crowd(F, cv)
        keep = np.lexsort((-cd, rk))[:pop]
        X, F, cv = X[keep], F[keep], cv[keep]
        rk, cd = rank_crowd(F, cv)
        if on_generation:
            on_generation(g + 1, X, F, cv)
    return X, F, cv


def hypervolume2(F, ref):
    """Dominated area for two minimized objectives."""
    F = np.asarray(F, float).reshape(-1, 2)
    F = F[(F < ref).all(1)]
    if not len(F):
        return 0.0
    F = F[np.argsort(F[:, 0])]
    area, y = 0.0, ref[1]
    for a, b in F:
        if b < y:
            area += (ref[0] - a) * (y - b)
            y = b
    return float(area)


# ---------------------------------------------------------------- panel problem

@dataclass(frozen=True)
class OptimizeConfig:
    objectives: tuple = ("mass", "deflection")
    # Panel size is a requirement, not a free variable: otherwise the search just shrinks the panel.
    length: float = 0.7
    width: float = 0.6
    # limit values in SI; None disables a constraint
    max_strength_index: float | None = 0.5
    max_deflection: float | None = 0.004
    min_frequency: float | None = 40.0
    min_buckling_load: float | None = 10000.0
    population: int = 60
    generations: int = 60
    seed: int = 1
    conservative: bool = True  # use the unfavourable 90% interval edge in constraints
    evaluator: str = "surrogate"  # or "frame"
    verify: int = 24
    baseline_samples: int = 60
    bounds: dict = field(default_factory=dict)
    targets: dict = field(default_factory=dict)  # {output: wanted value}; that objective becomes the relative distance to it
    stay_inside: bool = True  # keep to regions with training designs nearby

    def __post_init__(self):
        for k, v in self.targets.items():
            if k not in self.objectives or not (np.isfinite(v) and v > 0):
                raise ValueError("a target needs a positive value and must be one of the two objectives")
        if len(self.objectives) != 2 or len(set(self.objectives)) != 2 or set(self.objectives) - set(OBJECTIVES):
            raise ValueError(f"choose two different objectives from {sorted(OBJECTIVES)}")
        if self.evaluator not in ("surrogate", "frame"):
            raise ValueError("evaluator must be surrogate or frame")
        if not (8 <= self.population <= 400 and 1 <= self.generations <= 500 and 1 <= self.verify <= 200):
            raise ValueError("population 8-400, generations 1-500, verify 1-200")
        if not 0 <= self.baseline_samples <= 1000:
            raise ValueError("baseline_samples 0-1000")
        for _, _, v, _ in constraint_table(self):
            if not (np.isfinite(v) and v > 0):
                raise ValueError("constraint limits must be positive")


def constraint_table(cfg):
    """(output, sense, limit, source)"""
    rows = [("strength_index", "max", cfg.max_strength_index, "user limit; 1 = predicted yield or first-ply failure"),
            ("deflection", "max", cfg.max_deflection, "user serviceability limit"),
            ("frequency", "min", cfg.min_frequency, "user vibration requirement"),
            ("buckling_load", "min", cfg.min_buckling_load, "user in-plane load requirement")]
    return [r for r in rows if r[2] is not None]


def violations(cfg, out):
    """Relative violation per constraint; 0 when satisfied. Works on scalars and arrays."""
    return {k: np.maximum(0, out[k] / v - 1 if s == "max" else 1 - out[k] / v)
            for k, s, v, _ in constraint_table(cfg)}


def goals(cfg, out):
    """The two objectives as numbers to minimize: distance to a target, or the output with its sign."""
    return [np.abs(out[o] / cfg.targets[o] - 1) if o in cfg.targets else out[o] * OBJECTIVES[o] for o in cfg.objectives]


def _frame_output(topology, material, pressure, row):
    g = PanelGeometry(topology, **{k: (int(row[k]) if k in INTEGER else float(row[k])) for k in VARIABLES})
    return analyze(g, material, LoadCase(pressure))["outputs"]


def run(cfg: OptimizeConfig, topology, material_dict, pressure, bounds, models=None, prior_net=None,
        progress=lambda d, t, note="": None, cancelled=lambda: False, domain=None) -> dict:
    """`models`: {output: OutputModel}, required when cfg.evaluator is "surrogate". `domain`: ml.Domain of their training designs."""
    from .data import Cancelled
    from .ml import add_pinn_prior
    material = Material.from_dict(material_dict)
    bounds = {k: tuple(cfg.bounds.get(k, bounds[k])) for k in VARIABLES}
    for k in ("length", "width"):
        v = getattr(cfg, k)
        if not bounds[k][0] <= v <= bounds[k][1]:
            raise ValueError(f"{k} = {v} m lies outside the validated range {bounds[k]}")
        bounds[k] = (v, v)
    if cfg.evaluator == "surrogate":
        needed = set(cfg.objectives) | {k for k, *_ in constraint_table(cfg)}
        if not models or needed - set(models):
            raise ValueError(f"the surrogate must provide {sorted(needed - set(models or {}))}")
    lo = [bounds[k][0] - (0.499 if k in INTEGER else 0) for k in VARIABLES]
    hi = [bounds[k][1] + (0.499 if k in INTEGER else 0) for k in VARIABLES]
    sign = np.array([1 if o in cfg.targets else OBJECTIVES[o] for o in cfg.objectives])
    evals = {"surrogate": 0, "frame": 0}

    def table(X):
        df = pd.DataFrame(X, columns=VARIABLES)
        for k in INTEGER:
            df[k] = np.rint(df[k]).astype(int)
        return df

    def predict(df):
        if prior_net is not None:
            df = add_pinn_prior(df, prior_net, pressure)
        return {t: m.interval(df, 0.9) for t, m in models.items()}

    def evaluate(X):
        if cancelled():
            raise Cancelled
        df = table(X)
        F, cv = np.full((len(df), 2), 1e6), np.full(len(df), 1e3)
        ok, extra = [], []
        for i, r in enumerate(df.to_dict("records")):
            try:
                g = PanelGeometry(topology, **r)
                extra.append(plate_prior(g, material, pressure))
                ok.append(i)
            except GeometryError:
                pass
        if not ok:
            return F, cv
        good = pd.concat([df.iloc[ok].reset_index(drop=True), pd.DataFrame(extra)], axis=1)
        if cfg.evaluator == "surrogate":
            pr = predict(good)
            mid = {t: v[0] for t, v in pr.items()}
            con = {k: (pr[k][2] if s == "max" else pr[k][1]) if cfg.conservative else mid[k]
                   for k, s, *_ in constraint_table(cfg)}
            evals["surrogate"] += len(good)
        else:
            res = pd.DataFrame([_frame_output(topology, material, pressure, r)
                                for r in good[VARIABLES].to_dict("records")])
            mid = con = {t: res[t].to_numpy() for t in TARGETS}
            evals["frame"] += len(good)
        F[ok] = np.column_stack(goals(cfg, mid))
        v = violations(cfg, con)
        cv[ok] = np.nan_to_num(np.sum(list(v.values()), 0), posinf=1e3) if v else 0.0
        if domain is not None and cfg.stay_inside:
            cv[ok] += np.maximum(0, domain.assess(good)[1] - 1)
        return F, cv

    steps = cfg.generations + cfg.verify + cfg.baseline_samples
    history, t0 = [], time.perf_counter()

    def on_gen(g, X, F, cv):
        feas = cv <= 0
        history.append({"generation": g, "feasible": int(feas.sum()),
                        "front": (F[feas] * sign)[nondominated_sort(F[feas]) == 0].tolist() if feas.any() else []})
        progress(g, steps, f"generation {g}: {int(feas.sum())} feasible")

    X, F, cv = nsga2(evaluate, lo, hi, cfg.population, cfg.generations, cfg.seed, on_generation=on_gen)
    search_s = time.perf_counter() - t0
    feas = np.where(cv <= 0)[0]
    front = feas[nondominated_sort(F[feas]) == 0] if len(feas) else feas
    df = table(X[front]).assign(order=F[front, 0]).drop_duplicates(VARIABLES).sort_values("order").reset_index(drop=True)
    if len(df) > cfg.verify:  # even spread along the front
        df = df.iloc[np.unique(np.linspace(0, len(df) - 1, cfg.verify).round().astype(int))].reset_index(drop=True)
    guess = where = None
    if len(df) and cfg.evaluator == "surrogate":
        guess = predict(pd.concat([df, pd.DataFrame([plate_prior(PanelGeometry(topology, **r), material, pressure) for r in df[VARIABLES].to_dict("records")])], axis=1))
    if len(df) and domain is not None:
        where = domain.assess(df)
    cands, t1 = [], time.perf_counter()
    for i, r in enumerate(df.to_dict("records")):
        if cancelled():
            raise Cancelled
        out = _frame_output(topology, material, pressure, r)
        evals["frame"] += 1
        v = {k: float(x) for k, x in violations(cfg, out).items()}
        cands.append({"id": f"C{i:02d}", "design": {k: r[k] for k in VARIABLES}, "outputs": out,
                      "search_values": {o: float(guess[o][0][i]) if guess else out[o] for o in cfg.objectives},
                      "predicted": {t: {"value": float(p[i]), "lo": float(a[i]), "hi": float(b[i]), "held": bool(a[i] <= out[t] <= b[i])} for t, (p, a, b) in guess.items()} if guess else None,
                      "domain": where and {"status": str(where[0][i]), "distance": float(where[1][i]), "reason": where[2][i]},
                      "violations": v, "feasible": not any(x > 0 for x in v.values()), "pareto": False})
        progress(cfg.generations + i + 1, steps, f"frame check {i + 1} of {len(df)}")
    obj = lambda c: [float(v) for v in goals(cfg, c["outputs"])]
    ok = [c for c in cands if c["feasible"]]
    if ok:
        for c, rk in zip(ok, nondominated_sort(np.array([obj(c) for c in ok]))):
            c["pareto"] = bool(rk == 0)
    verify_s = time.perf_counter() - t1
    base = []
    if cfg.baseline_samples:  # what plain sampling finds: Latin hypercube designs solved by the frame model
        from scipy.stats import qmc
        u = qmc.LatinHypercube(len(VARIABLES), rng=np.random.default_rng(cfg.seed + 99)).random(cfg.baseline_samples)
        for i, r in enumerate(table(np.array(lo) + u * (np.array(hi) - np.array(lo))).to_dict("records")):
            if cancelled():
                raise Cancelled
            try:
                out = _frame_output(topology, material, pressure, r)
            except GeometryError:
                continue
            if not any(v > 0 for v in violations(cfg, out).values()):
                base.append({"design": r, "outputs": out})
            progress(cfg.generations + cfg.verify + i + 1, steps, f"baseline design {i + 1}")
        if base:
            keep = nondominated_sort(np.array([obj(c) for c in base])) == 0
            base = [b for b, k in zip(base, keep) if k]
    result = {"config": asdict(cfg), "topology": topology, "material": material_dict, "pressure": pressure,
              "bounds": bounds, "history": history, "candidates": cands, "evaluations": evals,
              "constraints": [{"output": k, "sense": s, "limit": v, "unit": OUTPUTS[k][0], "source": src,
                               "definition": OUTPUTS[k][1]} for k, s, v, src in constraint_table(cfg)],
              "search_seconds": search_s, "verify_seconds": verify_s,
              "rejected_by_frame": len(cands) - len(ok), "baseline_front": base,
              "guard": {"checked": domain is not None, "enforced": domain is not None and cfg.stay_inside,
                        "sparse": sum(1 for c in cands if c["domain"] and c["domain"]["status"] != "inside"),
                        "intervals_held": None if guess is None else [sum(p["held"] for c in cands for p in c["predicted"].values()), sum(len(c["predicted"]) for c in cands)]},
              "statement": "Candidates are the best found by a heuristic search of the stated bounds. "
                           "Global optimality is not established."}
    P = np.array([obj(c) for c in ok if c["pareto"]] or np.zeros((0, 2)))
    B = np.array([obj(b) for b in base] or np.zeros((0, 2)))
    if len(P) and len(B):
        both = np.vstack([P, B])
        ref = both.max(0) + 0.05 * np.ptp(both, 0) + 1e-12
        result["hypervolume"] = {"optimized": hypervolume2(P, ref), "baseline": hypervolume2(B, ref),
                                 "reference_point": (ref * sign).tolist()}
    return result



def robustness(design, topology, material_dict, pressure, cfg, samples=60, seed=0, stiffness_cv=0.05,
               load_cv=0.10, tolerance=1e-4, progress=lambda d, t, note="": None, cancelled=lambda: False):
    """Frame-model Monte Carlo over assumed scatter in stiffness, pressure and section size."""
    from .data import Cancelled
    rng, m0 = np.random.default_rng(seed), Material.from_dict(material_dict)
    rows = []
    for i in range(samples):
        if cancelled():
            raise Cancelled
        d = dict(design)
        kE, kq = max(0.5, rng.normal(1, stiffness_cv)), max(0.1, rng.normal(1, load_cv))
        db, dh = rng.normal(0, tolerance, 2)
        d["strut_width"] += db
        d["depth"] += dh
        out = _frame_output(topology, m0.scaled(kE), pressure * kq, d)
        rows.append({"stiffness": kE, "load": kq, "d_width": db, "d_depth": dh, **out,
                     "feasible": not any(v > 0 for v in violations(cfg, out).values())})
        progress(i + 1, samples)
    df = pd.DataFrame(rows)
    ins, outs = ["stiffness", "load", "d_width", "d_depth"], [t for t in TARGETS if t != "mass"]
    p = float(df.feasible.mean())
    z = 1.96  # Wilson interval for the feasibility fraction
    c = (p + z*z/(2*samples)) / (1 + z*z/samples)
    w = z * np.sqrt(p*(1-p)/samples + z*z/(4*samples**2)) / (1 + z*z/samples)
    return {"samples": samples, "seed": seed, "feasible_fraction": p, "feasible_ci95": [float(max(c-w, 0)), float(min(c+w, 1))],
            "assumptions": {"stiffness_cv": stiffness_cv, "load_cv": load_cv, "tolerance_m": tolerance,
                            "note": "illustrative normal scatter, not measured data"},
            "quantiles": {t: df[t].quantile([.05, .5, .95]).tolist() for t in outs},
            "sensitivity": {t: {i: float(v) for i, v in df[ins].corrwith(df[t], method="spearman").items()}
                            for t in outs}}
