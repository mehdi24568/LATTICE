"""Measured data: import, units, quality flags, specimen models, separation of roles, and the whole path over HTTP."""
import json
import time
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from lattice import experiments as X
from lattice import validation as V
from lattice.api import create_app
from lattice.core.coupons import LatticeBeam, PressurePanel, SolidBar, specimen
from lattice.core.solid import solve_cubic_beam
from lattice.services import SAMPLE
from lattice.store import Store, restore

ROOT = Path(__file__).parents[2]
BUNDLE = ROOT / "examples/experiments/talca-pla-beams"
COLUMNS = {"displacement": {"index": 0, "unit": "mm"}, "force": {"index": 1, "unit": "N"}}


def curve(k=1000.0, toe=0.1, n=200, end=2.0, plateau=1.0):
    """Synthetic record: soft toe, straight part of slope k N/mm, then a plateau. Used to test arithmetic only."""
    u = np.linspace(0, end, n)
    return u, np.clip(k * (u - toe), 0, k * plateau)


def write_csv(path, rows, head="Displacement (mm),Force (N)"):
    path.write_text(head + "\n" + "\n".join(",".join(map(str, r)) for r in rows), "utf-8")
    return path


def write_xlsx(path, sheets):
    """The smallest valid workbook, so that no spreadsheet writer is needed as a dependency."""
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pk = "http://schemas.openxmlformats.org/package/2006"
    cell = lambda v: f"<c><v>{v}</v></c>" if isinstance(v, (int, float)) else f'<c t="inlineStr"><is><t>{v}</t></is></c>'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", f'<Types xmlns="{pk}/content-types"><Default Extension="rels" ContentType="application/'
                   'vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/vnd.openxml'
                   'formats-officedocument.spreadsheetml.sheet.main+xml"/></Types>')
        z.writestr("_rels/.rels", f'<Relationships xmlns="{pk}/relationships"><Relationship Id="r1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f'<workbook {ns} xmlns:r="{rel}"><sheets>' + "".join(
            f'<sheet name="{n}" sheetId="{i + 1}" r:id="r{i + 1}"/>' for i, n in enumerate(sheets)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{pk}/relationships">' + "".join(
            f'<Relationship Id="r{i + 1}" Type="{rel}/worksheet" Target="worksheets/s{i + 1}.xml"/>' for i in range(len(sheets))) + "</Relationships>")
        for i, rows in enumerate(sheets.values()):
            z.writestr(f"xl/worksheets/s{i + 1}.xml", f"<worksheet {ns}><sheetData>" + "".join(
                "<row>" + "".join(map(cell, r)) + "</row>" for r in rows) + "</sheetData></worksheet>")
    return path


# ---------------------------------------------------------------- import
def test_layout_units_and_decimal_commas_are_recognised(tmp_path):
    u, y = curve()
    p = tmp_path / "a.csv"
    p.write_text("Prueba 1;;\nTiempo;Desplazamiento;Carga\ns;mm;kN\n" + "\n".join(
        f"{i};{a:.4f};{b / 1e3:.6f}".replace(".", ",") for i, (a, b) in enumerate(zip(u, y))), "utf-8")
    s = X.inspect(p)["sheets"][0]
    assert s["first_row"] == 3 and s["measurement"]
    assert [(c["quantity"], c["unit"]) for c in s["columns"]] == [("time", "s"), ("displacement", "mm"), ("force", "kN")]
    got, steps = X.extract(p, {"name": "a", "columns": {c["quantity"]: {"index": c["index"], "unit": c["unit"]} for c in s["columns"]}})
    t = got["a"]
    assert t.force.max() == pytest.approx(1000) and t.displacement.max() == pytest.approx(2e-3)
    assert t.row.iloc[0] == 4 and any("kN to N" in x for x in steps)


