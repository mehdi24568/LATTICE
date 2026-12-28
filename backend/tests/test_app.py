"""Storage, jobs, HTTP interface, analyst grounding and the complete workflow over HTTP."""
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lattice import analyst
from lattice.api import create_app
from lattice.data import Cancelled
from lattice.services import SAMPLE
from lattice.store import Jobs, NotFound, Store

ROOT = Path(__file__).parents[2]


def wait(get, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        j = get()
        if j["status"] not in ("queued", "running"):
            return j
        time.sleep(0.05)
    raise AssertionError(f"job still {j}")


def test_jobs_report_failure_cancellation_and_interruption(tmp_path):
    s = Store(tmp_path)
    jobs, started = Jobs(s), threading.Event()

    def boom(p, c):
        raise ValueError("no luck")

    def slow(p, c):
        started.set()
        while not c():
            time.sleep(0.01)
        raise Cancelled
    run = lambda fn: jobs.submit("t", "t", fn)["id"]
    j = run(boom)
    done = wait(lambda: s.job(j))
    assert done["status"] == "failed" and "no luck" in done["error"]
    a, b = run(slow), run(slow)
    started.wait(5)
    jobs.cancel(b)
    jobs.cancel(a)
    assert wait(lambda: s.job(a))["status"] == "cancelled" and s.job(b)["status"] == "cancelled"
    n = run(lambda p, c: {"x": float("nan")})
    assert wait(lambda: s.job(n))["result"] == {"x": None}
    s.job_set(a, status="running")  # as if the process died here
    jobs.stop()
    s.close()
    again = Store(tmp_path)
    assert again.job(a)["status"] == "interrupted"
    for bad in ("../../etc", "sim-1", "C:/x"):
        with pytest.raises(NotFound):
            again.folder(bad)
    again.close()


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path, token="secret"), headers={"x-lattice-token": "secret"}) as c:
        yield c


def test_only_the_local_page_with_the_token_gets_in(client):
    url = "/api/system"
    assert client.get(url).status_code == 200
    assert client.get(url, headers={"x-lattice-token": "wrong"}).status_code == 401
    assert client.get(url, headers={"host": "evil.example"}).status_code == 403
    assert client.get(url, headers={"origin": "http://evil.example"}).status_code == 403


def test_bad_requests_get_clear_answers(client):
    g = SAMPLE["design"]["geometry"]
    send = lambda u, body: client.post("/api" + u, json=body)
    r = send("/geometry", {"geometry": {**g, "nx": 500}, "material_id": "al6061t6"})
    assert r.status_code == 422 and "nx" in r.json()["error"]
    assert send("/geometry", {"geometry": {**g, "extra": 1}, "material_id": "al6061t6"}).status_code == 422
    assert client.get("/api/records/sim-000000-aaaaaa").status_code == 404
    assert send("/pinn", {"config": {"nonsense": 1}}).status_code == 422
    assert send("/analyst", {"records": {}, "url": "http://example.com"}).status_code == 422
    bad = {"name": "x", "kind": "isotropic", "density": -1, "E": 1, "nu": 0.3, "yield_strength": 1}
    assert send("/materials", bad).status_code == 422


def test_user_material_and_project_round_trip(client):
    m = client.post("/api/materials", json={"name": "Mine", "kind": "isotropic", "density": 1000, "E": 3e9, "nu": 0.35,
                                            "yield_strength": 5e7}).json()
    assert m["provenance"] == "user"
    d = {**SAMPLE["design"], "material_id": m["id"]}
    pid = client.post("/api/projects", json={"name": "P", "design": d}).json()["id"]
    d["geometry"] = {**d["geometry"], "depth": 0.02}
    client.put(f"/api/projects/{pid}", json={"name": "P2", "design": d})
    saved = client.get("/api/records?kind=project").json()
    assert len(saved) == 1 and saved[0]["name"] == "P2" and saved[0]["summary"]["design"]["geometry"]["depth"] == 0.02


def test_analyst_accepts_only_checkable_claims():
    F = {"sim.deflection": "3.09 mm", "model.gp.deflection.test_error": "0.65%"}
    check = analyst.grounded
    assert check("Deflection is 3.09 mm.", ["sim.deflection"], F) is None
    assert "numbers" in check("Deflection is 4 mm.", ["sim.deflection"], F)
    assert "unknown" in check("Deflection is 3.09 mm.", ["sim.other"], F)
    assert "no value" in check("Deflection is the lowest.", ["sim.deflection"], F)
    assert "no evidence" in check("Deflection is 3.09 mm.", [], F)
    for url in ("http://example.com", "https://localhost.evil.com:11434", "file:///c:/x"):
        with pytest.raises(ValueError):
            analyst._check_url(url)


