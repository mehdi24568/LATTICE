"""HTTP API on the loopback interface. Presentation-free: everything delegates to Services."""
from __future__ import annotations

import hmac
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from . import analyst, report
from .demo import Demo, NotStarted
from .experiments import integrity
from .services import Services
from .store import NotFound, clean

log = logging.getLogger("lattice")


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Geometry(Body):
    topology: Literal["orthogrid", "diagrid", "trigrid", "xgrid"]
    length: float
    width: float
    nx: int
    ny: int
    strut_width: float
    depth: float


class Load(Body):
    pressure: float
    support: Literal["simply_supported", "clamped"] = "simply_supported"


class Design(Body):
    geometry: Geometry
    material_id: str
    load: Load


class ProjectIn(Body):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    design: Design


class MaterialIn(Body):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["isotropic", "laminate"]
    density: float
    E: float | None = None
    nu: float | None = None
    yield_strength: float | None = None
    ply: dict[str, float] | None = None
    layup: list[float] = []
    source: str = ""


class GeometryIn(Body):
    geometry: Geometry
    material_id: str


class ExportIn(GeometryIn):
    format: Literal["stl", "step", "json"]


class SimIn(Body):
    design: Design
    project: str | None = None


class DatasetIn(Body):
    name: str = Field(min_length=1, max_length=120)
    project: str | None = None
    material_id: str
    topology: Literal["orthogrid", "diagrid", "trigrid", "xgrid"]
    pressure: float = Field(gt=0, le=1e7)
    samples: int = 300
    ood_samples: int = 60
    method: Literal["lhs", "sobol"] = "lhs"
    seed: int = Field(7, ge=0, lt=2**31)
    bounds: dict[str, tuple[float, float]] | None = None


class PinnIn(Body):
    name: str = "Plate PINN"
    project: str | None = None
    dataset: str | None = None
    config: dict[str, float | int | bool | str] = {}


class TrainIn(Body):
    dataset: str
    models: list[str]
    pinn: str | None = None
    project: str | None = None
    seed: int = 0


class CurveIn(Body):
    dataset: str
    models: list[str]
    target: str = "deflection"
    pinn: str | None = None
    project: str | None = None


class PredictIn(Body):
    dataset: str
    designs: list[dict[str, float]] = Field(max_length=500)
    level: float = Field(0.9, ge=0.5, le=0.95)


class SweepIn(Body):
    dataset: str
    base: dict[str, float]
    variable: str


class OptimizeIn(Body):
    dataset: str
    project: str | None = None
    config: dict = {}


class RobustIn(Body):
    candidate: str
    project: str | None = None
    samples: int = Field(60, ge=20, le=500)


class CalibrationIn(Body):
    series: list[str] = []
    modulus: float | None = None
    material_id: str | None = None
    relative_uncertainty: float | None = None
    source: str = ""


class ValidationIn(Body):
    experiment: str
    series: str
    specimens: list[str] | None = None
    calibration: CalibrationIn
    nu: float = 0.35
    nu_half: float = 0.05
    strut_tolerance: float = 0.0
    window: tuple[float, float] = (0.2, 0.4)
    solid: bool = False
    name: str | None = Field(None, max_length=160)
    project: str | None = None


class ExperimentIn(Body):
    evidence: Literal["PUBLIC_EXPERIMENTAL", "USER_EXPERIMENTAL"]
    metadata: dict
    series: list[dict] = Field(min_length=1, max_length=60)
    name: str | None = Field(None, max_length=160)
    project: str | None = None
    accept_warnings: bool = False


class ReportIn(Body):
    title: str = Field(min_length=1, max_length=160)
    project: str | None = None
    records: dict[Literal["project", "simulation", "dataset", "pinn", "optimization", "robustness", "verification", "validation", "plan"], str]
    model: str | None = None
    candidates: list[str] = Field([], max_length=3)


class CompareIn(Body):
    design: dict[str, float]