def test_workbook_sheets_become_specimens(tmp_path):
    u, y = curve()
    rows = [["Force", "Deformation"], ["N", "mm"], *[[float(b), float(a)] for a, b in zip(u, y)]]
    for r in rows[:6]:
        r.append("Modulus at 0.2%")  # a remark beside the table is not a column of specimen names
    results = [["x", "Peak displacement", "Peak load"], ["", "mm", "N"], *[[i, 1.0 + i, 900.0 + i] for i in range(12)]]  # looks like a record
    p = write_xlsx(tmp_path / "b.xlsx", {"Results": results, "B1": rows, "B2": rows})
    s = X.inspect(p)["sheets"]
    assert [x["measurement"] for x in s] == [False, True, True] and not s[1]["label_columns"]
    got, _ = X.extract(p, {"columns": {"force": {"index": 0, "unit": "N"}, "displacement": {"index": 1, "unit": "mm"}}})
    assert list(got) == ["B1", "B2"] and got["B1"].force.max() == pytest.approx(1000)


def test_problems_are_flagged_and_no_sample_is_dropped(tmp_path):
    u, y = curve()
    rows = [[a, b] for a, b in zip(u, y)]
    rows[50][1] = "error"
    rows[60][1] = ""
    rows[70] = rows[69]
    rows[120][1] = 5000.0
    rows.append([0.5, 300.0])
    got, _ = X.extract(write_csv(tmp_path / "c.csv", rows), {"name": "c", "columns": COLUMNS})
    q = X.quality(got["c"])
    assert q["samples"] == 201 and q["text_cells"] == 1 and q["missing"] == 2 and q["duplicates"] == 1
    assert q["outliers"] >= 1 and got["c"].outlier[120] and q["reversals"] == 1 and len(q["warnings"]) >= 4 and not q["errors"]
    assert "invert" in X.quality(got["c"].assign(force=-got["c"].force))["errors"][0]


@pytest.mark.parametrize("change, message", [
    ({"columns": {**COLUMNS, "force": {"index": 1, "unit": "stone"}}}, "not a unit"),
    ({"columns": {"displacement": COLUMNS["displacement"]}}, "choose the"),
    ({"model": "lattice_beam", "geometry": {"topology": "auxetic", "pitch": .008, "strut": .001, "skin": .001, "cells_length": 4,
                                            "cells_width": 1, "cells_depth": 1, "span": .03}}, "no LATTICE model"),
    ({"model": "solid_bar", "geometry": {"span": .064}}, "incomplete"),
    ({"sha256": "0" * 64}, "checksum")])
def test_unusable_imports_are_refused(tmp_path, change, message):
    p = write_csv(tmp_path / "d.csv", zip(*curve()))
    doc = {"evidence": "USER_EXPERIMENTAL", "metadata": {"title": "t"}, "series": [{"name": "d", "columns": COLUMNS, **change}]}
    with pytest.raises(ValueError, match=message):
        X.prepare(doc, lambda s: p)


def test_evidence_category_is_enforced(tmp_path):
    p = write_csv(tmp_path / "e.csv", zip(*curve()))
    s = [{"name": "e", "columns": COLUMNS}]
    with pytest.raises(ValueError, match="must be marked"):
        X.prepare({"evidence": "SYNTHETIC_DEMO", "metadata": {"title": "t"}, "series": s}, lambda s: p)
    with pytest.raises(ValueError, match="needs its"):
        X.prepare({"evidence": "PUBLIC_EXPERIMENTAL", "metadata": {"title": "t"}, "series": s}, lambda s: p)


# ---------------------------------------------------------------- mechanics
def test_initial_stiffness_ignores_the_toe_and_finds_the_straight_part():
    u, y = curve(k=1000, toe=0.1, end=2, plateau=1)
    m = V.measure(u, y)
    assert m["stiffness"] == pytest.approx(1000) and m["toe"] == pytest.approx(0.1) and m["r2"] > 0.999999
    # The straight part never extends past the peak, which the plateau reaches one displacement unit after the toe
    assert m["linear_limit"] == pytest.approx(1.0, abs=0.02) and m["energy_to_linear_limit"] == pytest.approx(500, rel=0.03)
    c = V.compare(u, y, m, 1100)
    assert c["stiffness_error"] == pytest.approx(0.1) and c["displacement_error"] == pytest.approx(-1 / 11)
    assert c["energy_error"] == pytest.approx(0.1, abs=0.06) and c["shape_error"] < 0.02
    with pytest.raises(ValueError):
        V.measure(u, -y)


