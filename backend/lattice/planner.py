"""What to do next: which simulation teaches a surrogate most, and which test teaches most about the physics.

Both planners only rank and explain. Nothing is solved, ordered or tested until a person approves it.

Simulations. A Gaussian process knows its variance at a design before the design is solved, because the variance depends on
the inputs only. The gain of a candidate is the drop of the mean variance over the whole design range (active learning after
Cohn). Designs are added one after the other, each knowing the ones before, so a batch does not ask the same question twice.

Tests. Three unknowns decide the stiffness of a printed lattice in LATTICE's frame model: the modulus E, the error of the
strut size, and the stiffness of the joints relative to the struts. A test measures one combination of them. With small
errors, log(stiffness) = prediction + S x (unknowns), where S is the sensitivity of the model, and everything is normal
(Bayesian linear design; Chaloner and Verdinelli, Statistical Science 10, 1995). The value of a test is the information it
gives about the chosen unknown: half the logarithm of variance before over variance after.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace

import numpy as np
import pandas as pd

from .core.coupons import LatticeBeam, SolidBar, specimen
from .core.geometry import GeometryError, PanelGeometry
from .data import DatasetConfig, VARIABLES, plate_prior, sample_designs

# ------------------------------------------------------------------ simulations

STRATEGIES = {"information": "Largest drop of the mean variance over the design range",
              "uncertainty": "Largest variance at the design itself",
              "coverage": "Farthest from every solved design",
              "random": "No strategy; the yardstick for the others"}


def _posterior(kernel, train, x):
    """Covariance at `x` given designs at `train`, and the noise variance, both without knowing any result."""
    noise = float(kernel(train[:1])[0, 0] - kernel(train[:1], train[:1])[0, 0])
    K = kernel(train, train) + (noise + 1e-10) * np.eye(len(train))
    A = kernel(train, x)
    return kernel(x, x) - A.T @ np.linalg.solve(K, A), max(noise, 1e-10)


def rank_designs(models, train, pool, count, strategy="information", seed=0, feasible=None):
    """Greedy choice of `count` rows of `pool`. `models`: fitted Gaussian process `OutputModel`s, one per output.

    Returns [{row, gain, ...}], with `gain` the share of the remaining mean variance that the design removes."""
    if strategy not in STRATEGIES:
        raise ValueError(f"strategy must be one of {list(STRATEGIES)}")
    count = min(count, len(pool))
    ok = np.ones(len(pool), bool) if feasible is None else np.array(feasible, bool)
    rng, picks = np.random.default_rng(seed), []
    states = []
    for m in models:
        P, noise = _posterior(m.estimator.kernel_, m._x(train), m._x(pool))
        states.append([P, noise, np.trace(P)])
    U = models[0]._x(pd.concat([train, pool]))
    near = np.linalg.norm(U[len(train):, None] - U[None, :len(train)], axis=2).min(1)
    X = U[len(train):]
    for _ in range(count):
        gain = np.mean([(P**2).sum(0) / (np.diag(P) + n) / t0 for P, n, t0 in states], 0)
        own = np.mean([np.diag(P) / np.diag(P).max() for P, *_ in states], 0)
        value = {"information": gain, "uncertainty": own, "coverage": near, "random": rng.random(len(pool))}[strategy]
        value = np.where(ok, value, -np.inf)
        i = int(np.argmax(value))
        if not np.isfinite(value[i]):
            break
        picks.append({"row": i, "gain": float(gain[i]), "own_variance": float(own[i]), "distance": float(near[i]),
                      "sd": [float(m.sd * np.sqrt(max(P[i, i], 0))) for m, (P, *_) in zip(models, states)]})
        ok[i] = False
        near = np.minimum(near, np.linalg.norm(X - X[i], axis=1))
        for s in states:
            P, n, _ = s
            s[0] = P - np.outer(P[:, i], P[i]) / (P[i, i] + n)
        picks[-1]["left"] = float(np.mean([np.trace(P) / t0 for P, _, t0 in states]))  # share of the first mean variance still there
    return picks


def candidate_pool(config: dict, size=400, seed=11):
    """Buildable designs inside the declared ranges, with plate theory filled in and nothing solved."""
    from .core.materials import Material
    cfg = DatasetConfig(**{**config, "samples": size, "ood_samples": 0, "seed": seed})
    df, m, rows = sample_designs(cfg), Material.from_dict(config["material"]), []
    for r in df[df.status == "pending"][VARIABLES].to_dict("records"):
        r = {k: int(v) if k in ("nx", "ny") else float(v) for k, v in r.items()}
        try:
            rows.append({**r, **plate_prior(PanelGeometry(config["topology"], **r), m, config["pressure"])})
        except GeometryError:
            continue
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ physical tests

UNKNOWNS = {"modulus": "Modulus of the printed material", "strut_size": "Error of the printed strut size",
            "joint_stiffness": "Stiffness of the joints relative to the struts"}


@dataclass(frozen=True)
class Beliefs:
    """Standard deviations before the test. Only the first can come from measurements so far; the others are assumptions."""
    modulus: float = 0.05  # relative
    strut_size: float = 5e-5  # m
    joint_stiffness: float = 1.0  # natural logarithm: a factor of 2.7 either way
    scatter: float = 0.05  # relative scatter between equal specimens
    model: float = 0.03  # relative error of the model that no number of specimens removes

    def __post_init__(self):
        for k, v in asdict(self).items():
            if not (np.isfinite(v) and 0 < v <= 10):
                raise ValueError(f"{k.replace('_', ' ')} must be a positive standard deviation")

    def covariance(self):
        return np.diag([self.modulus, self.strut_size, self.joint_stiffness])**2


def sensitivity(m, nu=0.35):
    """Change of log(stiffness) with (log E, strut size in m, log joint stiffness)."""
    if isinstance(m, SolidBar):
        return np.array([1.0, 0.0, 0.0])
    if not isinstance(m, LatticeBeam):
        raise ValueError("tests can be planned for solid bars and strut-lattice beams")
    s = m.sensitivities(nu)
    return np.array([1.0, s["strut_size"], s["joint_stiffness"]])


def update(cov, S, noise_sd, mean=None, value=None):
    """Normal update with one observation S x unknowns + noise. The covariance does not depend on the value."""
    k = cov @ S / (S @ cov @ S + noise_sd**2)
    new = cov - np.outer(k, S @ cov)
    return (new + new.T) / 2, None if mean is None else mean + k * (value - S @ mean)


def standard_candidates(bar: SolidBar, beams, replicates=5, gauge_sd=2e-5):
    """Tests to choose from: the bar, each beam, and measuring printed struts under a microscope."""
    out = [{"id": "bar", "name": "Solid bar in bending", "model": bar, "replicates": replicates},
           {"id": "gauge", "name": "Measure the printed struts", "model": None, "replicates": 1, "gauge_sd": gauge_sd}]
    for i, b in enumerate(beams):
        d = b.dimensions()
        out.append({"id": f"beam{i}", "name": f"{'BCC' if b.topology == 'bcc' else 'Cubic'} beam, {b.pitch * 1e3:.3g} mm cells, {b.strut * 1e3:.3g} mm struts, "
                    f"span {b.span * 1e3:.3g} mm", "model": b, "replicates": replicates, "size": d})
    return out


def beam_family(base: LatticeBeam, limits=None):
    """Variants of a tested beam: both cores, three strut sizes, two cell sizes, short and long span. `limits` (SI) removes what
    cannot be made or tested: `min_strut`, `max_length`, `max_depth`."""
    lim = {"min_strut": 8e-4, "max_length": 0.2, "max_depth": 0.05, **{k: v for k, v in (limits or {}).items() if v}}
    out, dropped = [], []
    for topology in ("cubic", "bcc"):
        for strut in (base.strut * 0.75, base.strut, base.strut * 1.5):
            for pitch in (base.pitch, base.pitch * 1.5):
                for span in (base.span, base.span * 1.5):
                    n = int(np.ceil(1.15 * span / pitch))
                    text = f"{topology}, {strut * 1e3:.2f} mm struts, {pitch * 1e3:.1f} mm cells, span {span * 1e3:.0f} mm"
                    try:
                        b = replace(base, topology=topology, strut=strut, pitch=pitch, span=span, cells_length=n)
                    except ValueError as e:
                        dropped.append({"test": text, "reason": str(e)})
                        continue
                    d = b.dimensions()
                    why = ("struts thinner than the printing limit" if strut < lim["min_strut"] - 1e-12 else
                           "longer than the largest specimen" if d["length"] > lim["max_length"] else
                           "deeper than the largest specimen" if d["depth"] > lim["max_depth"] else "")
                    dropped.append({"test": text, "reason": why}) if why else out.append(b)
    return out, dropped


def evidence(cov, observations, beliefs: Beliefs, nu=0.35):
    """What tests already made say about the three unknowns: (mean, covariance). An observation is
    {geometry, measured, predicted, replicates, scatter}, with `predicted` from the nominal geometry and modulus."""
    mean = np.zeros(3)
    for o in observations:
        m = specimen(o["kind"], o["geometry"])
        sd = np.hypot((o.get("scatter") or beliefs.scatter) / np.sqrt(o["replicates"]), beliefs.model)
        cov, mean = update(cov, sensitivity(m, nu), sd, mean, np.log(o["measured"] / o["predicted"]))
    return mean, cov


def caution(m):
    """Why the frame model may not deserve trust for this specimen."""
    if isinstance(m, LatticeBeam) and m.pitch / m.strut < 5:
        return f"Stocky struts: the cell is {m.pitch / m.strut:.1f} strut widths, and the frame model is meant for 5 or more. The gain is optimistic."
    return ""


def _sentence(name, before, after, S):
    if name == "gauge":
        return "It measures the strut size directly, without the modulus or the joints taking part."
    parts = [f"{UNKNOWNS[u][0].lower()}{UNKNOWNS[u][1:]} from {_unit(u, before[u])} to {_unit(u, after[u])}" for u in UNKNOWNS if after[u] < 0.97 * before[u]]
    lead = "It narrows " + ", ".join(parts) if parts else "It hardly narrows any unknown on its own"
    ratio = "" if S is None or abs(S[1]) < 1e-9 else f". Its stiffness changes by {5e-3 * S[1]:.1f}% for 0.05 mm of strut size and by {100 * (np.exp(0.0953 * S[2]) - 1):.1f}% for 10% stiffer joints"
    return lead + ratio + "."


def _unit(u, v):
    return f"±{100 * v:.1f}%" if u == "modulus" else f"±{v * 1e3:.3f} mm" if u == "strut_size" else f"a factor of {np.exp(v):.2f}"


def plan_tests(candidates, beliefs: Beliefs, goal="joint_stiffness", count=3, observations=(), costs=None, nu=0.35,
               progress=lambda d, t, note="": None, cancelled=lambda: False) -> dict:
    """Rank tests for one unknown, or for `all` three together. `costs`: {candidate id: cost}, only used when supplied."""
    from .data import Cancelled
    if goal not in (*UNKNOWNS, "all"):
        raise ValueError(f"goal must be one of {[*UNKNOWNS, 'all']}")
    if costs and any(not np.isfinite(v) or v <= 0 for v in costs.values()):
        raise ValueError("costs must be positive")
    S = {}
    for i, c in enumerate(candidates):
        if cancelled():
            raise Cancelled
        S[c["id"]] = np.array([0.0, 1.0, 0.0]) if c["model"] is None else sensitivity(c["model"], nu)
        progress(i + 1, len(candidates), c["name"])
    noise = {c["id"]: c["gauge_sd"] if c["model"] is None else float(np.hypot(beliefs.scatter / np.sqrt(c["replicates"]), beliefs.model)) for c in candidates}
    prior = beliefs.covariance()
    mean, cov = evidence(prior, observations, beliefs, nu)
    info = lambda a, b: 0.5 * np.log(np.linalg.det(a / np.outer(d, d)) / np.linalg.det(b / np.outer(d, d))) if goal == "all" else \
        0.5 * np.log(a[k, k] / b[k, k])
    d, k = np.sqrt(np.diag(prior)), None if goal == "all" else list(UNKNOWNS).index(goal)
    sd = lambda c: dict(zip(UNKNOWNS, np.sqrt(np.diag(c)).tolist()))
    corr = lambda c: float(c[1, 2] / np.sqrt(c[1, 1] * c[2, 2]))
    start, ranking = cov, []
    for c in candidates:
        new = update(start, S[c["id"]], noise[c["id"]])[0]
        g = float(info(start, new))
        ranking.append({"id": c["id"], "name": c["name"], "gain": g, "after": sd(new), "correlation": corr(new), "noise": noise[c["id"]],
                        "sensitivity": S[c["id"]].tolist(), "cost": (costs or {}).get(c["id"]), "replicates": c["replicates"], "size": c.get("size"),
                        "geometry": None if c["model"] is None else asdict(c["model"]),
                        "why": _sentence(c["id"], sd(start), sd(new), S[c["id"]]), "caution": caution(c["model"])})
    worth = lambda r, g: g / r["cost"] if costs and r["cost"] else g
    ranking.sort(key=lambda r: -worth(r, r["gain"]))
    steps, now, left = [], start, list(ranking)
    for _ in range(min(count, len(candidates))):  # a sequence: each test knows the ones before it
        val = [worth(r, float(info(now, update(now, S[r["id"]], noise[r["id"]])[0]))) for r in left]
        r = left.pop(int(np.argmax(val)))
        new = update(now, S[r["id"]], noise[r["id"]])[0]
        steps.append({"id": r["id"], "name": r["name"], "gain": float(info(now, new)), "before": sd(now), "after": sd(new),
                      "correlation": corr(new), "why": _sentence(r["id"], sd(now), sd(new), S[r["id"]]), "caution": r["caution"]})
        now = new
    return {"goal": goal, "unknowns": UNKNOWNS, "prior": sd(prior), "now": sd(start), "estimate": dict(zip(UNKNOWNS, mean.tolist())),
            "correlation_now": corr(start), "ranking": ranking, "sequence": steps, "observations": len(observations),
            "assumptions": [
                f"Strut size uncertain by ±{beliefs.strut_size * 1e3:.3f} mm and joint stiffness by a factor of {np.exp(beliefs.joint_stiffness):.2f} either way. Both are assumptions, not measurements.",
                f"Equal specimens scatter by {100 * beliefs.scatter:.1f}%, and the frame model itself is off by {100 * beliefs.model:.1f}%, whatever the number of specimens.",
                "The effect of each unknown is taken as proportional near the nominal design.",
                "The strut-size error and the joint stiffness are the same in every specimen. Another printer or setting breaks this.",
                "Sizes and printing limits are checked. Strength, availability and time are not."],
            "statement": "A ranking of information, not a test order. A person decides."}
