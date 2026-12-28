"""Calculates the demo study from nothing and writes it next to this file.

    $env:PYTHONPATH = "backend"
    & "$env:USERPROFILE\\.lattice\\venv\\Scripts\\python.exe" examples\\composite-panel\\build_study.py <empty work folder>

Every stage is stored in the work folder, so an interrupted run continues where it stopped.
"""
import sys
import time
from pathlib import Path

from lattice.data import DEFAULT_BOUNDS
from lattice.demo import export_study
from lattice.ml import available_models
from lattice.services import Services

COMPUTER = "four-core laptop processor, no graphics card"
DESIGN = {"geometry": {"topology": "trigrid", "length": 0.7, "width": 0.6, "nx": 6, "ny": 5, "strut_width": 0.004,
                       "depth": 0.012},
          "material_id": "cfrp_mix", "load": {"pressure": 5000.0, "support": "simply_supported"}}
SEARCH = {"objectives": ["mass", "deflection"], "length": 0.7, "width": 0.6, "max_deflection": 0.0024,
          "max_strength_index": 0.25, "min_frequency": 100.0, "min_buckling_load": 60000.0, "population": 60,
          "generations": 60, "seed": 1, "conservative": True, "evaluator": "surrogate", "verify": 24,
          "baseline_samples": 60, "bounds": {"depth": [0.008, 0.016]}}
PROBLEM = {
    "name": "Equipment platform panel",
    "design": DESIGN, "config": SEARCH,
    "basis": "The deflection limit is 1/250 of the 600 mm span. The other limits and the 5 kPa load are example "
             "requirements chosen for this demo, not values from a design code.",
}
CURVE = ["gradient_boosting", "mlp", "gp", "plate_gp", "pinn", "pinn_gp"]


def used(c):
    """Largest share of any limit this candidate uses."""
    o = c["outputs"]
    return max(o["deflection"] / SEARCH["max_deflection"], o["strength_index"] / SEARCH["max_strength_index"],
               SEARCH["min_frequency"] / o["frequency"], SEARCH["min_buckling_load"] / o["buckling_load"])


def main(work):
    svc, t0 = Services(work), time.perf_counter()

    def stage(kind, fn):
        have = svc.store.list(kind)
        if not have:
            fn()
            have = svc.store.list(kind)
        print(f"{time.perf_counter() - t0:7.1f} s  {kind}", flush=True)
        return have[0]["id"]

    try:
        pid = stage("project", lambda: svc.store.put("project", PROBLEM["name"], {
            "description": "Carbon-fibre lattice panel, 700 x 600 mm, carrying 5 kPa on four supported edges.",
            "design": DESIGN, "sample": True}))
        sim = stage("simulation", lambda: svc.simulate(DESIGN, pid))
        ver = stage("verification", lambda: svc.verify(pid))
        ds = stage("dataset", lambda: svc.make_dataset("Composite panel dataset", {
            "topology": "trigrid", "material": svc.material("cfrp_mix").to_dict(), "pressure": 5000.0,
            "samples": 300, "ood_samples": 60, "seed": 7, "bounds": dict(DEFAULT_BOUNDS)}, pid))
        pin = stage("pinn", lambda: svc.train_pinn("Plate PINN", {}, pid))
        for m in available_models():
            if m not in {r["summary"]["model"] for r in svc.models_for(ds)}:
                svc.train_models(ds, [m], pin, pid)
        models = [r["id"] for r in svc.models_for(ds)]
        curve = stage("curve", lambda: svc.learning_curve(ds, CURVE, "compliance", pin, pid))
        opt = stage("optimization", lambda: svc.optimize(ds, SEARCH, pid))
        front = [c for c in svc.store.get(opt, body=True)["body"]["candidates"] if c["pareto"]]
        # A: the lightest candidate that uses at most 85% of every limit. B: the lightest of all. C: a stiffer one.
        room = next(c for c in front if used(c) <= 0.85)
        picks = [room["id"], front[0]["id"], front[len(front) // 2]["id"]]
        for c in picks:
            if c not in {r["summary"]["candidate"] for r in svc.store.list("robustness")}:
                svc.robustness(opt, c, pid)
        rob = [r["id"] for r in svc.store.list("robustness")]
        export_study(svc, {"project": pid, "simulation": sim, "verification": ver, "dataset": ds, "pinn": pin,
                           "models": models, "curve": curve, "optimization": opt, "robustness": rob},
                     {**PROBLEM, "picks": picks}, Path(__file__).parent, COMPUTER)
        print(f"{time.perf_counter() - t0:7.1f} s  written")
    finally:
        svc.close()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