def test_complete_workflow_over_http(client):
    post = lambda u, **b: client.post("/api" + u, json=b)
    get = lambda u: client.get("/api" + u)

    def job(u, **b):
        r = post(u, **b)
        assert r.status_code == 200, r.text
        jid = r.json()["id"]
        j = wait(lambda: get(f"/jobs/{jid}").json(), 120)
        assert j["status"] == "done", j["error"]
        return j["result"]
    p = post("/projects/sample").json()
    d = p["summary"]["design"]
    g, mat = d["geometry"], d["material_id"]
    assert post("/projects/sample").json()["id"] == p["id"]
    assert post("/geometry", geometry=g, material_id=mat).json()["properties"]["mass_kg"] == pytest.approx(1.545, abs=0.01)
    assert len(post("/geometry/mesh", **g).content) % 36 == 0
    assert post("/geometry/export", geometry=g, material_id=mat, format="stl").json()["check"]["passed"]
    sim = post("/simulate", design=d, project=p["id"]).json()
    ds = job("/datasets", name="D", project=p["id"], material_id=mat, topology="orthogrid", pressure=2000,
             samples=60, ood_samples=12)["id"]
    for f in ("csv", "parquet", "manifest"):
        assert len(get(f"/datasets/{ds}/file/{f}").content) > 500
    pn = job("/pinn", config={"adam_steps": 50, "lbfgs_steps": 60, "width": 16})["id"]
    assert get(f"/pinn/{pn}/field?a1=0.4&a2=0.4").status_code == 200
    assert get(f"/pinn/{pn}/field?a1=0.9&a2=0.4").status_code == 422
    job("/models", dataset=ds, models=["ridge", "gp", "plate_gp", "pinn_gp"], pinn=pn)
    got = get(f"/datasets/{ds}/models").json()
    for t, s in got["selection"].items():  # chosen on validation error, never on test or OOD error
        val = {m["id"]: m["summary"]["targets"][t]["val"]["mape"] for m in got["models"] if t in m["summary"]["targets"]}
        assert s["record"] == min(val, key=val.get)
    base = {k: g[k] for k in ("length", "width", "nx", "ny", "strut_width", "depth")}
    a, b = post("/predict", dataset=ds, designs=[base, {**base, "depth": 0.03}]).json()["predictions"]
    assert a["outputs"]["deflection"]["value"] == pytest.approx(sim["body"]["outputs"]["deflection"], rel=0.05)
    assert b["domain"] == "outside" and not b["interval_valid"] and "depth" in b["reason"]
    assert len(post("/sweep", dataset=ds, base=base, variable="nx").json()["x"]) >= 5
    op = job("/optimize", dataset=ds, config={"population": 16, "generations": 6, "verify": 5, "baseline_samples": 6})["id"]
    cands = get(f"/records/{op}").json()["body"]["candidates"]
    best = next(c for c in cands if c["pareto"])
    assert len(get(f"/optimize/{op}/candidates.csv").text.split()) >= len(cands) + 1
    rb = job(f"/optimize/{op}/robustness", candidate=best["id"], samples=20)["id"]
    ids = {"project": p["id"], "simulation": sim["id"], "dataset": ds, "pinn": pn, "optimization": op, "robustness": rb}
    ex = job("/analyst", records={k: ids[k] for k in ("simulation", "dataset", "pinn", "optimization")})
    assert ex["findings"] and all(k in ex["facts"] for f in ex["findings"] for k in f["evidence"])
    off = job("/analyst", records={"simulation": sim["id"]}, model="none", url="http://localhost:9")
    assert off["error"] and off["findings"]  # rules still answer when the model is unreachable
    rep = job("/reports", title="T <script>", records=ids)["id"]
    html = get(f"/reports/{rep}/html").text
    assert "<script>" not in html and "Not an engineering certification" in html
    assert all(i in html for i in ids.values())
    assert len(get(f"/reports/{rep}/md").text) > 1000


def test_service_stops_with_its_window(tmp_path):
    p = subprocess.Popen([sys.executable, "-B", "-m", "lattice", "--home", str(tmp_path), "serve", "--port", "0",
                          "--parent-pipe"], cwd=ROOT / "backend", stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        port = json.loads(p.stdout.readline())["port"]
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=20) as r:
            assert json.load(r) == {"status": "ok"}
        p.stdin.close()
        assert p.wait(timeout=30) == 0
    finally:
        p.kill()


def test_desktop_shell(tmp_path):
    """Starts the real Electron app on an empty data folder. Skipped where the desktop part is not installed."""
    exe = Path.home() / ".lattice/ui-build/node_modules/electron/dist/electron.exe"
    if not exe.exists() or not (ROOT / "ui/dist/index.html").exists():
        pytest.skip("run scripts/setup.ps1 to install the desktop part")
    out = tmp_path / "smoke.json"
    env = {**os.environ, "LATTICE_HOME": str(tmp_path / "home"), "LATTICE_SMOKE": str(out)}
    env.pop("LATTICE_SHOTS", None)
    subprocess.run([str(exe), str(ROOT)], env=env, timeout=460)  # a guard against hanging; takes under two minutes on an idle computer
    r = json.loads(out.read_text("utf-8"))
    assert r["passed"], json.dumps(r, indent=1)
