"""Classical Lamination Theory (Kirchhoff-Love kinematics, plane-stress plies).

Convention: ply 0 is the bottom ply, z points up, angles in degrees from the strut axis.
Engineering shear strain is used throughout, so [N, M] = [[A, B], [B, D]] [e0, k].
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Ply:
    E1: float
    E2: float
    nu12: float
    G12: float
    G13: float
    G23: float
    Xt: float
    Xc: float
    Yt: float
    Yc: float
    S: float

    def __post_init__(self):
        if min(self.E1, self.E2, self.G12, self.G13, self.G23, self.Xt, self.Xc,
               self.Yt, self.Yc, self.S) <= 0:
            raise ValueError("ply moduli and strengths must be positive")
        if self.nu12**2 >= self.E1 / self.E2:
            raise ValueError("ply constants violate positive-definite compliance")

    @property
    def Q(self) -> np.ndarray:
        nu21 = self.nu12 * self.E2 / self.E1
        d = 1 - self.nu12 * nu21
        return np.array([[self.E1 / d, self.nu12 * self.E2 / d, 0],
                         [self.nu12 * self.E2 / d, self.E2 / d, 0],
                         [0, 0, self.G12]])


def stress_transform(deg: float) -> np.ndarray:
    """Maps laminate-axis stress (xx, yy, xy) to ply-axis stress (11, 22, 12)."""
    t = np.radians(deg)
    c, s = np.cos(t), np.sin(t)
    return np.array([[c*c, s*s, 2*s*c], [s*s, c*c, -2*s*c], [-s*c, s*c, c*c - s*s]])


def qbar(ply: Ply, deg: float) -> np.ndarray:
    # strain_12 = T(theta)^-T strain_xy for engineering strain, so Qbar = T^-1 Q T^-T
    Ti = stress_transform(-deg)
    return Ti @ ply.Q @ Ti.T


class Laminate:
    def __init__(self, ply: Ply, angles, ply_thickness: float):
        self.ply, self.angles, self.t = ply, [float(a) for a in angles], float(ply_thickness)
        if not self.angles or self.t <= 0:
            raise ValueError("a laminate needs at least one ply of positive thickness")
        self.h = self.t * len(self.angles)
        self.z = -self.h / 2 + self.t * np.arange(len(self.angles) + 1)
        self.Qb = np.array([qbar(ply, a) for a in self.angles])
        dz = [np.diff(self.z**p) / p for p in (1, 2, 3)]
        self.A, self.B, self.D = (np.einsum("k,kij->ij", d, self.Qb) for d in dz)
        self.ABD = np.block([[self.A, self.B], [self.B, self.D]])
        self.abd = np.linalg.inv(self.ABD)

    @property
    def symmetric(self) -> bool:
        return self.angles == self.angles[::-1]

    @property
    def balanced(self) -> bool:
        off = [a % 180 for a in self.angles if a % 90]
        return all(off.count(a) == off.count((-a) % 180) for a in set(off))

    def beam_moduli(self) -> dict:
        """Effective strip moduli with free lateral edges (N_y = M_y = 0)."""
        G13 = np.mean([self.ply.G13 * np.cos(np.radians(a))**2
                       + self.ply.G23 * np.sin(np.radians(a))**2 for a in self.angles])
        return {"E_axial": 1 / (self.h * self.abd[0, 0]),
                "E_bend": 12 / (self.h**3 * self.abd[3, 3]),
                "G_xy": 1 / (self.h * self.abd[2, 2]),
                "G_xz": float(G13)}

    def ply_stresses(self, resultants: np.ndarray) -> np.ndarray:
        """Ply-axis stresses for (m, 6) resultants [N, M] per width -> (m, plies, 2 faces, 3)."""
        e = np.atleast_2d(resultants) @ self.abd.T
        zz = np.stack([self.z[:-1], self.z[1:]], 1)
        strain = e[:, None, None, :3] + zz[None, :, :, None] * e[:, None, None, 3:]
        T = np.array([stress_transform(a) for a in self.angles])
        return np.einsum("kab,kbc,mkfc->mkfa", T, self.Qb, strain)

    def max_stress_index(self, s: np.ndarray) -> np.ndarray:
        """Largest stress/allowable ratio; failure at 1, linear in load."""
        p = self.ply
        return np.max([np.where(s[..., 0] >= 0, s[..., 0] / p.Xt, -s[..., 0] / p.Xc),
                       np.where(s[..., 1] >= 0, s[..., 1] / p.Yt, -s[..., 1] / p.Yc),
                       np.abs(s[..., 2]) / p.S], axis=0)

    def tsai_hill_index(self, s: np.ndarray) -> np.ndarray:
        """Square root of the Tsai-Hill sum (sign-aware allowables), so it scales with load."""
        p = self.ply
        X = np.where(s[..., 0] >= 0, p.Xt, p.Xc)
        X2 = np.where(s[..., 1] >= 0, p.Xt, p.Xc)
        Y = np.where(s[..., 1] >= 0, p.Yt, p.Yc)
        f = (s[..., 0]/X)**2 - s[..., 0]*s[..., 1]/X2**2 + (s[..., 1]/Y)**2 + (s[..., 2]/p.S)**2
        return np.sqrt(np.maximum(f, 0))
