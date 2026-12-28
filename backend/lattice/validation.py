"""Compare a model prediction with measured specimens.

Order of work, fixed so that the answer cannot leak into the prediction:
1. a modulus is taken from calibration specimens (or entered with its source);
2. the stiffness of the test specimens is predicted from that modulus and their nominal geometry;
3. only then are the measured test curves read and compared.
A specimen can be used for calibration or for testing, never both. Specimens are the unit of every statistic;
samples of one curve are not independent observations.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np
from scipy import stats

from .core.coupons import LatticeBeam, PressurePanel, SolidBar, describe, specimen

WINDOW = (0.20, 0.40)
MIN_POINTS = 8
METRICS = {
    "stiffness_error": "Predicted over measured initial stiffness, minus one. The main result: it tests exactly what a linear model claims.",
    "displacement_error": "Predicted over measured displacement at the same load, minus one, inside the straight part. The same information as stiffness error, in the terms a deflection limit uses.",
    "mae": "Mean absolute difference between predicted and measured load over the straight part. Useful for absolute load error.",
    "rmse": "Root mean square of the same difference. Larger than MAE when the error grows along the curve.",
    "relative_rmse": "RMSE divided by the load at the end of the straight part. Comparable between specimens of different strength.",
    "shape_error": "RMSE after both curves are scaled to end at 1. It ignores stiffness and shows only departure from a straight line.",
    "energy_error": "Predicted over measured work up to the end of the straight part, minus one. Says nothing about energy absorbed in crushing.",
    "coverage": "Share of test specimens whose measured stiffness lies inside the predicted 90% interval. Far below 90% means the model or its inputs are wrong by more than the stated uncertainty.",
}


def measure(u, y, window=WINDOW) -> dict:
    """Initial stiffness with toe compensation from one measured curve.

    The line is fitted between the first crossings of `window` times the peak load. Its zero crossing becomes the
    displacement origin. The straight part ends where the curve stays more than 5% away from that line.
    """
    u, y = np.asarray(u, float), np.asarray(y, float)
    ok = np.isfinite(u) & np.isfinite(y)
    u, y = u[ok], y[ok]
    if len(u) < 10:
        raise ValueError("fewer than ten usable samples")
    lo, hi = window
    if not 0 <= lo < hi <= 0.9:
        raise ValueError("the fitting window must satisfy 0 <= start < end <= 0.9 of the peak")
    top = int(np.argmax(y))
    peak = float(y[top])
    if peak <= 0:
        raise ValueError("the curve never carries a positive load")
    a = int(np.argmax(y >= lo * peak))
    b = int(np.argmax(y >= hi * peak))
    if b - a + 1 < MIN_POINTS or np.ptp(u[a:b + 1]) <= 0:
        raise ValueError(f"only {b - a + 1} samples lie in the fitting window; widen it")
    U, Y = u[a:b + 1], y[a:b + 1]
    k, c = np.polyfit(U, Y, 1)
    if k <= 0:
        raise ValueError("load falls with displacement in the fitting window")
    u0, r2 = -c / k, 1 - np.sum((Y - k * U - c)**2) / np.sum((Y - Y.mean())**2)
    x = u - u0
    away = np.abs(y - k * x) > 0.05 * k * np.maximum(x, 1e-300)
    away[:b] = False
    run = np.convolve(away, np.ones(5), "valid") == 5  # five samples in a row, so one spike does not end it
    end = min(int(np.argmax(run)) if run.any() else top, top)
    trap = lambda i, j: float(np.trapezoid(y[i:j + 1], u[i:j + 1]))
    x_end = float(x[end])
    return {"stiffness": float(k), "toe": float(u0), "r2": float(r2), "points": int(b - a + 1), "peak": peak,
            "displacement_at_peak": float(x[top]), "linear_limit": x_end, "load_at_linear_limit": float(y[end]),
            "linear_fraction": float(y[end] / peak), "energy_to_linear_limit": trap(a, end) + 0.5 * k * float(x[a])**2,
            "energy_to_peak": trap(0, top), "window": [lo, hi], "index": [a, b, end]}


def compare(u, y, m: dict, predicted_k: float) -> dict:
    """Errors of a straight predicted line against one measured curve, over its straight part."""
    u, y = np.asarray(u, float), np.asarray(y, float)
    ok = np.isfinite(u) & np.isfinite(y)
    a, _, end = m["index"]
    x, y = (u[ok] - m["toe"])[a:end + 1], y[ok][a:end + 1]
    grid = np.linspace(x.min(), x.max(), 200)  # even spacing: a dense part of the record must not dominate
    order = np.argsort(x, kind="stable")
    f = np.interp(grid, x[order], y[order])
    d, F = predicted_k * grid - f, m["load_at_linear_limit"]
    rmse = float(np.sqrt(np.mean(d**2)))
    work = 0.5 * predicted_k * m["linear_limit"]**2
    return {"stiffness_error": predicted_k / m["stiffness"] - 1, "displacement_error": m["stiffness"] / predicted_k - 1,
            "mae": float(np.mean(np.abs(d))), "rmse": rmse, "relative_rmse": rmse / F,
            "shape_error": float(np.sqrt(np.mean((f / F - grid / m["linear_limit"])**2))),
            "energy_error": work / m["energy_to_linear_limit"] - 1}


def calibrate(items, nu, window=WINDOW) -> dict:
    """Young's modulus from solid or structured specimens. items: (id, group, model, u, y)."""
    rows = []
    for sid, group, model, u, y in items:
        m = measure(u, y, window)
        rows.append({"specimen": sid, "group": group, "modulus": m["stiffness"] / model.unit_stiffness(nu), "stiffness": m["stiffness"], "r2": m["r2"]})
    E = np.array([r["modulus"] for r in rows])
    if len(E) < 2:
        raise ValueError("calibration needs at least two specimens, otherwise its scatter is unknown")
    groups = {}
    for r in rows:
        groups.setdefault(r["group"], []).append(r["modulus"])
    means = {g: float(np.mean(v)) for g, v in groups.items()}
    n, mean, sd = len(E), float(E.mean()), float(E.std(ddof=1))
    return {"modulus": mean, "sd": sd, "n": n, "specimens": rows, "groups": means,
            "group_spread": (max(means.values()) - min(means.values())) / mean if len(means) > 1 else None,
            # Standard uncertainty of the modulus of one new specimen of the same kind
            "relative_uncertainty": sd * np.sqrt(1 + 1 / n) / mean}


