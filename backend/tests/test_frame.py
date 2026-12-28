"""Verification of the frame solver against closed-form solutions."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from lattice.core.frame import Frame, Rigidity, torsion_constant  # noqa: E402

E, NU, RHO, B, H, L = 70e9, 0.3, 2700.0, 0.01, 0.02, 1.0
R = Rigidity.rectangle(E, NU, RHO, B, H)


def beam(n, direction=(1, 0, 0), length=L):
    t = np.linspace(0, length, n + 1)[:, None]
    return Frame(t * np.array(direction), np.c_[np.arange(n), np.arange(1, n + 1)], R)


def grid(n, a=1.0, sub=1):
    m = n * sub
    ids = lambda i, j: i * (m + 1) + j
    X = [(a * i / m, a * j / m, 0) for i in range(m + 1) for j in range(m + 1)]
    e = [(ids(i, j), ids(i + 1, j)) for i in range(m) for j in range(0, m + 1, sub)]
    e += [(ids(i, j), ids(i, j + 1)) for i in range(0, m + 1, sub) for j in range(m)]
    used = np.unique(e)
    return Frame(np.array(X)[used], np.searchsorted(used, e), R)


def supported(f, a=1.0):
    x, y = f.X[:, 0], f.X[:, 1]
    edge = np.where((x < 1e-9) | (x > a - 1e-9) | (y < 1e-9) | (y > a - 1e-9))[0]
    o = np.where((x < 1e-9) & (y < 1e-9))[0][0]
    c = np.where((x > a - 1e-9) & (y < 1e-9))[0][0]
    return np.r_[edge * 6 + 2, 6 * o, 6 * o + 1, 6 * c + 1]


def test_torsion_constant_square_and_thin_limit():
    assert torsion_constant(1, 1) == pytest.approx(0.1406, abs=1e-4)
    assert torsion_constant(1000, 1) == pytest.approx(1000 / 3, rel=1e-3)


@pytest.mark.parametrize("d", [(1, 0, 0), (0, 1, 0), (0.6, 0.8, 0), (0, 0, 1)])
def test_cantilever_exact_including_shear(d):
    f = beam(1, d)
    F = np.zeros(f.n)
    axis = 0 if d == (0, 0, 1) else 2
    F[6 + axis] = 100.0
    exact = 100 * L**3 / (3 * R.EIy) + 100 * L / R.GAz
    assert f.solve(F, range(6))["u"][6 + axis] == pytest.approx(exact, rel=1e-10)


def test_rigid_body_modes_and_total_mass():
    f = beam(3, (0.6, 0, 0.8))
    lam = np.linalg.eigvalsh(f.stiffness().toarray())
    assert np.sum(np.abs(lam) < 1e-9 * lam[-1]) == 6
    t = np.zeros(f.n)
    t[2::6] = 1
    assert t @ f.mass() @ t == pytest.approx(RHO * B * H * L, rel=1e-12)


def test_simply_supported_udl_moment_and_equilibrium():
    f = beam(8)
    F, fe = f.line_load_z(-50.0)
    s = f.solve(F, [0, 1, 2, 3, 8 * 6 + 1, 8 * 6 + 2], fe)
    exact = -(5 * 50 * L**4 / (384 * R.EIy) + 50 * L**2 / (8 * R.GAz))
    assert s["u"][4 * 6 + 2] == pytest.approx(exact, rel=1e-9)
    assert abs(s["end_forces"][3, 10]) == pytest.approx(50 * L**2 / 8, rel=1e-9)
    assert s["reactions"][2::6].sum() == pytest.approx(50 * L, rel=1e-9)


def test_frequency_and_euler_buckling():
    f = beam(24)
    fixed = [0, 1, 2, 3, 24 * 6 + 1, 24 * 6 + 2]
    # slender limit: weak axis (EIz) governs both; shear correction is < 0.1 %
    freq = np.pi / (2 * L**2) * np.sqrt(R.EIz / R.mA)
    assert f.modes(fixed, 1)[0][0] == pytest.approx(freq, rel=1e-3)
    F = np.zeros(f.n)
    F[24 * 6] = -1.0
    assert f.buckling(F, fixed)[0][0] == pytest.approx(np.pi**2 * R.EIz / L**2, rel=1e-3)


def test_buckling_rejects_tension():
    f = beam(8)
    F = np.zeros(f.n)
    F[8 * 6] = 1.0
    with pytest.raises(ValueError):
        f.buckling(F, [0, 1, 2, 3, 8 * 6 + 1, 8 * 6 + 2])


def test_reciprocity():
    f = grid(3)
    fixed, i, j = supported(f), 5 * 6 + 2, 9 * 6 + 2
    Fi, Fj = np.zeros(f.n), np.zeros(f.n)
    Fi[i], Fj[j] = 1, 1
    assert f.solve(Fi, fixed)["u"][j] == pytest.approx(f.solve(Fj, fixed)["u"][i], rel=1e-9)


def test_orthogrid_converges_to_homogenized_plate():
    """Navier solution of D w,xxxx + 2H w,xxyy + D w,yyyy = q, D = EI/s, 2H = 2GJ/s.

    Bending rigidity per strut is held fixed, so D grows with n; the ratio is compared.
    """
    errors = []
    for n in (4, 8, 16):
        f = grid(n)
        edge = np.all(np.isclose(f.X[f.el][:, :, 0] % 1, 0), 1) | np.all(np.isclose(f.X[f.el][:, :, 1] % 1, 0), 1)
        weight = np.where(edge, 0.5, 1.0)
        F, fe = f.line_load_z(1000 * weight / (weight @ f.L))
        w = f.solve(F, supported(f), fe)["u"][2::6].max()
        D, HH = R.EIy * n, 2 * R.GJ * n
        m = np.arange(1, 80, 2)
        M, N = np.meshgrid(m, m)
        s = np.sin(M * np.pi / 2) * np.sin(N * np.pi / 2)
        plate = np.sum(16 * 1000 * s / (np.pi**6 * M * N * (D * M**4 + HH * M**2 * N**2 + D * N**4)))
        errors.append(w / plate - 1)
    order = np.log2(errors[1] / errors[2])
    limit = 2 * errors[2] - errors[1]  # Richardson extrapolation for a first-order error
    print(f"orthogrid vs plate: errors {np.round(errors, 5)}, order {order:.2f}, limit {limit:.5f}")
    # edge effects scale with cell size / panel size, so the discrepancy is first order in 1/n
    assert order == pytest.approx(1.0, abs=0.15)
    assert abs(limit) < 0.005
