"""Panels as graphs, and a network that learns on them.

A node is a joint, an edge is a strut between two joints. That keeps what a table of six dimensions cannot hold: the lattice
pattern, and which struts are missing.

`GridNet` passes messages along struts. Every node carries scalars and plane vectors. Vectors are only ever scaled, added and
reduced to dot products (the construction of PaiNN, Schuett et al., ICML 2021, arXiv:2102.03150; written from the paper), so
the outputs do not change when a panel is moved, turned or mirrored, or when its joints are numbered differently. The tests
check this. It is not a new architecture, and graph networks for lattice stiffness were published before
(Grega et al., ICLR 2024, arXiv:2401.16914).

With `physics=True` the network learns log(frame result / plate theory of the intact panel) and sees the plate solution at
every joint and strut. With `physics=False` it sees geometry and section only, which measures what the physics is worth.
"""
from __future__ import annotations

import math
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass

import numpy as np
import torch
from torch import nn

from .core.geometry import GeometryError, PanelGeometry
from .core.materials import Material
from .core.panel import LoadCase, analyze, check_removed, section_stress
from .core.plate import homogenize
from .data import INTEGER, VARIABLES, plate_prior

# Buckling is left out: it depends on the direction of the edge load, and the network treats all directions alike.
GRAPH_TARGETS = ("deflection", "compliance", "strength_index", "frequency")


# ------------------------------------------------------------------ geometry representation

def plate_field(a1, a2, x, y, terms=9):
    """Plate deflection W and its derivatives (W, W_x, W_y, W_xx, W_yy, W_xy) on the unit square."""
    m = np.arange(1, 2 * terms, 2)
    M, N = np.meshgrid(m, m, indexing="ij")
    C = 16 / (np.pi**6 * M * N * (a1 * M**4 + (1 - a1 - a2) * M**2 * N**2 + a2 * N**4))
    px, py = np.pi * m * np.asarray(x)[:, None], np.pi * m * np.asarray(y)[:, None]
    sx, cx, sy, cy, k = np.sin(px), np.cos(px), np.sin(py), np.cos(py), np.pi * m
    f = lambda A, B: np.einsum("im,in,mn->i", A, B, C)
    return f(sx, sy), f(cx * k, sy), f(sx, cy * k), -f(sx * k**2, sy), -f(sx, sy * k**2), f(cx * k, cy * k)


def panel_graph(g: PanelGeometry, material: Material, removed=(), physics=True) -> dict:
    """Arrays of one panel. Lengths are divided by sqrt(length x width); curvatures by their largest value."""
    X, el, edge = g.mesh(1)
    keep = check_removed(g, removed) if len(removed) else np.ones(len(el), bool)
    r = material.rigidity(g.strut_width, g.depth)
    size = math.sqrt(g.length * g.width)
    a, b = X[el[:, 0], :2], X[el[:, 1], :2]
    d = b - a
    L = np.linalg.norm(d, axis=1)
    t, mid = d / L[:, None], (a + b) / 2
    x, y = X[:, 0], X[:, 1]
    tol = 1e-9
    normal = np.column_stack([(x > g.length - tol).astype(float) - (x < tol), (y > g.width - tol).astype(float) - (y < tol)])
    degree = np.bincount(el[keep].ravel(), minlength=len(X))
    node = [np.minimum(np.abs(normal).sum(1), 1), degree / 6, np.log(L.mean() / size) * np.ones(len(X))]
    strut = [np.log(L / size), edge.astype(float), np.log(r.EIy / (r.GAz * L**2)), np.full(len(L), math.log(r.GJ / r.EIy)),
             np.log(g.strut_width / size) * np.ones(len(L))]
    vectors = [normal]
    if physics:
        p = homogenize(g, r)
        W, Wx, Wy, *_ = plate_field(*p.alphas, x / g.length, y / g.width)
        *_, U, V, T = plate_field(*p.alphas, mid[:, 0] / g.length, mid[:, 1] / g.width)
        c, s = t.T
        k = np.abs(U / g.length**2 * c**2 + V / g.width**2 * s**2 + 2 * T / (g.length * g.width) * c * s)
        k = k / k.max()
        node.append(W / W.max())
        strut += [k]
        vectors.append(np.column_stack([Wx / g.length, Wy / g.width]) * size / W.max())
        weight = np.maximum(W / W.max(), 0)
        # share of the bending energy of plate theory that the missing struts carried
        energy = k**2 * L
        lost = float(energy[~keep].sum() / energy.sum())
    else:
        weight, lost = np.ones(len(X)), 0.0
    whole = np.array([math.log(g.length / g.width), lost, float((~keep).sum()) / len(el)])
    whole[0] = abs(whole[0])  # a panel turned by 90 degrees is the same panel
    both = np.r_[np.where(keep)[0], np.where(keep)[0]]
    src, dst = np.r_[el[keep, 1], el[keep, 0]], np.r_[el[keep, 0], el[keep, 1]]
    toward = np.r_[-t[keep], t[keep]]  # unit vector from the sending to the receiving joint
    f = lambda v: np.asarray(v, np.float32)
    return {"node": f(np.column_stack(node)), "vector": f(np.stack(vectors, 2)), "src": src, "dst": dst, "dir": f(toward),
            "strut": f(np.column_stack(strut)[both]), "weight": f(weight), "whole": f(whole)}


