"""Solid geometry: triangulated mesh, STL and STEP, each re-read and checked after writing."""
from __future__ import annotations

import importlib.util
import json
from collections import Counter
from pathlib import Path

import numpy as np

from .geometry import PanelGeometry


def step_available() -> bool:
    return importlib.util.find_spec("build123d") is not None


def _polygon(g: PanelGeometry):
    p = g.footprint()
    if p.geom_type != "Polygon" or not p.is_valid:
        raise ValueError("strut union is not a single valid polygon")
    return p


def triangles(g: PanelGeometry) -> np.ndarray:
    """Closed triangle soup (n, 3, 3) of the extruded strut union, outward facing."""
    import shapely
    from shapely.geometry.polygon import orient
    p = orient(shapely.set_precision(_polygon(g), 1e-9))
    h = g.depth / 2
    cap = np.array([np.array(orient(t).exterior.coords)[:3] for t in
                    shapely.constrained_delaunay_triangles(p).geoms])
    lift = lambda xy, z: np.concatenate([xy, np.full((*xy.shape[:-1], 1), z)], -1)
    out = [lift(cap, h), lift(cap[:, ::-1], -h)]
    for ring in (p.exterior, *p.interiors):  # exterior CCW, holes CW: solid lies to the left
        c = np.array(ring.coords)
        a, b = c[:-1], c[1:]
        a0, b0, a1, b1 = lift(a, -h), lift(b, -h), lift(a, h), lift(b, h)
        out += [np.stack([a0, b0, b1], 1), np.stack([a0, b1, a1], 1)]
    return np.concatenate(out)


def mesh_volume(t: np.ndarray) -> float:
    return float(np.einsum("ij,ij->", t[:, 0], np.cross(t[:, 1], t[:, 2])) / 6)


def is_watertight(t: np.ndarray, decimals=5) -> bool:
    v = [tuple(x) for x in np.round(t.reshape(-1, 3), decimals)]
    edges = Counter()
    for i in range(0, len(v), 3):
        for a, b in ((0, 1), (1, 2), (2, 0)):
            edges[(v[i + a], v[i + b])] += 1
    return all(n == edges.get((b, a), 0) for (a, b), n in edges.items())


def write_stl(g: PanelGeometry, path: Path) -> dict:
    """Binary STL in millimetres."""
    t = triangles(g) * 1e3
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-300)[:, None]
    rec = np.zeros(len(t), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = n, t
    with open(path, "wb") as f:
        f.write(b"LATTICE panel, units mm".ljust(80, b"\0"))
        f.write(np.uint32(len(t)).tobytes())
        rec.tofile(f)
    back = np.fromfile(path, dtype=rec.dtype, offset=84)["v"].astype(float)
    return _check(g, mesh_volume(back) * 1e-9, back.reshape(-1, 3) * 1e-3,
                  {"watertight": is_watertight(back, 3), "triangles": len(back), "units": "mm"})


def write_step(g: PanelGeometry, path: Path) -> dict:
    """STEP solid in millimetres through build123d / Open CASCADE."""
    if not step_available():
        raise RuntimeError("STEP export needs the optional build123d package")
    import build123d as bd
    p = _polygon(g)
    wire = lambda ring: bd.Wire.make_polygon([(x * 1e3, y * 1e3) for x, y in ring.coords[:-1]], close=True)
    face = bd.Face(wire(p.exterior), [wire(r) for r in p.interiors])
    solid = bd.Pos(0, 0, -g.depth * 5e2) * bd.extrude(face, amount=g.depth * 1e3, dir=(0, 0, 1))
    bd.export_step(solid, str(path))
    back = bd.import_step(str(path))
    bb = back.bounding_box()
    return _check(g, back.volume * 1e-9, np.array([[*bb.min], [*bb.max]]) * 1e-3,
                  {"solids": len(back.solids()), "valid": bool(back.is_valid), "units": "mm"})


def _check(g, volume, points, extra) -> dict:
    ref = g.footprint().area * g.depth
    size = points.max(0) - points.min(0)
    want = np.array([g.length + g.strut_width, g.width + g.strut_width, g.depth])
    r = {"volume_m3": volume, "volume_error": volume / ref - 1, "size_m": size.tolist(),
         "size_error_m": float(np.abs(size - want).max()), **extra}
    r["passed"] = bool(abs(r["volume_error"]) < 1e-4 and r["size_error_m"] < 1e-5
                       and extra.get("watertight", True) and extra.get("valid", True)
                       and extra.get("solids", 1) == 1)
    return r


def export(g: PanelGeometry, material: dict, fmt: str, folder: Path, name: str) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    if fmt not in ("stl", "step", "json"):
        raise ValueError(f"unsupported format {fmt!r}")
    path = folder / f"{name}.{fmt}"
    if fmt == "json":
        doc = {"geometry": g.to_dict(), "material": material, "units": "SI (m, Pa, kg)"}
        path.write_text(json.dumps(doc, indent=2), "utf-8")
        check = {"passed": PanelGeometry(**json.loads(path.read_text("utf-8"))["geometry"]) == g}
    else:
        check = (write_stl if fmt == "stl" else write_step)(g, path)
    return {"path": str(path), "format": fmt, "bytes": path.stat().st_size, "check": check}
