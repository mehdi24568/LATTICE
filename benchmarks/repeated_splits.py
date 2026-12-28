"""How much does the model ranking depend on the split and on the random seed?

    $env:PYTHONPATH = "backend"; python benchmarks\\repeated_splits.py

Uses the 360 solved panels of the composite study; nothing is solved again. Models, settings and measures are those of
`lattice.ml`. Three sets of runs, fixed before any result was seen:

  splits    20 new splits (seeds 101 to 120), each with its own model seed. Cell-count pairs stay together, as always.
  training  the published split with model seeds 1 to 10, which shows the randomness of training alone.
  scarce    the 20 splits again with only 15 training designs, for the claim about scarce data (compliance).

Every run is written to repeated_splits_runs.csv, and none is left out. The run on the published split must reproduce
model_comparison.csv, otherwise nothing is written. repeated_splits.csv is the summary.
"""
import csv
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

if __name__ == "__main__":  # before NumPy loads; worker processes inherit it
    # XGBoost samples per thread, so its results depend on the thread count as well as the seed. The published study used two.
    os.environ.update(OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="1")

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent / "examples" / "composite-panel"
SPLITS, TRAINING, PUBLISHED = range(101, 121), range(1, 11), (7, 0)  # published: split seed, model seed
SCARCE, SCARCE_MODELS = 15, ("gp", "plate_gp")
MODELS = ("ridge", "random_forest", "extra_trees", "gradient_boosting", "hist_gradient_boosting", "xgboost", "mlp", "gp", "plate",
          "pinn", "plate_gp", "pinn_gp")  # the published study; models added to LATTICE later are not part of it
ERRORS = ("validation_error", "test_error", "out_of_range_error")
COVER = ("test_coverage_90", "out_of_range_coverage_90")
HEAD = ["set", "split_seed", "model_seed", "model", "output", "test_designs", *ERRORS, *COVER]
_data = None


def load():
    """(solved designs with plate and PINN priors, split fractions), read once per process."""
    global _data
    if _data is None:
        import pandas as pd

        from lattice import ml, pinn
        study = json.loads((STUDY / "study.json").read_text("utf-8"))
        cfg = next(r for r in study["records"] if r["kind"] == "dataset")["summary"]["config"]
        df = pd.read_csv(STUDY / "dataset.csv", dtype={"error": str, "warnings": str})
        _data = ml.add_pinn_prior(df, pinn.load(STUDY / "pinn.pt")[0], cfg["pressure"]), cfg["split"]
    return _data


def run(kind, split_seed, model_seed, models=None):
    """One split, every model and output. The same calls as `ml.train_model`, without its timing and importance steps."""
    from lattice import ml
    from lattice.data import assign_splits
    df, fractions = load()
    df = df.assign(split=assign_splits(df, fractions, split_seed))
    df = df[df.status == "ok"]
    part = {s: df[df.split == s] for s in ("train", "val", "calib", "test", "ood")}
    if set(part["train"].group) & set(part["test"].group):
        raise RuntimeError("a cell-count pair is shared between training and test designs")
    error = lambda m, s: ml.metrics(part[s][m.target].to_numpy(float), m.predict(part[s]))["mape"]

    def cover(m, s):
        _, lo, hi = m.interval(part[s], 0.9)
        y = part[s][m.target].to_numpy(float)
        return float(((y >= lo) & (y <= hi)).mean())

    rows = []
    for name in models or (SCARCE_MODELS if kind == "scarce" else MODELS):
        for t in ("compliance",) if kind == "scarce" else ml.supported_targets(name):
            m = ml.OutputModel(name, t, model_seed)
            if kind == "scarce":
                m.fit(part["train"].sample(SCARCE, random_state=split_seed))
                rows.append([kind, split_seed, model_seed, name, t, len(part["test"]), None, error(m, "test"), error(m, "ood"), None, None])
            else:
                m.fit(part["train"]).calibrate(part["calib"])
                rows.append([kind, split_seed, model_seed, name, t, len(part["test"]), *(error(m, s) for s in ("val", "test", "ood")),
                             *(cover(m, s) for s in ("test", "ood"))])
    return rows


