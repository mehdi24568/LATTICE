"""Errors on unseen panels in engineering units: mean, root mean square, bias, median, worst panel and worst group.

    $env:PYTHONPATH = "backend"; python benchmarks\\panel_errors.py

The 360 solved panels of the composite study and the 20 splits of `repeated_splits.py`. The reference is the frame model
(NUMERICAL). A group is a pair of cell counts, and no group is shared between training and test. Every split gives one value
of each measure. The table holds their median and the range of the middle 80% of splits. Writes panel_errors.csv.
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
from repeated_splits import HERE, SPLITS, load  # noqa: E402

MODELS = ("plate", "ridge", "gp", "plate_gp", "mlp_ensemble")
UNITS = {"deflection": (1e3, "mm"), "compliance": (1e3, "mJ"), "strength_index": (1.0, ""), "frequency": (1.0, "Hz"), "buckling_load": (1e-3, "kN/m")}
MEASURES = ("mae", "rmse", "bias", "median_error", "worst_error", "worst_group_mae", "mean_value")


def run(seed):
    import warnings

    from lattice import ml
    from lattice.data import assign_splits
    warnings.filterwarnings("ignore")
    df, fractions = load()
    df = df.assign(split=assign_splits(df, fractions, seed))
    df = df[df.status == "ok"]
    part, rows = {s: df[df.split == s] for s in ("train", "test", "ood")}, []
    assert not set(ml.cell_groups(part["train"])) & set(ml.cell_groups(part["test"]))
    for name in MODELS:
        for t in ml.supported_targets(name):
            if t not in UNITS:
                continue
            m, k = ml.OutputModel(name, t, seed).fit(part["train"]), UNITS[t][0]
            for s in ("test", "ood"):
                y = k * part[s][t].to_numpy(float)
                e = k * m.predict(part[s]) - y
                g = ml.cell_groups(part[s])
                rows.append([seed, name, t, s, np.abs(e).mean(), np.sqrt((e**2).mean()), e.mean(), np.median(np.abs(e)), np.abs(e).max(),
                             max(np.abs(e[g == q]).mean() for q in np.unique(g)), y.mean()])
    return rows


def main():
    import pandas as pd
    t0 = time.perf_counter()
    with ProcessPoolExecutor(3) as ex:
        d = pd.DataFrame([r for one in ex.map(run, SPLITS) for r in one], columns=["seed", "model", "output", "set", *MEASURES])
    rows = []
    for (s, t, m), g in d.groupby(["set", "output", "model"], sort=False):
        q = lambda c: [f"{v:.4g}" for v in (g[c].median(), g[c].quantile(0.1), g[c].quantile(0.9))]
        rows.append(["unseen cell counts" if s == "test" else "outside the range", t, UNITS[t][1], m, *[v for c in MEASURES for v in q(c)]])
    with open(HERE / "panel_errors.csv", "w", newline="", encoding="utf-8") as h:
        csv.writer(h, lineterminator="\n").writerows([["set", "output", "unit", "model", *[f"{c}{x}" for c in MEASURES for x in ("", "_p10", "_p90")]], *rows])
    print(pd.DataFrame([[*r[:4], *r[4::3]] for r in rows], columns=["set", "output", "unit", "model", *MEASURES]).to_string(index=False))
    print(f"{time.perf_counter() - t0:.0f} s")


if __name__ == "__main__":
    main()
