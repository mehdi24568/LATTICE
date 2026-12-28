"""Linear-elastic models of laboratory specimens (SI units).

Every model answers one question: load-point stiffness of the specimen, in N/m (or Pa/m for a pressure test).
All of them are proportional to Young's modulus, so `unit_stiffness` returns stiffness for E = 1 Pa and the modulus is
applied by the caller. That keeps the material calibration separate from the geometry.

None of these models contains yielding, damage, contact, large displacement, layer adhesion or print defects.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace

import numpy as np

from .frame import Frame, Rigidity, torsion_constant
from .geometry import PanelGeometry


def _positive(o, *names):
    for n in names:
        v = getattr(o, n)
        if not (isinstance(v, (int, float)) and math.isfinite(v) and v > 0):
            raise ValueError(f"{n.replace('_', ' ')} must be a positive number")


@dataclass(frozen=True)
class SolidBar:
    """Solid rectangular bar in three-point bending, closed-form Timoshenko deflection."""
    span: float
    width: float
    depth: float

    quantity = "force"
    title = "Solid bar, three-point bending"
    theory = "Closed-form Timoshenko beam: deflection = P L^3 / (48 E I) + P L / (4 k G A), k = 5/6"

    def __post_init__(self):
        _positive(self, "span", "width", "depth")
        if self.span < 4 * self.depth:
            raise ValueError("span must be at least four depths for beam theory")

    def unit_stiffness(self, nu: float) -> float:
        G, A, I = 1 / (2 * (1 + nu)), self.width * self.depth, self.width * self.depth**3 / 12
        return 1 / (self.span**3 / (48 * I) + self.span / (4 * 5 / 6 * G * A))

    def slenderness(self):
        return self.span / self.depth


def _tee(skin_width, skin, strut, nu):
    """Unit-modulus rigidity of a skin strip fused to a square strut (T-section about its own centroid)."""
    a1, a2, z1 = skin_width * skin, strut**2, (strut + skin) / 2
    A = a1 + a2
    zc = a1 * z1 / A
    I_out = skin_width * skin**3 / 12 + a1 * (z1 - zc)**2 + strut**4 / 12 + a2 * zc**2
    I_in = skin * skin_width**3 / 12 + strut**4 / 12
    G = 1 / (2 * (1 + nu))
    J = torsion_constant(skin_width, skin) + torsion_constant(strut, strut)
    return Rigidity(A, I_out, I_in, G * J, 5/6 * G * A, 5/6 * G * A, 1.0, 1.0, 1.0)


@dataclass(frozen=True)
class LatticeBeam:
    """Sandwich beam with a cubic or BCC strut core and two solid skins, in three-point bending.

    The core is cells_length x cells_width x cells_depth cells of one pitch, made of square struts that lie on the cell
    edges (cubic), plus four body diagonals per cell (bcc). Total depth = cells_depth * pitch + strut + 2 * skin.
    """
    topology: str
    pitch: float
    strut: float
    skin: float
    cells_length: int
    cells_width: int
    cells_depth: int
    span: float

    quantity = "force"
    title = "Strut-lattice beam with skins, three-point bending"
    theory = ("3D Timoshenko frame on strut centre lines. Skins act with the outer struts as T-sections of tributary "
              "width. Joints are points: their finite size is ignored, which makes the frame too flexible.")

    def __post_init__(self):
        if self.topology not in ("cubic", "bcc"):
            raise ValueError(f"no LATTICE model covers the {self.topology!r} core; cubic and bcc are supported")
        _positive(self, "pitch", "strut", "skin", "span")
        for n in ("cells_length", "cells_width", "cells_depth"):
            v = getattr(self, n)
            if int(v) != v or not 1 <= v <= 40:
                raise ValueError(f"{n.replace('_', ' ')} must be a whole number from 1 to 40")
        if self.cells_length * self.cells_width * self.cells_depth > 4000:
            raise ValueError("lattice beams are limited to 4000 cells")
        if self.strut >= self.pitch / 2:
            raise ValueError("struts wider than half the pitch are not a strut lattice")
        if self.span > self.cells_length * self.pitch:
            raise ValueError("the span is longer than the specimen")

    def slenderness(self):
        return self.pitch / self.strut

    def dimensions(self):
        core = lambda n: n * self.pitch + self.strut
        return {"length": core(self.cells_length), "width": core(self.cells_width),
                "depth": core(self.cells_depth) + 2 * self.skin}

    def frame(self, nu: float, joint: float = 1.0):
        """(Frame with E = 1, support nodes, load nodes). `joint` multiplies the stiffness of every bare strut within half a
        strut width of its ends, the part that lies inside a real joint. 1 means joints without extra stiffness."""
        if not joint > 0:
            raise ValueError("the joint stiffness factor must be positive")
        p, nx, ny, nz = self.pitch, self.cells_length, self.cells_width, self.cells_depth
        xs, ys, zs = (np.arange(nx + 1) - nx / 2) * p, np.arange(ny + 1) * p, np.arange(nz + 1) * p
        key = lambda v: round(v / p, 6)
        rollers = [v for v in (-self.span / 2, 0.0, self.span / 2) if not np.any(np.isclose(xs, v))]
        skin_x = np.unique(np.r_[xs, rollers])
        nodes, index, elements, kind = [], {}, [], []
        members = [Rigidity.rectangle(1.0, nu, 1.0, self.strut, self.strut)]
        cache = {}

        def node(x, y, z):
            k = (key(x), key(y), key(z))
            if k not in index:
                index[k] = len(nodes)
                nodes.append((x, y, z))
            return index[k]

        def tee(i, n):  # skin strip carried by strut line i of n
            w = p if 0 < i < n else (p + self.strut) / 2
            if w not in cache:
                cache[w] = len(members)
                members.append(_tee(w, self.skin, self.strut, nu))
            return cache[w]

        def line(points, m):
            ids = [node(*q) for q in points]
            elements.extend(zip(ids[:-1], ids[1:]))
            kind.extend([m] * (len(ids) - 1))

        for k, z in enumerate(zs):
            outer = k in (0, nz)
            for j, y in enumerate(ys):
                line([(x, y, z) for x in (skin_x if outer else xs)], tee(j, ny) if outer else 0)
            for i, x in enumerate(xs):
                line([(x, y, z) for y in ys], tee(i, nx) if outer else 0)
        if rollers:  # a roller between joints bears on bare skin
            members.append(Rigidity.rectangle(1.0, nu, 1.0, p / 2, self.skin))
            for x in rollers:
                line([(x, y, zs[-1] if np.isclose(x, 0) else zs[0]) for y in ys], len(members) - 1)
        for x in xs:
            for y in ys:
                line([(x, y, z) for z in zs], 0)
        if self.topology == "bcc":
            for x in xs[:-1]:
                for y in ys[:-1]:
                    for z in zs[:-1]:
                        c = node(x + p/2, y + p/2, z + p/2)
                        for d in np.ndindex(2, 2, 2):
                            elements.append((node(x + d[0]*p, y + d[1]*p, z + d[2]*p), c))
                            kind.append(0)
        if joint != 1.0:
            members.append(replace(members[0], **{k: getattr(members[0], k) * joint for k in ("EA", "EIy", "EIz", "GJ", "GAy", "GAz")}))
            whole, sorts, elements, kind = elements, kind, [], []
            for (a, b), m in zip(whole, sorts):
                if m:  # skins and their struts have no free joint zone
                    elements.append((a, b))
                    kind.append(m)
                    continue
                A, B = np.array(nodes[a]), np.array(nodes[b])
                cut = self.strut / 2 / np.linalg.norm(B - A) * (B - A)
                nodes += [tuple(A + cut), tuple(B - cut)]
                elements += [(a, len(nodes) - 2), (len(nodes) - 2, len(nodes) - 1), (len(nodes) - 1, b)]
                kind += [len(members) - 1, 0, len(members) - 1]
        f = Frame(nodes, elements, Rigidity.per_element(members, kind))
        f.members, f.kind, f.skins = members, np.array(kind), cache
        at = lambda x, z: [index[(key(x), key(y), key(z))] for y in ys]
        return f, np.array(at(-self.span/2, zs[0]) + at(self.span/2, zs[0])), np.array(at(0.0, zs[-1]))

    def unit_stiffness(self, nu: float, joint: float = 1.0) -> float:
        return self._bend(nu, joint)[0]

    def sensitivities(self, nu: float) -> dict:
        """Stiffness for E = 1, and the change of its logarithm with the strut size [1/m] and with the logarithm of the joint
        stiffness factor. Both follow from one solution: with fixed roller positions, the share of the strain energy stored by a
        rigidity equals the change of log(stiffness) with the logarithm of that rigidity."""
        k, f, u = self._bend(nu, 1.0)
        F = np.einsum("eij,ejk,ek->ei", f.ke, f.T, u[f.dof])  # end forces: N, Vy, Vz, T, My, Mz at both ends
        r, L, bare = f.r, f.L, f.kind == 0

        def energy(a):
            """Strain energy per rigidity between the two ends (a = None), or within a distance a of them."""
            z = L if a is None else 2 * a
            out = {"EA": F[:, 6]**2 * z / r.EA, "GAy": F[:, 7]**2 * z / r.GAy, "GAz": F[:, 8]**2 * z / r.GAz, "GJ": F[:, 9]**2 * z / r.GJ}
            for name, i in (("EIy", 4), ("EIz", 5)):
                p, q = -F[:, i], F[:, i + 6]  # internal moment, linear from p to q
                over = lambda x: p**2 * x + p * (q - p) * x**2 / L + (q - p)**2 * x**3 / (3 * L**2)
                out[name] = (over(L) if a is None else over(a) + over(L) - over(L - a)) / getattr(r, name)
            return {n: v / 2 for n, v in out.items()}
        whole = energy(None)
        total = sum(v.sum() for v in whole.values())
        near = energy(np.minimum(self.strut / 2, L / 2))
        h, slope = 1e-4 * self.strut, 0.0
        width = {v: w for w, v in f.skins.items()}  # member number -> tributary skin width, which grows with the strut at an edge
        for m in np.unique(f.kind):
            if m == 0:
                a, b = (Rigidity.rectangle(1.0, nu, 1.0, self.strut + s, self.strut + s) for s in (-h, h))
            elif m in width:
                edge = not np.isclose(width[m], self.pitch)
                a, b = (_tee(width[m] + (s / 2 if edge else 0), self.skin, self.strut + s, nu) for s in (-h, h))
            else:
                continue  # bare skin under a roller
            slope += sum(np.log(getattr(b, n) / getattr(a, n)) / (2 * h) * v[f.kind == m].sum() for n, v in whole.items())
        return {"stiffness": k, "strut_size": float(slope / total), "joint_stiffness": float(sum(v[bare].sum() for v in near.values()) / total)}

    def _bend(self, nu, joint):
        """(stiffness, frame, displacements) with the loading roller moved by one unit."""
        f, support, load = self.frame(nu, joint)
        a, b = support[0], support[len(support) // 2 - 1]
        held = np.r_[support * 6 + 2, a * 6, a * 6 + 1, b * 6]  # rollers, no rigid motion in plane
        free = f._free(np.r_[held, load * 6 + 2])
        u, K = np.zeros(f.n), f.stiffness()
        u[load * 6 + 2] = -1.0  # the loading roller moves as a rigid line
        u[free] = f._factor(free).solve(-(K @ u)[free])
        r = K @ u
        push, back = -r[load * 6 + 2].sum(), r[support * 6 + 2].sum()
        if not np.isfinite(push) or abs(push - back) > 1e-6 * push:
            raise np.linalg.LinAlgError("the specimen model did not reach equilibrium")
        return float(push), f, u


@dataclass(frozen=True)
class PressurePanel:
    """The panel solved everywhere else in LATTICE: uniform pressure, all four edges supported."""
    topology: str
    length: float
    width: float
    nx: int
    ny: int
    strut_width: float
    depth: float
    support: str = "simply_supported"

    quantity = "pressure"
    title = "Lattice panel under uniform pressure"
    theory = "The same Timoshenko frame as the Simulation page; peak deflection per unit pressure"

    def __post_init__(self):
        self.geometry()
        if self.support not in ("simply_supported", "clamped"):
            raise ValueError("support must be simply_supported or clamped")

    def geometry(self):
        return PanelGeometry(self.topology, self.length, self.width, self.nx, self.ny, self.strut_width, self.depth)

    def slenderness(self):
        return self.geometry().properties()["clearance_m"] / max(self.strut_width, self.depth)

    def _solve(self, material):
        from .panel import LoadCase, analyze
        return 1000.0 / analyze(self.geometry(), material, LoadCase(1000.0, self.support), modes=1,
                                buckling=False)["outputs"]["deflection"]

    def unit_stiffness(self, nu: float) -> float:
        from .materials import Material
        E = 1e9
        return self._solve(Material("unit", "unit", "isotropic", 1000, "example", "", E=E, nu=nu, yield_strength=1e6)) / E


SPECIMENS = {"solid_bar": SolidBar, "lattice_beam": LatticeBeam, "pressure_panel": PressurePanel}


def specimen(kind: str, geometry: dict):
    if kind not in SPECIMENS:
        raise ValueError(f"unknown specimen model {kind!r}")
    try:
        return SPECIMENS[kind](**geometry)
    except TypeError as e:
        raise ValueError(f"specimen geometry is incomplete: {str(e).split('__init__() ')[-1]}") from None


def describe(m) -> dict:
    return {"title": m.title, "theory": m.theory, "geometry": asdict(m), "slenderness": m.slenderness()}
