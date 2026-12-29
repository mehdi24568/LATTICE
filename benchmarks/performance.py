"""What do the models cost, and how much time do they really save?

    $env:PYTHONPATH = "backend"; python benchmarks\\performance.py

Run it while nothing else uses the computer. The task is the same for every row: a composite panel given by its six
dimensions, and out come the outputs the model supports. A learned model needs plate theory and the exact strut area first,
so that preparation is part of its time. The frame solver gets the same panels.

  one        median seconds for one panel, preparation included
  batch      seconds per panel for 200 panels in one call, preparation included
  model      the same without the preparation, to show where the time goes
  break even number of designs from which solving 177 training and 45 calibration panels, fitting and predicting cost less
             than solving every design. Validation and test panels would come on top.
  intervals  seconds to find the widths of the intervals, with refits that leave out cell counts

Training uses the published split of the composite study. The graph network answers another question, panels with missing
struts, so it has a task of its own: aluminium panels against the frame solver on the same panels. Its speed does not depend
on the values of its weights, so it is trained for one epoch only, and its real training time is in geometry_network_runs.csv.
Writes performance.csv.
"""
import csv
import os
import pickle
import platform
import sys
import time
import tracemalloc
import warnings
from pathlib import Path

if __name__ == "__main__":
    os.environ.update(OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="1")  # as in the published study
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
from repeated_splits import HERE, STUDY, load  # noqa: E402

BATCH, SINGLE, FRAMES = 200, 7, 9


def median_time(f, n):
    t = []
    for _ in range(n):
        t0 = time.perf_counter()
        f()
        t.append(time.perf_counter() - t0)
    return float(np.median(t))


def network():
    """The graph network and the frame solver on the same 100 panels with missing struts."""
    import geometry_network as G

    from lattice import graph
    from lattice.core.geometry import PanelGeometry
    from lattice.core.materials import LIBRARY
    from lattice.core.panel import LoadCase, analyze
    from lattice.data import VARIABLES, plate_prior
    df = G.panels()
    df = df[df.broken].sample(100, random_state=0)
    T, m, load_case = graph.GRAPH_TARGETS, LIBRARY["al6061t6"], LoadCase(G.PRESSURE)
    shape = lambda r: PanelGeometry(r["topology"], **{k: r[k] for k in VARIABLES})

    def ready(d):
        rec = d.to_dict("records")
        for r in rec:
            plate_prior(shape(r), m, G.PRESSURE), graph.strength_prior(shape(r), m, G.PRESSURE)  # timed, the values are already in the table
        return G.graphs_of(d, True), np.log(d[[f"prior_{t}" for t in T]].to_numpy(float))
    e = graph.GraphEnsemble(graph.NetConfig(epochs=1))
    g, q = ready(df)
    e.fit(g, np.log(df[list(T)].to_numpy(float)), q)
    one = median_time(lambda: e.predict(*ready(df.iloc[:1])), SINGLE)
    batch, inner = median_time(lambda: e.predict(*ready(df)), 3) / len(df), median_time(lambda: e.predict(g, q), 3) / len(df)
    jobs = df.iloc[:25].to_dict("records")
    for r in jobs[:2]:
        analyze(shape(r), m, load_case, removed=r["removed"])
    frame = float(np.median([median_time(lambda r=r: analyze(shape(r), m, load_case, removed=r["removed"]), 1) for r in jobs]))
    out = [["frame solver, missing struts", 6, "", "", "", "", 1e3 * frame, 1e3 * frame, 1e3 * frame, 1.0, 1.0, ""],
           ["graph network, missing struts", len(T), "", "", len(pickle.dumps(e)) / 1e3, "", 1e3 * one, 1e3 * batch, 1e3 * inner, frame / one, frame / batch, ""]]
    [print("  ".join(f"{v:.4g}" if isinstance(v, float) else str(v) for v in r), flush=True) for r in out]
    return out


