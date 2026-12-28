"""Independent check: 3D linear elasticity of an orthogrid with scikit-fem (triquadratic hexahedra).

It shares no code with the frame model: struts are meshed as solid volumes, so joint size,
Poisson effects and shear are resolved rather than assumed. Isotropic orthogrids only.
"""
from __future__ import annotations

import numpy as np


def available() -> bool:
    try:
        import skfem  # noqa: F401
        return True
    except ImportError:
        return False


def _axis(length, cells, b, per_width, per_gap):
    pts = []
    for i in range(cells + 1):
        c = length * i / cells
        pts += list(np.linspace(c - b/2, c + b/2, per_width + 1))
        if i < cells:
            n = length * (i + 1) / cells
            # Grade towards the joints: sections change from restrained to freely warping within ~b
            s, e = c + b/2, n - b/2
            near = b * np.array([0.35, 1.0, 2.2])
            pts += [*(s + near), *np.linspace(s + near[-1], e - near[-1], per_gap + 1)[1:-1],
                    *(e - near[::-1])]
    return np.array(pts)


def solve_cubic_beam(m, nu: float, per_gap=4, per_strut=1, iterative=False, contact=None) -> dict:
    """Unit-modulus load-point stiffness of a `LatticeBeam` with a cubic core, meshed as drawn (quarter symmetry).

    Rollers press on strips of width `contact` (one strut width unless given) with uniform pressure, and displacement is
    the mean over each strip. An ideal line load is not usable: its local indentation grows without limit as the mesh is refined.
    """
    import scipy.sparse as sp
    import scipy.sparse.linalg as spla
    from skfem import Basis, BilinearForm, ElementHex2, ElementVector, FacetBasis, LinearForm, MeshHex
    from skfem.helpers import ddot, eye, sym_grad, trace

    if m.topology != "cubic":
        raise ValueError("the solid check covers cubic cores only; body diagonals need a tetrahedral mesh")
    if m.cells_length % 2 or m.cells_width % 2:
        raise ValueError("the solid check uses symmetry and needs even cell counts along the length and width")
    s = 1 / m.strut  # work in strut widths so that round-off tolerances are uniform
    P, S, half, w = m.pitch * s, m.skin * s, m.span * s / 2, (contact or m.strut) * s / 2

    def grid(lines):
        """Subdivide between lines that must be kept: struts and strips evenly, open gaps finer towards their ends."""
        lines, p = np.unique(np.round(lines, 9)), []
        for a, b in zip(lines[:-1], lines[1:]):
            t = np.linspace(0, 1, per_strut + 1) if b - a < 1.5 else 0.5 - 0.5 * np.cos(np.pi * np.linspace(0, 1, per_gap + 1))
            p += list(a + (b - a) * t[:-1])
        return np.r_[p, lines[-1]]

    faces = lambda n: [i * P + d for i in range(n + 1) for d in (-0.5, 0.5)]
    top = m.cells_depth * P + 0.5
    end = m.cells_length // 2 * P + 0.5
    if half + w > end:
        raise ValueError("the support strip reaches past the end of the specimen")
    x = grid([0.0, w, half - w, half + w, *[v for v in faces(m.cells_length // 2) if v > 0]])
    y = grid([0.0, *[v for v in faces(m.cells_width // 2) if v > 0]])
    z = grid([-0.5 - S, *faces(m.cells_depth), top + S])
    mesh = MeshHex.init_tensor(x, y, z)
    c = mesh.p[:, mesh.t].mean(1)
    on = lambda v: np.abs(v - np.round(v / P) * P) < 0.5
    core = (c[2] > -0.5) & (c[2] < top)
    mesh = mesh.remove_elements(np.where(core & (on(c[0]).astype(int) + on(c[1]) + on(c[2]) < 2))[0])
    lam, mu = nu / ((1 + nu) * (1 - 2 * nu)), 1 / (2 * (1 + nu))
    a = BilinearForm(lambda u, v, w: ddot(lam * eye(trace(sym_grad(u)), 3) + 2 * mu * sym_grad(u), sym_grad(v)))
    element = ElementVector(ElementHex2())
    basis = Basis(mesh, element, intorder=4)
    K, q = a.assemble(basis), basis.doflocs
    comp = np.zeros(basis.N, int)
    for k in range(3):
        for group in (basis.nodal_dofs, basis.facet_dofs, basis.edge_dofs, basis.interior_dofs):
            if len(group):
                comp[group[k::3].ravel()] = k

    def strip(height, mid):
        f = mesh.facets_satisfying(lambda r: (np.abs(r[2] - height) < 1e-7) & (np.abs(r[0] - mid) < w), boundaries_only=True)
        v = LinearForm(lambda v, _: v[2]).assemble(FacetBasis(mesh, element, facets=f, intorder=4))
        return v / v.sum()  # one unit of force on this quarter, and at the same time the mean displacement

    f = strip(-0.5 - S, half) - strip(top + S, 0.0)  # in balance, so any one vertical support only removes rigid motion
    at = lambda i, v: np.abs(q[i] - v) < 1e-7
    pin = np.where(at(0, 0) & at(1, 0) & at(2, -0.5 - S) & (comp == 2))[0][:1]
    held = np.union1d(np.where((at(0, 0) & (comp == 0)) | (at(1, 0) & (comp == 1)))[0], pin)
    I, u = np.setdiff1d(np.arange(basis.N), held), np.zeros(basis.N)
    A = K[I][:, I]
    if iterative:  # less memory for mesh studies
        u[I], info = spla.cg(A.tocsr(), f[I], rtol=1e-8, maxiter=30000, M=sp.diags(1 / A.diagonal()))
        if info:
            raise np.linalg.LinAlgError("the solid model did not converge")
    else:
        u[I] = spla.splu(A.tocsc(), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0, options={"SymmetricMode": True}).solve(f[I])
    volume = 4 * float(np.prod(np.ptp(mesh.p[:, mesh.t], axis=1), axis=0).sum()) / s**3
    return {"unit_stiffness": float(4 / (f @ u) / s), "dofs": int(basis.N), "volume": volume, "contact_width": 2 * w / s}


def solve_orthogrid(g, material, load, per_gap=3, per_width=2, per_depth=2) -> dict:
    import scipy.sparse.linalg as spla
    from skfem import (Basis, BilinearForm, ElementHex2, ElementVector, FacetBasis, LinearForm,
                       MeshHex, condense)
    from skfem.helpers import ddot, dot, eye, sym_grad, trace

    if g.topology != "orthogrid" or material.kind != "isotropic" or load.support != "simply_supported":
        raise ValueError("the solid check covers simply supported isotropic orthogrids only")
    if per_width % 2 or per_depth % 2:
        raise ValueError("even element counts are needed so nodes lie on the supported centre-lines")
    b, h = g.strut_width, g.depth
    mesh = MeshHex.init_tensor(_axis(g.length, g.nx, b, per_width, per_gap),
                               _axis(g.width, g.ny, b, per_width, per_gap),
                               np.linspace(-h/2, h/2, per_depth + 1))
    c = mesh.p[:, mesh.t].mean(axis=1)
    on = lambda v, p: np.abs(v - np.round(v / p) * p) < b / 2
    mesh = mesh.remove_elements(np.where(~(on(c[0], g.px) | on(c[1], g.py)))[0])
    E, nu = material.E, material.nu
    lam, mu = E * nu / ((1 + nu) * (1 - 2 * nu)), E / (2 * (1 + nu))

    @BilinearForm
    def a(u, v, w):
        e = sym_grad(u)
        return ddot(lam * eye(trace(e), 3) + 2 * mu * e, sym_grad(v))

    is_edge = lambda x, y: ((np.abs(x) < b/2) | (np.abs(x - g.length) < b/2)
                            | (np.abs(y) < b/2) | (np.abs(y - g.width) < b/2))

    @LinearForm
    def f(v, w):
        return -np.where(is_edge(w.x[0], w.x[1]), 0.5, 1.0) * v[2]

    el = ElementVector(ElementHex2())
    basis = Basis(mesh, el, intorder=4)
    top = mesh.facets_satisfying(lambda x: np.abs(x[2] - h/2) < 1e-9, boundaries_only=True)
    F = f.assemble(FacetBasis(mesh, el, facets=top, intorder=4))
    X = basis.doflocs
    comp = np.zeros(basis.N, int)
    for k in range(3):
        for group in (basis.nodal_dofs, basis.facet_dofs, basis.edge_dofs, basis.interior_dofs):
            if len(group):
                comp[group[k::3].ravel()] = k
    F *= load.pressure * g.length * g.width / -F[comp == 2].sum()
    near = lambda v, t: np.abs(v - t) < 1e-9
    mid = near(X[2], 0)
    line = mid & ((near(X[0], 0) | near(X[0], g.length)) & (X[1] > -1e-9) & (X[1] < g.width + 1e-9)
                  | (near(X[1], 0) | near(X[1], g.width)) & (X[0] > -1e-9) & (X[0] < g.length + 1e-9))
    origin, corner = mid & near(X[0], 0) & near(X[1], 0), mid & near(X[0], g.length) & near(X[1], 0)
    D = np.where((line & (comp == 2)) | (origin & (comp < 2)) | (corner & (comp == 1)))[0]
    K = a.assemble(basis)
    Kc, Fc, x, I = condense(K, F, D=D)
    x[I] = spla.spsolve(Kc.tocsc(), Fc)
    centre = mid & (comp == 2)
    return {"deflection": float(np.abs(x[centre]).max()), "compliance": float(F @ x),
            "dofs": int(basis.N), "elements": int(mesh.nelements)}
