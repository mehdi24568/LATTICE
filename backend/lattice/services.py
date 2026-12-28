"""Application services: every calculation the UI, CLI and tests use, with persistence."""
from __future__ import annotations

import importlib.util
import json
import os
import pickle
import platform
import shutil
import sys
import time
from dataclasses import asdict

import numpy as np
import pandas as pd

from . import SOLVER_VERSION, __version__
from . import data as D
from . import ml, optimize, pinn, verification
from .core import export as cad
from .core import solid
from .core.geometry import PanelGeometry
from .core.materials import LIBRARY, Material
from .core.panel import OUTPUTS, LoadCase, analyze, config_dict, mesh_study
from .store import Jobs, NotFound, Store

SAMPLE = {
    "name": "Equipment shelf panel",
    "description": "Lightweight aluminium panel, 0.7 x 0.6 m, carrying 2 kPa on simply supported edges.",
    "design": {"geometry": {"topology": "orthogrid", "length": 0.7, "width": 0.6, "nx": 7, "ny": 6,
                            "strut_width": 0.004, "depth": 0.015},
               "material_id": "al6061t6", "load": {"pressure": 2000.0, "support": "simply_supported"}},
}


class Services:
    def __init__(self, home=None):
        self.store = Store(home)
        self.jobs = Jobs(self.store)
        self._cache = {}

    def close(self):
        self.jobs.stop()
        self.store.close()

    # ------------------------------------------------------------ system
    def system(self):
        import psutil
        import torch
        vm = psutil.virtual_memory()
        return {
            "version": __version__, "solver_version": SOLVER_VERSION, "python": sys.version.split()[0],
            "platform": platform.platform(), "processor": platform.processor(), "cpu_count": os.cpu_count(),
            "memory_gb": round(vm.total / 2**30, 1), "process_memory_mb": round(
                psutil.Process().memory_info().rss / 2**20, 1),
            "storage": str(self.store.home), "free_disk_gb": round(shutil.disk_usage(self.store.home).free / 2**30, 1),
            "device": "cuda" if torch.cuda.is_available() else "cpu",
            "dependencies": [
                {"name": "PyTorch", "available": True, "detail": torch.__version__, "used_for": "PINN"},
                {"name": "build123d", "available": cad.step_available(), "used_for": "STEP export (optional)"},
                {"name": "scikit-fem", "available": solid.available(), "used_for": "3D solid check (optional)"},
                {"name": "XGBoost", "available": importlib.util.find_spec("xgboost") is not None,
                 "used_for": "one surrogate model (optional)"},
                {"name": "CalculiX", "available": shutil.which("ccx") is not None,
                 "used_for": "detected only; LATTICE has no CalculiX integration"},
            ]}

    # ------------------------------------------------------------ materials and projects
    def materials(self):
        user = [r["summary"] for r in self.store.list("material")]
        return [m.to_dict() for m in LIBRARY.values()] + user

    def material(self, mid) -> Material:
        if mid in LIBRARY:
            return LIBRARY[mid]
        return Material.from_dict(self.store.get(mid, "material")["summary"])

    def add_material(self, d):
        rid = self.store.new_id("material")
        m = Material.from_dict({**d, "id": rid, "provenance": "user", "source": d.get("source") or "Entered by user"})
        self.store.put("material", m.name, m.to_dict(), rid=rid)
        return m.to_dict()

    def _design(self, d):
        g = PanelGeometry(**d["geometry"])
        return g, self.material(d["material_id"]), LoadCase(**d["load"])

    def save_project(self, name, design, description="", rid=None):
        self._design(design)
        created = self.store.get(rid, "project")["summary"].get("sample", False) if rid else False
        return self.store.get(self.store.put("project", name.strip()[:120] or "Untitled", {
            "description": description[:2000], "design": design, "sample": created}, rid=rid), "project")

    def sample_project(self):
        for p in self.store.list("project"):
            if p["summary"].get("sample"):
                return p
        rid = self.store.put("project", SAMPLE["name"], {
            "description": SAMPLE["description"], "design": SAMPLE["design"], "sample": True})
        return self.store.get(rid)

    # ------------------------------------------------------------ geometry and simulation
    def geometry(self, geometry, material_id):
        t = time.perf_counter()
        g, m = PanelGeometry(**geometry), self.material(material_id)
        p = g.properties()
        segs = [[*map(float, a), *map(float, b), bool(e)] for a, b, e in g.segments_m()]
        return {"properties": {**p, "mass_kg": p["volume_m3"] * m.density}, "lines": segs,
                "generation_ms": (time.perf_counter() - t) * 1e3}

    def geometry_mesh(self, geometry):
        return cad.triangles(PanelGeometry(**geometry)).astype("<f4").tobytes()

    def export_geometry(self, geometry, material_id, fmt):
        g = PanelGeometry(**geometry)
        name = f"{g.topology}-{g.nx}x{g.ny}-{time.strftime('%Y%m%d-%H%M%S')}"
        return cad.export(g, self.material(material_id).to_dict(), fmt, self.store.home / "exports", name)

    def simulate(self, design, project=None, modes=4):
        g, m, load = self._design(design)
        r = analyze(g, m, load, modes=modes, fields=True)
        body = {"config": config_dict(g, m, load), "properties": g.properties(), **r}
        rid = self.store.put("simulation", f"{g.topology} {g.nx} x {g.ny}, {m.name}", {
            "outputs": r["outputs"], "warnings": r["warnings"], "diagnostics": r["diagnostics"], "design": design},
            project, body=body)
        return self.store.get(rid, body=True)

    def mesh_study(self, design):
        return mesh_study(*self._design(design))

    def solid_check(self, design, progress=None, cancelled=None):
        g, m, load = self._design(design)
        if g.nx * g.ny > 16:
            raise ValueError("the 3D solid check is limited to 16 cells to bound memory; reduce nx x ny")
        t = time.perf_counter()
        s = solid.solve_orthogrid(g, m, load)
        f = analyze(g, m, load, buckling=False)["outputs"]
        return {"solid": s, "frame": {k: f[k] for k in ("deflection", "compliance")},
                "ratio": {k: f[k] / s[k] for k in ("deflection", "compliance")}, "seconds": time.perf_counter() - t}

    def verify(self, project=None, progress=lambda *a: None, cancelled=lambda: False, include_solid=True):
        cases = verification.run(progress, cancelled, include_solid)
        n = sum(c["passed"] for c in cases)
        rid = self.store.put("verification", f"Benchmark suite: {n} of {len(cases)} passed",
                             {"passed": n, "total": len(cases), "solver": SOLVER_VERSION}, body={"cases": cases})
        return {"id": rid}

    # ------------------------------------------------------------ datasets
    def make_dataset(self, name, config, project=None, progress=lambda *a: None, cancelled=lambda: False, workers=None):
        cfg = D.DatasetConfig(**config)
        df, man = D.generate(cfg, progress, cancelled, workers)
        rid = self.store.new_id("dataset")
        f = self.store.folder(rid)
        df.to_csv(f / "data.csv", index=False)
        df.to_parquet(f / "data.parquet", index=False)
        (f / "manifest.json").write_text(json.dumps({"id": rid, **man}, indent=2, default=str), "utf-8")
        ins = D.inspect(df, cfg.bounds)
        self.store.put("dataset", name, {k: man[k] for k in ("counts", "splits", "version", "duration_s",
                       "designs_per_second", "workers")} | {"config": man["config"], "ood_bounds": man["ood_bounds"]},
                       project, body={"manifest": man, "inspection": ins}, rid=rid)
        return {"id": rid}

    def dataset(self, rid):
        """(record, table, config)"""
        if rid not in self._cache:
            rec = self.store.get(rid, "dataset", body=True)
            df = pd.read_parquet(self.store.folder(rid) / "data.parquet")
            if len(self._cache) > 6:
                self._cache.clear()
            self._cache[rid] = (rec, df, rec["body"]["manifest"]["config"])
        return self._cache[rid]

    def dataset_file(self, rid, fmt):
        self.store.get(rid, "dataset")
        names = {"csv": "data.csv", "parquet": "data.parquet", "manifest": "manifest.json"}
        if fmt not in names:
            raise ValueError("format must be csv, parquet or manifest")
        return self.store.folder(rid) / names[fmt]

    # ------------------------------------------------------------ PINN
    def train_pinn(self, name, config, project=None, dataset_id=None, progress=lambda *a: None, cancelled=lambda: False):
        cfg, data = pinn.PinnConfig(**config), None
        if cfg.w_data > 0:
            if not dataset_id:
                raise ValueError("a positive data weight needs a dataset")
            _, df, dc = self.dataset(dataset_id)
            tr = df[df.split == "train"]
            z = np.column_stack([np.full(len(tr), .5), np.full(len(tr), .5), tr.alpha1, tr.alpha2])
            data = (z, (tr.deflection * tr.plate_S / dc["pressure"]).to_numpy())
        net, hist, info = pinn.train(cfg, data, progress, cancelled)
        ev = pinn.evaluate_against_navier(net)
        rid = self.store.new_id("pinn")
        pinn.save(net, hist, info, self.store.folder(rid) / "model.pt")
        self.store.put("pinn", name, {**{k: v for k, v in info.items()},
                       "accuracy": {k: v for k, v in ev.items() if k != "cases"}}, project,
                       {"dataset": dataset_id} if data is not None else {}, {"history": hist, "evaluation": ev}, rid)
        return {"id": rid}

    def pinn_net(self, rid):
        key = ("pinn", rid)
        if key not in self._cache:
            self.store.get(rid, "pinn")
            self._cache[key] = pinn.load(self.store.folder(rid) / "model.pt")[0]
        return self._cache[key]

    def pinn_field(self, rid, a1, a2):
        if not (pinn.A_MIN <= a1 and pinn.A_MIN <= a2 and a1 + a2 <= 1):
            raise ValueError("need alpha1, alpha2 >= 0.01 and alpha1 + alpha2 <= 1")
        return pinn.field(self.pinn_net(rid), a1, a2)

    # ------------------------------------------------------------ surrogates
    def _with_pinn(self, df, dc, pinn_id):
        return ml.add_pinn_prior(df, self.pinn_net(pinn_id), dc["pressure"]) if pinn_id else df

    def train_models(self, dataset_id, model_ids, pinn_id=None, project=None, seed=0,
                     progress=lambda *a: None, cancelled=lambda: False):
        rec, df, dc = self.dataset(dataset_id)
        unknown = set(model_ids) - set(ml.available_models())
        if unknown or not model_ids:
            raise ValueError(f"unavailable models: {sorted(unknown)}" if unknown else "choose at least one model")
        if any(ml.SPECS[m].prior == "pinn" for m in model_ids) and not pinn_id:
            raise ValueError("PINN-based models need a trained PINN")
        df, out = self._with_pinn(df, dc, pinn_id), []
        for i, mid in enumerate(model_ids):
            if cancelled():
                raise D.Cancelled
            progress(i, len(model_ids), f"training {ml.SPECS[mid].name}")
            models, rep = ml.train_model(df, mid, seed)
            rid = self.store.new_id("model")
            with open(self.store.folder(rid) / "model.pkl", "wb") as f:
                pickle.dump(models, f)
            refs = {"dataset": dataset_id, "dataset_version": rec["summary"]["version"]}
            if ml.SPECS[mid].prior == "pinn":
                refs["pinn"] = pinn_id
            short = {t: {s: v[s] for s in ("val", "test", "ood") if s in v}
                     | {"cov90": {s: c[-1]["coverage"] for s, c in v["coverage"].items()}}
                     for t, v in rep["targets"].items()}
            self.store.put("model", ml.SPECS[mid].name, {
                "model": mid, "family": ml.SPECS[mid].family, "targets": short, "seed": seed,
                **{k: rep[k] for k in ("fit_seconds", "latency_ms", "size_bytes", "sizes")}}, project, refs, rep, rid)
            out.append(rid)
        progress(len(model_ids), len(model_ids))
        return {"ids": out}

    def models_for(self, dataset_id):
        """Newest trained instance of each model for a dataset."""
        seen = {}
        for r in self.store.list("model"):
            if r["refs"].get("dataset") == dataset_id:
                seen.setdefault(r["summary"]["model"], r)
        return [seen[m] for m in ml.SPECS if m in seen]

    def _load_models(self, rid):
        key = ("model", rid)
        if key not in self._cache:
            self.store.get(rid, "model")  # only artifacts this application wrote are unpickled
            with open(self.store.folder(rid) / "model.pkl", "rb") as f:
                self._cache[key] = pickle.load(f)
        return self._cache[key]

    def selection(self, dataset_id):
        """Best model per output by validation error. Test and OOD scores are never used to choose."""
        best = {}
        for r in self.models_for(dataset_id):
            for t, v in r["summary"]["targets"].items():
                e = v.get("val", {}).get("mape")
                if e is not None and (t not in best or e < best[t]["val_mape"]):
                    best[t] = {"record": r["id"], "model": r["summary"]["model"], "name": r["name"], "val_mape": e,
                               "test_mape": v["test"]["mape"], "pinn": r["refs"].get("pinn")}
        return best

    def _bundle(self, dataset_id):
        sel = self.selection(dataset_id)
        if not sel:
            raise ValueError("train surrogate models for this dataset first")
        models = {t: self._load_models(s["record"])[t] for t, s in sel.items()}
        pin = {s["pinn"] for s in sel.values() if s["pinn"]}
        return models, sel, pin

    def _features(self, dc, rows, pins):
        mat = Material.from_dict(dc["material"])
        pr = [D.plate_prior(PanelGeometry(dc["topology"], **r), mat, dc["pressure"]) for r in rows]
        df = pd.concat([pd.DataFrame(rows), pd.DataFrame(pr)], axis=1)
        if len(pins) > 1:
            raise ValueError("selected models use different PINNs; retrain them with one PINN")
        return self._with_pinn(df, dc, next(iter(pins), None))

    def predict(self, dataset_id, rows, level=0.9):
        _, df, dc = self.dataset(dataset_id)
        models, sel, pins = self._bundle(dataset_id)
        dom = ml.Domain(df[df.split == "train"], dc["bounds"])
        rows = [{k: (int(r[k]) if k in D.INTEGER else float(r[k])) for k in D.VARIABLES} for r in rows]
        return {"predictions": ml.predict_designs(models, dom, self._features(dc, rows, pins), level),
                "selection": sel, "level": level}

    def sweep(self, dataset_id, base, variable, points=17):
        """Prediction, interval and frame truth along one variable, through both box edges."""
        rec, _, dc = self.dataset(dataset_id)
        if variable not in D.VARIABLES:
            raise ValueError("unknown variable")
        lo, hi = rec["summary"]["ood_bounds"][variable]
        xs = np.unique(np.rint(np.linspace(lo, hi, points)).astype(int)) if variable in D.INTEGER \
            else np.linspace(lo, hi, points)
        rows, truth, mat = [], [], Material.from_dict(dc["material"])
        for x in xs:
            r = {**{k: base[k] for k in D.VARIABLES}, variable: x.item()}
            try:
                truth.append(analyze(PanelGeometry(dc["topology"], **r), mat, LoadCase(dc["pressure"]))["outputs"])
                rows.append(r)
            except ValueError:
                continue
        if not rows:
            raise ValueError("no feasible geometry along this sweep")
        p = self.predict(dataset_id, rows)
        return {"variable": variable, "x": [r[variable] for r in rows], "bounds": dc["bounds"][variable],
                "truth": truth, **p}

    def learning_curve(self, dataset_id, model_ids, target, pinn_id=None, project=None,
                       progress=lambda *a: None, cancelled=lambda: False):
        _, df, dc = self.dataset(dataset_id)
        model_ids = [m for m in model_ids if target in ml.supported_targets(m)]
        rows = ml.learning_curve(self._with_pinn(df, dc, pinn_id), model_ids, target, progress=progress)
        return {"id": self.store.put("curve", f"Learning curve: {target}", {"target": target, "models": model_ids},
                                     project, {"dataset": dataset_id, "pinn": pinn_id}, {"rows": rows})}

    # ------------------------------------------------------------ optimization
    def optimize(self, dataset_id, config, project=None, progress=lambda *a: None, cancelled=lambda: False):
        cfg = optimize.OptimizeConfig(**{**config, "objectives": tuple(config.get("objectives", ("mass", "deflection")))})
        rec, _, dc = self.dataset(dataset_id)
        models = sel = net = None
        if cfg.evaluator == "surrogate":
            models, sel, pins = self._bundle(dataset_id)
            net = self.pinn_net(next(iter(pins))) if pins else None
        r = optimize.run(cfg, dc["topology"], dc["material"], dc["pressure"], dc["bounds"], models, net,
                         progress, cancelled)
        r["selection"] = sel
        front = [c for c in r["candidates"] if c["pareto"]]
        rid = self.store.put("optimization", f"{' vs '.join(cfg.objectives)}: {len(front)} Pareto candidates", {
            "objectives": cfg.objectives, "pareto": len(front), "candidates": len(r["candidates"]),
            "rejected_by_frame": r["rejected_by_frame"], "hypervolume": r.get("hypervolume"),
            "evaluations": r["evaluations"], "search_seconds": r["search_seconds"], "seed": cfg.seed}, project,
            {"dataset": dataset_id, "dataset_version": rec["summary"]["version"],
             "models": sorted({s["record"] for s in (sel or {}).values()})}, r)
        return {"id": rid}

    def _candidate(self, oid, cid):
        r = self.store.get(oid, "optimization", body=True)["body"]
        for c in r["candidates"]:
            if c["id"] == cid:
                return r, c
        raise NotFound(cid)

    def robustness(self, oid, cid, project=None, samples=60, progress=lambda *a: None, cancelled=lambda: False):
        r, c = self._candidate(oid, cid)
        cfg = optimize.OptimizeConfig(**{**r["config"], "objectives": tuple(r["config"]["objectives"])})
        res = optimize.robustness(c["design"], r["topology"], r["material"], r["pressure"], cfg, samples,
                                  progress=progress, cancelled=cancelled)
        return {"id": self.store.put("robustness", f"Robustness of {cid}",
                                     {"candidate": cid, "feasible_fraction": res["feasible_fraction"],
                                      "ci95": res["feasible_ci95"], "samples": samples},
                                     project, {"optimization": oid}, res)}

    def candidates_csv(self, oid):
        r = self.store.get(oid, "optimization", body=True)["body"]
        rows = [{"id": c["id"], "feasible": c["feasible"], "pareto": c["pareto"], **c["design"],
                 **{f"{k} [{OUTPUTS[k][0]}]": v for k, v in c["outputs"].items()},
                 **{f"violation_{k}": v for k, v in c["violations"].items()}} for c in r["candidates"]]
        return pd.DataFrame(rows).to_csv(index=False)

    # ------------------------------------------------------------ meta
    def meta(self):
        from .core.geometry import LIMITS, TOPOLOGIES
        return {"outputs": {k: {"unit": u, "description": d, "path": p} for k, (u, d, p) in OUTPUTS.items()},
                "variables": D.VARIABLES, "units": D.UNITS, "topologies": TOPOLOGIES, "limits": LIMITS,
                "default_bounds": D.DEFAULT_BOUNDS, "models": [
                    {**asdict(ml.SPECS[m]), "targets": ml.supported_targets(m)} for m in ml.available_models()],
                "objectives": list(optimize.OBJECTIVES)}
