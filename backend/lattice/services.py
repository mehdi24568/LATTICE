"""Application services: every calculation the UI, CLI and tests use, with persistence."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import pickle
import platform
import re
import shutil
import sys
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from . import SOLVER_VERSION, __version__
from . import data as D
from . import experiments as X
from . import ml, optimize, pinn, validation, verification
from .core import export as cad
from .core import solid
from .core.coupons import specimen
from .core.geometry import PanelGeometry
from .core.materials import LIBRARY, Material
from .core.panel import OUTPUTS, LoadCase, analyze, config_dict, mesh_study
from .research import Research
from .store import Jobs, NotFound, Store

SAMPLE = {
    "name": "Equipment shelf panel",
    "description": "Lightweight aluminium panel, 0.7 x 0.6 m, carrying 2 kPa on simply supported edges.",
    "design": {"geometry": {"topology": "orthogrid", "length": 0.7, "width": 0.6, "nx": 7, "ny": 6,
                            "strut_width": 0.004, "depth": 0.015},
               "material_id": "al6061t6", "load": {"pressure": 2000.0, "support": "simply_supported"}},
}

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "experiments" / "talca-pla-beams"


class Services(Research):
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
        old = self.store.get(rid, "project")["summary"] if rid else {}
        if old and not self.revisions(rid):  # projects saved before revisions existed keep their first design
            self._revise(rid, old["design"], 1)
        rid = self.store.put("project", name.strip()[:120] or "Untitled", {
            "description": description[:2000], "design": design, "sample": old.get("sample", False)}, rid=rid)
        past = self.revisions(rid)
        if not past or past[0]["summary"]["design"] != design:
            self._revise(rid, design, past[0]["summary"]["number"] + 1 if past else 1)
        return self.store.get(rid, "project")

    def _revise(self, project, design, number):
        return self.store.put("revision", f"Revision {number}", {"design": design, "number": number}, project)

    def revisions(self, project):
        """Saved designs of a project, newest first. A revision is never changed after it is written."""
        return sorted(self.store.list("revision", project, 10**6), key=lambda r: -r["summary"]["number"])

    def history(self, project):
        """Everything recorded under a project, newest first, with the inputs each result came from."""
        self.store.get(project, "project")
        rev = self.revisions(project)
        number = lambda d: next((r["summary"]["number"] for r in rev if r["summary"]["design"] == d), None)
        rows = [{k: r[k] for k in ("id", "kind", "name", "created", "refs")}
                | {"revision": number(r["summary"].get("design")), "solver": r["summary"].get("solver") or
                   (r["summary"].get("diagnostics") or {}).get("solver")} for r in self.store.list(project=project)]
        return {"revisions": rev, "records": rows}

    def backup(self):
        return self.store.backup(self.store.home / "backups" / f"lattice-{time.strftime('%Y%m%d-%H%M%S')}.zip")

    def sample_project(self):
        for p in self.store.list("project"):
            if p["summary"].get("sample"):
                return p
        rid = self.store.put("project", SAMPLE["name"], {
            "description": SAMPLE["description"], "design": SAMPLE["design"], "sample": True})
        self._revise(rid, SAMPLE["design"], 1)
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
                       "designs_per_second", "workers")} | {"config": man["config"], "ood_bounds": man["ood_bounds"],
                          "evidence": "SYNTHETIC_DEMO"},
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
        models = sel = net = domain = None
        if cfg.evaluator == "surrogate":
            models, sel, pins = self._bundle(dataset_id)
            net = self.pinn_net(next(iter(pins))) if pins else None
            table = self.dataset(dataset_id)[1]
            domain = ml.Domain(table[table.split == "train"], dc["bounds"])
        r = optimize.run(cfg, dc["topology"], dc["material"], dc["pressure"], dc["bounds"], models, net,
                         progress, cancelled, domain)
        r["selection"] = sel
        front = [c for c in r["candidates"] if c["pareto"]]
        rid = self.store.put("optimization", f"{' vs '.join(cfg.objectives)}: {len(front)} Pareto candidates", {
            "objectives": cfg.objectives, "pareto": len(front), "candidates": len(r["candidates"]),
            "rejected_by_frame": r["rejected_by_frame"], "hypervolume": r.get("hypervolume"),
            "evaluations": r["evaluations"], "search_seconds": r["search_seconds"], "seed": cfg.seed}, project,
            {"dataset": dataset_id, "dataset_version": rec["summary"]["version"],
             "models": sorted({s["record"] for s in (sel or {}).values()})}, r)
        return {"id": rid}

    def candidate(self, oid, cid):
        r = self.store.get(oid, "optimization", body=True)["body"]
        for c in r["candidates"]:
            if c["id"] == cid:
                return r, c
        raise NotFound(cid)

    def robustness(self, oid, cid, project=None, samples=60, progress=lambda *a: None, cancelled=lambda: False):
        r, c = self.candidate(oid, cid)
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

    # ------------------------------------------------------------ measured data
    def _incoming(self):
        return self.store.home / "incoming"

    def receive(self, name, data: bytes):
        """Keep an uploaded measurement file until its import is accepted, and describe its content."""
        name = Path(name.replace("\\", "/")).name
        suffix = Path(name).suffix.lower()
        if suffix not in (".csv", ".tsv", ".txt", ".xlsx"):
            raise ValueError("supported measurement files are .csv, .tsv, .txt and .xlsx")
        if not data:
            raise ValueError("the file is empty")
        if len(data) > X.MAX_BYTES:
            raise ValueError(f"files are limited to {X.MAX_BYTES // 10**6} MB")
        token = hashlib.sha256(data).hexdigest() + suffix
        p = self._incoming() / token
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return {"token": token, "name": name, "bytes": len(data), "sha256": token[:64], **X.inspect(p)}

    def _received(self, s):
        t = str(s.get("file") or "")
        p = self._incoming() / t
        if not re.fullmatch(r"[0-9a-f]{64}\.(csv|tsv|txt|xlsx)", t) or not p.exists():
            raise ValueError("choose the measurement file again; it is no longer held")
        return p

    def check_experiment(self, payload):
        return X.report(X.prepare(payload, self._received))

    def add_experiment(self, payload, project=None, accept_warnings=False):
        p = X.prepare(payload, self._received)
        if p["warnings"] and not accept_warnings:
            raise ValueError(f"this import has {len(p['warnings'])} warnings; review and accept them first")
        rid = X.save(self.store, p, project, payload.get("name"))
        for s in payload["series"]:
            self._received(s).unlink(missing_ok=True) if (self._incoming() / str(s["file"])).exists() else None
        return self.store.get(rid, body=True)

    def example_experiment(self):
        """The published beams shipped with LATTICE, imported once through the same checks as any other file."""
        for r in self.store.list("experiment"):
            if r["summary"].get("example") == "talca-pla-beams":
                return self.store.get(r["id"], body=True)
        doc = json.loads((EXAMPLE / "experiment.json").read_text("utf-8"))
        p = X.prepare(doc, lambda s: EXAMPLE / Path(s["file"]).name)
        return self.store.get(X.save(self.store, p, extra={"example": "talca-pla-beams"}), body=True)

    def _measurements(self, rid):
        key = ("experiment", rid)
        if key not in self._cache:
            rec = self.store.get(rid, "experiment", body=True)
            df = pd.read_parquet(self.store.folder(rid) / "measurements.parquet")
            self._cache[key] = (rec, {k: g for k, g in df.groupby("specimen", sort=False)})
        return self._cache[key]

    def experiment_curves(self, rid):
        """Thinned curves and the measured properties of every specimen."""
        rec, tables = self._measurements(rid)
        out = []
        for s in rec["body"]["series"]:
            for i in s["specimens"]:
                t = tables[i]
                try:
                    m = validation.measure(t[s["x"]], t[s["y"]])
                except ValueError as e:
                    m = {"error": str(e)}
                out.append({"specimen": i, "series": s["id"], "x": s["x"], "y": s["y"], "curve": X.thin(t, s["x"], s["y"]), "measured": m})
        return {"id": rid, "curves": out}

    def experiment_csv(self, rid):
        self.store.get(rid, "experiment")
        df = pd.read_parquet(self.store.folder(rid) / "measurements.parquet")
        return df[["specimen", *[c for c in df if c != "specimen"]]].rename(
            columns={k: f"{k}_{u}" for k, u in X.SI.items() if u != "-"}).to_csv(index=False)

    def validate(self, config, project=None, progress=lambda *a: None, cancelled=lambda: False):
        c = {"nu": 0.35, "nu_half": 0.05, "strut_tolerance": 0.0, "window": validation.WINDOW, "solid": False, "specimens": None, **config}
        rec, tables = self._measurements(c["experiment"])
        body = rec["body"]
        series, records = {s["id"]: s for s in body["series"]}, {s["id"]: s for s in body["specimens"]}
        if c["series"] not in series:
            raise ValueError("choose a test series")
        test = series[c["series"]]
        ids = c["specimens"] or test["specimens"]
        if set(ids) - set(test["specimens"]):
            raise ValueError("a chosen specimen is not in the test series")
        if not 0 < c["nu"] < 0.5 or not 0 <= c["nu_half"] <= 0.2 or not 0 <= c["strut_tolerance"] <= 0.01:
            raise ValueError("Poisson's ratio, its range or the size tolerance is out of range")
        curve = lambda i: (tables[i][series[records[i]["series"]]["x"]], tables[i][series[records[i]["series"]]["y"]])
        cal, progress_note = c.get("calibration") or {}, "calibrating"
        progress(0, 3, progress_note)
        if cal.get("series"):
            items = []
            for k in cal["series"]:
                s = series.get(k)
                if s is None or not s["model"]:
                    raise ValueError("a calibration series needs a specimen model")
                if (s.get("material") or "") != (test.get("material") or ""):
                    raise ValueError(f"calibration material {s.get('material')!r} differs from the tested material {test.get('material')!r}")
                items += [(i, s.get("orientation") or s["name"], specimen(s["model"], records[i]["geometry"]), *curve(i)) for i in s["specimens"]]
            if {i[0] for i in items} & set(ids):
                raise ValueError("a specimen used for calibration cannot also be tested")
            calibration = validation.calibrate(items, c["nu"], c["window"])
        else:
            if cal.get("material_id"):
                m = self.material(cal["material_id"])
                if m.kind != "isotropic":
                    raise ValueError("laminate materials are not supported in the Validation Lab yet; the specimen models are isotropic")
                cal = {**cal, "modulus": m.E, "source": f"{m.name}: {m.source}"}
            if not cal.get("modulus") or cal["modulus"] <= 0:
                raise ValueError("choose calibration specimens, or enter a modulus with its source")
            if not str(cal.get("source") or "").strip():
                raise ValueError("an entered modulus needs its source")
            u = cal.get("relative_uncertainty")
            if u is None or not 0 <= u <= 1:
                raise ValueError("an entered modulus needs its relative standard uncertainty (0 to 1)")
            calibration = {"modulus": float(cal["modulus"]), "relative_uncertainty": float(u), "source": cal["source"]}
        sol = None
        if c["solid"] and test["model"] == "lattice_beam":
            progress(1, 3, "3D solid model, about half a minute")
            sol = solid.solve_cubic_beam(specimen("lattice_beam", test["description"]["geometry"]), c["nu"])
        progress(2, 3, "comparing")
        r = validation.run(test, [records[i] for i in ids], curve, calibration, body["metadata"], nu=c["nu"], nu_half=c["nu_half"],
                           strut_tol=c["strut_tolerance"], window=tuple(c["window"]), solid=sol)
        r |= {"calibration": calibration, "config": c, "series": {k: test[k] for k in ("id", "name", "x", "y", "material", "manufacturing", "loading", "notes")},
              "source": {**{k: body["metadata"][k] for k in ("title", "source_url", "authors", "licence", "version", "known_issues", "measurement_method")},
                         "evidence": rec["summary"]["evidence"], "content": rec["summary"]["version"]},
              "curves": {i: X.thin(tables[i], test["x"], test["y"]) for i in ids},
              "software": {"version": __version__, "solver": SOLVER_VERSION}}
        roles = {"calibration": [q["specimen"] for q in calibration.get("specimens", [])], "test": list(ids)}
        r["roles"] = roles
        name = c.get("name") or f"{test['name']}: {'no model' if r['prediction'] is None else f'{100 * r['errors']['stiffness_error']:+.0f}% stiffness'}"
        rid = self.store.put("validation", name[:160], {
            "evidence": rec["summary"]["evidence"], "series": test["name"], "specimens": len(ids), "status": r["applicability"]["status"],
            "stiffness_error": (r["errors"] or {}).get("stiffness_error"), "coverage": (r["errors"] or {}).get("coverage"),
            "modulus": calibration["modulus"], "solver": SOLVER_VERSION}, project,
            {"experiment": rec["id"], "experiment_version": rec["summary"]["version"]}, r)
        progress(3, 3)
        return {"id": rid}

    # ------------------------------------------------------------ meta
    def meta(self):
        from .core.geometry import LIMITS, TOPOLOGIES
        return {"outputs": {k: {"unit": u, "description": d, "path": p} for k, (u, d, p) in OUTPUTS.items()},
                "variables": D.VARIABLES, "units": D.UNITS, "topologies": TOPOLOGIES, "limits": LIMITS,
                "default_bounds": D.DEFAULT_BOUNDS, "models": [
                    {**asdict(ml.SPECS[m]), "targets": ml.supported_targets(m)} for m in ml.available_models()],
                "objectives": list(optimize.OBJECTIVES), "evidence": X.EVIDENCE,
                "experiment_units": X.UNITS, "specimen_models": X.MODELS, "metrics": validation.METRICS}
