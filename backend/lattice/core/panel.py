"""Reference analysis of a lattice panel: static pressure, free vibration, linear buckling."""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass

import numpy as np

from .. import SOLVER_VERSION
from .frame import Frame
from .geometry import PanelGeometry
from .materials import Material
from .plate import homogenize

OUTPUTS = {  # name: (unit, description, calculation path)
    "mass": ("kg", "Panel mass", "density x depth x exact planform area of the strut union"),
    "deflection": ("m", "Largest transverse displacement", "max |uz| over frame nodes"),
    "compliance": ("J", "External work F.u under the pressure load", "load vector dot displacement"),
    "strength_index": ("-", "Strength demand / capacity (failure at 1)",
                       "von Mises/yield for metals, Tsai-Hill first ply for laminates, from strut end forces"),
    "frequency": ("Hz", "Fundamental transverse natural frequency",
                  "lowest out-of-plane eigenvalue of K v = w^2 M v"),
    "buckling_load": ("N/m", "Critical uniform edge compression along the length",
                      "lowest positive eigenvalue of (K + l Kg) v = 0, out-of-plane or in-plane"),
}


@dataclass(frozen=True)
class LoadCase:
    pressure: float = 2000.0  # Pa, downward, uniform over length x width
    support: str = "simply_supported"  # or "clamped"

    def __post_init__(self):
        if self.support not in ("simply_supported", "clamped"):
            raise ValueError("support must be simply_supported or clamped")
        if not (np.isfinite(self.pressure) and 0 < self.pressure <= 1e7):
            raise ValueError("pressure must be in (0, 1e7] Pa")


def _supports(g, X, support):
    x, y = X[:, 0], X[:, 1]
    tol = 1e-9
    left, right = x < tol, x > g.length - tol
    bottom, top = y < tol, y > g.width - tol
    edge = np.where(left | right | bottom | top)[0]
    if support == "clamped":
        rx = ry = edge
    else:
        # w = 0 along a whole edge also means zero slope along it, so the tangential slope is
        # fixed at edge nodes; without this the answer would depend on the edge subdivision.
        rx, ry = np.where(left | right)[0], np.where(bottom | top)[0]
    # Both supports act out of plane only. In plane the edges can move, which edge compression needs;
    # the last three entries just stop rigid motion.
    o, c = np.where(left & bottom)[0][0], np.where(right & bottom)[0][0]
    return np.unique(np.r_[edge * 6 + 2, rx * 6 + 3, ry * 6 + 4, 6 * o, 6 * o + 1, 6 * c + 1]), left, right


def pressure_line_load(g, frame, edge, pressure):
    """Pressure as a strut line load; edge struts border one cell, so they carry half weight."""
    w = np.where(edge, 0.5, 1.0)
    return -pressure * g.length * g.width * w / (w @ frame.L)


def _edge_compression(g, mesh_joint, X, left, right):
    """Unit compression [1 N/m] on both short edges, lumped to joints by tributary width."""
    F = np.zeros(6 * len(X))
    for side, sign in ((left, 1.0), (right, -1.0)):
        ids = np.where(side & mesh_joint)[0]
        ids = ids[np.argsort(X[ids, 1])]
        y = X[ids, 1]
        mid = np.r_[y[0], (y[1:] + y[:-1]) / 2, y[-1]]
        F[ids * 6] = sign * np.diff(mid)
    return F


def section_stress(material: Material, b, h, f):
    """Stress state at strut ends from local end forces f (m, 12).

    Isotropic: outer-fibre normal stress combined with peak torsion + transverse shear. The peaks
    occur at different points, so the combination is conservative.
    Laminate: plate resultants at both width edges -> ply stresses -> criteria. Transverse shear and
    interlaminar stress are not in the ply criterion.
    """
    ends = np.stack([f[:, :6] * -1.0, f[:, 6:]], 1).reshape(-1, 6)
    N, Vy, Vz, T, My, Mz = ends.T
    A, Iy, Iz = b * h, b * h**3 / 12, h * b**3 / 12
    if material.kind == "isotropic":
        sigma = np.abs(N) / A + np.abs(My) * h / 2 / Iy + np.abs(Mz) * b / 2 / Iz
        a, c = max(b, h), min(b, h)
        n = np.arange(1, 60, 2)
        J = a * c**3 / 3 * (1 - 192 * c / (np.pi**5 * a) * np.sum(np.tanh(n*np.pi*a/(2*c)) / n**5))
        k = 1 - 8 / np.pi**2 * np.sum(1 / (n**2 * np.cosh(np.minimum(n * np.pi * a / (2 * c), 700))))
        tau = np.abs(T) * c / J * k + 1.5 * np.hypot(Vy, Vz) / A
        vm = np.sqrt(sigma**2 + 3 * tau**2)
        out = {"index": vm / material.yield_strength, "normal": sigma, "shear": tau, "von_mises": vm}
    else:
        lam = material.laminate(h)
        idx, ms, s1 = [], [], []
        for sgn in (1.0, -1.0):
            R = np.zeros((len(N), 6))
            R[:, 0] = N / b + sgn * Mz * (b / 2) * h / Iz
            R[:, 3] = -My / b  # +My compresses the top face; M_x is positive in tension at +z
            R[:, 5] = T / (2 * b)
            s = lam.ply_stresses(R)
            idx.append(lam.tsai_hill_index(s).max((1, 2)))
            ms.append(lam.max_stress_index(s).max((1, 2)))
            s1.append(np.abs(s[..., 0]).max((1, 2)))
        out = {"index": np.max(idx, 0), "max_stress_index": np.max(ms, 0), "normal": np.max(s1, 0)}
    return {k: v.reshape(-1, 2).max(1) for k, v in out.items()}