def test_specimen_models_match_theory_and_each_other():
    b = SolidBar(0.064, 0.0127, 0.0032)
    assert b.unit_stiffness(0.3) == pytest.approx(48 * 0.0127 * 0.0032**3 / 12 / 0.064**3, rel=0.01)
    m = LatticeBeam("cubic", .0083, .0012, .0012, 12, 2, 2, .064)
    assert tuple(m.dimensions().values()) == pytest.approx((.1008, .0178, .0202))
    k = m.unit_stiffness(.35)
    # Scaling every length by s scales a linear-elastic stiffness by s
    assert LatticeBeam("cubic", .0166, .0024, .0024, 12, 2, 2, .128).unit_stiffness(.35) == pytest.approx(2 * k, rel=1e-6)
    assert LatticeBeam("bcc", .0083, .0012, .0012, 12, 2, 2, .064).unit_stiffness(.35) > 5 * k
    # A very long beam with stiff diagonals approaches sandwich theory: two skins far apart carry the bending
    p = PressurePanel("orthogrid", .5, .5, 6, 6, .004, .015)
    assert p.unit_stiffness(.33) > 0 and p.quantity == "pressure"


def test_solid_beam_is_stiffer_than_the_point_joint_frame():
    m = LatticeBeam("cubic", .0083, .0012, .0012, 4, 2, 1, .0249)
    s = solve_cubic_beam(m, .35, per_gap=3)
    L, W, H = m.dimensions().values()
    assert s["volume"] < L * W * H and 1.0 < s["unit_stiffness"] / m.unit_stiffness(.35) < 2.5
    with pytest.raises(ValueError, match="cubic"):
        solve_cubic_beam(LatticeBeam("bcc", .0083, .0012, .0012, 4, 2, 1, .0249), .35)


# ---------------------------------------------------------------- comparison
def test_roles_never_overlap_and_uncertainty_is_reported():
    bar = SolidBar(0.064, 0.0127, 0.0032)
    ku = bar.unit_stiffness(.35)
    make = lambda E: (np.linspace(0, .005, 300), np.linspace(0, .005, 300) * E * ku)
    data = {f"b{i}": make(E) for i, E in enumerate((2.9e9, 3.0e9, 3.1e9, 3.05e9))}
    c = V.calibrate([(i, "X", bar, *data[i]) for i in ("b0", "b1", "b2")], .35)
    assert c["modulus"] == pytest.approx(3e9) and c["relative_uncertainty"] == pytest.approx(0.1 / 3 * np.sqrt(4 / 3), rel=1e-3)
    series = {"id": "S1", "model": "solid_bar", "geometry": dict(span=.064, width=.0127, depth=.0032), "loading": "three-point"}
    r = V.run(series, [{"id": "b3"}], data.get, c, {}, nu=.35)
    assert r["errors"]["stiffness_error"] == pytest.approx(3 / 3.05 - 1) and r["errors"]["coverage"] == 1 and not r["errors"]["resolved"]
    with pytest.raises(ValueError, match="cannot also be tested"):
        V.run(series, [{"id": "b0"}], data.get, c, {})
    with pytest.raises(ValueError, match="at least two"):
        V.calibrate([("b0", "X", bar, *data["b0"])], .35)


def test_bundled_measurements_are_the_published_ones():
    """Checksums and counts of the extract; `scripts/extract_talca.py` rebuilds it from the original workbooks."""
    doc = json.loads((BUNDLE / "experiment.json").read_text("utf-8"))
    assert doc["evidence"] == "PUBLIC_EXPERIMENTAL" and "CC BY 4.0" in doc["metadata"]["licence"]
    p = X.prepare(doc, lambda s: BUNDLE / s["file"])  # refuses a file whose checksum differs
    n = {s["name"]: len(s["specimens"]) for s in p["series"]}
    assert not p["errors"] and sorted(n.values()) == [6, 6, 6, 7, 7, 7]
    assert sum(len(t) for t in p["tables"].values()) == 29802 + 29535 + 16403 + 12064 + 4955 + 17003


