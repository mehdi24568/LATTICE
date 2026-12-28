"""Benchmark suite: each case compares a computed value with an independent reference."""
from __future__ import annotations

from dataclasses import replace

import numpy as np

from .core import solid
from .core.frame import Frame, Rigidity, torsion_constant
from .core.geometry import TOPOLOGIES, PanelGeometry
from .core.laminate import Laminate
from .core.materials import LIBRARY
from .core.panel import LoadCase, analyze
from .core.plate import navier


def _case(group, name, value, reference, tol, source):
    err = value / reference - 1
    return {"group": group, "name": name, "value": float(value), "reference": float(reference),
            "relative_error": float(err), "tolerance": tol, "passed": bool(abs(err) <= tol), "source": source}


def _beam(n, r, L=1.0):
    t = np.linspace(0, L, n + 1)[:, None]
    return Frame(t * [1.0, 0, 0], np.c_[np.arange(n), np.arange(1, n + 1)], r)


def beam_cases():
    r = Rigidity.rectangle(70e9, 0.3, 2700, 0.01, 0.02)
    src = "closed-form beam theory"
    f = _beam(1, r)
    F = np.zeros(f.n)
    F[8] = 100
    yield _case("Beam", "Cantilever tip deflection with shear", f.solve(F, range(6))["u"][8],
                100 / (3 * r.EIy) + 100 / r.GAz, 1e-9, src)
    f = _beam(24, r)
    ss = [0, 1, 2, 3, 24*6 + 1, 24*6 + 2]
    yield _case("Beam", "Simply supported fundamental frequency", f.modes(ss, 1)[0][0],
                np.pi / 2 * np.sqrt(r.EIz / r.mA), 1e-3, src)
    F = np.zeros(f.n)
    F[24*6] = -1
    yield _case("Beam", "Euler column load", f.buckling(F, ss)[0][0], np.pi**2 * r.EIz, 1e-3, src)
    yield _case("Beam", "Torsion constant of a square", torsion_constant(1, 1), 0.1406, 5e-4,
                "Timoshenko & Goodier")


def laminate_cases():
    lam = Laminate(LIBRARY["cfrp_ud"].ply, [0, 30, -45], 0.005)
    ref = {"A": [[1.739e9, 3.884e8, 5.663e7], [3.884e8, 4.533e8, -1.141e8], [5.663e7, -1.141e8, 4.525e8]],
           "B": [[-3.129e6, 9.855e5, -1.072e6], [9.855e5, 1.158e6, -1.072e6], [-1.072e6, -1.072e6, 9.855e5]],
           "D": [[3.343e4, 6.461e3, -5.240e3], [6.461e3, 9.320e3, -5.596e3], [-5.240e3, -5.596e3, 7.663e3]]}
    for k, m in ref.items():
        q = getattr(lam, k) / np.array(m)
        yield _case("Laminate", f"[{k}] matrix of [0/30/-45], worst entry", q.flat[np.argmax(np.abs(q - 1))], 1.0,
                    1e-3, "Kaw (2006), Example 4.2")


def plate_cases():
    yield _case("Plate", "Isotropic square plate, centre deflection", navier(.25, .25, .5, .5) / 4, 0.00406, 1e-3,
                "Timoshenko & Woinowsky-Krieger, Table 8")
    m = LIBRARY["al6061t6"]
    for t in TOPOLOGIES:
        e = {k: [] for k in ("deflection", "compliance", "frequency")}
        for n in (1, 2, 4):
            r = analyze(PanelGeometry(t, 0.8, 0.6, 6*n, 4*n, 0.003, 0.006), m, subdivisions=1, buckling=False,
                        fields=True)
            for k in e:
                e[k].append(r["outputs"][k] / r["plate"][k])
        for k, v in e.items():  # remove the first- and second-order terms in cell size
            yield _case("Convergence", f"{t}: {k}, extrapolated to infinitely many cells",
                        (v[0] - 6*v[1] + 8*v[2]) / 3, 1.0, 0.003,
                        "homogenized plate (closed form)")


def solid_cases():
    if not solid.available():
        return
    m = LIBRARY["al6061t6"]
    ratio = []
    for b in (0.012, 0.006):
        g = PanelGeometry("orthogrid", 0.3, 0.3, 2, 2, b, 1.5 * b)
        s = solid.solve_orthogrid(g, m, LoadCase(), per_gap=6)
        ratio.append(analyze(g, m, buckling=False)["outputs"]["deflection"] / s["deflection"])
        yield _case("3D solid", f"Frame / solid deflection, strut width {b*1e3:.0f} mm", ratio[-1], 1.0, 0.10,
                    "scikit-fem triquadratic hexahedra")
    yield _case("3D solid", "Same, extrapolated to slender struts", 2*ratio[1] - ratio[0], 1.0, 0.02,
                "scikit-fem triquadratic hexahedra")


def invariance_cases():
    g, m = PanelGeometry("trigrid", 0.8, 0.6, 8, 6, 0.004, 0.012), LIBRARY["al6061t6"]
    a, b = analyze(g, m), analyze(g, replace(m, E=2 * m.E))
    yield _case("Scaling", "Deflection halves when stiffness doubles", b["outputs"]["deflection"],
                a["outputs"]["deflection"] / 2, 1e-8, "linearity")
    c = analyze(g, m, LoadCase(4000.0))
    yield _case("Scaling", "Compliance is quadratic in load", c["outputs"]["compliance"],
                4 * a["outputs"]["compliance"], 1e-8, "linearity")
    k = 2.0
    s = analyze(PanelGeometry("trigrid", .8*k, .6*k, 8, 6, .004*k, .012*k), m)
    yield _case("Scaling", "Frequency scales as 1/size", s["outputs"]["frequency"], a["outputs"]["frequency"] / k,
                1e-6, "dimensional analysis")


def run(progress=lambda d, t, note="": None, cancelled=lambda: False, include_solid=True):
    from .data import Cancelled
    suites = [beam_cases, laminate_cases, invariance_cases, plate_cases] + ([solid_cases] if include_solid else [])
    out = []
    for i, s in enumerate(suites):
        for c in s():
            out.append(c)
            progress(i, len(suites), c["name"])
            if cancelled():
                raise Cancelled
    progress(len(suites), len(suites))
    return out
