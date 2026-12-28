"""Homogenized Kirchhoff plate for straight-through lattices, with closed-form solutions.

Curvature vector is (kxx, kyy, 2 kxy). For a strut family at angle t with length per area r:
    D += r (EI a a^T + GJ g g^T),  a = (c^2, s^2, c s),  g = (-c s, c s, (c^2 - s^2)/2)
This is exact for slender struts whose nodes are centres of inversion. It ignores transverse
shear, finite cell count and edge-frame stiffness; those are what the frame model adds.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .frame import Rigidity
from .geometry import PanelGeometry


def strut_families(g: PanelGeometry):
    """[(angle in radians, strut length per unit area)]"""
    out = []
    if g.topology in ("orthogrid", "xgrid", "trigrid"):
        out.append((0.0, 1 / g.py))
    if g.topology in ("orthogrid", "xgrid"):
        out.append((np.pi / 2, 1 / g.px))
    if g.topology != "orthogrid":
        t = np.radians(g.diagonal_angle)
        step = 2 * g.py if g.topology == "trigrid" else g.py
        out += [(t, 1 / (step * np.cos(t))), (-t, 1 / (step * np.cos(t)))]
    return out


@dataclass(frozen=True)
class Plate:
    a: float
    b: float
    D: np.ndarray
    mass_area: float

    @property
    def H(self):
        return self.D[0, 1] + 2 * self.D[2, 2]

    @property
    def S(self):
        """Stiffness scale: q / (pi^4 S) is the leading Navier amplitude over 16/pi^2."""
        return self.D[0, 0] / self.a**4 + 2 * self.H / (self.a * self.b)**2 + self.D[1, 1] / self.b**4

    @property
    def alphas(self):
        """The two dimensionless numbers that fix the normalized deflection field."""
        return self.D[0, 0] / (self.a**4 * self.S), self.D[1, 1] / (self.b**4 * self.S)

    def deflection_max(self, q):
        return q / self.S * float(navier(*self.alphas, 0.5, 0.5))

    def compliance(self, q):
        return q**2 * self.a * self.b / self.S * navier_mean(*self.alphas)

    def frequency(self):
        return np.pi / 2 * np.sqrt(self.S / self.mass_area)

    def buckling_nx(self):
        m = np.arange(1, 60)
        D = self.D
        return float(np.min(np.pi**2 * (D[0, 0] * (m / self.a)**2 + 2 * self.H / self.b**2
                                        + D[1, 1] * (self.a / m)**2 / self.b**4)))


def homogenize(g: PanelGeometry, r: Rigidity) -> Plate:
    D, length = np.zeros((3, 3)), 0.0
    for t, rho in strut_families(g):
        c, s = np.cos(t), np.sin(t)
        a, k = np.array([c*c, s*s, c*s]), np.array([-c*s, c*s, (c*c - s*s) / 2])
        D += rho * (r.EIy * np.outer(a, a) + r.GJ * np.outer(k, k))
        length += rho
    return Plate(g.length, g.width, D, r.mA * length)


def navier(a1, a2, x, y, terms=39):
    """W solving a1 W_1111 + (1-a1-a2) W_1122 + a2 W_2222 = 1, simply supported unit square."""
    m = np.arange(1, terms + 1, 2)
    M, N = np.meshgrid(m, m, indexing="ij")
    C = 16 / (np.pi**6 * M * N * (a1 * M**4 + (1 - a1 - a2) * M**2 * N**2 + a2 * N**4))
    sx, sy = np.sin(np.pi * np.multiply.outer(np.asarray(x, float), m)), \
        np.sin(np.pi * np.multiply.outer(np.asarray(y, float), m))
    return np.einsum("...m,...n,mn->...", sx, sy, C)


def navier_mean(a1, a2, terms=79):
    m = np.arange(1, terms + 1, 2)
    M, N = np.meshgrid(m, m, indexing="ij")
    return float(np.sum(64 / (np.pi**8 * (M * N)**2
                              * (a1 * M**4 + (1 - a1 - a2) * M**2 * N**2 + a2 * N**4))))
