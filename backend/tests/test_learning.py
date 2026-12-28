"""Dataset integrity, leakage, metrics, calibration, applicability domain and optimization."""
import pickle

import numpy as np
import pytest

from lattice import data as D
from lattice import ml, optimize
from lattice.core.materials import LIBRARY

AL = LIBRARY["al6061t6"].to_dict()


def config(**kw):
    return D.DatasetConfig(**{"material": AL, "samples": 60, "ood_samples": 12, **kw})


@pytest.fixture(scope="session")
def made():
    return D.generate(config(), workers=3)


def test_dataset_is_reproducible_and_independent_of_workers():
    small = config(samples=20, ood_samples=4)
    a, b = D.generate(small, workers=1), D.generate(small, workers=3)
    assert a[1]["version"] == b[1]["version"]
    assert a[1]["version"] != D.generate(config(samples=20, ood_samples=4, seed=8), workers=3)[1]["version"]


def test_splits_do_not_share_cell_counts(made):
    df, man = made
    parts = {s: set(df[df.split == s].group) for s in ("train", "val", "calib", "test")}
    assert all(parts.values())
    assert sum(map(len, parts.values())) == len(set().union(*parts.values()))
    assert not D.inspect(df, man["config"]["bounds"])["duplicates"]
    ood = df[df.region == "ood"]
    assert len(ood) == 12 and not D.in_box(ood, D.DEFAULT_BOUNDS).any() and set(ood.split) <= {"ood", "unused"}


def test_rejected_and_failed_runs_are_kept_out_of_training(monkeypatch):
    wide = {**D.DEFAULT_BOUNDS, "strut_width": (0.02, 0.05), "nx": (8, 20), "ny": (8, 20)}
    df = D.sample_designs(config(bounds=wide, ood_samples=0))
    assert (df.status == "rejected").any() and df[df.status == "rejected"].error.str.len().min() > 10
    real, n = D.analyze, [0]

    def flaky(*a, **k):
        n[0] += 1
        if n[0] % 5 == 0:
            raise np.linalg.LinAlgError("singular")
        return real(*a, **k)
    monkeypatch.setattr(D, "analyze", flaky)
    df, man = D.generate(config(samples=20, ood_samples=0), workers=1)
    bad = df[df.status == "failed"]
    assert len(bad) == man["counts"]["failed"] == 4 and set(bad.split) == {"unused"} and "singular" in bad.error.iloc[0]


def test_metrics_by_hand():
    m = ml.metrics(np.array([1., 2, 4]), np.array([1., 3, 3]))
    assert m["mae"] == pytest.approx(2 / 3) and m["rmse"] == pytest.approx(np.sqrt(2 / 3))
    assert m["mape"] == pytest.approx(0.25) and m["max_abs"] == 1
    assert m["r2"] == pytest.approx(1 - 2 / np.sum((np.array([1, 2, 4]) - 7 / 3)**2))


def test_models_only_see_training_data(made):
    df = made[0]
    tr = df[df.split == "train"]
    m = ml.OutputModel("ridge", "deflection").fit(tr)
    assert np.allclose(m.scaler.mean_, np.log(tr[D.VARIABLES].to_numpy(float)).mean(0))
    spoiled = df.copy()
    spoiled.loc[spoiled.split != "train", D.TARGETS] = 1e9  # changing other splits must not change the fit
    a, b = (ml.train_model(x, "ridge")[0]["deflection"].predict(tr) for x in (df, spoiled))
    assert np.array_equal(a, b)


def test_benchmark_persistence_and_known_physics(made):
    df = made[0]
    models, rep = ml.train_model(df, "plate_gp")
    test, m = df[df.split == "test"], models["deflection"]
    assert np.array_equal(pickle.loads(pickle.dumps(models))["deflection"].predict(test), m.predict(test))
    assert rep["targets"]["mass"]["test"]["mape"] < 1e-6  # the prior uses the exact strut-union area
    others = [ml.train_model(df, k)[1]["targets"]["deflection"]["test"]["mape"] for k in ("gradient_boosting", "plate")]
    assert rep["targets"]["deflection"]["test"]["mape"] < min(others)


def test_conformal_quantile_and_coverage():
    m = ml.OutputModel("ridge", "deflection")
    m.scores = np.arange(1., 10)
    assert m.half_width(0.9) == 9 and m.half_width(0.5) == 5 and m.half_width(0.95) == np.inf
    rng, hit = np.random.default_rng(0), []
    for _ in range(2000):  # exchangeable scores must be covered at about the requested rate
        m.scores = np.sort(rng.exponential(size=30))
        hit.append(rng.exponential() <= m.half_width(0.8))
    assert 0.77 < np.mean(hit) < 0.85