def main():
    import json

    import pandas as pd

    from lattice import data as D
    from lattice import ml, pinn
    from lattice.core.geometry import PanelGeometry
    from lattice.core.materials import Material
    from lattice.core.panel import LoadCase, analyze
    warnings.filterwarnings("ignore")
    df, _ = load()
    study = json.loads((STUDY / "study.json").read_text("utf-8"))
    raw = next(r for r in study["records"] if r["kind"] == "dataset")["summary"]["config"]
    topology, pressure, material = raw["topology"], raw["pressure"], Material.from_dict(raw["material"])
    load_case = LoadCase(pressure=pressure)
    ok = df[df.status == "ok"]
    train, calib, test = (ok[ok.split == s] for s in ("train", "calib", "test"))
    rng = np.random.default_rng(0)
    many = train[D.VARIABLES].iloc[rng.integers(0, len(train), BATCH)].reset_index(drop=True)
    net = pinn.load(STUDY / "pinn.pt")[0]

    panels = [PanelGeometry(topology, **r) for r in test[D.VARIABLES].iloc[:FRAMES].to_dict("records")]
    analyze(panels[0], material, load_case)
    frame = float(np.median([median_time(lambda g=g: analyze(g, material, load_case), 1) for g in panels]))
    print(f"frame solver, median of {FRAMES} panels: {1e3 * frame:.0f} ms", flush=True)

    def prepare(d, need_net):
        plate = [D.plate_prior(PanelGeometry(topology, **r), material, pressure) for r in d.to_dict("records")]
        q = pd.concat([d.reset_index(drop=True), pd.DataFrame(plate)], axis=1)
        return ml.add_pinn_prior(q, net, pressure) if need_net else q
    rows = [["frame solver", "all", "", "", "", "", 1e3 * frame, 1e3 * frame, 1e3 * frame, 1.0, 1.0, ""]]
    for name in ml.SPECS:
        targets, need = ml.supported_targets(name), ml.SPECS[name].prior == "pinn"
        fit = lambda: {t: ml.OutputModel(name, t, 0).fit(train) for t in targets}
        t0 = time.perf_counter()
        models = fit()
        seconds = time.perf_counter() - t0
        t0 = time.perf_counter()
        [m.calibrate_groups(calib, train) for m in models.values()]
        widths = time.perf_counter() - t0
        tracemalloc.start()  # NumPy reports to tracemalloc; memory inside PyTorch and XGBoost is not seen
        x = prepare(many, need)
        [m.predict(x) for m in models.values()]
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        run = lambda d: [m.predict(d) for m in models.values()]
        one = median_time(lambda: run(prepare(many.iloc[:1], need)), SINGLE)
        batch = median_time(lambda: run(prepare(many, need)), 3) / BATCH
        inner = median_time(lambda: run(x), 3) / BATCH
        fixed = ((len(train) + len(calib)) * frame + seconds + widths) if ml.SPECS[name].learned else 0.0
        rows.append([name, len(targets), seconds, widths, len(pickle.dumps(models)) / 1e3, peak / 1e6, 1e3 * one, 1e3 * batch, 1e3 * inner,
                     frame / one, frame / batch, int(np.ceil(fixed / (frame - batch)))])
        print("  ".join(f"{v:.4g}" if isinstance(v, float) else str(v) for v in rows[-1]), flush=True)
    rows += network()
    head = ["model", "outputs", "fit_seconds", "interval_seconds", "size_kB", "peak_numpy_memory_MB", "one_ms", "batch_ms_per_panel", "model_only_ms_per_panel",
            "speed_up_one", "speed_up_batch", "break_even_designs"]
    with open(HERE / "performance.csv", "w", newline="", encoding="utf-8") as h:
        csv.writer(h, lineterminator="\n").writerows([head, *[[f"{v:.4g}" if isinstance(v, float) else v for v in r] for r in rows]])
    print(f"Python {platform.python_version()}, {platform.processor()}, {os.cpu_count()} threads, pandas {pd.__version__}")


if __name__ == "__main__":
    main()