class SimPlanIn(Body):
    count: int = Field(10, ge=1, le=100)
    strategy: Literal["information", "uncertainty", "coverage", "random"] = "information"
    outputs: list[str] = Field(["deflection", "strength_index"], min_length=1, max_length=6)
    min_strut: float | None = Field(None, gt=0)
    project: str | None = None


class TestPlanIn(Body):
    goal: Literal["modulus", "strut_size", "joint_stiffness", "all"] = "joint_stiffness"
    count: int = Field(3, ge=1, le=10)
    replicates: int = Field(5, ge=2, le=30)
    beliefs: dict[Literal["modulus", "strut_size", "joint_stiffness", "scatter", "model"], float] = {}
    limits: dict[Literal["min_strut", "max_length", "max_depth"], float] = {}
    costs: dict[str, float] | None = None
    nu: float = 0.35
    project: str | None = None


class DecisionIn(Body):
    verdict: Literal["approved", "rejected"]
    accepted: list[str] = Field([], max_length=200)
    note: str = Field("", max_length=2000)
    project: str | None = None


class PreferencesIn(Body):
    theme: Literal["system", "light", "dark"] = "system"


class ExplainIn(Body):
    records: dict[Literal["simulation", "dataset", "pinn", "optimization"], str]
    question: str = ""
    model: str | None = None
    url: str = analyst.DEFAULT_URL