def strength_prior(g: PanelGeometry, material: Material, pressure: float) -> float:
    """Strength index of a strut bent to the largest curvature that plate theory gives along any strut of the intact panel."""
    X, el, _ = g.mesh(1)
    r = material.rigidity(g.strut_width, g.depth)
    p = homogenize(g, r)
    d = X[el[:, 1], :2] - X[el[:, 0], :2]
    (c, s), mid = (d / np.linalg.norm(d, axis=1)[:, None]).T, X[el, :2].mean(1)
    *_, U, V, T = plate_field(*p.alphas, mid[:, 0] / g.length, mid[:, 1] / g.width)
    k = pressure / p.S * np.abs(U / g.length**2 * c**2 + V / g.width**2 * s**2 + 2 * T / (g.length * g.width) * c * s).max()
    ends = np.zeros((1, 12))
    ends[0, [4, 10]] = r.EIy * k
    return float(section_stress(material, g.strut_width, g.depth, ends)["index"][0])


def batch(graphs) -> dict:
    """Several panels as one graph without connections between them. Sizes may differ."""
    n = np.cumsum([0] + [len(g["node"]) for g in graphs])
    cat = lambda k: torch.from_numpy(np.concatenate([g[k] for g in graphs]))
    out = {k: cat(k) for k in ("node", "vector", "dir", "strut", "weight")}
    out |= {k: torch.from_numpy(np.concatenate([g[k] + o for g, o in zip(graphs, n)])) for k in ("src", "dst")}
    out["graph"] = torch.from_numpy(np.repeat(np.arange(len(graphs)), np.diff(n)))
    out["whole"], out["count"] = torch.from_numpy(np.stack([g["whole"] for g in graphs])), len(graphs)
    return out


# ------------------------------------------------------------------ network

@dataclass(frozen=True)
class NetConfig:
    hidden: int = 32
    layers: int = 3
    epochs: int = 40
    batch_size: int = 16
    learning_rate: float = 2e-3
    weight_decay: float = 1e-4
    members: int = 3  # independently started networks; their spread is the epistemic part
    physics: bool = True
    seed: int = 0

    def __post_init__(self):
        if not (8 <= self.hidden <= 256 and 1 <= self.layers <= 10 and 1 <= self.epochs <= 2000 and 1 <= self.members <= 10):
            raise ValueError("hidden 8-256, layers 1-10, epochs 1-2000, members 1-10")
        if not (2 <= self.batch_size <= 512 and 0 < self.learning_rate <= 0.1 and 0 <= self.weight_decay <= 1):
            raise ValueError("batch size 2-512, learning rate up to 0.1, weight decay 0-1")


def _mlp(i, h, o):
    return nn.Sequential(nn.Linear(i, h), nn.SiLU(), nn.Linear(h, o))


def _dot(a, b):
    """Dot product over the two plane components, which are axis 1."""
    return a[:, 0] * b[:, 0] + a[:, 1] * b[:, 1]


