"""3D Timoshenko frame finite elements (SI units throughout).

Node DOF order: ux, uy, uz, rx, ry, rz. Two-node elements use the interdependent
Timoshenko shape functions (cubic deflection, quadratic rotation), for which the
transverse shear strain is constant and the static stiffness is nodally exact.
K, M and the geometric stiffness Kg all come from the same shape functions.

Per-element rigidities (EA, EIy, EIz, GJ, GAy, GAz) are inputs, so isotropic and
laminated struts share one solver. Local x is the strut axis, local z is global z
(global x for vertical struts), local y = z cross x.
"""
from __future__ import annotations

from dataclasses import dataclass, fields

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

_G, _W = np.polynomial.legendre.leggauss(4)
GAUSS = 0.5 * (_G + 1.0)
WEIGHT = 0.5 * _W


def torsion_constant(b: float, h: float) -> float:
    """Saint-Venant torsion constant of a solid rectangle (series solution)."""
    a, c = max(b, h), min(b, h)
    n = np.arange(1, 60, 2)
    series = np.sum(np.tanh(n * np.pi * a / (2 * c)) / n**5)
    return a * c**3 / 3 * (1 - 192 * c / (np.pi**5 * a) * series)


@dataclass(frozen=True)
class Rigidity:
    EA: float
    EIy: float  # bending in the local x-z plane (out of the panel plane)
    EIz: float  # bending in the local x-y plane
    GJ: float
    GAy: float  # shear-corrected, along local y
    GAz: float  # shear-corrected, along local z
    mA: float  # mass per length
    mIy: float  # rotary inertia per length about local y
    mIz: float

    @staticmethod
    def rectangle(E: float, nu: float, rho: float, b: float, h: float) -> "Rigidity":
        """Isotropic solid rectangle: width b along local y, depth h along local z."""
        if min(E, rho, b, h) <= 0 or not -1 < nu < 0.5:
            raise ValueError("E, rho, b, h must be positive and -1 < nu < 0.5")
        G, A = E / (2 * (1 + nu)), b * h
        Iy, Iz = b * h**3 / 12, h * b**3 / 12
        return Rigidity(E * A, E * Iy, E * Iz, G * torsion_constant(b, h),
                        5 / 6 * G * A, 5 / 6 * G * A, rho * A, rho * Iy, rho * Iz)

    @staticmethod
    def per_element(members: list["Rigidity"], index) -> "Rigidity":
        """One structure with several member types: element i uses members[index[i]]."""
        index = np.asarray(index, int)
        return Rigidity(**{f.name: np.array([getattr(m, f.name) for m in members], float)[index]
                           for f in fields(Rigidity)})


def _shape(xi: float, L: np.ndarray, phi: np.ndarray):
    """Deflection w, slope w', rotation psi and curvature psi' for (w1, psi1, w2, psi2)."""
    d, o = 1 + phi, np.ones_like(L)
    w = np.stack([(2*xi**3 - 3*xi**2 - phi*xi + 1 + phi) / d,
                  L * (xi**3 - (2 + phi/2)*xi**2 + (1 + phi/2)*xi) / d,
                  (-2*xi**3 + 3*xi**2 + phi*xi) / d,
                  L * (xi**3 - (1 - phi/2)*xi**2 - phi/2*xi) / d], 1)
    dw = np.stack([(6*xi**2 - 6*xi - phi) / (d*L),
                   (3*xi**2 - (4 + phi)*xi + 1 + phi/2) / d,
                   (-6*xi**2 + 6*xi + phi) / (d*L),
                   (3*xi**2 - (2 - phi)*xi - phi/2) / d], 1)
    psi = np.stack([6*(xi**2 - xi) / (d*L), (3*xi**2 - (4 + phi)*xi + 1 + phi) / d,
                    -6*(xi**2 - xi) / (d*L), (3*xi**2 - (2 - phi)*xi) / d], 1)
    dpsi = np.stack([(12*xi - 6) / (d*L**2), (6*xi - 4 - phi) / (d*L),
                     -(12*xi - 6) / (d*L**2), (6*xi - 2 + phi) / (d*L)], 1) * o[:, None]
    return w, dw, psi, dpsi