def predict(model, E, u_E, dof, nu, nu_half=0.05, strut_tol=0.0) -> dict:
    """Stiffness with a 90% interval from the stated input uncertainties. Model error is not included."""
    k = E * model.unit_stiffness(nu)
    parts = {"modulus": u_E}
    lo, hi = max(nu - nu_half, 0.0), min(nu + nu_half, 0.49)
    if nu_half > 0:
        parts["poisson_ratio"] = abs(model.unit_stiffness(hi) - model.unit_stiffness(lo)) * E / k / 2 / np.sqrt(3)
    if strut_tol > 0:
        name = {"SolidBar": "depth", "LatticeBeam": "strut", "PressurePanel": "depth"}[type(model).__name__]
        v = getattr(model, name)
        a, b = (replace(model, **{name: v + s * strut_tol}).unit_stiffness(nu) * E for s in (-1, 1))
        parts["section_size"] = abs(b - a) / 2 / k / np.sqrt(3)  # rectangular distribution of half-width tol
    u = float(np.sqrt(sum(v**2 for v in parts.values())))
    # The t factor belongs to the modulus only; using it for the whole budget is slightly conservative
    z = float(stats.t.ppf(0.95, dof)) if dof else 1.645
    return {"stiffness": float(k), "relative_uncertainty": u, "parts": {n: float(v) for n, v in parts.items()},
            "factor": z, "lo": float(k * (1 - z * u)), "hi": float(k * (1 + z * u))}


ORDER = {"inside": 0, "near": 1, "outside": 2}


