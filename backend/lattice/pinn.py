"""Parametric physics-informed network for the homogenized lattice plate.

Problem on the unit square, for every (a1, a2) with a1, a2 > 0 and a12 = 1 - a1 - a2 >= 0:

    kinematics     U = W_xx,   V = W_yy
    constitutive   P = -(a1 U + a12/2 V),   Q = -(a2 V + a12/2 U)      (built in exactly)
    equilibrium    P_xx + Q_yy + 1 = 0
    simply supported edges   W = U = V = 0   (so P = Q = 0)

Eliminating U and V gives a1 W_xxxx + a12 W_xxyy + a2 W_yyyy = 1, the orthotropic Kirchhoff plate.
The network outputs (W, U, V). Carrying curvatures rather than moments keeps the kinematic
equations well conditioned when a1 or a2 is small; with moments as unknowns, a curvature error is
multiplied by that small number and becomes invisible to the loss.

At a corner every term of the equilibrium equation vanishes except the load, so its residual is
exactly 1 for any admissible field. The loss therefore carries a weight that vanishes there.
The physical field is w = q W / S. The network needs no simulation labels: one training run covers
every simply supported panel, topology and material. Navier's series is used only to score it.
"""
from __future__ import annotations

import math
import time
from dataclasses import asdict, dataclass

import numpy as np
import torch

from .core.plate import navier

W0 = 16 / math.pi**6  # leading Navier coefficient
M0 = math.pi**2 * W0
A_MIN = 0.01


@dataclass(frozen=True)
class PinnConfig:
    width: int = 28
    layers: int = 3
    seed: int = 0
    adam_steps: int = 300
    lbfgs_steps: int = 1600
    learning_rate: float = 3e-3
    collocation: int = 384
    w_equilibrium: float = 1.0
    w_kinematic: float = 1.0
    w_boundary: float = 1.0
    w_data: float = 0.0
    hard_boundary: bool = True
    patience: int = 1200
    device: str = "auto"

    def __post_init__(self):
        if not (4 <= self.width <= 256 and 1 <= self.layers <= 8 and 32 <= self.collocation <= 20000):
            raise ValueError("width 4-256, layers 1-8, collocation 32-20000")
        if not (0 < self.learning_rate <= 0.1 and 0 <= self.adam_steps <= 50000 and 0 <= self.lbfgs_steps <= 5000):
            raise ValueError("learning rate or step counts out of range")
        if min(self.w_equilibrium, self.w_kinematic, self.w_boundary, self.w_data) < 0:
            raise ValueError("loss weights must be non-negative")


class PlateNet(torch.nn.Module):
    """tanh MLP: (x, y, a1, a2) -> (W, U, V), with second derivatives propagated forward."""

    def __init__(self, cfg: PinnConfig):
        super().__init__()
        gen = torch.Generator().manual_seed(cfg.seed)
        sizes = [4] + [cfg.width] * cfg.layers + [3]
        self.W = torch.nn.ParameterList()
        self.b = torch.nn.ParameterList()
        for i, o in zip(sizes, sizes[1:]):
            s = math.sqrt(6 / (i + o))
            self.W.append(torch.nn.Parameter((torch.rand(i, o, generator=gen, dtype=torch.float64) * 2 - 1) * s))
            self.b.append(torch.nn.Parameter(torch.zeros(o, dtype=torch.float64)))
        self.hard = cfg.hard_boundary
        self.register_buffer("scale", torch.tensor([W0, M0, M0], dtype=torch.float64))

    def jets(self, z):
        """Value and x, y, xx, yy derivatives of (W, U, V) at points z = (x, y, a1, a2)."""
        # Load and supports are mirror-symmetric, so x and y enter only through 4x(1-x), 4y(1-y).
        o, x, y = torch.zeros_like(z[:, 0]), z[:, 0], z[:, 1]
        u = torch.stack([8*x*(1 - x) - 1, 8*y*(1 - y) - 1, 2*z[:, 2] - 1, 2*z[:, 3] - 1], 1)
        ux, uy = torch.stack([8 - 16*x, o, o, o], 1), torch.stack([o, 8 - 16*y, o, o], 1)
        uxx, uyy = torch.stack([o - 16, o, o, o], 1), torch.stack([o, o - 16, o, o], 1)
        for k, (W, b) in enumerate(zip(self.W, self.b)):
            u, ux, uy, uxx, uyy = u @ W + b, ux @ W, uy @ W, uxx @ W, uyy @ W
            if k < len(self.W) - 1:
                t = torch.tanh(u)
                d = 1 - t * t
                dd = -2 * t * d
                u, ux, uy, uxx, uyy = t, d*ux, d*uy, d*uxx + dd*ux*ux, d*uyy + dd*uy*uy
        if self.hard:  # multiply by sin(pi x) sin(pi y), which vanishes on every edge
            # This factor is also the leading plate mode, so evaluate_against_navier reports the
            # one-term solution as the baseline the network has to beat.
            x, y, pi = z[:, :1], z[:, 1:2], math.pi
            f, g, fx, gy = torch.sin(pi*x), torch.sin(pi*y), pi*torch.cos(pi*x), pi*torch.cos(pi*y)
            fxx, gyy = -pi**2 * f, -pi**2 * g
            u, ux, uy, uxx, uyy = (f*g*u, g*(fx*u + f*ux), f*(gy*u + g*uy),
                                   g*(fxx*u + 2*fx*ux + f*uxx), f*(gyy*u + 2*gy*uy + g*uyy))
        return [q * self.scale for q in (u, ux, uy, uxx, uyy)]

    def forward(self, z):
        return self.jets(z)[0]