class Layer(nn.Module):
    """Vectors have the shape (joint, plane component, channel)."""

    def __init__(self, h, strut):
        super().__init__()
        self.h = h
        self.message = _mlp(2 * h + strut + 2, h, 3 * h)
        self.mix = nn.Linear(h, 2 * h, bias=False)  # combines vector channels; no bias, or turning the panel would matter
        self.update = _mlp(4 * h, h, 2 * h)
        self.norm = nn.LayerNorm(h)

    def forward(self, s, v, b):
        i, j, u = b["dst"], b["src"], b["dir"][..., None]
        vj = v[j]
        ends = torch.cat([_dot(vj, u).abs().mean(1, keepdim=True), _dot(v[i], u).abs().mean(1, keepdim=True)], 1)
        a, p, q = self.message(torch.cat([s[i], s[j], b["strut"], ends], 1)).chunk(3, 1)
        s = s + torch.zeros_like(s).index_add_(0, i, a) / 4
        v = v + torch.zeros_like(v).index_add_(0, i, p[:, None] * vj + q[:, None] * u) / 4
        x, y = self.mix(v).chunk(2, 2)
        mean = _pool(s, b, None)[b["graph"]]
        ds, gate = self.update(torch.cat([s, _dot(x, y), _dot(x, x).add(1e-8).sqrt(), mean], 1)).chunk(2, 1)
        return self.norm(s + ds), v + gate[:, None] * x


def _pool(s, b, w):
    w = torch.ones(len(s), 1) if w is None else w[:, None]
    tot = torch.zeros(b["count"], s.shape[1]).index_add_(0, b["graph"], s * w)
    return tot / torch.zeros(b["count"], 1).index_add_(0, b["graph"], w).clamp_min(1e-6)


class GridNet(nn.Module):
    def __init__(self, cfg: NetConfig, outputs: int):
        super().__init__()
        h, extra = cfg.hidden, int(cfg.physics)
        self.node = _mlp(3 + extra, h, h)
        self.vector = nn.Linear(1 + extra, h, bias=False)
        self.layers = nn.ModuleList(Layer(h, 5 + extra) for _ in range(cfg.layers))
        self.out = _mlp(2 * h + 3, h, outputs)

    def forward(self, b):
        s, v = self.node(b["node"]), self.vector(b["vector"])
        for layer in self.layers:
            s, v = layer(s, v, b)
        return self.out(torch.cat([_pool(s, b, None), _pool(s, b, b["weight"]), b["whole"]], 1))


