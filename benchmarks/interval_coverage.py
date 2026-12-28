"""Do 90% intervals cover 90% of panels with cell counts nobody has solved? Two calibrations, and three added models.

    $env:PYTHONPATH = "backend"; python benchmarks\\interval_coverage.py

The 360 solved panels of the composite study and the 20 splits of `repeated_splits.py`; nothing is solved again.
  designs  the calibration used until now: every calibration design counts as independent
  groups   the grouped calibration of `lattice.ml`: designs with equal cell counts count together, and the training designs
           take part through models that never saw their cell counts
The models added since that study (support vectors, network ensemble) are fitted on the same splits, and tree ensembles with
settings chosen inside the training part, because their fixed settings were never tuned.
Writes interval_coverage.csv and added_models.csv: one row for each split, model and output.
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

MODELS = ("ridge", "gp", "plate_gp", "mlp", "mlp_ensemble", "svr")
TREES = {"extra_trees": {"min_samples_leaf": [1, 3], "max_features": [0.5, 1.0]},
         "gradient_boosting": {"max_depth": [2, 3, 5], "learning_rate": [0.05, 0.1]}}


def run(seed):
    import warnings

    from sklearn.ensemble import ExtraTreesRegressor, GradientBoostingRegressor
    from sklearn.model_selection import GridSearchCV, GroupKFold

    from lattice import ml
    from lattice.data import VARIABLES, assign_splits
    warnings.filterwarnings("ignore")
    df, fractions = load()
    df = df.assign(split=assign_splits(df, fractions, seed))
    df = df[df.status == "ok"]
    part = {s: df[df.split == s] for s in ("train", "calib", "test", "ood")}
    cover, errors = [], []
    for name in MODELS:
        for t in ml.supported_targets(name):
            m = ml.OutputModel(name, t, seed).fit(part["train"])
            errors.append([seed, name, t, *(ml.metrics(part[s][t].to_numpy(float), m.predict(part[s]))["mape"] for s in ("test", "ood"))])
            for kind, go in (("designs", lambda: m.calibrate(part["calib"])), ("groups", lambda: m.calibrate_groups(part["calib"], part["train"]))):
                go()
                row = [seed, name, t, kind]
                for s in ("test", "ood"):
                    _, lo, hi = m.interval(part[s], 0.9)
                    y = part[s][t].to_numpy(float)
                    row += [float(((y >= lo) & (y <= hi)).mean()), float(np.median(hi / lo - 1))]
                cover.append(row)
    make = {"extra_trees": ExtraTreesRegressor(200, random_state=seed), "gradient_boosting": GradientBoostingRegressor(n_estimators=300, subsample=0.8, random_state=seed)}
    if seed < min(SPLITS) + 5:  # five splits are enough to see whether tuning changes the ranking
        x = lambda d: np.log(d[VARIABLES].to_numpy(float))
        for name, grid in TREES.items():
            for t in ("deflection", "strength_index", "buckling_load"):
                g = GridSearchCV(make[name], grid, cv=GroupKFold(3), scoring="neg_mean_squared_error")
                g.fit(x(part["train"]), np.log(part["train"][t]), groups=ml.cell_groups(part["train"]))
                errors.append([seed, name + " tuned", t, *(ml.metrics(part[s][t].to_numpy(float), np.exp(g.predict(x(part[s]))))["mape"] for s in ("test", "ood"))])
    return cover, errors


def main():
    import pandas as pd
    t0 = time.perf_counter()
    with ProcessPoolExecutor(3) as ex:
        res = list(ex.map(run, SPLITS))
    f = lambda v: f"{v:.6g}" if isinstance(v, float) else v
    tables = {}
    for name, head, k in (("interval_coverage.csv", ["split_seed", "model", "output", "calibration", "test_coverage_90", "test_width", "out_of_range_coverage_90", "out_of_range_width"], 0),
                          ("added_models.csv", ["split_seed", "model", "output", "test_error", "out_of_range_error"], 1)):
        rows = [r for one in res for r in one[k]]
        with open(HERE / name, "w", newline="", encoding="utf-8") as h:
            csv.writer(h, lineterminator="\n").writerows([head, *[[f(v) for v in r] for r in rows]])
        tables[k] = pd.DataFrame(rows, columns=head)
    c = tables[0][tables[0].output != "mass"]
    q = c.groupby(["model", "calibration"])[["test_coverage_90", "test_width", "out_of_range_coverage_90", "out_of_range_width"]]
    print("means\n", q.mean().round(3).to_string(), "\nlowest split\n", q.min().round(3).to_string())
    e = tables[1]
    print(e[e.output != "mass"].pivot_table(index="model", columns="output", values=["test_error", "out_of_range_error"], aggfunc="median").mul(100).round(2).to_string())
    print(f"{time.perf_counter() - t0:.0f} s")


if __name__ == "__main__":
    main()