def residuals(net: PlateNet, z):
    """Dimensionless residuals (equilibrium, kinematic U, kinematic V)."""
    v, _, _, xx, yy = net.jets(z)
    a1, a2 = z[:, 2], z[:, 3]
    h = (1 - a1 - a2) / 2
    return (1 - a1 * xx[:, 1] - h * (xx[:, 2] + yy[:, 1]) - a2 * yy[:, 2],
            (v[:, 1] - xx[:, 0]) / M0, (v[:, 2] - yy[:, 0]) / M0)


def corner_weight(z):
    """1 in the interior and along edges, 0 at the four corners."""
    f, g = 4 * z[:, 0] * (1 - z[:, 0]), 4 * z[:, 1] * (1 - z[:, 1])
    return 1 - ((1 - f) * (1 - g))**4


def moments(net, z):
    """Normalized generalized moments (P, Q) from the constitutive law."""
    v = net(z)
    h = (1 - z[:, 2] - z[:, 3]) / 2
    return -(z[:, 2] * v[:, 1] + h * v[:, 2]), -(z[:, 3] * v[:, 2] + h * v[:, 1])


def sample_alpha(n, gen):
    """Half uniform on the admissible triangle, half concentrated on its rim.

    Orthogrids have almost no twisting stiffness, so they sit on the rim (a1 + a2 near 1), where
    the response changes fastest and uniform sampling leaves the largest errors.
    """
    r = torch.rand(n, 2, generator=gen, dtype=torch.float64)
    flip = r.sum(1) > 1
    r[flip] = 1 - r[flip]
    k = n // 2
    if k:
        u = torch.rand(k, 2, generator=gen, dtype=torch.float64)
        rim, share = 1 - u[:, 0]**2, torch.sin(math.pi / 2 * u[:, 1])**2
        r[:k] = torch.stack([rim * share, rim * (1 - share)], 1)
    return A_MIN + r * (1 - 2 * A_MIN)


def sample_interior(n, gen):
    return torch.cat([torch.rand(n, 2, generator=gen, dtype=torch.float64), sample_alpha(n, gen)], 1)


def sample_boundary(n, gen):
    z = sample_interior(n, gen)
    k = torch.arange(n) % 4
    z[k == 0, 0], z[k == 1, 0], z[k == 2, 1], z[k == 3, 1] = 0.0, 1.0, 0.0, 1.0
    return z


def losses(net, zi, zb, data=None):
    re, ru, rv = residuals(net, zi)
    out = {"equilibrium": ((corner_weight(zi) * re)**2).mean(), "kinematic": (ru**2).mean() + (rv**2).mean(),
           "boundary": ((net(zb) / net.scale)**2).mean()}
    if data is not None:
        zd, wd = data
        out["data"] = (((net(zd)[:, 0] - wd) / W0)**2).mean()
    return out


