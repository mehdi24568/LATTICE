"""PINN derivatives, equations, boundary conditions, training and persistence."""
import math

import numpy as np
import pytest
import torch

from lattice import pinn
from lattice.core.plate import navier
from lattice.data import Cancelled


def points(n=40):
    return pinn.sample_interior(n, torch.Generator().manual_seed(3))


@pytest.mark.parametrize("hard", [True, False])
def test_forward_derivatives_match_autograd(hard):
    net, z = pinn.PlateNet(pinn.PinnConfig(width=9, layers=2, hard_boundary=hard)), points().requires_grad_()
    v, vx, vy, vxx, vyy = net.jets(z)
    for k in range(3):
        g = torch.autograd.grad(v[:, k].sum(), z, create_graph=True)[0]
        assert torch.allclose(vx[:, k], g[:, 0], rtol=1e-9) and torch.allclose(vy[:, k], g[:, 1], rtol=1e-9)
        for j, d in ((0, vxx), (1, vyy)):
            h = torch.autograd.grad(g[:, j].sum(), z, retain_graph=True)[0][:, j]
            assert torch.allclose(d[:, k], h, rtol=1e-8, atol=1e-12)


class OneTerm:
    """W = c sin(pi x) sin(pi y), whose residual is known: 1 - pi^4 W for every stiffness split."""
    c = 0.01

    def jets(self, z):
        w = (self.c * torch.sin(math.pi * z[:, 0]) * torch.sin(math.pi * z[:, 1]))[:, None]
        k = -math.pi**2
        v = torch.cat([w, k * w, k * w], 1)
        return v, None, None, k * v, k * v


def test_residuals_on_a_manufactured_field():
    z = points()
    e, u, v = pinn.residuals(OneTerm(), z)
    w = OneTerm().jets(z)[0][:, 0]
    assert torch.allclose(e, 1 - math.pi**4 * w, atol=1e-12) and u.abs().max() < 1e-12 and v.abs().max() < 1e-12


def test_edges_corners_and_sampling():
    net, gen = pinn.PlateNet(pinn.PinnConfig(width=8)), torch.Generator().manual_seed(0)
    assert net(pinn.sample_boundary(80, gen)).abs().max() < 1e-15
    corner = torch.tensor([[0., 0, .3, .3], [1, 1, .1, .8]], dtype=torch.float64)
    assert torch.allclose(pinn.residuals(net, corner)[0], torch.ones(2, dtype=torch.float64))
    assert pinn.corner_weight(corner).abs().max() == 0
    a = pinn.sample_alpha(4000, gen)
    assert a.min() >= pinn.A_MIN and a.sum(1).max() <= 1 + 1e-12


def test_reference_solution_against_finite_differences():
    """Navier series against an independent difference solve of the same plate."""
    import scipy.sparse as sp
    from scipy.sparse.linalg import spsolve
    n, a1, a2 = 40, 0.6, 0.15
    D2 = sp.diags([1, -2, 1], [-1, 0, 1], shape=(n - 1, n - 1)) * n**2
    one = sp.identity(n - 1)
    X, Y = sp.kron(D2, one), sp.kron(one, D2)
    w = spsolve((a1 * X @ X + (1 - a1 - a2) * X @ Y + a2 * Y @ Y).tocsc(), np.ones((n - 1)**2)).reshape(n - 1, -1)
    assert w[n // 2 - 1, n // 2 - 1] == pytest.approx(np.asarray(navier(a1, a2, 0.5, 0.5)).item(), rel=3e-3)


CFG = pinn.PinnConfig(width=16, layers=2, adam_steps=100, lbfgs_steps=160, collocation=128)


def test_training_learns_without_labels_and_is_reproducible(tmp_path):
    net, hist, info = pinn.train(CFG)
    again = pinn.train(CFG)[0]
    z = points()
    assert torch.allclose(net(z), again(z), rtol=1e-9, atol=1e-14) and info["labels_used"] == 0
    assert info["best_validation"] < 1e-2 * hist[0]["validation"]
    e = pinn.evaluate_against_navier(net)
    assert e["median_rel_l2"] < e["one_term_median_rel_l2"]  # better than the shape built into the network
    pinn.save(net, hist, info, tmp_path / "m.pt")
    assert torch.equal(pinn.load(tmp_path / "m.pt")[0](z), net(z))


def test_data_term_soft_boundary_and_cancel():
    cfg = pinn.PinnConfig(width=8, layers=1, adam_steps=60, lbfgs_steps=0, collocation=64, w_data=1.0,
                          hard_boundary=False)
    data = (np.array([[.5, .5, .4, .4]]), np.array([0.016]))
    _, h, info = pinn.train(cfg, data)
    assert info["labels_used"] == 1 and "data" in h[0] and h[0]["boundary"] > 0
    with pytest.raises(Cancelled):
        pinn.train(cfg, cancelled=lambda: True)
    with pytest.raises(ValueError):
        pinn.PinnConfig(learning_rate=5)
