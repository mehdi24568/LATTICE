"""Materials with explicit provenance. SI units.

provenance: "sourced" (values read in the cited source), "user", or "example" (illustrative).
Any constant that is an assumption rather than a sourced value is listed in `assumptions`.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from .frame import Rigidity, torsion_constant
from .laminate import Laminate, Ply


@dataclass(frozen=True)
class Material:
    id: str
    name: str
    kind: str  # "isotropic" | "laminate"
    density: float
    provenance: str
    source: str
    E: float | None = None
    nu: float | None = None
    yield_strength: float | None = None
    ply: Ply | None = None
    layup: tuple = ()
    assumptions: tuple = field(default_factory=tuple)

    def __post_init__(self):
        if self.density <= 0:
            raise ValueError("density must be positive")
        if self.provenance not in ("sourced", "user", "example"):
            raise ValueError("provenance must be sourced, user or example")
        if self.kind == "isotropic":
            if not (self.E and self.E > 0 and self.nu is not None and -1 < self.nu < 0.5
                    and self.yield_strength and self.yield_strength > 0):
                raise ValueError("isotropic materials need E > 0, -1 < nu < 0.5 and a yield strength")
        elif self.kind == "laminate":
            if self.ply is None or not self.layup:
                raise ValueError("laminate materials need ply constants and a layup")
            lam = self.laminate(0.01)
            if not lam.symmetric or not lam.balanced:
                raise ValueError("the strut model requires a symmetric, balanced layup "
                                 "(otherwise extension, bending and shear couple)")
        else:
            raise ValueError(f"unknown material kind {self.kind!r}")

    def laminate(self, depth: float) -> Laminate:
        """Plies stacked through the strut depth; the layup is scaled to fill it."""
        return Laminate(self.ply, self.layup, depth / len(self.layup))

    def rigidity(self, b: float, h: float, mass_factor: float = 1.0) -> Rigidity:
        if self.kind == "isotropic":
            r = Rigidity.rectangle(self.E, self.nu, self.density, b, h)
        else:
            lam = self.laminate(h)
            m = lam.beam_moduli()
            Gt = 12 / (h**3 * lam.abd[5, 5])  # twisting modulus of the laminate
            # Orthotropic Saint-Venant torsion reduces to the isotropic case by stretching width
            s = np.sqrt(Gt / m["G_xz"])
            GJ = s * Gt * torsion_constant(b / s, h)
            A = b * h
            r = Rigidity(m["E_axial"] * A, m["E_bend"] * b * h**3 / 12, m["E_axial"] * h * b**3 / 12,
                         GJ, 5/6 * m["G_xy"] * A, 5/6 * m["G_xz"] * A, self.density * A,
                         self.density * b * h**3 / 12, self.density * h * b**3 / 12)
        return replace(r, mA=r.mA * mass_factor, mIy=r.mIy * mass_factor, mIz=r.mIz * mass_factor)

    def scaled(self, stiffness: float) -> "Material":
        """Copy with all elastic moduli multiplied (for robustness studies)."""
        if self.kind == "isotropic":
            return replace(self, E=self.E * stiffness)
        p = self.ply
        return replace(self, ply=replace(p, **{k: getattr(p, k) * stiffness
                                               for k in ("E1", "E2", "G12", "G13", "G23")}))

    def to_dict(self) -> dict:
        d = {k: getattr(self, k) for k in ("id", "name", "kind", "density", "provenance", "source",
                                           "E", "nu", "yield_strength")}
        d["layup"], d["assumptions"] = list(self.layup), list(self.assumptions)
        d["ply"] = dict(self.ply.__dict__) if self.ply else None
        d["failure_criterion"] = "von Mises yield" if self.kind == "isotropic" else "Tsai-Hill first ply"
        if self.kind == "laminate":
            d["effective_moduli"] = self.laminate(0.01).beam_moduli()
        return d

    @staticmethod
    def from_dict(d: dict) -> "Material":
        keys = ("id", "name", "kind", "density", "provenance", "source", "E", "nu", "yield_strength")
        return Material(**{k: d.get(k) for k in keys}, ply=Ply(**d["ply"]) if d.get("ply") else None,
                        layup=tuple(d.get("layup") or ()), assumptions=tuple(d.get("assumptions") or ()))


_KAW = ("Kaw, Mechanics of Composite Materials, 2nd ed. (2006), Table 2.1 (stiffness, strength; from "
        "Tsai & Hahn) and Table 1.1 (specific gravity)")
_G23 = "G13 = G12 and G23 = 0.5 G12 are assumptions; the source gives in-plane constants only"
_CFRP = Ply(181e9, 10.30e9, 0.28, 7.17e9, 7.17e9, 3.585e9, 1500e6, 1500e6, 40e6, 246e6, 68e6)
_GFRP = Ply(38.6e9, 8.27e9, 0.26, 4.14e9, 4.14e9, 2.07e9, 1062e6, 610e6, 31e6, 118e6, 72e6)
_MIX = (0, 0, 45, -45, 0, 0, -45, 45, 0, 0)

LIBRARY = {m.id: m for m in (
    Material("al6061t6", "Aluminium EN AW-6061 T6", "isotropic", 2700, "sourced",
             "Yield 240 MPa: EN 1999-1-1 Table 3.2b (extrusions, t <= 20 mm; read in a secondary copy). "
             "E: NIST cryogenic 6061-T6 fit evaluated at 295 K (70.3 GPa). Density: ASM/MatWeb 2.7 g/cc.",
             E=70.3e9, nu=0.33, yield_strength=240e6,
             assumptions=("Poisson's ratio 0.33 is a customary value, not read in the cited sources",)),
    Material("s355", "Structural steel S355", "isotropic", 7850, "sourced",
             "EN 1993-1-1 3.2.6 and Table 3.1 (t <= 40 mm), as reproduced by eurocodeapplied.com",
             E=210e9, nu=0.30, yield_strength=355e6),
    Material("cfrp_ud", "Graphite/epoxy, unidirectional", "laminate", 1600, "sourced", _KAW,
             ply=_CFRP, layup=(0,) * 8, assumptions=(_G23,)),
    Material("cfrp_mix", "Graphite/epoxy [0/0/45/-45/0]s", "laminate", 1600, "sourced", _KAW,
             ply=_CFRP, layup=_MIX, assumptions=(_G23, "The layup is an example, not a product")),
    Material("gfrp_ud", "Glass/epoxy, unidirectional", "laminate", 1800, "sourced", _KAW,
             ply=_GFRP, layup=(0,) * 8, assumptions=(_G23,)),
)}