# ---------------------------------------------------------------- the whole path
@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "home", token="t"), headers={"x-lattice-token": "t"}) as c:
        yield c


def finish(client, r):
    assert r.status_code == 200, r.text
    end = time.time() + 120
    while time.time() < end:
        j = client.get(f"/api/jobs/{r.json()['id']}").json()
        if j["status"] not in ("queued", "running"):
            return j
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_published_beams_from_import_to_report(client):
    post = lambda u, **b: client.post("/api" + u, json=b)
    x = post("/experiments/example").json()
    assert post("/experiments/example").json()["id"] == x["id"] and x["summary"]["evidence"] == "PUBLIC_EXPERIMENTAL"
    assert all(f["intact"] for f in client.get(f"/api/experiments/{x['id']}/integrity").json())
    assert len(client.get(f"/api/experiments/{x['id']}/curves").json()["curves"]) == 39
    ser = {s["name"]: s["id"] for s in x["body"]["series"]}
    bars = [s["id"] for s in x["body"]["series"] if s["model"] == "solid_bar"]
    run = lambda name, **k: finish(client, post("/validations", experiment=x["id"], series=ser[name], strut_tolerance=5e-5,
                                                **{"calibration": {"series": bars}, **k}))
    v = client.get(f"/api/records/{run('PLA cubic lattice beams')['result']['id']}").json()
    b = v["body"]
    # Regression values of this comparison, not acceptance limits
    assert b["calibration"]["modulus"] == pytest.approx(3.02e9, rel=0.005) and b["measured_summary"]["mean"] == pytest.approx(41350, rel=0.005)
    assert b["errors"]["stiffness_error"] == pytest.approx(0.030, abs=0.005) and b["applicability"]["status"] == "near"
    assert not set(b["roles"]["calibration"]) & set(b["roles"]["test"])
    bcc = client.get(f"/api/records/{run('PLA BCC lattice beams')['result']['id']}").json()["body"]
    assert all("Do not read this as proof" in q["statement"] for q in (b, bcc))  # neither run included the solid check
    assert "rests on the assumed" in bcc["statement"]  # this verdict depends on an assumption and must say so
    aux = client.get(f"/api/records/{run('PLA auxetic re-entrant beams')['result']['id']}").json()["body"]
    assert aux["prediction"] is None and aux["applicability"]["status"] == "outside"
    assert "cannot also be tested" in finish(client, post("/validations", experiment=x["id"], series=bars[0], calibration={"series": bars}))["error"]
    assert "source" in run("PLA cubic lattice beams", calibration={"modulus": 3e9, "relative_uncertainty": .05})["error"]
    rep = finish(client, post("/reports", title="T", records={"validation": v["id"]}))["result"]["id"]
    html = client.get(f"/api/reports/{rep}/html").text
    for t in ("Measured specimens", "Published measurements", "Material calibration", "Model applicability", "CC BY 4.0", "Only for the specimens"):
        assert t in html, t
    assert "None has been performed" not in html and "Known issue" in html


def test_user_file_needs_accepted_warnings_and_stays_unchanged(client):
    u, y = curve()
    data = ("mm,N\n" + "\n".join(f"{a},{b}" for a, b in zip(u, y)) + "\n0.5,\n").encode()
    f = client.post("/api/experiments/files?name=..%5C..%5Cmine.csv", content=data).json()
    assert f["name"] == "mine.csv" and f["sheets"][0]["measurement"]
    body = {"evidence": "USER_EXPERIMENTAL", "metadata": {"title": "Mine"}, "series": [
        {"file": f["token"], "filename": f["name"], "name": "mine", "columns": COLUMNS, "model": "solid_bar",
         "geometry": {"span": .064, "width": .0127, "depth": .0032}}]}
    rep = client.post("/api/experiments/check", json=body).json()
    assert rep["total"]["missing"] == 1 and rep["warnings"]
    assert client.post("/api/experiments", json=body).status_code == 422
    r = client.post("/api/experiments", json={**body, "accept_warnings": True}).json()
    assert r["summary"]["evidence"] == "USER_EXPERIMENTAL" and r["body"]["files"][0]["sha256"] == f["sha256"]
    text = client.get(f"/api/experiments/{r['id']}/measurements.csv").text
    assert "displacement_m" in text.splitlines()[0] and len(text.splitlines()) == 202
    assert client.post("/api/experiments/files?name=x.exe", content=b"MZ").status_code == 422
    assert client.post("/api/experiments/check", json={**body, "series": [{**body["series"][0], "file": "../../x"}]}).status_code == 422