def routes(svc) -> APIRouter:
    """The complete interface of one workspace: the user's own results, or the demo."""
    r = APIRouter()
    ok = lambda v: JSONResponse(clean(v))
    get, post = r.get, r.post

    @get("/system")
    def system():
        return ok(svc.system())

    @get("/meta")
    def meta():
        return ok(svc.meta())

    @get("/materials")
    def materials():
        return ok(svc.materials())

    @post("/materials")
    def add_material(b: MaterialIn):
        return ok(svc.add_material(b.model_dump()))

    @get("/records")
    def records(kind: str | None = None, project: str | None = None, limit: int = 200):
        return ok(svc.store.list(kind, project, min(limit, 1000)))

    @get("/records/{rid}")
    def record(rid: str):
        return ok(svc.store.get(rid, body=True))

    @post("/projects")
    def new_project(b: ProjectIn):
        return ok(svc.save_project(b.name, b.design.model_dump(), b.description))

    @post("/projects/sample")
    def sample():
        return ok(svc.sample_project())

    @r.put("/projects/{rid}")
    def save_project(rid: str, b: ProjectIn):
        return ok(svc.save_project(b.name, b.design.model_dump(), b.description, rid))

    @get("/projects/{rid}/history")
    def history(rid: str):
        return ok(svc.history(rid))

    @post("/backup")
    def backup():
        return job("backup", "Back up all results", lambda p, c: svc.backup())

    @post("/experiments/files")
    async def experiment_file(request: Request, name: str):
        return ok(svc.receive(name, await request.body()))

    @post("/experiments/example")
    def experiment_example():
        return ok(svc.example_experiment())

    @post("/experiments/check")
    def experiment_check(b: ExperimentIn):
        return ok(svc.check_experiment(b.model_dump()))

    @post("/experiments")
    def experiment(b: ExperimentIn):
        return ok(svc.add_experiment(b.model_dump(exclude={"project", "accept_warnings"}), b.project, b.accept_warnings))

    @get("/experiments/{rid}/curves")
    def experiment_curves(rid: str):
        return ok(svc.experiment_curves(rid))

    @get("/experiments/{rid}/integrity")
    def experiment_integrity(rid: str):
        return ok(integrity(svc.store, rid))

    @get("/experiments/{rid}/measurements.csv")
    def experiment_csv(rid: str):
        return PlainTextResponse(svc.experiment_csv(rid), media_type="text/csv")

    @post("/validations")
    def validations(b: ValidationIn):
        svc.store.get(b.experiment, "experiment")
        c = b.model_dump(exclude={"project"})
        return job("validation", "Compare model with measurements", lambda p, x: svc.validate(c, b.project, p, x), b.project)

    @post("/geometry")
    def geometry(b: GeometryIn):
        return ok(svc.geometry(b.geometry.model_dump(), b.material_id))

    @post("/geometry/mesh")
    def mesh(b: Geometry):
        return Response(svc.geometry_mesh(b.model_dump()), media_type="application/octet-stream")

    @post("/geometry/export")
    def export(b: ExportIn):
        return ok(svc.export_geometry(b.geometry.model_dump(), b.material_id, b.format))

    @post("/simulate")
    def simulate(b: SimIn):
        return ok(svc.simulate(b.design.model_dump(), b.project))

    @post("/simulate/mesh-study")
    def study(b: SimIn):
        return ok(svc.mesh_study(b.design.model_dump()))

    def job(kind, title, fn, project=None):
        return ok(svc.jobs.submit(kind, title, fn, project))

    @post("/simulate/solid-check")
    def solid_check(b: SimIn):
        d = b.design.model_dump()
        return job("solid", "3D solid check", lambda p, c: svc.solid_check(d, p, c), b.project)

    @post("/verification")
    def verify():
        return job("verification", "Numerical verification suite", lambda p, c: svc.verify(None, p, c))

    @post("/datasets")
    def datasets(b: DatasetIn):
        from .data import DEFAULT_BOUNDS, DatasetConfig
        cfg = {k: getattr(b, k) for k in ("topology", "pressure", "samples", "ood_samples", "method", "seed")}
        cfg |= {"material": svc.material(b.material_id).to_dict(), "bounds": b.bounds or dict(DEFAULT_BOUNDS)}
        DatasetConfig(**cfg)  # validate before queueing
        return job("dataset", f"Dataset: {b.name}", lambda p, c: svc.make_dataset(b.name, cfg, b.project, p, c), b.project)

    @get("/datasets/{rid}/rows")
    def rows(rid: str):
        _, df, _ = svc.dataset(rid)
        return Response(df.to_json(orient="records", double_precision=10), media_type="application/json")

    @get("/datasets/{rid}/file/{fmt}")
    def dataset_file(rid: str, fmt: str):
        p = svc.dataset_file(rid, fmt)
        return FileResponse(p, filename=f"{rid}-{p.name}")

    @get("/datasets/{rid}/models")
    def dataset_models(rid: str):
        return ok({"models": svc.models_for(rid), "selection": svc.selection(rid)})

    @get("/datasets/{rid}/cards")
    def dataset_cards(rid: str):
        return ok(svc.cards(rid))

    @get("/credibility")
    def credibility():
        return ok(svc.credibility())

    @post("/datasets/{rid}/compare")
    def compare(rid: str, b: CompareIn):
        if set(b.design) != {"length", "width", "nx", "ny", "strut_width", "depth"}:
            raise ValueError("a design needs length, width, nx, ny, strut_width and depth")
        return ok(svc.compare(rid, b.design))

    @post("/datasets/{rid}/consistency")
    def consistency(rid: str):
        svc.store.get(rid, "dataset")
        return job("consistency", "Check models against physical rules", lambda p, c: {"dataset": rid, **svc.consistency(rid, progress=p, cancelled=c)})

    @post("/datasets/{rid}/plan")
    def plan_simulations(rid: str, b: SimPlanIn):
        svc.store.get(rid, "dataset")
        return job("plan", "Propose simulations", lambda p, c: svc.plan_simulations(rid, **b.model_dump(), progress=p, cancelled=c), b.project)

    @post("/experiments/{rid}/plan")
    def plan_tests(rid: str, b: TestPlanIn):
        svc.store.get(rid, "experiment")
        return job("plan", "Propose tests", lambda p, c: svc.plan_tests(rid, **b.model_dump(), progress=p, cancelled=c), b.project)

    @get("/decisions/{subject}")
    def decisions(subject: str):
        return ok(svc.decisions(subject))

    @post("/decisions/{subject}")
    def decide(subject: str, b: DecisionIn):
        """Approved simulations start at once. Approved tests and designs are only recorded."""
        d = svc.decide(subject, b.verdict, b.accepted, b.note, b.project)
        s = svc.store.get(subject)
        run = b.verdict == "approved" and s["kind"] == "plan" and s["summary"]["type"] == "simulation"
        j = svc.jobs.submit("dataset", f"Solve {len(b.accepted)} approved designs", lambda p, c: svc.extend_dataset(subject, b.accepted, b.project, p, c), b.project) if run else None
        return ok({"decision": d, "job": j})

    @get("/plans/{rid}/sheet.csv")
    def sheet(rid: str):
        return PlainTextResponse(svc.test_sheet(rid), media_type="text/csv")

    @post("/pinn")
    def train_pinn(b: PinnIn):
        from .pinn import PinnConfig
        PinnConfig(**b.config)
        return job("pinn", f"PINN: {b.name}", lambda p, c: svc.train_pinn(b.name, b.config, b.project, b.dataset, p, c),
                   b.project)

    @get("/pinn/{rid}/field")
    def pinn_field(rid: str, a1: float, a2: float):
        return ok(svc.pinn_field(rid, a1, a2))

    @post("/models")
    def train(b: TrainIn):
        svc.dataset(b.dataset)
        return job("models", f"Train {len(b.models)} surrogates",
                   lambda p, c: svc.train_models(b.dataset, b.models, b.pinn, b.project, b.seed, p, c), b.project)

    @post("/learning-curve")
    def curve(b: CurveIn):
        return job("curve", f"Learning curve: {b.target}",
                   lambda p, c: svc.learning_curve(b.dataset, b.models, b.target, b.pinn, b.project, p, c), b.project)

    @post("/predict")
    def predict(b: PredictIn):
        return ok(svc.predict(b.dataset, b.designs, b.level))

    @post("/sweep")
    def sweep(b: SweepIn):
        return ok(svc.sweep(b.dataset, {k: int(v) if k in ("nx", "ny") else v for k, v in b.base.items()}, b.variable))

    @post("/optimize")
    def optimize(b: OptimizeIn):
        from .optimize import OptimizeConfig
        OptimizeConfig(**{**b.config, "objectives": tuple(b.config.get("objectives", ("mass", "deflection")))})
        return job("optimization", "Pareto optimization", lambda p, c: svc.optimize(b.dataset, b.config, b.project, p, c),
                   b.project)

    @post("/optimize/{rid}/robustness")
    def robust(rid: str, b: RobustIn):
        svc.candidate(rid, b.candidate)
        return job("robustness", f"Robustness of {b.candidate}",
                   lambda p, c: svc.robustness(rid, b.candidate, b.project, b.samples, p, c), b.project)

    @get("/optimize/{rid}/candidates.csv")
    def candidates(rid: str):
        return PlainTextResponse(svc.candidates_csv(rid), media_type="text/csv")

    def explain_now(ids, question, model, url=analyst.DEFAULT_URL):
        return analyst.explain(svc, {k: v for k, v in ids.items()
                                     if k in ("simulation", "dataset", "pinn", "optimization")}, question, model, url)

    @post("/reports")
    def make_report(b: ReportIn):
        report.collect(svc, b.records)

        def run(p, c):
            a = explain_now(b.records, "", b.model) if b.model else None
            return {"id": report.build(svc, b.title, b.records, b.project, a, b.candidates)["id"]}
        return job("report", f"Report: {b.title}", run, b.project)

    @get("/reports/{rid}/{fmt}")
    def report_file(rid: str, fmt: Literal["html", "md"]):
        svc.store.get(rid, "report")
        return FileResponse(svc.store.folder(rid) / f"report.{fmt}", filename=f"{rid}.{fmt}",
                            media_type="text/html" if fmt == "html" else "text/markdown")

    @get("/analyst")
    def analyst_status(url: str = analyst.DEFAULT_URL):
        return ok(analyst.status(url))

    @post("/analyst")
    def explain(b: ExplainIn):
        report.collect(svc, b.records)
        analyst._check_url(b.url)
        return job("analyst", "Analyst explanation", lambda p, c: explain_now(b.records, b.question, b.model, b.url))

    @get("/jobs")
    def jobs(limit: int = 30):
        return ok(svc.store.jobs(min(limit, 200)))

    @get("/jobs/{jid}")
    def one_job(jid: str):
        return ok(svc.store.job(jid))

    @post("/jobs/{jid}/cancel")
    def cancel(jid: str):
        return ok(svc.jobs.cancel(jid))

    return r


