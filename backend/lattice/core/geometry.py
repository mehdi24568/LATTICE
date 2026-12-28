"""Parametric planar lattice panels made of straight-through rectangular struts.

The same centre-lines drive the frame model, the homogenized plate and the exported solid.
Panel length and width are measured between edge-strut centre-lines.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

TOPOLOGIES = {
    "orthogrid": "Orthogonal struts in two directions",
    "diagrid": "Diagonal struts with an edge frame",
    "trigrid": "Triangular grid: rows plus two diagonal families",
    "xgrid": "Orthogonal grid with braced diagonals in every cell",
}

# Hard limits enforce geometric meaning; model validity limits only raise warnings.
LIMITS = {"length": (0.1, 3.0), "width": (0.1, 3.0), "nx": (2, 24), "ny": (2, 24),
          "strut_width": (0.001, 0.05), "depth": (0.002, 0.08)}


class GeometryError(ValueError):
    pass


@dataclass(frozen=True)
class PanelGeometry:
    topology: str = "orthogrid"
    length: float = 0.8
    width: float = 0.6
    nx: int = 8
    ny: int = 6
    strut_width: float = 0.005
    depth: float = 0.015

    def __post_init__(self):
        if self.topology not in TOPOLOGIES:
            raise GeometryError(f"unknown topology {self.topology!r}")
        for k, (lo, hi) in LIMITS.items():
            v = getattr(self, k)
            if not np.isfinite(v) or not lo <= v <= hi:
                raise GeometryError(f"{k} = {v} is outside [{lo}, {hi}] (SI units)")
        if int(self.nx) != self.nx or int(self.ny) != self.ny:
            raise GeometryError("cell counts must be integers")
        if self.clearance() < 1.5 * self.strut_width:
            raise GeometryError(
                f"struts are too wide for the cells: centre-line clearance "
                f"{self.clearance()*1e3:.1f} mm must be at least 1.5 x strut width")

    @property
    def px(self):
        return self.length / self.nx

    @property
    def py(self):
        return self.width / self.ny

    @property
    def diagonal_angle(self):
        """Angle of the diagonal families from the length axis [deg]; None for orthogrid."""
        if self.topology == "orthogrid":
            return None
        run = self.px / 2 if self.topology == "trigrid" else self.px
        return float(np.degrees(np.arctan2(self.py, run)))

    def clearance(self):
        """Smallest perpendicular spacing between parallel struts, or cell inradius scale."""
        if self.topology == "orthogrid":
            return min(self.px, self.py)
        t = np.radians(self.diagonal_angle)
        if self.topology == "diagrid":
            return min(self.px * np.sin(t), self.py * np.cos(t))
        # triangles: use twice the inradius, which bounds the inscribed opening
        a = self.px / 2 if self.topology == "trigrid" else self.px
        if self.topology == "trigrid":
            base, side = self.px, np.hypot(a, self.py)
            return 2 * (base * self.py) / (base + 2 * side)
        half = np.hypot(self.px, self.py) / 2
        tri = lambda base, height: base * height / (base + 2 * half)
        return 2 * min(tri(self.px, self.py / 2), tri(self.py, self.px / 2))

    def lines(self):
        """Maximal straight centre-lines as ((x0, y0), (x1, y1), is_edge) on integer half-cells."""
        nx, ny = int(self.nx), int(self.ny)
        out = [((0, 0), (2*nx, 0), True), ((0, 2*ny), (2*nx, 2*ny), True),
               ((0, 0), (0, 2*ny), True), ((2*nx, 0), (2*nx, 2*ny), True)]
        if self.topology in ("orthogrid", "xgrid"):
            out += [((0, 2*j), (2*nx, 2*j), False) for j in range(1, ny)]
            out += [((2*i, 0), (2*i, 2*ny), False) for i in range(1, nx)]
        if self.topology == "trigrid":
            out += [((0, 2*j), (2*nx, 2*j), False) for j in range(1, ny)]
        if self.topology != "orthogrid":
            # slope dy/dx in half-cell units: 1 for diagrid/xgrid, 2 for trigrid
            m = 2 if self.topology == "trigrid" else 1
            W, H = 2 * nx, 2 * ny
            for c in range(-m * W, H + 1):
                if c % (2 * m):  # diagonals pass through lattice nodes only
                    continue
                pts = _clip(m, c, W, H)
                if pts:
                    out.append((*pts, False))
                    (a, b), (e, f) = pts
                    out.append(((W - a, b), (W - e, f), False))
        return out

    def segments_m(self):
        s = np.array([self.px / 2, self.py / 2])
        return [(np.array(a) * s, np.array(b) * s, e) for a, b, e in self.lines()]

    def mesh(self, subdivisions: int = 2):
        """Nodes (n, 3), elements (m, 2), and an edge flag per element.

        Nodes are placed at every strut crossing; crossings are found exactly in half-cell
        coordinates, so connectivity does not depend on a floating-point tolerance.
        """
        if subdivisions < 1:
            raise GeometryError("subdivisions must be at least 1")
        from fractions import Fraction as Fr
        L = self.lines()
        params = [{Fr(0), Fr(1)} for _ in L]
        P = np.array([[a[0], a[1], b[0] - a[0], b[1] - a[1]] for a, b, _ in L], dtype=np.int64)
        for i in range(len(L)):
            x, y, dx, dy = P[i]
            den = dx * P[:, 3] - dy * P[:, 2]
            rx, ry = P[:, 0] - x, P[:, 1] - y
            t, u = rx * P[:, 3] - ry * P[:, 2], rx * dy - ry * dx
            sg = np.sign(den)
            ok = (den != 0) & (t*sg >= 0) & (t*sg <= den*sg) & (u*sg >= 0) & (u*sg <= den*sg)
            params[i].update(Fr(int(a), int(b)) for a, b in zip(t[ok], den[ok]))
        ids, xy, elements, edge = {}, [], [], []

        def node(p):
            if p not in ids:
                ids[p] = len(xy)
                xy.append((float(p[0]) * self.px / 2, float(p[1]) * self.py / 2, 0.0))
            return ids[p]

        for (a, b, e), ts in zip(L, params):
            ts = sorted(ts)
            fine = [p + (q - p) * Fr(k, subdivisions) for p, q in zip(ts, ts[1:])
                    for k in range(subdivisions)] + [ts[-1]]
            n = [node((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))) for t in fine]
            elements += list(zip(n, n[1:]))
            edge += [e] * (len(n) - 1)
        return np.array(xy), np.array(elements), np.array(edge)

    def footprint(self):
        """Exact planform polygon of the strut union (struts merged at joints)."""
        from shapely import box
        from shapely.geometry import LineString
        from shapely.ops import unary_union
        b = self.strut_width / 2
        frame = box(-b, -b, self.length + b, self.width + b).difference(
            box(b, b, self.length - b, self.width - b))
        bars = [LineString([p, q]).buffer(b, cap_style="flat")
                for p, q, e in self.segments_m() if not e]
        return unary_union([frame, *bars])

    def properties(self) -> dict:
        nodes, el, _ = self.mesh(1)
        poly = self.footprint()
        lengths = np.linalg.norm(nodes[el[:, 1]] - nodes[el[:, 0]], axis=1)
        naive = lengths.sum() * self.strut_width
        solid = poly.area
        warnings = []
        s = lengths.min() / max(self.strut_width, self.depth)
        if s < 3:
            warnings.append(f"shortest strut is only {s:.1f} x its section size; rigid-joint beam "
                            "theory loses accuracy below about 3")
        return {
            "volume_m3": solid * self.depth,
            "planform_area_m2": solid,
            "relative_density": solid / ((self.length + self.strut_width) * (self.width + self.strut_width)),
            "strut_length_total_m": float(lengths.sum()),
            "joint_overlap_fraction": 1 - solid / naive,
            "min_strut_length_m": float(lengths.min()),
            "min_strut_slenderness": float(s),
            "clearance_m": float(self.clearance()),
            "cell_x_m": self.px, "cell_y_m": self.py,
            "diagonal_angle_deg": self.diagonal_angle,
            "nodes": len(nodes), "struts": len(el),
            "connected_components": connected_components(len(nodes), el),
            "warnings": warnings,
        }

    def to_dict(self):
        return asdict(self)


def _clip(m, c, W, H):
    """Integer end points of y = m x + c inside [0, W] x [0, H], or None if degenerate."""
    from fractions import Fraction as Fr
    x0, x1 = max(Fr(0), Fr(-c, m)), min(Fr(W), Fr(H - c, m))
    if x1 <= x0:
        return None
    if x0.denominator != 1 or x1.denominator != 1:
        raise GeometryError("internal: diagonal does not end on the half-cell grid")
    return (int(x0), int(m*x0 + c)), (int(x1), int(m*x1 + c))


def connected_components(n, elements) -> int:
    import scipy.sparse as sp
    from scipy.sparse.csgraph import connected_components as cc
    e = np.asarray(elements)
    return int(cc(sp.coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), (n, n)), directed=False)[0])
