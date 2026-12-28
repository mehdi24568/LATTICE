"""How well do simple and learned models predict the measured stiffness of printed cellular specimens of an unseen density?

Data: Leon, Universidad Industrial de Santander, Mendeley Data nvzrft8c7d version 1, CC BY 4.0. Not part of this repository.
Download it from https://data.mendeley.com/datasets/nvzrft8c7d/1 and pass the folder with the three workbooks:

    python scripts/benchmark_density.py <folder>

The published moduli are used as given. A group is one test series, pattern and density with 2 to 5 replicates. Each group
is left out in turn, with all its replicates, so no model ever sees another specimen of the design it is asked about.
"""
import hashlib
import json
import re
import sys
import warnings
from pathlib import Path

import numpy as np
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import RBF, ConstantKernel, WhiteKernel
from sklearn.linear_model import Ridge

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from lattice.experiments import read_sheets  # noqa: E402

FILES = {"compression": ("Compressivedata.xlsx", 3), "tension A": ("TensiondataA.xlsx", 4), "tension B": ("TensiondataB.xlsx", 4)}
PATTERN = {"g": "grid", "t": "triangle", "h": "hexagon", "r": "rectangle"}


def load(folder):
    """(test series, pattern, density in %, modulus in MPa, specimen). Solids and names without a density are left out."""
    rows, sums = [], {}
    for test, (name, _) in FILES.items():
        path = Path(folder) / name
        sums[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        table = read_sheets(path)[0]["Resumen"]
        head = next(i for i, r in enumerate(table) if any(str(c).strip().lower().startswith(("modulo young", "young mod")) for c in r))
        col = next(j for j, c in enumerate(table[head]) if str(c).strip().lower().startswith(("modulo young", "young mod")))
        for r in table[head + 1:]:
            label = next((str(c).strip() for c in r[:col] if isinstance(c, str) and c.strip()), "")
            if label.lower().startswith("avg"):
                break
            m = re.fullmatch(r"(?:([A-Za-z]+)(\d\d)Q?[A-Ea-e]|(\d\d)\s?([A-Za-z]+?)[A-C](?:\(.*\))?)", label)
            if m and isinstance(r[col], (int, float)) and r[col] > 0:
                word, rho = (m[1], m[2]) if m[1] else (m[4], m[3])
                rows.append((test, PATTERN[word[0].lower()], int(rho), float(r[col]), label))
    return rows, sums


def features(rows, keys):
    one = np.array([[float((t, p) == k) for k in keys] for t, p, *_ in rows])
    return one, np.log(np.array([r[2] for r in rows]) / 100)[:, None]


def series_mean(A, r, y, B, q):
    c = np.linalg.lstsq(A, y, rcond=None)[0]
    return B @ c


def power_law(A, r, y, B, q):
    """log E = constant of the pattern in its test series + one density exponent shared by all."""
    c = np.linalg.lstsq(np.c_[A, r], y, rcond=None)[0]
    return np.c_[B, q] @ c


def power_law_each(A, r, y, B, q):
    """A separate constant and exponent for every pattern in every test series."""
    c = np.linalg.lstsq(np.c_[A, A * r], y, rcond=None)[0]
    return np.c_[B, B * q] @ c


def _gp(X, y, Z):
    k = ConstantKernel(1.0, (1e-3, 1e3)) * RBF(np.ones(X.shape[1]), (0.05, 50)) + WhiteKernel(0.01, (1e-5, 1))
    m = GaussianProcessRegressor(k, normalize_y=True, n_restarts_optimizer=2, random_state=0).fit(X, y)
    return m.predict(Z)


def gp(A, r, y, B, q):
    return _gp(np.c_[A, r], y, np.c_[B, q])


def hybrid(A, r, y, B, q):
    """Power law first, Gaussian process on what it leaves."""
    base = power_law(A, r, y, A, r)
    return power_law(A, r, y, B, q) + _gp(np.c_[A, r], y - base, np.c_[B, q])


def ridge(A, r, y, B, q):
    return Ridge(1.0).fit(np.c_[A, r, A * r], y).predict(np.c_[B, q, B * q])


def forest(A, r, y, B, q):
    return RandomForestRegressor(300, random_state=0, n_jobs=2).fit(np.c_[A, r], y).predict(np.c_[B, q])


def boosting(A, r, y, B, q):
    return GradientBoostingRegressor(random_state=0).fit(np.c_[A, r], y).predict(np.c_[B, q])


MODELS = {"Mean of the same pattern": series_mean, "Power law, one shared exponent": power_law, "Power law, own exponent per pattern": power_law_each,
          "Ridge": ridge, "Gaussian process": gp, "Power law + Gaussian process": hybrid, "Random forest": forest, "Gradient boosting": boosting}


def main(folder):
    warnings.filterwarnings("ignore")
    rows, sums = load(folder)
    keys = sorted({r[:2] for r in rows})
    groups = sorted({r[:3] for r in rows})
    A, r = features(rows, keys)
    E, g = np.array([x[3] for x in rows]), np.array([groups.index(x[:3]) for x in rows])
    y, err = np.log(E), {n: [] for n in MODELS}
    for i in range(len(groups)):
        tr, te = g != i, g == i
        for n, f in MODELS.items():
            p = float(np.exp(f(A[tr], r[tr], y[tr], A[te][:1], r[te][:1])[0]))
            err[n].append(p / E[te].mean() - 1)
    # Replicate scatter is the floor: no model of the design can be expected to do better on one specimen
    cv = [E[g == i].std(ddof=1) / E[g == i].mean() for i in range(len(groups)) if (g == i).sum() > 1]
    # Whether the left-out density lies between two others of the same pattern and test, or beyond them
    inner = np.array([any(h[:2] == k[:2] and h[2] < k[2] for h in groups) and any(h[:2] == k[:2] and h[2] > k[2] for h in groups) for k in groups])
    rng = np.random.default_rng(0)
    pick = rng.integers(0, len(groups), (4000, len(groups)))
    out = {"specimens": len(rows), "groups": len(groups), "replicate_cv": float(np.mean(cv)), "inner_groups": int(inner.sum()), "sha256": sums, "models": {}}
    print(f"{len(rows)} specimens, {len(groups)} groups, mean replicate scatter {100 * np.mean(cv):.1f}%\n")
    print("| Model | Mean absolute error | 95% interval | Worst group | Between tested densities | Beyond them |\n|---|---|---|---|---|---|")
    ref = np.abs(err["Power law, one shared exponent"])
    for n, e in err.items():
        a = np.abs(e)
        lo, hi = np.percentile(a[pick].mean(1), [2.5, 97.5])
        d = np.percentile((a - ref)[pick].mean(1), [2.5, 97.5])
        out["models"][n] = {"mape": float(a.mean()), "ci95": [float(lo), float(hi)], "worst": float(a.max()), "inner": float(a[inner].mean()),
                            "outer": float(a[~inner].mean()), "minus_power_law_ci95": d.tolist()}
        print(f"| {n} | {100 * a.mean():.1f}% | {100 * lo:.1f} to {100 * hi:.1f}% | {100 * a.max():.0f}% | {100 * a[inner].mean():.1f}% | {100 * a[~inner].mean():.1f}% |")
    print("\nGroups:", "; ".join(f"{t} {p} {d}% (n={int((g == i).sum())})" for i, (t, p, d) in enumerate(groups)))
    print("\n" + json.dumps(out))


if __name__ == "__main__":
    main(sys.argv[1])