class Frame:
    def __init__(self, nodes, elements, rigidity: Rigidity):
        self.X = np.asarray(nodes, float)
        self.el = np.asarray(elements, int)
        self.r = rigidity
        d = self.X[self.el[:, 1]] - self.X[self.el[:, 0]]
        self.L = np.linalg.norm(d, axis=1)
        if np.any(self.L < 1e-12):
            raise ValueError("zero-length element")
        ex = d / self.L[:, None]
        ref = np.where(np.abs(ex[:, 2:3]) > 0.999, [[1.0, 0, 0]], [[0, 0, 1.0]])
        ey = np.cross(ref, ex)
        ey /= np.linalg.norm(ey, axis=1)[:, None]
        R = np.stack([ex, ey, np.cross(ex, ey)], 1)
        self.T = np.zeros((len(self.el), 12, 12))
        for k in range(4):
            self.T[:, 3*k:3*k+3, 3*k:3*k+3] = R
        self.dof = (self.el[:, :, None] * 6 + np.arange(6)).reshape(-1, 12)
        self.n = 6 * len(self.X)
        self.ke, self.me = self._matrices()
        self._K = self._M = None
        self._lu = {}

    # (local dofs, sign mapping theta to psi, EI, GA, rotary inertia) per bending plane
    def _planes(self):
        r = self.r
        return (([2, 4, 8, 10], np.array([1., -1, 1, -1]), r.EIy, r.GAz, r.mIy),
                ([1, 5, 7, 11], np.ones(4), r.EIz, r.GAy, r.mIz))

    def _matrices(self):
        L, r, m = self.L, self.r, len(self.L)
        k, mm = np.zeros((m, 12, 12)), np.zeros((m, 12, 12))
        rot = (r.mIy + r.mIz)  # polar inertia per length
        each = lambda v: np.broadcast_to(np.asarray(v, float), (m,))[:, None, None]
        for idx, stiff, mass in (([0, 6], r.EA, r.mA), ([3, 9], r.GJ, rot)):
            k[np.ix_(range(m), idx, idx)] = each(stiff) / L[:, None, None] * np.array([[1, -1], [-1, 1]])
            mm[np.ix_(range(m), idx, idx)] = each(mass) * L[:, None, None] / 6 * np.array([[2, 1], [1, 2]])
        for idx, s, EI, GA, inertia in self._planes():
            phi = 12 * EI / (GA * L**2)
            kb, mb = np.zeros((m, 4, 4)), np.zeros((m, 4, 4))
            for xi, wt in zip(GAUSS, WEIGHT):
                w, dw, psi, dpsi = (q * s for q in _shape(xi, L, phi))
                f = (wt * L)[:, None, None]
                op = lambda a: a[:, :, None] * a[:, None, :]
                kb += f * (each(EI) * op(dpsi) + each(GA) * op(dw - psi))
                mb += f * (each(r.mA) * op(w) + each(inertia) * op(psi))
            k[np.ix_(range(m), idx, idx)] = kb
            mm[np.ix_(range(m), idx, idx)] = mb
        return k, mm

    def _assemble(self, local):
        g = np.einsum("eji,ejk,ekl->eil", self.T, local, self.T)
        i = np.repeat(self.dof, 12, 1).ravel()
        j = np.tile(self.dof, (1, 12)).ravel()
        A = sp.csc_matrix((g.ravel(), (i, j)), (self.n, self.n))
        return (A + A.T) * 0.5

    def stiffness(self):
        if self._K is None:
            self._K = self._assemble(self.ke)
        return self._K

    def mass(self):
        if self._M is None:
            self._M = self._assemble(self.me)
        return self._M

    def _factor(self, free):
        """LU of the constrained stiffness, reused by statics, vibration and buckling."""
        key = free.tobytes()
        if key not in self._lu:
            self._lu[key] = spla.splu(self.stiffness()[free][:, free], permc_spec="MMD_AT_PLUS_A",
                                      diag_pivot_thresh=0.0, options={"SymmetricMode": True})
        return self._lu[key]

    def geometric(self, axial):
        """Kg for element axial forces (tension positive)."""
        kg = np.zeros_like(self.ke)
        m = len(self.L)
        for idx, s, EI, GA, _ in self._planes():
            phi = 12 * EI / (GA * self.L**2)
            b = np.zeros((m, 4, 4))
            for xi, wt in zip(GAUSS, WEIGHT):
                dw = _shape(xi, self.L, phi)[1] * s
                b += (wt * self.L * axial)[:, None, None] * dw[:, :, None] * dw[:, None, :]
            kg[np.ix_(range(m), idx, idx)] = b
        return self._assemble(kg)

    def line_load_z(self, p):
        """Consistent global-z line load p [N/m] on in-plane struts. Returns (F, local fe)."""
        if np.any(np.abs(self.T[:, 0, 2]) > 1e-9):
            raise ValueError("line_load_z requires struts lying in the xy plane")
        p = np.broadcast_to(np.asarray(p, float), self.L.shape)
        fe = np.zeros((len(self.L), 12))
        idx, s, EI, GA, _ = self._planes()[0]
        phi = 12 * EI / (GA * self.L**2)
        for xi, wt in zip(GAUSS, WEIGHT):
            fe[:, idx] += (wt * self.L * p)[:, None] * _shape(xi, self.L, phi)[0] * s
        F = np.zeros(self.n)
        np.add.at(F, self.dof, np.einsum("eji,ej->ei", self.T, fe))
        return F, fe

    def _free(self, fixed):
        return np.setdiff1d(np.arange(self.n), np.asarray(fixed, int))

    def solve(self, F, fixed, fe=None):
        K, free = self.stiffness(), self._free(fixed)
        u = np.zeros(self.n)
        lu = self._factor(free)
        u[free] = lu.solve(F[free])
        u[free] += lu.solve((F - K @ u)[free])  # one step of iterative refinement
        if not np.all(np.isfinite(u)):
            raise np.linalg.LinAlgError("singular system: check supports and connectivity")
        residual = K @ u - F
        scale = max(np.linalg.norm(F), 1e-300)
        ue = np.einsum("eij,ej->ei", self.T, u[self.dof])
        forces = np.einsum("eij,ej->ei", self.ke, ue) - (0 if fe is None else fe)
        return {"u": u, "reactions": np.where(np.isin(np.arange(self.n), free), 0, residual),
                "end_forces": forces, "compliance": float(F @ u),
                "relative_residual": float(np.linalg.norm(residual[free]) / scale)}

    def modes(self, fixed, k=4):
        """Natural frequencies [Hz] and shapes."""
        f = self._free(fixed)
        op = spla.LinearOperator((len(f), len(f)), self._factor(f).solve, dtype=float)
        v0 = np.random.default_rng(0).standard_normal(len(f))  # fixed start: reproducible results
        lam, v = spla.eigsh(self.stiffness()[f][:, f], k, self.mass()[f][:, f], sigma=0, which="LM",
                            OPinv=op, v0=v0)
        o = np.argsort(lam)
        shapes = np.zeros((self.n, k))
        shapes[f] = v[:, o]
        return np.sqrt(np.maximum(lam[o], 0)) / (2 * np.pi), shapes

    def buckling(self, F, fixed, k=1, axial=None):
        """Smallest positive linear-buckling multipliers of the reference load F.

        Pass `axial` (element forces, tension positive) to reuse a known prestress.
        """
        if axial is None:
            s = self.solve(F, fixed)
            axial = 0.5 * (s["end_forces"][:, 6] - s["end_forces"][:, 0])
        f = self._free(fixed)
        K, Kg = self.stiffness()[f][:, f], self.geometric(axial)[f][:, f]
        # (-Kg) v = mu K v with K positive definite; load factor = 1 / mu
        op = spla.LinearOperator((len(f), len(f)), self._factor(f).solve, dtype=float)
        v0 = np.random.default_rng(0).standard_normal(len(f))
        mu, v = spla.eigsh(-Kg, k, K, which="LA", Minv=op, v0=v0)
        o = np.argsort(-mu)
        if mu[o[0]] <= 0:
            raise ValueError("no compressive buckling mode for this load")
        shapes = np.zeros((self.n, k))
        shapes[f] = v[:, o]
        return 1 / mu[o], shapes
