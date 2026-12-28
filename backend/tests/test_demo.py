"""The guided demo: honest labels, reproducible results, a working reset, and no contact with the user's projects."""
import csv
import hashlib
import importlib.util
import json
import shutil
import socket
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from lattice.api import create_app
from lattice.core.geometry import PanelGeometry
from lattice.core.materials import LIBRARY
from lattice.core.panel import LoadCase, analyze
from lattice.data import VARIABLES
from lattice.demo import BUNDLE, Demo
from lattice.services import SAMPLE

W = "/api/demo/workspace"
STUDY = json.loads((BUNDLE / "study.json").read_text("utf-8"))
IDS = STUDY["ids"]
body = lambda rid: json.loads((BUNDLE / "records" / f"{rid}.json").read_text("utf-8"))


def finish(c, jid, base=W, seconds=120):
    end = time.time() + seconds
    while time.time() < end:
        j = c.get(f"{base}/jobs/{jid}").json()
        if j["status"] not in ("queued", "running"):
            assert j["status"] == "done", j["error"]
            return j["result"]
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def ready(c):
    s = c.post("/api/demo/start").json()
    if not s["fitted"]:
        finish(c, s["fit"]["id"])
    return c.get("/api/demo").json()


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    with TestClient(create_app(tmp_path_factory.mktemp("home"), token="secret"), headers={"x-lattice-token": "secret"}) as c:
        yield c


def content(home):
    """Hash of everything the user owns: database rows and files, without the demo folder and the log."""
    import sqlite3
    db = sqlite3.connect(home / "lattice.db")
    rows = db.execute("SELECT * FROM records ORDER BY id").fetchall() + db.execute("SELECT * FROM jobs ORDER BY id").fetchall()
    db.close()
    h = hashlib.sha256(repr(rows).encode())
    for p in sorted(home.rglob("*")):
        rel = p.relative_to(home).as_posix()
        if p.is_file() and not rel.startswith(("demo/", "lattice.")):
            h.update(rel.encode() + p.read_bytes())
    return h.hexdigest()