def test_applicability_domain(made):
    df = made[0]
    tr = df[df.split == "train"]
    dom = ml.Domain(tr, D.DEFAULT_BOUNDS)
    assert (dom.assess(df[df.region == "ood"])[0] == "outside").all()
    assert (dom.assess(tr)[0] == "inside").mean() > 0.9
    status, _, why = dom.assess(tr.iloc[:1].assign(depth=0.05))
    assert status[0] == "outside" and "depth" in why[0]


def test_sorting_and_hypervolume_by_hand():
    F = np.array([[1, 4], [2, 2], [4, 1], [3, 3], [5, 5]])
    assert optimize.nondominated_sort(F).tolist() == [0, 0, 0, 1, 2]
    rank = optimize.nondominated_sort(F, [0, 1, 0, 0, 0])
    assert rank[1] == rank.max() and (np.delete(rank, 1) < rank[1]).all()  # infeasible designs rank last
    assert optimize.hypervolume2(F[:3], [5, 5]) == pytest.approx(4 * 1 + 3 * 2 + 1 * 1)


def test_search_on_problems_with_known_fronts():
    def zdt1(X):
        g = 1 + 9 * X[:, 1:].mean(1)
        return np.c_[X[:, 0], g * (1 - np.sqrt(X[:, 0] / g))], np.zeros(len(X))
    X, F, _ = optimize.nsga2(zdt1, [0] * 6, [1] * 6, 60, 150, 1)
    assert np.abs(F[:, 1] - (1 - np.sqrt(F[:, 0]))).max() < 0.05 and np.ptp(F[:, 0]) > 0.9
    assert np.array_equal(X, optimize.nsga2(zdt1, [0] * 6, [1] * 6, 60, 150, 1)[0])

    def bnh(X):  # Binh and Korn: the front is x = y up to 3, then y = 3
        x, y = X.T
        c = np.maximum(0, (x - 5)**2 + y**2 - 25) + np.maximum(0, 7.7 - (x - 8)**2 - (y + 3)**2)
        return np.c_[4*x*x + 4*y*y, (x - 5)**2 + (y - 5)**2], c
    X, F, cv = optimize.nsga2(bnh, [0, 0], [5, 3], 60, 60, 1)
    low, t = F[F[:, 0] < 72], np.linspace(0, 5, 60)
    assert (low[:, 1] - 2 * (np.sqrt(low[:, 0] / 8) - 5)**2).min() > -1e-9  # nothing beats the true front
    ideal, _ = bnh(np.c_[t, np.minimum(t, 3)])
    found, best = (optimize.hypervolume2(f, [140, 52]) for f in (F, ideal))
    assert (cv == 0).all() and 0.99 < found / best < 1.01


def test_every_reported_design_is_checked_by_the_frame_model():
    small = dict(evaluator="frame", population=10, generations=3, verify=6, baseline_samples=6)
    cfg = optimize.OptimizeConfig(**small)
    r = optimize.run(cfg, "orthogrid", AL, 2000.0, D.DEFAULT_BOUNDS)
    for c in r["candidates"]:
        out = optimize._frame_output("orthogrid", LIBRARY["al6061t6"], 2000.0, c["design"])
        assert out["deflection"] == pytest.approx(c["outputs"]["deflection"], rel=1e-9)
        assert c["feasible"] == (max(optimize.violations(cfg, out).values()) == 0) and (c["feasible"] or not c["pareto"])
        assert c["design"]["length"] == 0.7
    hopeless = optimize.OptimizeConfig(**{**small, "generations": 1, "baseline_samples": 0}, min_frequency=1e5)
    none = optimize.run(hopeless, "orthogrid", AL, 2000.0, D.DEFAULT_BOUNDS)
    assert not any(c["feasible"] or c["pareto"] for c in none["candidates"])


def test_bad_settings_are_refused():
    for bad in ({"objectives": ("mass", "mass")}, {"max_deflection": -1}, {"population": 2}):
        with pytest.raises(ValueError):
            optimize.OptimizeConfig(**bad)
    for bad in ({"samples": 3}, {"method": "x"}, {"bounds": {}}):
        with pytest.raises(ValueError):
            config(**bad)