def analyze(g: PanelGeometry, material: Material, load: LoadCase = LoadCase(), *, subdivisions=2,
            modes=1, buckling=True, fields=False) -> dict:
    t0 = time.perf_counter()
    X, el, edge = g.mesh(subdivisions)
    joints = np.zeros(len(X), bool)
    joints[np.unique(g.mesh(1)[1])] = True if subdivisions == 1 else False
    if subdivisions > 1:
        J = {tuple(np.round(p, 9)) for p in g.mesh(1)[0]}
        joints = np.array([tuple(np.round(p, 9)) in J for p in X])
    solid_area = g.footprint().area
    mass = material.density * g.depth * solid_area
    L = np.linalg.norm(X[el[:, 1]] - X[el[:, 0]], axis=1)
    mass_factor = solid_area / (L.sum() * g.strut_width)  # joints are counted once, as in the solid
    r = material.rigidity(g.strut_width, g.depth, mass_factor)
    frame = Frame(X, el, r)
    fixed, left, right = _supports(g, X, load.support)
    F, fe = frame.line_load_z(pressure_line_load(g, frame, edge, load.pressure))
    # A flat, symmetric panel decouples: (uz, rx, ry) bends, (ux, uy, rz) stretches in plane.
    k = np.arange(frame.n) % 6
    bend = np.union1d(fixed, np.where((k < 2) | (k == 5))[0])
    plane = np.union1d(fixed, np.where((k >= 2) & (k < 5))[0])
    s = frame.solve(F, bend, fe)
    uz = s["u"][2::6]
    stress = section_stress(material, g.strut_width, g.depth, s["end_forces"])
    freq, shapes = frame.modes(bend, modes)
    out = {"mass": mass, "deflection": float(np.abs(uz).max()), "compliance": s["compliance"],
           "strength_index": float(stress["index"].max()), "frequency": float(freq[0])}
    bshape = None
    if buckling:
        pre = frame.solve(_edge_compression(g, joints, X, left, right), plane)["end_forces"]
        axial = 0.5 * (pre[:, 6] - pre[:, 0])
        crit = {n: frame.buckling(None, f, axial=axial) for n, f in (("out_of_plane", bend), ("in_plane", plane))}
        family = min(crit, key=lambda n: crit[n][0][0])
        out["buckling_load"] = float(crit[family][0][0])
        bshape = crit["out_of_plane"][1]
    total = load.pressure * g.length * g.width
    plate = homogenize(g, r)
    warnings = list(g.properties()["warnings"]) if fields else []
    if out["deflection"] > 0.5 * g.depth:
        warnings.append("deflection exceeds half the depth: linear small-displacement theory overestimates it")
    if out["strength_index"] >= 1:
        warnings.append("strength index >= 1: predicted yield or first-ply failure, linear results no longer apply")
    result = {
        "outputs": out,
        "diagnostics": {
            "solver": SOLVER_VERSION, "dofs": frame.n, "elements": len(el), "subdivisions": subdivisions,
            "relative_residual": s["relative_residual"],
            "equilibrium_error": float(abs(s["reactions"][2::6].sum() - total) / total),
            "converged": bool(s["relative_residual"] < 1e-8),
            "duration_s": time.perf_counter() - t0,
        },
        "warnings": warnings,
    }
    if not result["diagnostics"]["converged"]:
        raise np.linalg.LinAlgError(f"linear solve residual {s['relative_residual']:.1e} exceeds 1e-8")
    if fields:
        result["frequencies_hz"] = freq.tolist()
        result["strength_criterion"] = material.to_dict()["failure_criterion"]
        if buckling:
            result["buckling"] = {"governing": family, **{n: float(v[0][0]) for n, v in crit.items()}}
        result["in_plane_frequency_hz"] = float(frame.modes(plane, 1)[0][0])
        if result["in_plane_frequency_hz"] < out["frequency"]:
            result["warnings"].append("an in-plane sway mode lies below the transverse mode because the edges "
                                      "are free to move in plane; attach the panel to a stiff frame to suppress it")
        result["peak_stress"] = {k: float(v.max()) for k, v in stress.items()}
        if load.support == "simply_supported":
            result["plate"] = {"deflection": plate.deflection_max(load.pressure),
                               "compliance": plate.compliance(load.pressure),
                               "frequency": plate.frequency(), "buckling_load": plate.buckling_nx(),
                               "alphas": plate.alphas}
        norm = lambda v: (v / np.abs(v).max()).tolist()
        result["fields"] = {
            "nodes": X[:, :2].tolist(), "elements": el.tolist(), "edge": edge.tolist(),
            "uz": uz.tolist(), "strength_index": stress["index"].tolist(),
            "modes": [norm(shapes[2::6, i]) if np.abs(shapes[2::6, i]).max() > 1e-6 * np.abs(shapes[:, i]).max()
                      else None for i in range(shapes.shape[1])],
            "buckling": None if bshape is None else norm(bshape[2::6, 0]),
        }
    return result


def mesh_study(g, material, load=LoadCase(), levels=(1, 2, 4)) -> list[dict]:
    rows = [{"subdivisions": n, **(r := analyze(g, material, load, subdivisions=n))["outputs"],
             "dofs": r["diagnostics"]["dofs"]} for n in levels]
    for row in rows:
        row["change_vs_finest"] = {k: row[k] / rows[-1][k] - 1 for k in OUTPUTS}
    return rows


def config_dict(g, material, load):
    return {"geometry": g.to_dict(), "material": material.to_dict(), "load": asdict(load)}
