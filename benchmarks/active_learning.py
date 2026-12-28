"""Does choosing panels by information teach a surrogate faster than choosing them by chance?

    $env:PYTHONPATH = "backend"; python benchmarks\\active_learning.py

A replay on the 360 solved panels of the composite study (NUMERICAL, frame model). Nothing is solved again. The training part of
a split plays the unsolved candidates. Every strategy of `lattice.planner` starts from the same 20 random panels and adds 10 a
round until 70. After every round the Gaussian processes are fitted again and scored on cell counts nobody has solved.
Fixed before any result was seen: 10 splits, two outputs (the smooth deflection and the uneven strength index), these sizes.
Writes active_learning.csv, one row for each split, strategy, size and output.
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

SEEDS, START, STEP, STOP, OUTPUTS = range(101, 111), 20, 10, 70, ("deflection", "strength_index")


def run(job):
    import warnings

    from lattice import ml, planner
    from lattice.data import assign_splits
    warnings.filterwarnings("ignore")
    seed, strategy = job
    df, fractions = load()
    df = df.assign(split=assign_splits(df, fractions, seed))
    df = df[df.status == "ok"]
    pool, test, ood = (df[df.split == s].reset_index(drop=True) for s in ("train", "test", "ood"))
    have = np.random.default_rng(seed).permutation(len(pool))[:START].tolist()
    rows = []
    while True:
        models = [ml.OutputModel("gp", t, seed).fit(pool.iloc[have]) for t in OUTPUTS]
        for m in models:
            e, o = (ml.metrics(p[m.target].to_numpy(float), m.predict(p)) for p in (test, ood))
            rows.append([seed, strategy, len(have), m.target, e["mape"], float(np.abs(m.predict(test) / test[m.target] - 1).max()), o["mape"]])
        if len(have) >= STOP:
            return rows
        rest = np.setdiff1d(np.arange(len(pool)), have)
        picks = planner.rank_designs(models, pool.iloc[have], pool.iloc[rest].reset_index(drop=True), STEP, strategy, seed=1000 * seed + len(have))
        have += [int(rest[p["row"]]) for p in picks]


def main():
    import pandas as pd

    from lattice.planner import STRATEGIES
    t0 = time.perf_counter()
    with ProcessPoolExecutor(3) as ex:
        rows = [r for one in ex.map(run, [(s, k) for s in SEEDS for k in STRATEGIES]) for r in one]
    head = ["split_seed", "strategy", "training_panels", "output", "test_error", "test_worst", "out_of_range_error"]
    with open(HERE / "active_learning.csv", "w", newline="", encoding="utf-8") as h:
        csv.writer(h, lineterminator="\n").writerows([head, *[[f"{v:.6g}" if isinstance(v, float) else v for v in r] for r in rows]])
    d = pd.DataFrame(rows, columns=head)
    print(d.pivot_table(index=["output", "training_panels"], columns="strategy", values="test_error", aggfunc="median").mul(100).round(2).to_string())
    # the same split and start for every strategy, so differences are paired
    w = d[d.training_panels > START].pivot_table(index=["output", "split_seed", "training_panels"], columns="strategy", values="test_error")
    for k in STRATEGIES:
        if k != "random":
            r = np.log(w[k] / w["random"]).groupby(["output", "split_seed"]).mean()
            for t in OUTPUTS:
                x = r[t].to_numpy()
                print(f"{t:15s} {k:12s} error x {np.exp(x.mean()):.2f} of random, better in {(x < 0).sum()} of {len(x)} splits")
    print(f"{time.perf_counter() - t0:.0f} s")


if __name__ == "__main__":
    main()
