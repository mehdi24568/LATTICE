"""How often do the learned models break rules that physics imposes?

    $env:PYTHONPATH = "backend"; python benchmarks\\physical_rules.py

Aluminium orthogrid study: 177 solved training panels, models with their usual settings, 200 new designs inside the training
range. The rules and the counting are those of Model Studio (`lattice.research.rules`). An orthogrid of an isotropic metal is
used because exchanging its length and width must not change it. No solver result is needed for the 200 designs: a rule is
broken or it is not. The panels are generated again if they are not on this computer, in about half a minute.

`broken_share` is the share of designs for which a prediction moves the wrong way when one dimension grows by 2%.
For the rule `mirror` it is the median change of the prediction. Writes physical_rules.csv.
"""
import csv
import json
import os
import time
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

if __name__ == "__main__":
    os.environ.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent / "examples" / "aluminium-orthogrid"
MODELS = ("plate", "ridge", "svr", "gp", "plate_gp", "mlp", "mlp_ensemble", "random_forest", "extra_trees", "gradient_boosting", "hist_gradient_boosting", "xgboost")
DESIGNS, SEED = 200, 3


def study():
    import pandas as pd

    from lattice import data as D
    m = json.loads((STUDY / "manifest.json").read_text("utf-8"))
    cfg = D.DatasetConfig(**{k: v for k, v in m["config"].items() if k in D.DatasetConfig.__dataclass_fields__})
    f = STUDY / "dataset.csv"
    if f.exists():
        df = pd.read_csv(f, dtype={"error": str, "warnings": str})
    else:
        df = D.generate(cfg)
        df = df[0] if isinstance(df, tuple) else df
    return df[df.status == "ok"], cfg


def run(name):
    import pandas as pd

    from lattice import data as D
    from lattice import ml
    from lattice.core.geometry import PanelGeometry
    from lattice.core.materials import Material
    from lattice.research import rules
    warnings.filterwarnings("ignore")
    df, cfg = study()
    train, material = df[df.split == "train"], Material.from_dict(cfg.material)
    models = {t: ml.OutputModel(name, t, 0).fit(train) for t in ml.supported_targets(name)}
    new = D.sample_designs(D.DatasetConfig(**{**cfg.__dict__, "samples": DESIGNS, "ood_samples": 0, "seed": SEED}))
    rows = new.query("status == 'pending'")[D.VARIABLES].to_dict("records")

    def features(q):
        return pd.DataFrame([{**r, **D.plate_prior(PanelGeometry(cfg.topology, **r), material, cfg.pressure)} for r in q])
    out = rules(models, features, rows, {"pressure": cfg.pressure, "bounds": cfg.bounds, "topology": cfg.topology})
    return [[name, rule, t, len(rows), f"{v:.4g}"] for rule, o in out.items() for t, v in o.items()]


def main():
    import pandas as pd
    t0 = time.perf_counter()
    with ProcessPoolExecutor(3) as ex:
        rows = [r for one in ex.map(run, MODELS) for r in one]
    with open(HERE / "physical_rules.csv", "w", newline="", encoding="utf-8") as h:
        csv.writer(h, lineterminator="\n").writerows([["model", "rule", "output", "designs", "broken_share"], *rows])
    d = pd.DataFrame(rows, columns=["model", "rule", "output", "designs", "v"]).assign(v=lambda x: 100 * x.v.astype(float))
    print(d.pivot_table(index="model", columns=["rule", "output"], values="v", sort=False).round(1).T.to_string())
    print(f"{time.perf_counter() - t0:.0f} s")


if __name__ == "__main__":
    main()
