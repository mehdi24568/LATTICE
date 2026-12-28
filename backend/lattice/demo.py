"""Guided demo: a separate workspace filled from the study stored in examples/composite-panel.

The study was calculated by this software and is kept as JSON, CSV and network weights. Fitted scikit-learn
models are not stored there, because loading them would mean running pickled code from the repository. They are
rebuilt on the user's computer from the stored designs and kernel parameters, which takes seconds, and the
resulting test errors are compared with the stored ones.

The demo lives in <results folder>/demo with its own database, so it cannot touch the user's projects.
"""
from __future__ import annotations

import json
import pickle
import shutil
import stat
import threading
import time
from pathlib import Path

import pandas as pd

from . import SOLVER_VERSION, __version__, ml, pinn
from .data import Cancelled, DatasetConfig, fingerprint
from .services import Services
from .store import clean

BUNDLE = Path(__file__).resolve().parents[2] / "examples" / "composite-panel"
OWN = ("artifacts", "incoming", "lattice.db", "lattice.db-wal", "lattice.db-shm", "demo.json")  # all a reset removes


class NotStarted(RuntimeError):
    pass


def _short(o):
    """Nine significant digits are far below any model error and keep the study small. Settings stay exact, because the
    dataset version is computed from them."""
    if isinstance(o, dict):
        return {k: v if k == "config" else _short(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_short(v) for v in o]
    return float(f"{o:.9g}") if isinstance(o, float) else o


def export_study(svc, ids: dict, problem: dict, out: Path, computer: str):
    """Write the records in `ids` ({kind: id or list of ids}) as the study that `Demo` loads."""
    out = Path(out)
    (out / "records").mkdir(parents=True, exist_ok=True)
    for old in (out / "records").glob("*.json"):
        old.unlink()
    rows, tag = [], {"date": time.strftime("%Y-%m-%d"), "computer": computer, "version": __version__,
                     "solver": SOLVER_VERSION}
    for v in ids.values():
        for rid in v if isinstance(v, list) else [v]:
            r = svc.store.get(rid, body=True)
            body = r.pop("body")
            r.pop("project")
            r["summary"]["precomputed"] = tag
            rows.append(r)
            if body is not None:
                (out / "records" / f"{rid}.json").write_text(json.dumps(_short(clean(body)), separators=(",", ":")), "utf-8")
    shutil.copy(svc.store.folder(ids["dataset"]) / "data.csv", out / "dataset.csv")
    net, hist, info = pinn.load(svc.store.folder(ids["pinn"]) / "model.pt")
    pinn.save(net, hist, info, out / "pinn.pt")
    (out / "study.json").write_text(json.dumps(
        {"problem": problem, "calculated": tag, "ids": ids, "records": _short(clean(rows))}, indent=1) + "\n", "utf-8")


class Demo:
    """Behaves like `Services` once started; every other attribute is passed on to them."""

    def __init__(self, home: Path, bundle: Path = BUNDLE):
        self.home, self.bundle, self._svc, self._lock = Path(home) / "demo", Path(bundle), None, threading.RLock()

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return getattr(self._open(), name)

    def _open(self, create=False) -> Services:
        with self._lock:
            if self._svc is None:
                if not create and not (self.home / "demo.json").exists():
                    raise NotStarted("start the demo first")
                self._svc = Services(self.home)
            return self._svc

    def close(self):
        with self._lock:
            if self._svc is not None:
                self._svc.close()
                self._svc = None

    # ------------------------------------------------------------ study
    @property
    def _study(self):
        return json.loads((self.bundle / "study.json").read_text("utf-8"))

    def _fill(self, svc, study):
        """Copy the stored study into the demo workspace after checking that the dataset is the one it names."""
        pid = None
        for r in sorted(study["records"], key=lambda r: r["kind"] != "project"):
            rid, kind = r["id"], r["kind"]
            f = self.bundle / "records" / f"{rid}.json"
            body = json.loads(f.read_text("utf-8")) if f.exists() else None
            if kind == "dataset":
                df = pd.read_csv(self.bundle / "dataset.csv",
                                 dtype={"error": str, "warnings": str}).fillna({"error": "", "warnings": ""})
                if fingerprint(df, DatasetConfig(**r["summary"]["config"])) != r["summary"]["version"]:
                    raise ValueError("the demo dataset was changed: its content does not match its recorded version")
                to = svc.store.folder(rid)
                shutil.copy(self.bundle / "dataset.csv", to / "data.csv")
                df.to_parquet(to / "data.parquet", index=False)
                (to / "manifest.json").write_text(json.dumps({"id": rid, **body["manifest"]}, indent=2), "utf-8")
            if kind == "pinn":
                shutil.copy(self.bundle / "pinn.pt", svc.store.folder(rid) / "model.pt")
            svc.store.put(kind, r["name"], r["summary"], pid, r["refs"], body, rid, r["created"])
            pid = rid if kind == "project" else pid
        (self.home / "demo.json").write_text(json.dumps({"study": study["calculated"], "ids": study["ids"]}), "utf-8")

    def start(self):
        """Prepare the demo workspace if needed. Changes made in an earlier visit are kept."""
        with self._lock:
            study, mark = self._study, self.home / "demo.json"
            if not mark.exists() or json.loads(mark.read_text("utf-8")).get("study") != study["calculated"]:
                self._clear()
                self._fill(self._open(create=True), study)
            svc = self._open()
            if self._unfitted(svc, study) and not self._fit_job(svc, ("queued", "running")):
                svc.jobs.submit("fit", "Rebuild the prediction models on this computer",
                                lambda p, c: self._fit(svc, study, p, c), study["ids"]["project"])
            return self.state()

    def reset(self):
        """Return to the stored study. Only files the demo created are removed; exported files stay."""
        with self._lock:
            self._clear()
            return self.start()

    def _clear(self):
        svc = self._svc
        if svc is None and (self.home / "lattice.db").exists():
            svc = self._svc = Services(self.home)
        if svc is not None:
            svc.jobs.stop(60)
            if svc.jobs.thread.is_alive():
                raise ValueError("a demo calculation is still stopping; try again in a moment")
            self.close()
        for n in OWN:
            p = self.home / n
            if p.is_dir():
                for q in p.rglob("original/*"):  # imported measurement files are stored read-only
                    q.chmod(stat.S_IWRITE)
                shutil.rmtree(p)
            else:
                p.unlink(missing_ok=True)

    # ------------------------------------------------------------ prediction models
    def _unfitted(self, svc, study):
        chosen = {s["record"] for s in svc.selection(study["ids"]["dataset"]).values()}
        return sorted(r for r in chosen if not (svc.store.folder(r) / "model.pkl").exists())

    @staticmethod
    def _fit_job(svc, status):
        return next((j for j in svc.store.jobs() if j["kind"] == "fit" and j["status"] in status), None)

    def _fit(self, svc, study, progress, cancelled):
        """Rebuild the models the study chose and measure how far their test errors move from the stored ones."""
        ds, t0, moved = study["ids"]["dataset"], time.perf_counter(), 0.0
        _, df, dc = svc.dataset(ds)
        df = svc._with_pinn(df, dc, study["ids"]["pinn"])
        todo = self._unfitted(svc, study)
        for i, rid in enumerate(todo):
            if cancelled():
                raise Cancelled
            r = svc.store.get(rid, "model", body=True)
            kernels = {t: v["kernel"] for t, v in r["body"]["targets"].items() if v.get("kernel")}
            progress(i, len(todo), r["name"])
            models, rep = ml.train_model(df, r["summary"]["model"], r["summary"]["seed"], kernels)
            for t, v in rep["targets"].items():
                moved = max(moved, abs(v["test"]["mape"] - r["summary"]["targets"][t]["test"]["mape"]))
            f = svc.store.folder(rid) / "model.pkl"
            f.with_suffix(".tmp").write_bytes(pickle.dumps(models))
            f.with_suffix(".tmp").replace(f)
        progress(len(todo), len(todo))
        return {"models": len(todo), "seconds": time.perf_counter() - t0, "largest_test_error_change": moved}

    # ------------------------------------------------------------ status
    def state(self):
        out = {"available": (self.bundle / "study.json").exists(), "started": (self.home / "demo.json").exists()}
        if not (out["available"] and out["started"]):
            return out
        svc, study = self._open(), self._study
        return {**out, "problem": study["problem"], "calculated": study["calculated"], "ids": study["ids"],
                "fitted": not self._unfitted(svc, study), "fit": self._fit_job(svc, ("queued", "running", "done", "failed"))}
