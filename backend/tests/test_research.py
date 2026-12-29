"""Graph network, grouped intervals, planners, model states, physical rules, decisions and the guard of the design search."""
import pickle
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from lattice import data as D
from lattice import graph, ml, optimize, planner, registry, report, research
from lattice.core.coupons import LatticeBeam, SolidBar
from lattice.core.geometry import PanelGeometry
from lattice.core.materials import LIBRARY, Material
from lattice.core.panel import LoadCase, analyze
from lattice.services import Services

AL = LIBRARY["al6061t6"]
G = PanelGeometry("xgrid", 0.6, 0.5, 4, 4, 0.004, 0.012)
BEAM = LatticeBeam("cubic", 0.008, 0.0012, 0.001, 10, 2, 2, 0.064)


@pytest.fixture(scope="module")
def made():
    return D.generate(D.DatasetConfig(material=AL.to_dict(), samples=70, ood_samples=10), workers=3)


# ---------------------------------------------------------------- panels with missing struts, and the graph network

def test_a_missing_strut_makes_the_panel_softer_and_keeps_equilibrium():
    whole = analyze(G, AL, LoadCase(2000.0))
    inner = np.where(~G.mesh(1)[2])[0]
    for i in (inner[len(inner) // 2], inner[0]):
        r = analyze(G, AL, LoadCase(2000.0), removed=[int(i)])
        assert r["outputs"]["compliance"] > whole["outputs"]["compliance"] and r["outputs"]["mass"] < whole["outputs"]["mass"]
        assert r["diagnostics"]["equilibrium_error"] < 1e-8
    with pytest.raises(ValueError):
        analyze(G, AL, LoadCase(2000.0), removed=[int(np.where(G.mesh(1)[2])[0][0])])  # the edge frame carries the supports


def turned(g, angle, mirror):
    c, s = np.cos(angle), np.sin(angle)
    Q = (np.array([[c, -s], [s, c]]) @ np.diag([1, -1 if mirror else 1])).astype(np.float32)
    return {**g, "dir": g["dir"] @ Q.T, "vector": np.einsum("ij,njc->nic", Q, g["vector"])}


def renumbered(g, rng):
    p = rng.permutation(len(g["node"]))
    back, e = np.argsort(p), rng.permutation(len(g["src"]))
    return {**g, **{k: g[k][p] for k in ("node", "vector", "weight")}, "src": back[g["src"]][e], "dst": back[g["dst"]][e], "dir": g["dir"][e], "strut": g["strut"][e]}


def test_the_network_does_not_care_how_a_panel_is_placed_or_numbered():
    rng = np.random.default_rng(0)
    gs = [graph.panel_graph(PanelGeometry(t, 0.6, 0.5, n, 4, 0.004, 0.012), AL, physics=True) for t in ("orthogrid", "trigrid") for n in (3, 5)]
    y = rng.normal(size=(4, 4))
    e = graph.GraphEnsemble(graph.NetConfig(hidden=16, layers=2, epochs=2, members=2)).fit(gs, y)
    a = e.predict(gs)[0]
    assert np.allclose(a, e.predict([turned(g, 1.1, True) for g in gs])[0], atol=1e-5)
    assert np.allclose(a, e.predict([renumbered(g, rng) for g in gs])[0], atol=1e-5)
    assert np.allclose(a[2], e.predict([gs[2]])[0][0], atol=1e-5)  # a panel does not see the others in its batch
    again = graph.GraphEnsemble(e.cfg).fit(gs, y)
    assert np.array_equal(a, again.predict(gs)[0]) and np.allclose(a, pickle.loads(pickle.dumps(e)).predict(gs)[0])


def test_the_network_can_learn_what_a_table_cannot_say():
    """Panels that differ only in which strut is missing have identical tables but different results."""
    inner = np.where(~G.mesh(1)[2])[0][::3]
    rows = graph.solve_many([("xgrid", {k: getattr(G, k) for k in D.VARIABLES}, [int(i)], AL.to_dict(), 2000.0) for i in inner], 1)
    y, prior = (np.log([[r[p + t] for t in graph.GRAPH_TARGETS] for r in rows]) for p in ("", "prior_"))
    gs = [graph.panel_graph(G, AL, r["removed"]) for r in rows]
    e = graph.GraphEnsemble(graph.NetConfig(hidden=24, layers=2, epochs=60, members=1, batch_size=4)).fit(gs, y, prior)
    left = e.predict(gs, prior)[0] - y
    assert np.sqrt((left[:, 1]**2).mean()) < 0.5 * (y - prior)[:, 1].std()  # compliance; needs the panel inputs on a common scale


# ---------------------------------------------------------------- intervals

def test_grouped_quantile_by_hand_and_on_grouped_data():
    assert ml.weighted_quantile(np.arange(1., 20), np.arange(19), 0.9) == 18  # one design per group: the ordinary rule
    assert ml.weighted_quantile(np.arange(1., 6), np.arange(5), 0.9) == np.inf
    rng, plain, grouped = np.random.default_rng(1), [], []
    for _ in range(1500):  # groups of very unequal size that share an error
        size = rng.integers(1, 12, 24)
        g = np.repeat(np.arange(24), size)
        s = np.abs(rng.normal(size=24)[g] + 0.2 * rng.normal(size=len(g)))
        new = abs(rng.normal() + 0.2 * rng.normal())
        grouped.append(new <= ml.weighted_quantile(s, g, 0.8))
        plain.append(new <= np.quantile(s, 0.8))
    assert np.mean(grouped) > 0.79 and np.mean(grouped) > np.mean(plain)


def test_cross_fitted_scores_never_come_from_a_model_that_saw_the_group(made, monkeypatch):
    df = made[0]
    tr, ca = df[df.split == "train"], df[df.split == "calib"]
    m, seen, fit = ml.OutputModel("ridge", "deflection").fit(tr), [], ml.OutputModel.fit

    def spy(self, d, *a, **k):
        seen.append(set(ml.cell_groups(d)))
        return fit(self, d, *a, **k)
    monkeypatch.setattr(ml.OutputModel, "fit", spy)
    m.calibrate_groups(ca, tr)
    assert len(m.scores) == len(tr) + len(ca) and len(seen) == 8
    left_out = [set(ml.cell_groups(tr)) - s for s in seen]
    assert all(left_out) and sum(map(len, left_out)) == len(set(ml.cell_groups(tr)))


def test_added_models_learn_and_repeat(made):
    df = made[0]
    ok = df[df.status == "ok"]
    for k in ("svr", "mlp_ensemble"):
        a, b = (ml.OutputModel(k, "deflection").fit(ok[ok.split == "train"]) for _ in range(2))
        test = ok[ok.split == "test"]
        assert np.array_equal(a.predict(test), b.predict(test)) and ml.metrics(test.deflection.to_numpy(), a.predict(test))["mape"] < 0.25


# ---------------------------------------------------------------- model cards and states

def test_states_follow_from_evidence_only():
    s = registry.state
    assert s("SYNTHETIC_DEMO", 0) == "Experimental development" and s("SYNTHETIC_DEMO", 9) == "Numerically evaluated"
    assert s("NUMERICAL", 9, ["compared"]) == "Numerically evaluated"  # calculated data can never reach an experimental state
    assert s("EXPERIMENTAL", 6, ["calibration"]) == "Calibration only" and s("EXPERIMENTAL", 6, ["compared", "unresolved"]) == "Unresolved"
    reachable = {s(e, n, r) for e in ("NUMERICAL", "EXPERIMENTAL") for n in (0, 9) for r in ([], ["calibration"], ["compared"], ["cross-validated"], ["unresolved"])}
    assert not reachable & set(registry.DECLARED) and reachable <= set(registry.STATES)
    with pytest.raises(ValueError):
        s("GUESS")


def test_every_model_declares_the_same_contract():
    cards = [registry.contract(m) for m in [*ml.available_models(), "graph"]]
    for c in cards:
        assert all(c[k] for k in ("name", "family", "inputs", "outputs", "physics", "uncertainty", "limits", "constraints")) and isinstance(c["learned"], bool)


# ---------------------------------------------------------------- planning

def test_planner_variance_is_the_variance_after_solving(made):
    """The promised variance needs no result: adding the design with any value gives the same number."""
    df = made[0]
    ok = df[df.status == "ok"]
    tr, pool = ok[ok.split == "train"], ok[ok.split.isin(["val", "calib"])].reset_index(drop=True)
    m = ml.OutputModel("plate_gp", "deflection").fit(tr)
    first, second = planner.rank_designs([m], tr, pool, 2)
    K, more = m.estimator.kernel_, pd.concat([tr, pool.iloc[[first["row"]]]])
    P, noise = planner._posterior(K, m._x(more), m._x(pool))
    assert second["sd"][0] == pytest.approx(m.sd * np.sqrt(P[second["row"], second["row"]]), rel=1e-4)
    assert first["row"] != second["row"] and 0 < second["left"] < first["left"] < 1
    best = [np.trace(planner._posterior(K, m._x(pd.concat([tr, pool.iloc[[i]]])), m._x(pool))[0]) for i in range(len(pool))]
    assert int(np.argmin(best)) == first["row"]  # brute force agrees with the formula


def test_test_planner_by_hand():
    b = planner.Beliefs(modulus=0.1, strut_size=1e-4, joint_stiffness=1.0, scatter=0.05, model=0.03)
    cov, _ = planner.update(b.covariance(), np.array([1.0, 0, 0]), 0.1)
    assert np.sqrt(cov[0, 0]) == pytest.approx(0.1 / np.sqrt(2)) and cov[1, 1] == pytest.approx(1e-8)
    cands = planner.standard_candidates(SolidBar(0.064, 0.0127, 0.0032), [BEAM])
    r = planner.plan_tests(cands, b, "modulus", 2)
    assert {q["id"]: q["gain"] for q in r["ranking"]}["gauge"] == pytest.approx(0, abs=1e-12) and r["ranking"][0]["id"] == "bar"
    j = planner.plan_tests(cands, b, "joint_stiffness", 3)
    gain = {q["id"]: q["gain"] for q in j["ranking"]}
    assert gain["bar"] == pytest.approx(0, abs=1e-12) and gain["beam0"] > 0
    assert planner.plan_tests(cands, b, "all", 3, costs={"gauge": 1.0, "bar": 1e6, "beam0": 1e6})["ranking"][0]["id"] == "gauge"
    with pytest.raises(ValueError):
        planner.Beliefs(scatter=0)


def test_beam_sensitivities_against_differences():
    for t in ("cubic", "bcc"):
        m = replace(BEAM, topology=t, cells_length=8, cells_width=1)
        s, h = m.sensitivities(0.35), 2e-7
        d = np.log(replace(m, strut=m.strut + h).unit_stiffness(0.35) / replace(m, strut=m.strut - h).unit_stiffness(0.35)) / (2 * h)
        j = np.log(m.unit_stiffness(0.35, joint=1.001) / m.unit_stiffness(0.35, joint=1 / 1.001)) / (2 * np.log(1.001))
        assert s["stiffness"] == pytest.approx(m.unit_stiffness(0.35)) and s["strut_size"] == pytest.approx(d, rel=1e-4) and s["joint_stiffness"] == pytest.approx(j, rel=1e-3)


# ---------------------------------------------------------------- design search

def test_search_keeps_away_from_empty_regions_and_reports_its_predictions(made):
    df, man = made
    tr = df[df.split == "train"]
    models = {t: m for t, m in ml.train_model(df, "gp")[0].items()}
    dom = ml.Domain(tr, D.DEFAULT_BOUNDS)
    cfg = optimize.OptimizeConfig(population=24, generations=12, verify=8, baseline_samples=0, targets={"deflection": 0.002})
    r = optimize.run(cfg, "orthogrid", AL.to_dict(), 2000.0, D.DEFAULT_BOUNDS, models, domain=dom)
    assert r["guard"]["enforced"] and r["guard"]["sparse"] == 0 and any(c["pareto"] for c in r["candidates"])
    for c in r["candidates"]:
        p = c["predicted"]["deflection"]
        assert p["held"] == (p["lo"] <= c["outputs"]["deflection"] <= p["hi"]) and c["domain"]["status"] == "inside"
    assert min(abs(c["outputs"]["deflection"] / 0.002 - 1) for c in r["candidates"]) < 0.05
    again = optimize.run(cfg, "orthogrid", AL.to_dict(), 2000.0, D.DEFAULT_BOUNDS, models, domain=dom)
    other = optimize.run(replace(cfg, seed=2), "orthogrid", AL.to_dict(), 2000.0, D.DEFAULT_BOUNDS, models, domain=dom)
    assert again["candidates"] == r["candidates"] and again["history"] == r["history"]  # same settings, same frontier
    assert other["candidates"] != r["candidates"]  # so the comparison above is not empty
    with pytest.raises(ValueError):
        optimize.OptimizeConfig(targets={"frequency": 50})  # a target must be an objective


# ---------------------------------------------------------------- physical rules

def test_rules_catch_an_unphysical_model(made):
    df, man = made
    models = ml.train_model(df, "plate")[0]
    dc = man["config"]
    mat = Material.from_dict(dc["material"])

    def features(rows):
        pr = [D.plate_prior(PanelGeometry("orthogrid", **q), mat, dc["pressure"]) for q in rows]
        return pd.concat([pd.DataFrame(rows), pd.DataFrame(pr)], axis=1)
    rows = df[df.split == "train"][D.VARIABLES].head(30).to_dict("records")
    good = research.rules(models, features, rows, dc)
    assert all(v == 0 for k in ("positive", "energy", "depth", "strut_width") for v in good[k].values()) and max(good["mirror"].values()) < 1e-9

    class Upside(ml.OutputModel):
        def predict(self, d):
            return 1 / super().predict(d)
    bad = Upside("plate", "deflection").fit(df[df.split == "train"])
    assert research.rules({"deflection": bad}, features, rows, dc)["depth"]["deflection"] == 1
    assert research.broken({"deflection": {"value": 1e-3}, "compliance": {"value": 2.0}}, 1000.0) == ["energy"]
    assert research.broken({"mass": {"value": float("nan")}}, 1.0) == ["positive"]


# ---------------------------------------------------------------- services

@pytest.fixture(scope="module")
def svc(tmp_path_factory):
    s = Services(tmp_path_factory.mktemp("home"))
    yield s
    s.close()


def test_simulations_are_proposed_approved_and_added(svc):
    cfg = {"material": AL.to_dict(), "samples": 60, "ood_samples": 10}
    ds = svc.make_dataset("Panels", cfg, workers=3)["id"]
    svc.train_models(ds, ["ridge", "plate", "plate_gp"])
    svc.train_models(ds, ["plate_gp"], seed=1)
    card = next(c for c in svc.cards(ds)["cards"] if c["contract"]["id"] == "plate_gp")
    assert (card["version"], card["versions"], card["state"], card["data"]["class"]) == (2, 2, "Numerically evaluated", "NUMERICAL")
    assert card["against_plate_theory"]["deflection"]["better"] and card["data"]["current"]
    row = {"length": 0.7, "width": 0.6, "nx": 7, "ny": 6, "strut_width": 0.004, "depth": 0.015}
    c = svc.compare(ds, row)
    assert {m["model"] for m in c["models"]} == {"ridge", "plate", "plate_gp"} and not any(m["broken_rules"] for m in c["models"])
    assert abs(c["plate"]["deflection"]["against_frame"]) < 0.2 and "not evidence" in c["measured"]
    assert svc.compare(ds, {**row, "depth": 0.03})["domain"]["status"] == "outside"
    assert {m["model"] for m in svc.consistency(ds, 30)["models"]} == {"ridge", "plate", "plate_gp"}

    old = svc.dataset(ds)[1].copy()
    p = svc.store.get(svc.plan_simulations(ds, 4)["id"], body=True)
    held = set(old[old.split.isin(["val", "calib", "test"])].group)
    assert len(p["body"]["items"]) == 4 and not {f"{i['design']['nx']}x{i['design']['ny']}" for i in p["body"]["items"]} & held
    with pytest.raises(ValueError):
        svc.decide(p["id"], "approved", ["S99"])
    svc.decide(p["id"], "approved", ["S01", "S03"], "enough for today")
    with pytest.raises(ValueError):
        svc.decide(p["id"], "rejected")
    new = svc.extend_dataset(p["id"], ["S01", "S03"])["id"]
    rec, df, _ = svc.dataset(new)
    assert len(df) == len(old) + 2 and rec["refs"]["parent"] == ds and rec["summary"]["evidence"] == "SYNTHETIC_DEMO"
    assert set(df[df.split == "test"].design_id) == set(old[old.split == "test"].design_id)
    assert rec["summary"]["version"] != svc.dataset(ds)[0]["summary"]["version"] and len(svc.dataset(ds)[1]) == len(old)


def test_tests_are_proposed_from_measurements_and_need_approval(svc):
    x = svc.example_experiment()
    series = {s["name"]: s for s in x["body"]["series"]}
    bars = [s["id"] for s in series.values() if s["model"] == "solid_bar"]
    for s in series.values():
        if s["model"] == "lattice_beam":
            svc.validate({"experiment": x["id"], "series": s["id"], "calibration": {"series": bars}})
    state = {m["id"]: m for m in svc.credibility()["models"]}
    assert state["modulus"]["state"] == "Calibration only" and state["frame"]["state"] in ("Experimentally compared", "Unresolved")
    assert not svc.credibility()["panels_tested"]
    pid = svc.plan_tests(x["id"], count=2, limits={"max_length": 0.1})["id"]
    b = svc.store.get(pid, body=True)["body"]
    assert len(b["used"]) == 2 and set(b["from_measurements"]) == {"modulus", "scatter"} and b["dropped"]
    assert b["now"]["joint_stiffness"] < b["prior"]["joint_stiffness"] and b["items"][0]["after"]["joint_stiffness"] < b["now"]["joint_stiffness"]
    with pytest.raises(ValueError):
        svc.test_sheet(pid)
    first = b["items"][0]["id"]
    svc.decide(pid, "approved", [first])
    text = report.build(svc, "Plan", {"plan": pid})
    page = (svc.store.folder(text["id"]) / "report.md").read_text("utf-8")
    assert "Proposed next tests" in page and "Approved: " + b["items"][0]["name"] in page and "Assumption: " in page
    with pytest.raises(ValueError):
        svc.plan_tests(x["id"], costs={"bar": 5.0})
    sheet = svc.test_sheet(pid)
    assert sheet.count(first + "-") == b["replicates"] and "measured_strut_width_mm" in sheet


def test_theme_choice_is_kept(tmp_path):
    from fastapi.testclient import TestClient

    from lattice.api import create_app
    with TestClient(create_app(tmp_path)) as c:
        assert c.get("/api/preferences").json() == {"theme": "system"}
        assert c.put("/api/preferences", json={"theme": "dark"}).status_code == 200 and c.put("/api/preferences", json={"theme": "pink"}).status_code == 422
        assert c.get("/api/preferences").json() == {"theme": "dark"}
        (tmp_path / "preferences.json").write_text("{broken", "utf-8")
        assert c.get("/api/preferences").json() == {"theme": "system"}