def test_stepwise_pressure_test_of_a_panel(client):
    """The protocol of docs/TEST_PROGRAMME.md: ten load steps up and down. Made-up readings, 5% stiffer than the frame."""
    g = dict(topology="orthogrid", length=.4, width=.4, nx=8, ny=8, strut_width=.005, depth=.008, support="simply_supported")
    k = specimen("pressure_panel", g).unit_stiffness(.33) * 70.3e9 * 1.05
    q = [200 * i for i in range(11)] + [200 * i for i in range(9, -1, -1)]
    rows = "\n".join(f"P{n},{p / k * 1e3},{p}" for n in (1, 2) for p in q)
    f = client.post("/api/experiments/files?name=panel.csv", content=("specimen,w_center_mm,pressure_Pa\n" + rows).encode()).json()
    body = {"evidence": "USER_EXPERIMENTAL", "accept_warnings": True, "metadata": {"title": "Panel"}, "series": [
        {"file": f["token"], "filename": f["name"], "name": "panel", "specimen_column": 0, "model": "pressure_panel", "geometry": g,
         "columns": {"displacement": {"index": 1, "unit": "mm"}, "pressure": {"index": 2, "unit": "Pa"}}}]}
    x = client.post("/api/experiments", json=body).json()
    ask = lambda w: finish(client, client.post("/api/validations", json={"experiment": x["id"], "series": x["body"]["series"][0]["id"], "nu": .33, "window": w,
                           "calibration": {"modulus": 70.3e9, "relative_uncertainty": .02, "source": "test"}}))
    assert "widen it" in ask([.2, .4])["error"]
    b = client.get(f"/api/records/{ask([.05, .85])['result']['id']}").json()["body"]
    assert b["errors"]["stiffness_error"] == pytest.approx(1 / 1.05 - 1, abs=1e-6) and "this panel" in b["statement"]
    assert "uses the frame model directly" in b["surrogates"]


def test_design_history_backup_and_restore(client, tmp_path):
    d = SAMPLE["design"]
    p = client.post("/api/projects", json={"name": "P", "design": d}).json()["id"]
    e = {**d, "geometry": {**d["geometry"], "depth": 0.02}}
    for design in (e, e, d):  # an unchanged save adds no revision
        assert client.put(f"/api/projects/{p}", json={"name": "P", "design": design}).status_code == 200
    h = client.get(f"/api/projects/{p}/history").json()
    assert [r["summary"]["number"] for r in h["revisions"]] == [3, 2, 1] and h["revisions"][1]["summary"]["design"] == e
    b = finish(client, client.post("/api/backup"))["result"]
    n = restore(Path(b["path"]), tmp_path / "again")
    s = Store(tmp_path / "again")
    with pytest.raises(ValueError, match="already exists"):
        s.backup(Path(b["path"]))
    assert n == b["records"] and s.get(p)["summary"]["design"] == d
    s.close()
    with pytest.raises(ValueError, match="not empty"):
        restore(Path(b["path"]), tmp_path / "again")
    with zipfile.ZipFile(tmp_path / "bad.zip", "w") as z:
        z.writestr("lattice.db", b"")
        z.writestr("artifacts/../../evil.txt", b"x")
    with pytest.raises(ValueError, match="unexpected file"):
        restore(tmp_path / "bad.zip", tmp_path / "new")
