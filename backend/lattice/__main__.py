"""Command line: `python -m lattice serve | workflow | verify | validate | backup | restore`."""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def serve(a):
    import uvicorn

    from .api import create_app
    app = create_app(a.home, ui=ROOT / "ui" / "dist")
    s = socket.socket()
    s.bind(("127.0.0.1", a.port))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
    if a.parent_pipe:  # the desktop shell holds stdin open; when it goes away, stop cleanly
        def watch():
            sys.stdin.read()
            server.should_exit = True
        threading.Thread(target=watch, daemon=True).start()
    print(json.dumps({"event": "listening", "port": s.getsockname()[1]}), flush=True)
    server.run(sockets=[s])


def workflow(a):
    """The complete sample workflow through the same services the application uses."""
    from . import analyst, report
    from .data import DEFAULT_BOUNDS
    from .services import Services
    q = a.quick
    svc, t0, log = Services(a.home), time.perf_counter(), {}

    def step(name, fn):
        t = time.perf_counter()
        r = fn()
        log[name] = round(time.perf_counter() - t, 2)
        print(f"[{time.perf_counter() - t0:6.1f} s] {name} ({log[name]} s)", flush=True)
        return r

    try:
        p = step("load sample project", svc.sample_project)
        pid, d = p["id"], p["summary"]["design"]
        step("inspect geometry", lambda: svc.geometry(d["geometry"], d["material_id"]))
        for f in ("stl", "step", "json"):
            if f == "step" and not svc.system()["dependencies"][1]["available"]:
                continue
            e = step(f"export {f}", lambda f=f: svc.export_geometry(d["geometry"], d["material_id"], f))
            assert e["check"]["passed"], e
        sim = step("reference calculation", lambda: svc.simulate(d, pid))
        assert sim["body"]["diagnostics"]["converged"]
        step("mesh study", lambda: svc.mesh_study(d))
        ver = step("numerical verification", lambda: svc.verify(include_solid=not q))["id"]
        ds = step("dataset", lambda: svc.make_dataset("Sample dataset", {
            "topology": d["geometry"]["topology"], "material": svc.material(d["material_id"]).to_dict(),
            "pressure": d["load"]["pressure"], "samples": 80 if q else 300, "ood_samples": 20 if q else 60,
            "bounds": dict(DEFAULT_BOUNDS)}, pid))["id"]
        pn = step("PINN", lambda: svc.train_pinn("Plate PINN", {"adam_steps": 100, "lbfgs_steps": 100} if q else {}, pid))["id"]
        from .ml import available_models
        ms = ["ridge", "gradient_boosting", "gp", "plate", "pinn", "plate_gp", "pinn_gp"] if q else available_models()
        step("surrogates", lambda: svc.train_models(ds, ms, pn, pid))
        if not q:
            step("learning curve", lambda: svc.learning_curve(
                ds, ["gradient_boosting", "mlp", "gp", "plate_gp", "pinn", "pinn_gp"], "compliance", pn, pid))
        base = {k: d["geometry"][k] for k in ("length", "width", "nx", "ny", "strut_width", "depth")}
        sw = step("reliability sweep", lambda: svc.sweep(ds, base, "depth", 9))
        assert {x["domain"] for x in sw["predictions"]} >= {"outside"}
        op = step("optimization", lambda: svc.optimize(ds, {"population": 24, "generations": 12, "verify": 8,
                  "baseline_samples": 12} if q else {}, pid))["id"]
        o = svc.store.get(op, body=True)["body"]
        best = [c for c in o["candidates"] if c["pareto"]]
        assert best, "no feasible candidate"
        rb = step("robustness", lambda: svc.robustness(op, best[len(best) // 2]["id"], pid, 20 if q else 60))["id"]
        ids = {"project": pid, "simulation": sim["id"], "verification": ver, "dataset": ds, "pinn": pn,
               "optimization": op, "robustness": rb}
        step("analyst (rules)", lambda: analyst.explain(svc, {k: ids[k] for k in ("simulation", "dataset", "pinn", "optimization")}))
        rep = step("report", lambda: report.build(svc, "Equipment shelf panel: design study", ids, pid))
        out = {"records": {**ids, "report": rep["id"]}, "seconds": log, "total_seconds": round(time.perf_counter() - t0, 1),
               "report": str(svc.store.folder(rep["id"]) / "report.html")}
        print(json.dumps(out, indent=2))
        return out
    finally:
        svc.close()


def validate(a):
    """Print the comparison with the published beams. Same calculation as the Validation Lab."""
    from .services import Services
    svc = Services(a.home)
    try:
        x = svc.example_experiment()
        ser = x["body"]["series"]
        bars = [s["id"] for s in ser if s["model"] == "solid_bar"]
        for s in ser:
            if s["model"] == "solid_bar":
                continue
            rid = svc.validate({"experiment": x["id"], "series": s["id"], "calibration": {"series": bars}, "strut_tolerance": 5e-5,
                                "solid": a.solid and "cubic" in s["name"]})["id"]
            b = svc.store.get(rid, body=True)["body"]
            print(f"\n{s['name']}\n  {b['statement']}")
            for m in b["models"]:
                print(f"  {m['name']:<18} {m['stiffness'] / 1e3:8.1f} N/mm  {100 * m['error']:+6.1f}%   "
                      f"measured {b['measured_summary']['mean'] / 1e3:.1f} N/mm")
    finally:
        svc.close()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lattice")
    ap.add_argument("--home", default=os.environ.get("LATTICE_HOME"), help="data folder (default ~/.lattice/data)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the local API and web interface")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--parent-pipe", action="store_true", help=argparse.SUPPRESS)
    w = sub.add_parser("workflow", help="run the full sample workflow")
    w.add_argument("--quick", action="store_true", help="small settings, about a minute")
    sub.add_parser("verify", help="run the numerical benchmark suite")
    v = sub.add_parser("validate", help="compare the specimen models with the published beam tests shipped with LATTICE")
    v.add_argument("--solid", action="store_true", help="add the 3D solid model of the cubic beam, about half a minute")
    b = sub.add_parser("backup", help="write all results to one zip file")
    b.add_argument("file", type=Path)
    r = sub.add_parser("restore", help="unpack a backup into a new, empty folder")
    r.add_argument("file", type=Path)
    r.add_argument("folder", type=Path)
    a = ap.parse_args(argv)
    if a.cmd == "serve":
        serve(a)
    elif a.cmd == "workflow":
        workflow(a)
    elif a.cmd == "validate":
        validate(a)
    elif a.cmd == "backup":
        from .store import Store, default_home
        s = Store(a.home or default_home())
        print(json.dumps(s.backup(a.file), indent=2))
        s.close()
    elif a.cmd == "restore":
        from .store import restore
        print(f"{restore(a.file, a.folder)} records restored to {a.folder}. Use it with --home or LATTICE_HOME.")
    else:
        from .verification import run
        cases = run()
        for c in cases:
            print(f"{'PASS' if c['passed'] else 'FAIL'}  {c['group']:<12} {c['name']:<62} {100*c['relative_error']:+.4f}%")
        sys.exit(any(not c["passed"] for c in cases))


if __name__ == "__main__":
    main()
