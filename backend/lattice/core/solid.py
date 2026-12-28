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