def applicability(model, series, calibration, evidence, no_model_reason=None) -> dict:
    """Which assumptions of the model hold for this specimen, one line each. The worst line sets the verdict."""
    rows = []

    def add(name, status, value, rule):
        rows.append({"check": name, "status": status, "value": value, "rule": rule})

    if model is None:
        add("Geometry", "outside", no_model_reason or "not described", "A LATTICE model must describe this architecture")
        return {"status": "outside", "checks": rows}
    add("Geometry", "inside", model.title, "A LATTICE model describes this architecture")
    s = model.slenderness()
    if isinstance(model, LatticeBeam):
        add("Strut slenderness", "inside" if s >= 10 else "near" if s >= 5 else "outside", f"pitch / strut = {s:.1f}",
            "Beam theory on centre lines: 10 or more is inside, 5 to 10 is near the boundary because joints are not points")
    elif isinstance(model, SolidBar):
        add("Span to depth", "inside" if s >= 10 else "near", f"{s:.1f}", "10 or more is inside")
    else:
        add("Strut slenderness", "inside" if s >= 5 else "near" if s >= 2 else "outside", f"spacing / section = {s:.1f}", "5 or more is inside, 2 to 5 is near the boundary")
    if calibration.get("specimens"):
        g = calibration["group_spread"]
        if g is None:
            add("Isotropic material", "near", "one direction tested", "Direction dependence is unknown when only one orientation was calibrated")
        else:
            add("Isotropic material", "inside" if g <= 0.05 else "near" if g <= 0.2 else "outside", f"modulus differs by {100 * g:.0f}% between directions",
                "Up to 5% is inside, up to 20% is near the boundary")
        add("Material evidence", "inside", f"{calibration['n']} separate specimens from the same data set", "The modulus comes from specimens that are not tested here")
    else:
        add("Material evidence", "near", calibration.get("source") or "entered value", "The modulus was entered, not measured on this material batch")
    add("Test conditions", "near" if evidence.get("known_issues") or not series.get("loading") else "inside", series.get("loading") or "not described",
        "Inside only when the loading is described and the data set lists no known issues")
    method = evidence.get("measurement_method") or "not described"
    add("Displacement measurement", "inside" if "extensometer" in method.lower() or "correlation" in method.lower() else "near", method,
        "Machine travel includes fixture and contact deformation, which makes a specimen look softer than it is")
    add("Response", "inside", "initial straight part only", "Yield, damage, buckling, crushing, peak load and absorbed energy are outside every LATTICE model")
    return {"status": max((r["status"] for r in rows), key=ORDER.get), "checks": rows}


SURROGATES = ("The Gaussian process, tree, neural and PINN surrogates were trained on frame solutions of panels under uniform pressure. "
              "This specimen is another structure with other inputs, so none of them can predict it. "
              "Their scores on the Surrogates page measure agreement with the frame model, not with experiments.")

PANEL_SURROGATES = ("This comparison uses the frame model directly. Surrogates trained on this kind of panel add their own error to it. That error is "
                    "measured on the Reliability page, against the frame model and not against experiments.")


def run(series, specimens, curve, calibration, evidence, *, nu=0.35, nu_half=0.05, strut_tol=0.0, window=WINDOW, solid=None) -> dict:
    """series: the tested series; specimens: its chosen records; curve(id) -> (u, y); calibration: from `calibrate` or
    {"modulus", "relative_uncertainty", "source"}; solid: optional unit stiffness of a 3D solid model."""
    if not series.get("model"):
        a = applicability(None, series, calibration, evidence, series.get("no_model_reason"))
        measured = [{"specimen": s["id"], **measure(*curve(s["id"]), window)} for s in specimens]
        return {"applicability": a, "measured": measured, "prediction": None, "errors": None, "models": [], "surrogates": SURROGATES,
                "statement": "No prediction was made: " + (series.get("no_model_reason") or "the geometry has no LATTICE model") + "."}
    used = {r["specimen"] for r in calibration.get("specimens", [])}
    if used & {s["id"] for s in specimens}:
        raise ValueError("a specimen used for calibration cannot also be tested: " + ", ".join(sorted(used & {s["id"] for s in specimens})))
    model = specimen(series["model"], series["geometry"] if "geometry" in series else series["description"]["geometry"])
    dof = calibration["n"] - 1 if calibration.get("n") else None
    nominal = predict(model, calibration["modulus"], calibration["relative_uncertainty"], dof, nu, nu_half, strut_tol)
    rows = []
    for s in specimens:
        own = specimen(series["model"], s["geometry"]) if s.get("geometry") else model
        p = nominal if own == model else predict(own, calibration["modulus"], calibration["relative_uncertainty"], dof, nu, nu_half, strut_tol)
        u, y = curve(s["id"])
        m = measure(u, y, window)
        rows.append({"specimen": s["id"], "measured": m, "predicted": p["stiffness"], **compare(u, y, m, p["stiffness"]),
                     "covered": bool(p["lo"] <= m["stiffness"] <= p["hi"])})
    K = np.array([r["measured"]["stiffness"] for r in rows])
    mean, sd = float(K.mean()), float(K.std(ddof=1)) if len(K) > 1 else None
    avg = lambda n: float(np.mean([r[n] for r in rows]))
    kinds = {"frame": nominal["stiffness"]}
    if solid is not None:
        kinds["solid"] = calibration["modulus"] * solid["unit_stiffness"]
    models = [{"id": n, "name": {"frame": "Timoshenko frame" if not isinstance(model, SolidBar) else "Timoshenko beam", "solid": "3D solid elements"}[n],
               "stiffness": v, "error": v / mean - 1, **({"dofs": solid["dofs"]} if n == "solid" else {})} for n, v in kinds.items()]
    err = nominal["stiffness"] / mean - 1
    # Validation comparison in the sense of ASME V&V 20: is the error larger than what the inputs and scatter can explain?
    ratio, scatter = nominal["stiffness"] / mean, (sd or 0) / mean / np.sqrt(len(K))
    u_val = float(np.hypot(nominal["relative_uncertainty"] * ratio, scatter))
    # The same question without the assumed size tolerance: a verdict that needs an assumption must say so
    firm = np.sqrt(sum(v**2 for n, v in nominal["parts"].items() if n != "section_size"))
    u_firm = float(np.hypot(firm * ratio, scatter))
    out = {"applicability": applicability(model, series, calibration, evidence), "prediction": nominal, "model": describe(model),
           "specimens": rows, "models": models, "surrogates": PANEL_SURROGATES if isinstance(model, PressurePanel) else SURROGATES,
           "measured_summary": {"n": len(K), "mean": mean, "sd": sd, "min": float(K.min()), "max": float(K.max())},
           "errors": {"stiffness_error": err, "mae": avg("mae"), "rmse": avg("rmse"), "relative_rmse": avg("relative_rmse"),
                      "shape_error": avg("shape_error"), "energy_error": avg("energy_error"), "displacement_error": avg("displacement_error"),
                      "coverage": float(np.mean([r["covered"] for r in rows])), "validation_uncertainty": u_val, "resolved": bool(abs(err) > 1.645 * u_val),
                      "resolved_without_tolerance": bool(abs(err) > 1.645 * u_firm)},
           "linear_fraction": avg_measured(rows, "linear_fraction"), "peak": avg_measured(rows, "peak"),
           "energy_to_peak": avg_measured(rows, "energy_to_peak"), "metrics": METRICS}
    if solid is not None:
        out["solid_note"] = ("The solid model uses a coarse mesh, which makes it too stiff. On the bundled cubic beam a mesh with five times as many "
                             "unknowns lowered its stiffness by 5%, from 49% to 41% above the measurement.")
    out["statement"] = statement(out, model)
    return out