def total(parts, cfg):
    t = cfg.w_equilibrium * parts["equilibrium"] + cfg.w_kinematic * parts["kinematic"]
    if not cfg.hard_boundary:
        t = t + cfg.w_boundary * parts["boundary"]
    if "data" in parts:
        t = t + cfg.w_data * parts["data"]
    return t


def pick_device(name):
    if name == "auto":
        return "cuda" if torch.cuda.is_available() else "cpu"
    if name == "cuda" and not torch.cuda.is_available():
        return "cpu"
    return name


def train(cfg: PinnConfig, data=None, progress=lambda done, total, note="": None, cancelled=lambda: False):
    """Returns (net, history, info). `data` = (z, W) arrays, used only when w_data > 0."""
    dev = pick_device(cfg.device)
    net = PlateNet(cfg).to(dev)
    gen = torch.Generator().manual_seed(cfg.seed + 1)
    val_gen = torch.Generator().manual_seed(12345)
    zv, zvb = sample_interior(2048, val_gen).to(dev), sample_boundary(256, val_gen).to(dev)
    d = None
    if data is not None and cfg.w_data > 0:
        d = tuple(torch.as_tensor(np.asarray(a), dtype=torch.float64, device=dev) for a in data)
    history, t0 = [], time.perf_counter()
    best, best_state, best_step, events = math.inf, None, 0, []
    steps_total = cfg.adam_steps + cfg.lbfgs_steps

    def record(step, phase, parts, grad):
        nonlocal best, best_state, best_step
        with torch.no_grad():
            v = losses(net, zv, zvb, d)
            vt = float(total(v, cfg))
        history.append({"step": step, "phase": phase, **{k: float(p.detach()) for k, p in parts.items()},
                        "validation": vt, "grad_norm": grad})
        if vt < best:
            best, best_step = vt, step
            best_state = {k: p.detach().clone() for k, p in net.state_dict().items()}
        progress(step, steps_total, f"{phase}: validation residual {vt:.2e}")

    opt = torch.optim.Adam(net.parameters(), cfg.learning_rate)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, max(cfg.adam_steps, 1), cfg.learning_rate * 0.02)
    for step in range(cfg.adam_steps):
        if cancelled():
            from .data import Cancelled
            raise Cancelled
        opt.zero_grad()
        parts = losses(net, sample_interior(cfg.collocation, gen).to(dev),
                       sample_boundary(cfg.collocation // 4, gen).to(dev), d)
        loss = total(parts, cfg)
        loss.backward()
        gn = float(torch.nn.utils.clip_grad_norm_(net.parameters(), 10.0))
        if not math.isfinite(gn) or not math.isfinite(float(loss.detach())):
            events.append(f"non-finite loss or gradient at step {step}; restored the best checkpoint")
            if best_state:
                net.load_state_dict(best_state)
            break
        opt.step()
        sched.step()
        if step % 50 == 0:
            record(step, "adam", parts, gn)
            if step - best_step > cfg.patience:
                events.append(f"early stop: no validation gain for {cfg.patience} steps")
                break
    if cfg.lbfgs_steps:
        zi = sample_interior(max(2048, cfg.collocation * 4), gen).to(dev)
        zb = sample_boundary(512, gen).to(dev)
        opt2 = torch.optim.LBFGS(net.parameters(), lr=1, max_iter=20, history_size=50,
                                 line_search_fn="strong_wolfe", tolerance_grad=1e-12, tolerance_change=1e-14)
        last = {}

        def closure():
            opt2.zero_grad()
            last["parts"] = losses(net, zi, zb, d)
            loss = total(last["parts"], cfg)
            loss.backward()
            return loss

        for k in range(math.ceil(cfg.lbfgs_steps / 20)):
            if cancelled():
                from .data import Cancelled
                raise Cancelled
            value = float(opt2.step(closure).detach())
            if not math.isfinite(value):
                events.append("L-BFGS diverged; restored the best checkpoint")
                break
            gn = math.sqrt(sum(float((p.grad**2).sum()) for p in net.parameters()))
            record(cfg.adam_steps + min((k + 1) * 20, cfg.lbfgs_steps), "l-bfgs", last["parts"], gn)
    if best_state:
        net.load_state_dict(best_state)
    net = net.cpu()
    info = {"config": asdict(cfg), "device": dev, "duration_s": time.perf_counter() - t0, "best_step": best_step,
            "best_validation": best, "parameters": sum(p.numel() for p in net.parameters()),
            "labels_used": 0 if d is None else len(d[0]), "events": events}
    return net, history, info


def evaluate_against_navier(net, grid=21, alphas=None) -> dict:
    """Error against the exact series on parameters unseen as fixed points in training."""
    s = np.linspace(0, 1, grid)
    X, Y = np.meshgrid(s, s, indexing="ij")
    if alphas is None:
        v = [0.02, 0.1, 0.25, 0.45, 0.7, 0.9]
        alphas = [(a, b) for a in v for b in v if a + b <= 0.98]
    rows = []
    for a1, a2 in alphas:
        ref = np.array([navier(a1, a2, xi, s) for xi in s])
        z = torch.tensor(np.stack([X.ravel(), Y.ravel(), np.full(X.size, a1), np.full(X.size, a2)], 1))
        with torch.no_grad():
            w = net(z)[:, 0].numpy().reshape(X.shape)
        c = grid // 2
        one = W0 * np.outer(np.sin(np.pi * s), np.sin(np.pi * s))
        rows.append({"alpha1": a1, "alpha2": a2, "rel_l2": float(np.linalg.norm(w - ref) / np.linalg.norm(ref)),
                     "one_term_rel_l2": float(np.linalg.norm(one - ref) / np.linalg.norm(ref)),
                     "center_error": float(w[c, c] / ref[c, c] - 1)})
    e = np.array([r["rel_l2"] for r in rows])
    b = np.array([r["one_term_rel_l2"] for r in rows])
    return {"cases": rows, "median_rel_l2": float(np.median(e)), "max_rel_l2": float(e.max()),
            "one_term_median_rel_l2": float(np.median(b)), "one_term_max_rel_l2": float(b.max()),
            "max_center_error": float(max(abs(r["center_error"]) for r in rows))}


def field(net, a1, a2, grid=31) -> dict:
    s = np.linspace(0, 1, grid)
    X, Y = np.meshgrid(s, s, indexing="ij")
    z = torch.tensor(np.stack([X.ravel(), Y.ravel(), np.full(X.size, a1), np.full(X.size, a2)], 1))
    with torch.no_grad():
        w = net(z)[:, 0].numpy().reshape(X.shape)
        res = residuals(net, z)[0].numpy().reshape(X.shape)
    ref = np.array([navier(a1, a2, xi, s) for xi in s])
    return {"grid": grid, "pinn": w.tolist(), "exact": ref.tolist(), "error": (w - ref).tolist(),
            "equilibrium_residual": res.tolist()}


_GX, _GW = np.polynomial.legendre.leggauss(8)
_GX, _GW = (_GX + 1) / 2, _GW / 2


def plate_response(net, alpha1, alpha2):
    """(W at the centre, mean of W) per design: all that deflection and compliance need."""
    a = np.column_stack([alpha1, alpha2])
    X, Y = np.meshgrid(_GX, _GX, indexing="ij")
    pts = np.vstack([[0.5, 0.5], np.column_stack([X.ravel(), Y.ravel()])])
    z = np.hstack([np.tile(pts, (len(a), 1)), np.repeat(a, len(pts), 0)])
    with torch.no_grad():
        w = net(torch.tensor(z))[:, 0].numpy().reshape(len(a), -1)
    return w[:, 0], w[:, 1:] @ np.outer(_GW, _GW).ravel()


def save(net, history, info, path):
    torch.save({"state": net.state_dict(), "history": history, "info": info}, path)


def load(path):
    d = torch.load(path, weights_only=True)
    net = PlateNet(PinnConfig(**d["info"]["config"]))
    net.load_state_dict(d["state"])
    return net, d["history"], d["info"]
