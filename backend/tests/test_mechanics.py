"""Geometry, laminate, panel physics, exports and the published-benchmark suite."""
import numpy as np
import pytest

from lattice import verification
from lattice.core import export
from lattice.core.geometry import TOPOLOGIES, GeometryError, PanelGeometry
from lattice.core.laminate import Laminate, Ply, qbar
from lattice.core.materials import LIBRARY, Material
from lattice.core.panel import LoadCase, analyze

AL, CF = LIBRARY["al6061t6"], LIBRARY["cfrp_mix"]
G = dict(length=0.6, width=0.5, nx=4, ny=4, strut_width=0.004, depth=0.012)


@pytest.mark.parametrize("t", TOPOLOGIES)
def test_every_lattice_is_one_connected_part(t):
    p = PanelGeometry(t, **G).properties()
    assert p["connected_components"] == 1 and p["volume_m3"] > 0


def test_orthogrid_area_counts_joints_once():
    b, L, W, n = G["strut_width"], G["length"], G["width"], 4
    exact = (L + b) * (W + b) - n * n * (L / n - b) * (W / n - b)
    assert PanelGeometry("orthogrid", **G).footprint().area == pytest.approx(exact, rel=1e-12)


@pytest.mark.parametrize("bad", [{"nx": 1}, {"nx": 4.5}, {"depth": float("nan")}, {"length": -1}, {"topology": "x"},
                                 {"strut_width": 0.05, "nx": 24}])
def test_impossible_geometry_is_refused(bad):
    with pytest.raises(GeometryError):
        PanelGeometry(**{"topology": "orthogrid", **G, **bad})


def test_laminate_invariants():
    p = CF.ply
    assert np.allclose(qbar(p, 0), p.Q) and np.allclose(qbar(p, 180), p.Q, atol=1e-3 * p.G12)
    first = lambda q: q[0, 0] + q[1, 1] + 2 * q[0, 1]  # unchanged by rotation
    assert first(qbar(p, 37)) == pytest.approx(first(p.Q), rel=1e-12)
    s = Laminate(p, [0, 45, -45, -45, 45, 0], 1e-3)
    assert np.abs(s.B).max() < 1e-9 * np.abs(s.A).max() and s.symmetric and s.balanced
    assert not Laminate(p, [0, 45], 1e-3).symmetric


def test_unphysical_materials_are_refused():
    with pytest.raises(ValueError):
        Ply(10e9, 100e9, 0.5, *[5e9] * 3, *[1e8] * 5)  # nu12^2 > E1/E2
    with pytest.raises(ValueError):
        Material.from_dict({**CF.to_dict(), "layup": [0, 45]})


@pytest.mark.parametrize("m", [AL, CF], ids=["metal", "laminate"])
def test_response_is_linear_in_pressure(m):
    g = PanelGeometry("xgrid", **G)
    a, b = (analyze(g, m, LoadCase(p), buckling=False)["outputs"] for p in (1000, 3000))
    assert b["deflection"] / a["deflection"] == pytest.approx(3, rel=1e-8)
    assert b["compliance"] / a["compliance"] == pytest.approx(9, rel=1e-8)
    assert b["strength_index"] / a["strength_index"] == pytest.approx(3, rel=1e-8)
    assert b["frequency"] == pytest.approx(a["frequency"], rel=1e-9)


def test_turning_the_panel_changes_nothing():
    a = analyze(PanelGeometry("orthogrid", **{**G, "ny": 5}), AL, buckling=False)["outputs"]
    turned = {**G, "length": G["width"], "width": G["length"], "nx": 5}
    b = analyze(PanelGeometry("orthogrid", **turned), AL, buckling=False)["outputs"]
    for k in a:
        assert a[k] == pytest.approx(b[k], rel=1e-8), k


def test_physical_trends_balance_and_warnings():
    g = PanelGeometry("orthogrid", **G)
    a = analyze(g, AL, fields=True, modes=3)
    c = analyze(g, AL, LoadCase(2000, "clamped"))["outputs"]
    assert c["deflection"] < a["outputs"]["deflection"] and c["frequency"] > a["outputs"]["frequency"]
    assert a["diagnostics"]["equilibrium_error"] < 1e-9
    assert a["frequencies_hz"] == sorted(a["frequencies_hz"])
    # the coloured picture must show the reported number
    assert max(a["fields"]["strength_index"]) == a["outputs"]["strength_index"]
    heavy = analyze(g, AL, LoadCase(5e5), buckling=False)["warnings"]
    assert any("small-displacement" in w for w in heavy) and any("yield" in w for w in heavy)


def test_clamped_edges_reach_the_classical_plate_value():
    """An equilateral grid bends isotropically: w = 0.001265 q a^4 / D for a clamped square plate."""
    from lattice.core.plate import homogenize
    ratio = []
    for nx, ny in ((7, 8), (14, 16)):
        g = PanelGeometry("trigrid", 1.0, 1.0, nx, ny, 0.001, 0.002)
        D = homogenize(g, AL.rigidity(g.strut_width, g.depth)).D
        assert D[0, 0] == pytest.approx(D[1, 1], rel=0.03)
        r = analyze(g, AL, LoadCase(1.0, "clamped"))
        ratio.append(r["outputs"]["deflection"] / (0.001265 / np.sqrt(D[0, 0] * D[1, 1])))
    limit = 2 * ratio[1] - ratio[0]  # first-order error in cell size
    print("clamped plate ratio", ratio, limit)
    assert abs(ratio[1] - 1) < abs(ratio[0] - 1) + 1e-3 and limit == pytest.approx(1, abs=0.02)


def test_clamping_raises_out_of_plane_buckling():
    g = PanelGeometry("orthogrid", **G)
    a, b = (analyze(g, AL, LoadCase(2000, s), fields=True)["buckling"] for s in ("simply_supported", "clamped"))
    assert b["out_of_plane"] > 1.5 * a["out_of_plane"] and b["in_plane"] == pytest.approx(a["in_plane"], rel=1e-6)


def test_stiffness_scaling_keeps_the_original():
    m, g = CF.scaled(2), PanelGeometry("orthogrid", **G)
    a, b = (analyze(g, x, buckling=False)["outputs"]["deflection"] for x in (CF, m))
    assert a / b == pytest.approx(2, rel=1e-9) and CF.ply.E1 * 2 == m.ply.E1


@pytest.mark.parametrize("t,fmt", [*[(t, "stl") for t in TOPOLOGIES], ("diagrid", "step"), ("xgrid", "json")])
def test_exports_are_read_back_and_match(t, fmt, tmp_path):
    if fmt == "step" and not export.step_available():
        pytest.skip("build123d is not installed")
    r = export.export(PanelGeometry(t, **G), AL.to_dict(), fmt, tmp_path, "panel")
    assert r["check"]["passed"], r


def test_published_benchmarks():
    cases = verification.run()
    bad = [(c["name"], c["relative_error"]) for c in cases if not c["passed"]]
    assert len(cases) >= 20 and not bad