def create_app(home=None, token: str | None = None, ui: Path | None = None) -> FastAPI:
    svc = Services(home)
    demo = Demo(svc.store.home)
    h = RotatingFileHandler(svc.store.home / "lattice.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(h)
    log.setLevel(logging.INFO)

    @asynccontextmanager
    async def life(_):
        yield
        svc.close()
        demo.close()
        log.removeHandler(h)
        h.close()

    app = FastAPI(title="LATTICE", lifespan=life, docs_url=None, redoc_url=None, openapi_url="/api/openapi.json")
    app.state.services, app.state.demo = svc, demo
    token = token or os.environ.get("LATTICE_TOKEN")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = (request.headers.get("host") or "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost", "testserver"):  # stops DNS-rebinding pages
            return JSONResponse({"error": "forbidden host"}, 403)
        if request.url.path.startswith("/api"):
            origin = request.headers.get("origin")
            if origin and origin.split("//")[-1] != request.headers.get("host"):
                return JSONResponse({"error": "cross-origin request refused"}, 403)
            if token and not hmac.compare_digest(request.headers.get("x-lattice-token", ""), token):
                return JSONResponse({"error": "missing or wrong token"}, 401)
        t = time.perf_counter()
        r = await call_next(request)
        if request.method != "GET":
            log.info(json.dumps({"event": "request", "method": request.method, "path": request.url.path,
                                 "status": r.status_code, "ms": round((time.perf_counter() - t) * 1e3, 1)}))
        return r

    @app.exception_handler(NotFound)
    async def nf(_, e):
        return JSONResponse({"error": f"not found: {e.args[0]}"}, 404)

    @app.exception_handler(NotStarted)
    async def idle(_, e):
        return JSONResponse({"error": str(e)}, 409)

    @app.exception_handler(ValueError)
    async def bad(_, e):
        return JSONResponse({"error": str(e)}, 422)

    @app.exception_handler(TypeError)
    async def badtype(_, e):
        return JSONResponse({"error": f"invalid configuration: {e}"}, 422)

    @app.exception_handler(RequestValidationError)
    async def invalid(_, e):
        return JSONResponse({"error": "; ".join(f"{'.'.join(map(str, x['loc'][1:]))}: {x['msg']}" for x in e.errors())}, 422)

    @app.exception_handler(Exception)
    async def crash(_, e):
        log.exception("unhandled error")
        return JSONResponse({"error": f"{type(e).__name__}: {e}"}, 500)

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    prefs = svc.store.home / "preferences.json"  # kept here because the address of the interface changes with every start

    @app.get("/api/preferences")
    def preferences():
        try:
            return PreferencesIn(**json.loads(prefs.read_text("utf-8"))).model_dump()
        except (OSError, ValueError):
            return PreferencesIn().model_dump()

    @app.put("/api/preferences")
    def set_preferences(b: PreferencesIn):
        prefs.write_text(b.model_dump_json(), "utf-8")
        return b.model_dump()

    @app.get("/api/demo")
    def demo_state():
        return JSONResponse(clean(demo.state()))

    @app.post("/api/demo/start")
    def demo_start():
        return JSONResponse(clean(demo.start()))

    @app.post("/api/demo/reset")
    def demo_reset():
        return JSONResponse(clean(demo.reset()))

    app.include_router(routes(svc), prefix="/api")
    app.include_router(routes(demo), prefix="/api/demo/workspace")

    if ui and (ui / "index.html").exists():
        app.mount("/", StaticFiles(directory=ui, html=True), name="ui")
    return app