def differences(rows, tolerance=0.02):
    """Where the run on the published split departs from the published table, relative to the published error."""
    with open(HERE / "model_comparison.csv", encoding="utf-8") as f:
        old = {(r["model"], r["output"]): r for r in csv.DictReader(f)}
    new = {(r[3], r[4]): dict(zip(HEAD, r)) for r in rows}
    if set(old) != set(new):
        return ["the models or outputs differ: " + ", ".join(map(str, set(old) ^ set(new)))]
    return [f"{k} {c}: {new[k][c]:.6g}, published {float(old[k][c]):.6g}" for k in old for c in (*ERRORS, *COVER)
            if abs(new[k][c] - float(old[k][c])) > tolerance * abs(float(old[k][c])) + 1e-9]


def summary(rows):
    """Header and rows of repeated_splits.csv, from rows as in repeated_splits_runs.csv."""
    val = lambda r, c: float(r[HEAD.index(c)])
    out = [["set", "model", "output", "runs", *(f"{c}_{q}" for c in ERRORS[1:] for q in ("median", "p10", "p90")),
            *(f"{c}_{q}" for c in COVER for q in ("median", "min")), "median_rank_on_test", "times_best_on_test", "times_chosen_on_validation"]]
    for kind in dict.fromkeys(r[0] for r in rows):
        mine = [r for r in rows if r[0] == kind]
        for t in dict.fromkeys(r[4] for r in mine):
            table = {}
            for r in mine:
                if r[4] == t:
                    table.setdefault(r[3], {})[(r[1], r[2])] = r
            runs = list(next(iter(table.values())))
            order = {k: sorted(table, key=lambda m: val(table[m][k], "test_error")) for k in runs}  # stable: the first wins a tie
            picks = [] if kind == "scarce" else [min(table, key=lambda m: val(table[m][k], "validation_error")) for k in runs]
            for m, rs in table.items():
                e = [np.percentile([val(r, c) for r in rs.values()], [50, 10, 90]) for c in ERRORS[1:]]
                c = [[None] * 2 if kind == "scarce" else [np.median(v := [val(r, c) for r in rs.values()]), min(v)] for c in COVER]
                out.append([kind, m, t, len(rs), *np.concatenate(e).tolist(), *(float(x) if x is not None else None for y in c for x in y),
                            float(np.median([order[k].index(m) + 1 for k in runs])), sum(order[k][0] == m for k in runs),
                            None if kind == "scarce" else picks.count(m)])
    head, body = out[0], out[1:]
    return [head, *sorted(body, key=lambda r: (list(dict.fromkeys(x[0] for x in rows)).index(r[0]), r[2], r[4]))]


def write(name, rows):
    f6 = lambda v: "" if v is None else f"{v:.6g}" if isinstance(v, float) else v
    with open(HERE / name, "w", newline="", encoding="utf-8") as f:
        csv.writer(f, lineterminator="\n").writerows([[f6(v) for v in r] for r in rows])


def main():
    t0 = time.perf_counter()
    bad = differences(run("published", *PUBLISHED))
    print(f"published split repeated in {time.perf_counter() - t0:.0f} s;", "same results" if not bad else "DIFFERENT:\n" + "\n".join(bad), flush=True)
    if bad:
        return 1
    if "--check" in sys.argv:
        return 0
    from lattice import ml
    random = [m for m in MODELS if ml.SPECS[m].learned and m != "ridge"]  # the others have no random part
    jobs = [("splits", s, s, None) for s in SPLITS] + [("training", PUBLISHED[0], s, random) for s in TRAINING] + [("scarce", s, s, None) for s in SPLITS]
    done = {}
    with ProcessPoolExecutor(max(1, min(4, (os.cpu_count() or 2) // 2))) as ex:
        todo = {ex.submit(run, *j): i for i, j in enumerate(jobs)}
        for f in as_completed(todo):
            done[todo[f]] = f.result()  # a failing run stops everything: no split is dropped silently
            print(f"{len(done)} of {len(jobs)}, {time.perf_counter() - t0:.0f} s", flush=True)
    rows = [r for i in sorted(done) for r in done[i]]
    write("repeated_splits_runs.csv", [HEAD, *rows])
    write("repeated_splits.csv", summary(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