def avg_measured(rows, k):
    return float(np.mean([r["measured"][k] for r in rows]))


def statement(r, model) -> str:
    """What this comparison shows, and what it does not."""
    e, n, band = r["errors"], r["measured_summary"]["n"], r["prediction"]["relative_uncertainty"] * r["prediction"]["factor"]
    s = [f"The predicted initial stiffness is {abs(100 * e['stiffness_error']):.0f}% {'above' if e['stiffness_error'] > 0 else 'below'} the mean of {n} measured specimen{'s' if n != 1 else ''}.",
         f"The error is {'larger than' if e['resolved'] else 'within'} what the stated input uncertainty and specimen scatter can explain."]
    if not e["resolved"] and e["resolved_without_tolerance"]:
        s.append("That verdict rests on the assumed section size tolerance. Without it, the error is larger than the uncertainty, so the model error is probably real.")
    if not e["resolved"] and band > 0.1:
        s.append(f"That is a weak confirmation, because the interval is wide (plus or minus {100 * band:.0f}%).")
    if len(r["models"]) > 1:
        f, h = r["models"][0], r["models"][1]
        if abs(h["error"]) > abs(f["error"]) + 0.05:
            s.append(f"The more detailed 3D solid model is {100 * h['error']:+.0f}% from the measurements. The frame ignores joint size, which makes it too flexible; "
                     "the printed part is also more flexible than its drawing. These two errors partly cancel, so the small frame error does not show that the frame describes this part correctly.")
    elif isinstance(model, LatticeBeam) and model.slenderness() < 10:
        s.append("Do not read this as proof that the frame is right. It treats joints as points, which makes it too flexible at this slenderness, "
                 "and an error in the printed part can hide that. " + ("Add the 3D solid model to separate the two." if model.topology == "cubic"
                 else "LATTICE has no 3D solid check for this core, so the two cannot be separated here."))
    s.append(f"The specimens left the straight part at {100 * r['linear_fraction']:.0f}% of their peak load on average. Everything beyond that point is outside the model.")
    s.append("This result holds for this specimen type and material only. It does not validate fibre composites, other lattices, or panels under pressure."
             if not isinstance(model, PressurePanel) else "This result holds for this panel, material and support only.")
    return " ".join(s)