class GraphEnsemble:
    """Several networks for several outputs at once. `y` and `prior` are natural logarithms, one column per output."""

    def __init__(self, cfg: NetConfig = NetConfig(), targets=GRAPH_TARGETS):
        self.cfg, self.targets, self.nets, self.history = cfg, tuple(targets), [], []

    def fit(self, graphs, y, prior=None, val=None, progress=lambda d, t, note="": None, cancelled=lambda: False):
        """`val`: (graphs, y, prior), used only to keep the best epoch. Without it the last epoch is kept."""
        from .data import Cancelled
        r = y - (0 if prior is None else prior)
        self.mu, self.sd = r.mean(0), np.maximum(r.std(0), 1e-9)
        self.scale = {}
        for k, stack in (("strut", np.concatenate), ("node", np.concatenate), ("whole", np.stack)):
            x = stack([g[k] for g in graphs])
            self.scale[k] = x.mean(0), np.maximum(x.std(0), 1e-4)  # an input that hardly varies is not blown up
        z = torch.tensor((r - self.mu) / self.sd, dtype=torch.float32)
        graphs = self._scaled(graphs)
        zv = None if val is None else (torch.tensor((val[1] - (0 if val[2] is None else val[2]) - self.mu) / self.sd, dtype=torch.float32),
                                       self._batches(self._scaled(val[0])))
        steps = self.cfg.members * self.cfg.epochs
        self.nets, self.history, t0 = [], [], time.perf_counter()
        for k in range(self.cfg.members):
            seed = self.cfg.seed * 1000 + k
            with torch.random.fork_rng():
                torch.manual_seed(seed)
                net = GridNet(self.cfg, len(self.targets))
            rng = np.random.default_rng(seed)
            opt = torch.optim.AdamW(net.parameters(), self.cfg.learning_rate, weight_decay=self.cfg.weight_decay)
            per = math.ceil(len(graphs) / self.cfg.batch_size)
            sched = torch.optim.lr_scheduler.OneCycleLR(opt, self.cfg.learning_rate, total_steps=per * self.cfg.epochs, pct_start=0.15)
            best, state, rows = math.inf, None, []
            for epoch in range(self.cfg.epochs):
                if cancelled():
                    raise Cancelled
                net.train()
                total, order = 0.0, rng.permutation(len(graphs))
                for i in range(per):
                    ids = order[i * self.cfg.batch_size:(i + 1) * self.cfg.batch_size]
                    opt.zero_grad()
                    loss = nn.functional.huber_loss(net(batch([graphs[q] for q in ids])), z[ids], delta=1.0)
                    loss.backward()
                    nn.utils.clip_grad_norm_(net.parameters(), 1.0)
                    opt.step()
                    sched.step()
                    total += float(loss.detach()) * len(ids)
                row = {"epoch": epoch + 1, "train": total / len(graphs)}
                if zv is not None:
                    net.eval()
                    with torch.no_grad():
                        row["validation"] = float(nn.functional.huber_loss(torch.cat([net(b) for b in zv[1]]), zv[0]))
                    if row["validation"] < best:
                        best, state = row["validation"], {n: p.detach().clone() for n, p in net.state_dict().items()}
                if not math.isfinite(row["train"]):
                    raise ArithmeticError("training of the graph network diverged")
                rows.append(row)
                progress(k * self.cfg.epochs + epoch + 1, steps, f"network {k + 1} of {self.cfg.members}, epoch {epoch + 1}")
            if state:
                net.load_state_dict(state)
            net.eval()
            self.nets.append(net)
            self.history.append(rows)
        self.seconds = time.perf_counter() - t0
        return self

    def _scaled(self, graphs):
        return [{**g, **{k: ((g[k] - a) / b).astype(np.float32) for k, (a, b) in self.scale.items()}} for g in graphs]

    def _batches(self, graphs, size=64):
        return [batch(graphs[i:i + size]) for i in range(0, len(graphs), size)]

    def members(self, graphs):
        """Log correction of every network: (network, panel, output)."""
        bs = self._batches(self._scaled(graphs))
        with torch.no_grad():
            z = np.stack([torch.cat([n(b) for b in bs]).numpy() for n in self.nets]).astype(float)
        return z * self.sd + self.mu

    def predict(self, graphs, prior=None):
        """(log prediction, standard deviation between the networks), each (panel, output)."""
        m = self.members(graphs)
        spread = m.std(0, ddof=1) if len(m) > 1 else np.zeros(m.shape[1:])
        return m.mean(0) + (0 if prior is None else prior), spread

    def parameters(self):
        return sum(p.numel() for p in self.nets[0].parameters())

    def config(self):
        return asdict(self.cfg)


# ------------------------------------------------------------------ panels with missing struts

def random_missing(g: PanelGeometry, count, rng, tries=200):
    """Numbers of `count` inner struts whose removal leaves the panel in one piece."""
    inner = np.where(~g.mesh(1)[2])[0]
    for _ in range(tries):
        ids = np.sort(rng.choice(inner, count, replace=False))
        try:
            check_removed(g, ids)
            return ids.tolist()
        except ValueError:
            continue
    raise GeometryError("no connected panel with that many missing struts was found")


def solve(args) -> dict:
    """One panel by the frame model: a NUMERICAL result, not a measurement."""
    topology, design, removed, material, pressure = args
    g, m = PanelGeometry(topology, **{k: (int(design[k]) if k in INTEGER else float(design[k])) for k in VARIABLES}), Material.from_dict(material)
    t = time.perf_counter()
    r = analyze(g, m, LoadCase(pressure), removed=removed)
    dt = time.perf_counter() - t
    return {"topology": topology, **design, "removed": list(map(int, removed)), **r["outputs"], **plate_prior(g, m, pressure),
            "prior_strength_index": strength_prior(g, m, pressure), "seconds": dt}


def solve_many(jobs, workers=3):
    if workers <= 1:
        return [solve(j) for j in jobs]
    with ProcessPoolExecutor(workers) as ex:
        return list(ex.map(solve, jobs, chunksize=8))
