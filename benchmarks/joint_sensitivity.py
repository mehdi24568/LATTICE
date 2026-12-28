"""Why do the frame and the solid model of the printed beams disagree, and what would reconcile them with the tests?

    $env:PYTHONPATH = "backend"; python benchmarks\\joint_sensitivity.py

The beams of the bundled public tests (EXPERIMENTAL) against LATTICE's frame and solid models (NUMERICAL). Everything varied
here is an ASSUMED range. The data set reports neither printed strut sizes nor anything about the joints.
Writes joint_sensitivity.csv.
"""
import csv
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

if __name__ == "__main__":
    os.environ.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")

import numpy as np  # noqa: E402
from scipy.optimize import brentq  # noqa: E402

HERE = Path(__file__).resolve().parent
MEASURED = {"cubic": 41.35, "bcc": 466.9}  # N/mm, mean of six specimens each, docs/EXPERIMENTAL_VALIDATION.md
E, NU, RIGID = 3.02e9, 0.35, 1000.0
FINE_SOLID = 58.4  # N/mm, the finest mesh there


def beam(topology):
    from lattice.core.coupons import LatticeBeam
    doc = json.loads((HERE.parent / "examples" / "experiments" / "talca-pla-beams" / "experiment.json").read_text("utf-8"))
    g = next(s["description"]["geometry"] for s in doc["series"] if s.get("model") == "lattice_beam" and s["description"]["geometry"]["topology"] == topology)
    return LatticeBeam(**g)


def one(job):
    kind, topology, a, b = job
    m = beam(topology)
    if kind == "frame":  # a: change of strut size in mm, b: joint stiffness factor
        return replace(m, strut=m.strut + a * 1e-3).unit_stiffness(NU, joint=b) * E / 1e3
    if kind == "poisson":
        return m.unit_stiffness(a) * E / 1e3
    if kind == "span":
        return replace(m, span=m.span + a * 1e-3).unit_stiffness(NU) * E / 1e3
    if kind == "solid":  # b: width of the roller contact in strut widths
        from lattice.core import solid
        r = solid.solve_cubic_beam(replace(m, strut=m.strut + a * 1e-3), NU, contact=b * m.strut)
        return r["unit_stiffness"] * E / 1e3
    # strut size at which the frame agrees with the mean of the tests, for a given joint factor
    f = lambda d: replace(m, strut=m.strut + d * 1e-3).unit_stiffness(NU, joint=b) * E / 1e3 - MEASURED[topology]
    return brentq(f, -0.5, 0.2, xtol=1e-3)


def main():
    jobs = [("frame", t, 0.0, j) for t in MEASURED for j in (0.1, 0.3, 1.0, 3.0, 10.0, RIGID)]
    jobs += [("frame", t, d, j) for t in MEASURED for d in (-0.2, -0.1, -0.05, 0.05) for j in (1.0, RIGID)]
    jobs += [("poisson", t, v, 1.0) for t in MEASURED for v in (0.30, 0.40)] + [("span", t, v, 1.0) for t in MEASURED for v in (-1.0, 1.0)]
    jobs += [("reconcile", t, 0.0, j) for t in MEASURED for j in (1.0, RIGID)]
    jobs += [("solid", "cubic", 0.0, 1.0), ("solid", "cubic", 0.0, 0.5), ("solid", "cubic", -0.1, 1.0)]
    with ProcessPoolExecutor(3) as ex:
        val = list(ex.map(one, jobs))
    base = {t: val[jobs.index(("frame", t, 0.0, 1.0))] for t in MEASURED}
    rows = [["study", "beam", "change", "joint_factor_or_contact", "result", "against_nominal_frame", "against_tests"]]
    for (k, t, a, b), v in zip(jobs, val):
        rel = ["", ""] if k == "reconcile" else [f"{v / base[t] - 1:+.4f}", f"{v / MEASURED[t] - 1:+.4f}"]
        rows.append([k, t, a, b, f"{v:.5g}", *rel])
    with open(HERE / "joint_sensitivity.csv", "w", newline="", encoding="utf-8") as h:
        csv.writer(h, lineterminator="\n").writerows(rows)
    print("\n".join("  ".join(f"{str(c):>12s}" for c in r) for r in rows))
    rigid = val[jobs.index(("frame", "cubic", 0.0, RIGID))]
    print(f"\nrigid joints raise the cubic frame by {100 * (rigid / base['cubic'] - 1):.0f}%; the finest solid mesh lies {100 * (FINE_SOLID / base['cubic'] - 1):.0f}% above the frame")


if __name__ == "__main__":
    sys.exit(main())