def test_shipped_study_holds_no_code_and_no_personal_data():
    files = [p for p in BUNDLE.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    assert {p.suffix for p in files} <= {".json", ".csv", ".pt", ".md", ".py"}
    for p in files:
        if p.suffix in (".json", ".csv"):
            t = p.read_text("utf-8").lower()
            assert not any(x in t for x in ("c:\\\\users", "/home/", "/users/", "appdata", "@gmail", "onedrive")), p
    assert all(r["summary"]["precomputed"]["date"] for r in STUDY["records"])


def test_user_workspace_is_untouched_by_starting_using_and_resetting(tmp_path):
    with TestClient(create_app(tmp_path)) as c:
        assert c.get(f"{W}/records").status_code == 409  # nothing exists before the demo is started
        mine = c.post("/api/projects", json={"name": "Mine", "design": SAMPLE["design"]}).json()
        c.post("/api/simulate", json={"design": SAMPLE["design"], "project": mine["id"]})
        before = content(tmp_path)
        ready(c)
        d = STUDY["problem"]["design"]
        first = {r["id"] for r in c.get(f"{W}/records").json()}
        extra = c.post(f"{W}/simulate", json={"design": d}).json()["id"]
        p = c.put(f"{W}/projects/{IDS['project']}", json={"name": "Changed", "design": d}).json()
        assert p["name"] == "Changed"
        out = c.post(f"{W}/geometry/export", json={"geometry": d["geometry"], "material_id": d["material_id"], "format": "json"}).json()
        slow = c.post(f"{W}/datasets", json={"name": "x", "material_id": "cfrp_mix", "topology": "xgrid", "pressure": 1000, "samples": 400}).json()
        assert extra not in {r["id"] for r in c.get("/api/records").json()}
        assert c.post("/api/demo/workspace/experiments/example").status_code == 200  # stores read-only originals
        s = c.post("/api/demo/reset").json()
        assert s["started"] and c.get(f"{W}/jobs/{slow['id']}").status_code == 404
        after = c.get(f"{W}/records").json()
        assert {r["id"] for r in after} == first and next(r for r in after if r["id"] == IDS["project"])["name"] != "Changed"
        assert (tmp_path / "demo" / "exports" / out["path"].replace("\\", "/").split("/")[-1]).exists()  # exported files are the user's
        assert content(tmp_path) == before


def test_second_visit_keeps_changes_and_does_not_rebuild_models(client):
    ready(client)
    d = STUDY["problem"]["design"]
    sim = client.post(f"{W}/simulate", json={"design": d}).json()["id"]
    n = len(client.get(f"{W}/jobs").json())
    s = client.post("/api/demo/start").json()
    assert s["fitted"] and len(client.get(f"{W}/jobs").json()) == n and client.get(f"{W}/records/{sim}").status_code == 200


def test_records_of_earlier_versions_work_with_the_newer_pages(client):
    """The shipped study was stored before model cards, plans and guards existed. Projects of users from that time look the same."""
    ready(client)
    ds = f"{W}/datasets/{IDS['dataset']}"
    r = client.get(f"{ds}/cards").json()
    assert len(r["cards"]) >= 12 and {c["state"] for c in r["cards"]} == {"Numerically evaluated"} and {c["data"]["class"] for c in r["cards"]} == {"NUMERICAL"}
    x = client.post(f"{ds}/compare", json={"design": {k: STUDY["problem"]["design"]["geometry"][k] for k in VARIABLES}}).json()
    assert x["models"] and x["domain"]["status"] in ("inside", "sparse")
    plan = finish(client, client.post(f"{ds}/plan", json={"count": 2, "outputs": ["compliance"]}).json()["id"])
    assert len(client.get(f"{W}/records/{plan['id']}").json()["body"]["items"]) == 2
    assert client.get(f"{W}/credibility").status_code == 200
    best = next(c for c in body(IDS["optimization"])["candidates"] if c["feasible"])
    d = client.post(f"{W}/decisions/{IDS['optimization']}", json={"verdict": "approved", "accepted": [best["id"]]})
    assert d.status_code == 200 and d.json()["decision"]["summary"]["accepted"] == [best["id"]]


def test_demo_needs_the_token(client):
    for u in ("/api/demo", f"{W}/records"):
        assert client.get(u, headers={"x-lattice-token": "no"}).status_code == 401
    assert client.post("/api/demo/reset", headers={"x-lattice-token": "no"}).status_code == 401


def test_shipped_numbers_are_what_the_solver_gives_now(client):
    """Guards against a solver change that silently leaves old demo results in place."""
    p = STUDY["problem"]["design"]
    ready(client)
    live = client.post(f"{W}/simulate", json={"design": p}).json()
    for k, v in body(IDS["simulation"])["outputs"].items():
        assert live["body"]["outputs"][k] == pytest.approx(v, rel=1e-6)
    assert "precomputed" not in live["summary"]
    o = body(IDS["optimization"])
    for c in o["candidates"][::6]:
        r = analyze(PanelGeometry(o["topology"], **{k: c["design"][k] for k in VARIABLES}), LIBRARY["cfrp_mix"], LoadCase(o["pressure"]))
        for k, v in c["outputs"].items():
            assert r["outputs"][k] == pytest.approx(v, rel=1e-6)
    rows = client.get(f"{W}/datasets/{IDS['dataset']}/rows").json()
    for r in [x for x in rows if x["status"] == "ok"][::90]:
        out = analyze(PanelGeometry("trigrid", **{k: r[k] for k in VARIABLES}), LIBRARY["cfrp_mix"], LoadCase(5000.0))["outputs"]
        assert out["deflection"] == pytest.approx(r["deflection"], rel=1e-6)


def test_rebuilt_models_give_the_shipped_predictions(client):
    s = ready(client)
    assert s["fitted"] and s["fit"]["result"]["largest_test_error_change"] < 1e-3
    got = client.get(f"{W}/datasets/{IDS['dataset']}/models").json()
    rows = {r["design_id"]: r for r in client.get(f"{W}/datasets/{IDS['dataset']}/rows").json()}
    for t, sel in got["selection"].items():
        ship = body(sel["record"])["predictions"][t]
        pick = [i for i, x in enumerate(ship["split"]) if x == "test"][:12]
        now = client.post(f"{W}/predict", json={"dataset": IDS["dataset"], "designs": [
            {k: rows[ship["design_id"][i]][k] for k in VARIABLES} for i in pick]}).json()["predictions"]
        assert np.allclose([x["outputs"][t]["value"] for x in now], [ship["predicted"][i] for i in pick], rtol=1e-3)


def test_story_told_by_the_demo_is_true(client):
    """The starting design misses its limit, every shown candidate holds all limits, and the best designs beat the start."""
    c, o = STUDY["problem"]["config"], body(IDS["optimization"])
    start = body(IDS["simulation"])["outputs"]
    assert start["deflection"] > c["max_deflection"]
    ok = lambda u: (u["deflection"] <= c["max_deflection"] and u["strength_index"] <= c["max_strength_index"]
                    and u["frequency"] >= c["min_frequency"] and u["buckling_load"] >= c["min_buckling_load"])
    front = [x for x in o["candidates"] if x["pareto"]]
    assert front and all(ok(x["outputs"]) for x in front) and set(STUDY["problem"]["picks"]) <= {x["id"] for x in front}
    assert o["config"]["seed"] == c["seed"] and o["config"]["max_deflection"] == c["max_deflection"]


def test_whole_demo_runs_without_a_network(client, monkeypatch):
    real = socket.socket.connect

    def local_only(self, address):
        if isinstance(address, tuple) and address[0] not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError(f"the demo tried to reach {address}")
        return real(self, address)
    monkeypatch.setattr(socket.socket, "connect", local_only)
    ready(client)
    p, g = STUDY["problem"], STUDY["problem"]["design"]["geometry"]
    base = {k: g[k] for k in VARIABLES}
    far = client.post(f"{W}/predict", json={"dataset": IDS["dataset"], "designs": [{**base, "depth": 0.023}]}).json()["predictions"][0]
    assert far["domain"] == "outside" and not far["interval_valid"]
    j = client.post(f"{W}/optimize", json={"dataset": IDS["dataset"], "config": {**p["config"], "population": 12, "generations": 3,
                    "verify": 4, "baseline_samples": 3}}).json()
    finish(client, j["id"])
    ids = {k: IDS[k] for k in ("project", "simulation", "verification", "dataset", "pinn", "optimization")}
    live = client.post(f"{W}/simulate", json={"design": p["design"]}).json()["id"]
    for sim, origin in ((ids["simulation"], "Precomputed and shipped with the demo"), (live, "Calculated on this computer")):
        j = client.post(f"{W}/reports", json={"title": "R", "records": {**ids, "simulation": sim}, "candidates": p["picks"]}).json()
        html = client.get(f"{W}/reports/{finish(client, j['id'])['id']}/html").text
        assert origin in html and "Selected design" in html and "of limit used" in html and "Not an engineering certification" in html
        assert all(i in html for i in (*p["picks"], IDS["dataset"], sim))
    bad = client.post(f"{W}/reports", json={"title": "R", "records": {"dataset": IDS["dataset"]}, "candidates": ["C00"]}).json()
    end = time.time() + 20
    while (s := client.get(f"{W}/jobs/{bad['id']}").json())["status"] in ("queued", "running") and time.time() < end:
        time.sleep(0.05)
    assert s["status"] == "failed" and "optimization" in s["error"]


def test_altered_dataset_is_refused(tmp_path):
    b = tmp_path / "bundle"
    shutil.copytree(BUNDLE, b)
    t = (b / "dataset.csv").read_text("utf-8").splitlines()
    cells = t[3].split(",")
    i = t[0].split(",").index("deflection")
    cells[i] = repr(float(cells[i]) * 1.01)
    t[3] = ",".join(cells)
    (b / "dataset.csv").write_text("\n".join(t) + "\n", "utf-8")
    d = Demo(tmp_path / "home", b)
    try:
        with pytest.raises(ValueError, match="does not match"):
            d.start()
        assert not (d.home / "demo.json").exists()  # a failed start is not mistaken for a finished one
    finally:
        d.close()


def test_published_tables_match_the_study():
    folder = BUNDLE.parents[1] / "benchmarks"
    spec = importlib.util.spec_from_file_location("tables", folder / "tables.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for name, rows in mod.tables().items():
        with open(folder / name, newline="", encoding="utf-8") as f:
            assert list(csv.reader(f)) == [[str(v) for v in r] for r in rows], name


def test_repeated_splits_are_complete_and_repeatable():
    """Every planned run is in the table, the summary follows from the runs, and one split gives the same numbers today."""
    folder = BUNDLE.parents[1] / "benchmarks"
    spec = importlib.util.spec_from_file_location("repeated_splits", folder / "repeated_splits.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with open(folder / "repeated_splits_runs.csv", newline="", encoding="utf-8") as f:
        head, *rows = csv.reader(f)
    assert head == mod.HEAD
    seeds = lambda kind, col: {int(r[col]) for r in rows if r[0] == kind}
    assert seeds("splits", 1) == seeds("scarce", 1) == set(mod.SPLITS) and seeds("training", 2) == set(mod.TRAINING)
    cells = {(r[3], r[4]) for r in rows if r[0] == "splits"}
    assert len(cells) == 62 and sum(r[0] == "splits" for r in rows) == 62 * len(mod.SPLITS)
    with open(folder / "repeated_splits.csv", newline="", encoding="utf-8") as f:
        stored = list(csv.reader(f))
    fresh = mod.summary(rows)
    assert stored[0] == fresh[0] and len(stored) == len(fresh)
    for a, b in zip(stored[1:], fresh[1:]):
        assert a[:4] == [str(v) for v in b[:4]]
        assert all((x == "") == (y is None) and (y is None or float(x) == pytest.approx(y, rel=1e-4, abs=1e-15)) for x, y in zip(a[4:], b[4:])), a
    kept = {(r[3], r[4]): r for r in rows if r[0] == "splits" and int(r[1]) == mod.SPLITS[0]}
    for r in mod.run("splits", mod.SPLITS[0], mod.SPLITS[0], ["ridge", "plate"]):
        assert [float(v) for v in kept[r[3], r[4]][6:]] == pytest.approx(r[6:], rel=1e-4, abs=1e-15)
