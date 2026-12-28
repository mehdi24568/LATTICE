"""Technical report assembled only from stored records. HTML (self-contained) and Markdown."""
from __future__ import annotations

import html
import time

from . import SOLVER_VERSION, __version__
from .core.geometry import PanelGeometry
from .core.panel import OUTPUTS
from .data import VARIABLES
from .store import NotFound

VALIDITY = [
    ("Physical validity", "Does the frame model represent the structure? Evidence: analytical benchmarks, "
     "convergence to plate theory and a 3D solid model. Joint stress concentration, non-linearity and "
     "manufacturing defects are outside the model."),
    ("Surrogate fidelity", "Does the ML model reproduce the frame model? Evidence: errors on held-out designs. "
     "High fidelity says nothing about physical validity."),
    ("Experimental validation", "Do results agree with physical measurements? None has been performed. "
     "No result in this report is validated by experiment."),
]
COMPARED = ("Experimental validation", "Do results agree with physical measurements? Only for the specimens in the section "
            "\"Comparison with measurements\", under their test conditions. That comparison does not validate any other "
            "structure, material or load in this report.")
SCALE = {"m": (1e3, "mm"), "Pa": (1e-6, "MPa"), "N/m": (1e-3, "kN/m")}


def fmt(name, v):
    u = OUTPUTS[name][0]
    k, u = SCALE.get(u, (1, u))
    return f"{v * k:.4g}" + ("" if u == "-" else f" {u}")


def pct(v):
    return "n/a" if v is None else f"{100 * v:.2f}%"


def collect(svc, ids: dict) -> dict:
    """ids: any of project, simulation, dataset, pinn, optimization, robustness, verification, validation."""
    out = {}
    for kind, rid in ids.items():
        if rid:
            try:
                out[kind] = svc.store.get(rid, kind, body=True)
            except NotFound:
                raise ValueError(f"{kind} {rid} does not exist") from None
    if "dataset" in out:
        out["models"] = svc.models_for(ids["dataset"])
        out["selection"] = svc.selection(ids["dataset"])
        out["cards"] = svc.cards(ids["dataset"])["cards"]
    out["decisions"] = [d for k in ("plan", "optimization") if k in out for d in svc.decisions(ids[k])]
    return out


def sections(rec, analyst=None):
    """[(title, tag, blocks)]; a block is ('p', text), ('table', header, rows) or ('svg', markup)."""
    S = []
    if "project" in rec:
        p = rec["project"]
        S.append(("Project", "User input", [("p", f"{p['name']} ({p['id']}). {p['summary']['description']}")]))
    if rec.get("chosen"):  # what the reader came for goes first
        S.append(chosen_section(rec["optimization"]["body"], rec["chosen"]))
        if "robustness" in rec:
            S.append(robustness_section(rec["robustness"]))
    if "simulation" in rec:
        s = rec["simulation"]
        b, c = s["body"], s["body"]["config"]
        g, m = c["geometry"], c["material"]
        S.append(("Starting design" if rec.get("chosen") else "Design", "User input", [("table", ["Item", "Value"], [
            ["Topology", g["topology"]], ["Length x width", f"{g['length']*1e3:.0f} x {g['width']*1e3:.0f} mm"],
            ["Cells", f"{g['nx']} x {g['ny']}"],
            ["Strut width x depth", f"{g['strut_width']*1e3:.2f} x {g['depth']*1e3:.2f} mm"],
            ["Material", f"{m['name']} [{m['provenance']}]"], ["Material source", m["source"]],
            ["Material assumptions", "; ".join(m["assumptions"]) or "none"],
            ["Load", f"{c['load']['pressure']:.0f} Pa uniform pressure"],
            ["Support", c["load"]["support"].replace("_", " ")]])]))
        d = b["diagnostics"]
        S.append(("Reference calculation", "Calculated", [
            ("p", f"Record {s['id']}, solver {d['solver']}, {d['dofs']} degrees of freedom. Relative residual "
                  f"{d['relative_residual']:.1e}; reactions balance the load to {d['equilibrium_error']:.1e}."),
            ("table", ["Quantity", "Value", "Calculation path"],
             [[OUTPUTS[k][1], fmt(k, v), OUTPUTS[k][2]] for k, v in b["outputs"].items()]),
            *[("p", "Warning: " + w) for w in b["warnings"]]]))
    if "verification" in rec:
        v = rec["verification"]
        S.append(("Numerical verification", "Calculated", [
            ("p", f"{v['summary']['passed']} of {v['summary']['total']} benchmarks within tolerance ({v['id']})."),
            ("table", ["Case", "Computed / reference", "Error", "Tolerance", "Reference"],
             [[c["name"], f"{c['value']:.5g} / {c['reference']:.5g}", f"{100*c['relative_error']:.3f}%",
               f"{100*c['tolerance']:.2g}%", c["source"]] for c in v["body"]["cases"]])]))
    if "dataset" in rec:
        d = rec["dataset"]
        c, n = d["summary"]["config"], d["summary"]["splits"]
        S.append(("Dataset", "Calculated", [("p",
            f"{d['name']} ({d['id']}, version {d['summary']['version']}): {c['topology']}, "
            f"{c['material']['name']}, {c['pressure']:.0f} Pa, {c['method'].upper()} sampling, seed {c['seed']}. "
            f"Splits by whole cell-count groups: " + ", ".join(f"{k} {v}" for k, v in n.items()) + ".")]))
    if rec.get("models"):
        ts = list(OUTPUTS)
        for split, label in (("test", "Held-out test error (mean relative)"),
                             ("ood", "Out-of-distribution error (mean relative)")):
            rows = [[r["name"], *[pct(r["summary"]["targets"][t][split]["mape"])
                                  if split in r["summary"]["targets"].get(t, {}) else "n/a" for t in ts]]
                    for r in rec["models"]]
            S.append((label, "ML prediction", [("table", ["Model", *ts], rows)]))
        S.append(("Interval coverage", "Estimated uncertainty", [
            ("p", "Share of designs inside the nominal 90% split-conformal interval. The guarantee applies to "
                  "designs exchangeable with the calibration set, so OOD coverage is measured, not promised."),
            ("table", ["Output", "Model chosen on validation error", "Test coverage", "OOD coverage"],
             [[t, s["name"], *[pct(next(r for r in rec["models"] if r["id"] == s["record"])["summary"]["targets"][t]
                                   ["cov90"].get(k)) for k in ("test", "ood")]] for t, s in rec["selection"].items()])]))
        S.append(("Credibility of the models", "Record keeping", [
            ("p", "States follow from stored records. \"Numerically evaluated\" means tested on unseen designs that a LATTICE solver calculated. No measurement is involved."),
            ("table", ["Model", "Version", "State", "Outputs better than plate theory", "Physics inside"],
             [[c["contract"]["name"], f"{c['version']} of {c['versions']}", c["state"],
               f"{sum(v['better'] for v in c['against_plate_theory'].values())} of {len(c['against_plate_theory'])}" if c["contract"]["learned"] else "is the baseline",
               c["contract"]["physics"]] for c in rec["cards"]])]))
    if "pinn" in rec:
        p, a = rec["pinn"], rec["pinn"]["summary"]["accuracy"]
        S.append(("Physics-informed network", "ML prediction", [("p",
            f"{p['name']} ({p['id']}): {p['summary']['parameters']} parameters, {p['summary']['labels_used']} "
            f"simulation labels, {p['summary']['duration_s']:.0f} s on {p['summary']['device']}. Relative L2 error "
            f"against Navier's exact series: median {pct(a['median_rel_l2'])}, worst {pct(a['max_rel_l2'])}. "
            f"The one-term approximation gives {pct(a['one_term_median_rel_l2'])} and "
            f"{pct(a['one_term_max_rel_l2'])}. The PINN solves the homogenized plate, so its error against the "
            f"frame model also contains the plate approximation.")]))
    if "optimization" in rec:
        o = rec["optimization"]
        b = o["body"]
        pf = [c for c in b["candidates"] if c["pareto"]]
        ob = b["config"]["objectives"]
        S.append(("Optimization", "Calculated", [
            ("p", f"{o['id']}: NSGA-II, population {b['config']['population']}, {b['config']['generations']} "
                  f"generations, seed {b['config']['seed']}, evaluator {b['config']['evaluator']}. Every candidate "
                  f"below was re-solved with the frame model; {b['rejected_by_frame']} failed a constraint there "
                  f"and are excluded. {b['statement']}"),
            ("table", ["Constraint", "Sense", "Limit", "Source"],
             [[c["definition"], c["sense"], fmt(c["output"], c["limit"]), c["source"]] for c in b["constraints"]]),
            ("svg", pareto_svg(b, ob)),
            ("table", ["Candidate", "Cells", "Strut width x depth (mm)", *[OUTPUTS[k][1] for k in OUTPUTS if k != "compliance"]],
             [[c["id"], f"{c['design']['nx']} x {c['design']['ny']}",
               f"{c['design']['strut_width']*1e3:.2f} x {c['design']['depth']*1e3:.2f}",
               *[fmt(k, c["outputs"][k]) for k in OUTPUTS if k != "compliance"]] for c in pf])]))
    if "robustness" in rec and not rec.get("chosen"):
        S.append(robustness_section(rec["robustness"]))
    if "validation" in rec:
        S += validation_sections(rec["validation"])
    if "plan" in rec:
        S.append(plan_section(rec["plan"]))
    if rec.get("decisions"):
        S.append(("Decisions", "User input", [
            ("p", "What a person decided. A decision is not a certification."),
            ("table", ["Decision", "About", "Note", "Date"],
             [[d["name"], d["summary"]["subject"], d["summary"]["note"] or "none", time.strftime("%Y-%m-%d %H:%M", time.localtime(d["created"]))] for d in rec["decisions"]])]))
    S.append(provenance_section(rec))
    kinds = [*VALIDITY[:2], COMPARED if "validation" in rec else VALIDITY[2]]
    S.append(("Three kinds of validity", "Assumptions", [("table", ["Question", "Status"], [list(v) for v in kinds])]))
    if analyst:
        S.append(("Analyst commentary", "AI interpretation", [
            ("p", f"Written by {analyst['source']}. {analyst['summary']}"),
            *[("p", "- " + f["claim"] + " [" + ", ".join(f["evidence"]) + "]") for f in analyst["findings"]]]))
    return S


def plan_section(rec):
    """What was proposed next, why, and on which assumptions."""
    b = rec["body"]
    return ("Proposed next " + ("tests" if b["type"] == "test" else "simulations"), "Estimated uncertainty", [
        ("p", f"{b['statement']} ({rec['id']})"),
        ("table", ["Order", "Proposal", "Why"], [
            [str(i + 1), q["name"] if b["type"] == "test" else f"{q['design']['nx']} x {q['design']['ny']} cells, struts "
             f"{q['design']['strut_width'] * 1e3:.2f} x {q['design']['depth'] * 1e3:.2f} mm, panel {q['design']['length'] * 1e3:.0f} x {q['design']['width'] * 1e3:.0f} mm",
             " ".join(filter(None, [q["why"], q.get("caution")]))] for i, q in enumerate(b["items"])]),
        *[("p", "Assumption: " + a) for a in b["assumptions"]]])


def robustness_section(rec):
    r, a = rec["body"], rec["body"]["assumptions"]
    return ("Robustness", "Estimated uncertainty", [("p",
        f"{rec['summary']['candidate']}: {pct(r['feasible_fraction'])} of {r['samples']} frame "
        f"solutions stayed feasible (95% interval {pct(r['feasible_ci95'][0])} to {pct(r['feasible_ci95'][1])}). "
        f"Assumed scatter: stiffness {pct(a['stiffness_cv'])}, load {pct(a['load_cv'])}, section "
        f"{a['tolerance_m']*1e3:.2f} mm ({a['note']}).")])


WHERE = {"inside": "Inside the domain", "near": "Near the boundary of the domain", "outside": "Outside the domain"}
CATEGORY = {"PUBLIC_EXPERIMENTAL": "Published measurements", "USER_EXPERIMENTAL": "Measurements supplied by the user"}


def validation_sections(rec):
    """Measured, calibrated, predicted and assumed values in separate tables."""
    b = rec["body"]
    src, cal, app, series = b["source"], b["calibration"], b["applicability"], b["series"]
    bend = series["y"] == "force"
    k_unit = lambda v: f"{v / 1e3:.4g} N/mm" if bend else f"{v / 1e6:.4g} kPa/mm"
    y_unit = lambda v: f"{v:.4g} N" if bend else f"{v / 1e3:.4g} kPa"
    signed = lambda v: "n/a" if v is None else f"{100 * v:+.1f}%"
    S = [("Measured specimens", CATEGORY[src["evidence"]], [
        ("p", f"{src['title']}. {src['authors'] or 'Author not recorded'}. {src['source_url'] or 'No public source'}. "
              f"Licence: {src['licence'] or 'not recorded'}. Content version {src['content']}."),
        ("table", ["Item", "As recorded"], [
            ["Series", series["name"]], ["Material", series["material"] or "not recorded"],
            ["Manufacturing", series["manufacturing"] or "not recorded"], ["Loading", series["loading"] or "not recorded"],
            ["Measurement", src["measurement_method"] or "not recorded"], ["Notes", series["notes"] or "none"]]),
        *[("p", "Known issue: " + i) for i in src["known_issues"] or []]])]
    S.append(("Model applicability", "Assumptions", [
        ("p", f"{WHERE[app['status']]}. The least favourable line decides."),
        ("table", ["Check", "Status", "This case", "Rule"],
         [[c["check"], WHERE[c["status"]], c["value"], c["rule"]] for c in app["checks"]])]))
    if b["prediction"] is None:
        S.append(("Comparison with measurements", "Measured", [
            ("p", b["statement"]), ("table", ["Specimen", "Measured stiffness", "Measured peak"],
                                    [[r["specimen"], k_unit(r["stiffness"]), y_unit(r["peak"])] for r in b["measured"]])]))
        return S
    p, e, ms = b["prediction"], b["errors"], b["measured_summary"]
    if cal.get("specimens"):
        S.append(("Material calibration", "Measured, then fitted", [
            ("p", f"Young's modulus {cal['modulus'] / 1e9:.3f} GPa from {cal['n']} specimens that are not tested below "
                  f"(standard deviation {cal['sd'] / 1e9:.3f} GPa)."),
            ("table", ["Group", "Mean modulus"], [[g, f"{v / 1e9:.3f} GPa"] for g, v in cal["groups"].items()])]))
    else:
        S.append(("Material input", "User input", [
            ("p", f"Young's modulus {cal['modulus'] / 1e9:.4g} GPa, relative standard uncertainty "
                  f"{pct(cal['relative_uncertainty'])}. Source: {cal['source']}.")]))
    S.append(("Comparison with measurements", "Measured and calculated", [
        ("p", b["statement"]), ("svg", comparison_svg(b)),
        ("table", ["Specimen", "Measured stiffness", "Predicted stiffness", "Error", "Inside 90% interval", "Load RMSE", "Shape error", "Measured peak"],
         [[r["specimen"], k_unit(r["measured"]["stiffness"]), k_unit(r["predicted"]), signed(r["stiffness_error"]), "yes" if r["covered"] else "no",
           pct(r["relative_rmse"]), pct(r["shape_error"]), y_unit(r["measured"]["peak"])] for r in b["specimens"]]),
        ("table", ["Model", "Predicted stiffness", "Error against the measured mean"],
         [[m["name"], k_unit(m["stiffness"]), signed(m["error"])] for m in b["models"]]),
        *([("p", b["solid_note"])] if b.get("solid_note") else []), ("p", b["surrogates"])]))
    c = b["config"]
    basis = {"modulus": "scatter between calibration specimens" if cal.get("specimens") else "entered by the user",
             "poisson_ratio": f"assumed range {c['nu'] - c['nu_half']:.2f} to {c['nu'] + c['nu_half']:.2f}",
             "section_size": f"assumed tolerance of {1e3 * c['strut_tolerance']:.3g} mm, not measured"}
    S.append(("Uncertainty of the prediction", "Estimated uncertainty", [
        ("p", f"Predicted {k_unit(p['stiffness'])}, 90% interval {k_unit(p['lo'])} to {k_unit(p['hi'])}. {pct(e['coverage'])} of the measured "
              f"specimens lie inside. The interval covers the inputs listed here, not errors of the model itself. Measured mean "
              f"{k_unit(ms['mean'])}" + (f", specimen standard deviation {k_unit(ms['sd'])}." if ms["sd"] is not None else ".")),
        ("table", ["Input", "Relative standard uncertainty", "Basis"],
         [[n.replace("_", " "), pct(v), basis[n]] for n, v in p["parts"].items()])]))
    S.append(("How the errors are defined", "Record keeping", [
        ("table", ["Metric", "Meaning"], [[k.replace("_", " "), v] for k, v in b["metrics"].items()])]))
    return S


def comparison_svg(b, W=720, H=330):
    """Measured curves with the predicted line and its interval, both starting at the compensated origin."""
    bend = b["series"]["y"] == "force"
    ky = 1.0 if bend else 1e-3
    toe = {r["specimen"]: r["measured"]["toe"] for r in b["specimens"]}
    end = max(r["measured"]["linear_limit"] for r in b["specimens"])
    xmax = 1.6 * end
    curves = {i: [((x - toe[i]) * 1e3, y * ky) for x, y in zip(c["x"], c["y"]) if 0 <= x - toe[i] <= xmax]
              for i, c in b["curves"].items()}
    p = b["prediction"]
    top = 1.05 * max([p["hi"] * end * ky, *[y for c in curves.values() for _, y in c]])
    X = lambda v: 60 + v / (xmax * 1e3) * (W - 80)
    Y = lambda v: H - 46 - v / top * (H - 84)
    line = lambda k: f"L{X(end * 1e3):.1f} {Y(k * end * ky):.1f}"
    o = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Measured and predicted curves">',
         f'<path d="M{X(0):.1f} {Y(0):.1f}{line(p["lo"])}{line(p["hi"])}z" fill="#0090a0" fill-opacity=".16"/>']
    o += ['<path d="M' + "L".join(f"{X(x):.1f} {Y(y):.1f}" for x, y in c)
          + '" fill="none" stroke="#b07a1e" stroke-width="1.2" stroke-opacity=".7"/>' for c in curves.values() if c]
    o.append(f'<path d="M{X(0):.1f} {Y(0):.1f}{line(p["stiffness"])}" fill="none" stroke="#0090a0" stroke-width="2.4"/>')
    o.append(f'<path d="M60 30V{H-46}H{W-20}" fill="none" stroke="#8a938f"/>')
    for i in range(1, 6):
        a, c = xmax * 1e3 * i / 5, top * i / 5
        o.append(f'<text x="{X(a):.0f}" y="{H-30}" text-anchor="middle">{a:.3g}</text>'
                 f'<text x="54" y="{Y(c)+4:.0f}" text-anchor="end">{c:.3g}</text>')
    o.append(f'<path d="M120 12h22" stroke="#b07a1e" stroke-width="2"/><text x="148" y="16">Measured, {len(curves)} specimens</text>'
             f'<path d="M320 12h22" stroke="#0090a0" stroke-width="2.4"/><text x="348" y="16">Predicted with 90% interval, straight part only</text>'
             f'<text x="{W/2:.0f}" y="{H-8}" text-anchor="middle">Displacement after toe compensation (mm)</text>'
             f'<text x="4" y="16">{"Load (N)" if bend else "Pressure (kPa)"}</text></svg>')
    return "".join(o)


def chosen_section(b, chosen):
    """The selected design against every limit, next to the designs it was compared with."""
    c, g = chosen[0], PanelGeometry(b["topology"], **{k: chosen[0]["design"][k] for k in VARIABLES})
    use = lambda k, x: x["outputs"][k["output"]] / k["limit"] if k["sense"] == "max" else k["limit"] / x["outputs"][k["output"]]
    d = c["design"]
    return ("Selected design", "Calculated", [
        ("p", f"Candidate {c['id']}: {b['topology']}, {d['nx']} x {d['ny']} cells, struts {d['strut_width']*1e3:.2f} mm wide and "
              f"{d['depth']*1e3:.2f} mm deep, {b['material']['name']}, {fmt('mass', c['outputs']['mass'])}. "
              + ("It meets every limit in the frame model." if c["feasible"] else "It breaks a limit in the frame model.")),
        ("svg", plan_svg(g)),
        ("table", ["Quantity", "Limit", *[x["id"] for x in chosen]],
         [["Mass", "minimized" if "mass" in b["config"]["objectives"] else "none", *[fmt("mass", x["outputs"]["mass"]) for x in chosen]],
          *[[OUTPUTS[k["output"]][1], ("at most " if k["sense"] == "max" else "at least ") + fmt(k["output"], k["limit"]),
             *[f"{fmt(k['output'], x['outputs'][k['output']])} ({100 * use(k, x):.0f}% of limit used)" for x in chosen]]
            for k in b["constraints"]]])])


def plan_svg(g, W=640):
    """Plan view of the strut layout, drawn to scale, with the simply supported edges marked."""
    m, s = 46, (W - 92) / g.length
    H = g.width * s + 2 * m
    X, Y = (lambda x: m + x * s), (lambda y: H - m - y * s)
    lines = "".join(f'<path d="M{X(a[0]):.1f} {Y(a[1]):.1f}L{X(b[0]):.1f} {Y(b[1]):.1f}"/>' for a, b, _ in g.segments_m())
    n, t = 14, 7  # support triangles just outside each edge
    tri = lambda x, y, dx, dy: (f'<path d="M{x:.1f} {y:.1f}l{dx*t*1.6 - dy*t:.1f} {dy*t*1.6 - dx*t:.1f}'
                                f'L{x + dx*t*1.6 + dy*t:.1f} {y + dy*t*1.6 + dx*t:.1f}z"/>')
    e = g.strut_width * s / 2
    marks = "".join(tri(X(g.length * (i + .5) / n), Y(0) + e, 0, 1) + tri(X(g.length * (i + .5) / n), Y(g.width) - e, 0, -1)
                    + tri(X(0) - e, Y(g.width * (i + .5) / n), -1, 0) + tri(X(g.length) + e, Y(g.width * (i + .5) / n), 1, 0)
                    for i in range(n))
    return (f'<svg viewBox="0 0 {W} {H:.0f}" role="img" aria-label="Plan view of the selected lattice" style="max-width:560px">'
            f'<g stroke="#14525c" stroke-width="{max(1.2, g.strut_width * s):.2f}" fill="none">{lines}</g><g fill="#b07a1e">{marks}</g>'
            f'<text x="{W/2:.0f}" y="{H-8:.0f}" text-anchor="middle">{g.length*1e3:.0f} mm, supported on all four edges</text>'
            f'<text x="14" y="{H/2:.0f}" text-anchor="middle" transform="rotate(-90 14 {H/2:.0f})">{g.width*1e3:.0f} mm</text></svg>')


def provenance_section(rec):
    rows = []
    for r in [v for k, v in rec.items() if isinstance(v, dict) and "kind" in v] + list(rec.get("models") or []):
        p = r["summary"].get("precomputed")
        rows.append([r["kind"], r["id"], time.strftime("%Y-%m-%d %H:%M", time.localtime(r["created"])),
                     f"Precomputed and shipped with the demo ({p['computer']}, LATTICE {p['version']})" if p else "Calculated on this computer"])
    return ("Provenance", "Record keeping", [
        ("p", f"Written by LATTICE {__version__}, solver {SOLVER_VERSION}. Each result keeps its full configuration under its identifier."),
        ("table", ["Kind", "Identifier", "Calculated", "Origin"], rows)])


def pareto_svg(b, ob, W=640, H=320):
    from .optimize import OBJECTIVES  # noqa: F401  (documents which outputs can appear)
    k = [SCALE.get(OUTPUTS[o][0], (1, OUTPUTS[o][0])) for o in ob]
    val = lambda x: [x["outputs"][o] * s[0] for o, s in zip(ob, k)]
    sets = [([val(c) for c in b["baseline_front"]], "#b07a1e", "Baseline sampling"),
            ([val(c) for c in b["candidates"] if c["pareto"]], "#12858a", "Pareto candidates")]
    pts = [p for s, *_ in sets for p in s]
    if not pts:
        return ""
    lo = [min(p[i] for p in pts) for i in (0, 1)]
    hi = [max(p[i] for p in pts) for i in (0, 1)]
    sp = [(h - l) or 1 for l, h in zip(lo, hi)]
    X = lambda v: 64 + (v - lo[0]) / sp[0] * (W - 90)
    Y = lambda v: H - 48 - (v - lo[1]) / sp[1] * (H - 90)
    o = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Pareto front">',
         f'<path d="M64 24V{H-48}H{W-20}" fill="none" stroke="#8a938f"/>']
    for i in range(5):
        a, c = lo[0] + sp[0]*i/4, lo[1] + sp[1]*i/4
        o.append(f'<text x="{X(a):.0f}" y="{H-32}" text-anchor="middle">{a:.3g}</text>'
                 f'<text x="58" y="{Y(c)+4:.0f}" text-anchor="end">{c:.3g}</text>')
    for s, col, _ in sets:
        o += [f'<circle cx="{X(p[0]):.1f}" cy="{Y(p[1]):.1f}" r="4.5" fill="{col}" stroke="#fff"/>' for p in s]
    for i, (_, col, name) in enumerate(sets):
        o.append(f'<circle cx="{W-190}" cy="{22+18*i}" r="4.5" fill="{col}"/><text x="{W-180}" y="{26+18*i}">{name}</text>')
    o.append(f'<text x="{W/2:.0f}" y="{H-10}" text-anchor="middle">{ob[0]} ({k[0][1]})</text>'
             f'<text x="64" y="14">{ob[1]} ({k[1][1]})</text></svg>')
    return "".join(o)


CSS = """body{font:15px/1.55 'Segoe UI',system-ui,sans-serif;color:#23302f;background:#fbf9f4;max-width:980px;margin:40px auto;padding:0 24px}
h1{font-weight:600;color:#0e3b43;margin-bottom:4px}h2{font-size:19px;color:#0e3b43;margin:34px 0 8px;border-bottom:1px solid #d9d3c4;padding-bottom:6px}
.tag{float:right;font-size:12px;font-weight:500;color:#6d5418;background:#f3ead3;border-radius:4px;padding:2px 8px}
table{border-collapse:collapse;width:100%;font-size:13px;margin:10px 0}th,td{text-align:left;padding:5px 8px;border-bottom:1px solid #e6e1d4;vertical-align:top}
th{color:#4d5c5a;font-weight:600}svg{width:100%;font-size:12px;fill:#4d5c5a}@media print{body{margin:0;background:#fff}h2{break-after:avoid}tr{break-inside:avoid}}"""


def to_html(title, secs, refs):
    e = lambda v: html.escape(str(v))
    out = [f"<!doctype html><html lang='en'><meta charset='utf-8'><title>{e(title)}</title><style>{CSS}</style>",
           f"<h1>{e(title)}</h1><p>LATTICE, {time.strftime('%Y-%m-%d %H:%M')}. Records: {e(refs)}</p>",
           "<p>Research and design-exploration output. Not an engineering certification.</p>"]
    for t, tag, blocks in secs:
        out.append(f"<h2>{e(t)}<span class='tag'>{e(tag)}</span></h2>")
        for b in blocks:
            if b[0] == "p":
                out.append(f"<p>{e(b[1])}</p>")
            elif b[0] == "svg":
                out.append(b[1])
            else:
                out.append("<table><tr>" + "".join(f"<th>{e(h)}</th>" for h in b[1]) + "</tr>" + "".join(
                    "<tr>" + "".join(f"<td>{e(c)}</td>" for c in r) + "</tr>" for r in b[2]) + "</table>")
    return "\n".join(out) + "</html>"


def to_markdown(title, secs, refs):
    c = lambda v: str(v).replace("|", "\\|").replace("\n", " ")
    out = [f"# {title}", f"Records: {refs}", "Research and design-exploration output. Not an engineering certification."]
    for t, tag, blocks in secs:
        out.append(f"## {t}\n\n*{tag}*")
        for b in blocks:
            if b[0] == "p":
                out.append(b[1])
            elif b[0] == "table":
                out.append("\n".join(["| " + " | ".join(map(c, r)) + " |" for r in
                                      [b[1], ["---"] * len(b[1]), *b[2]]]))
    return "\n\n".join(out) + "\n"


def build(svc, title, ids, project=None, analyst=None, candidates=()):
    """`candidates`: optimization candidates to describe; the first is the selected design."""
    rec = collect(svc, ids)
    if candidates:
        if "optimization" not in rec:
            raise ValueError("selected candidates need their optimization record")
        rec["chosen"] = [svc.candidate(ids["optimization"], c)[1] for c in candidates]
    if not rec:
        raise ValueError("choose at least one record to report on")
    secs = sections(rec, analyst)
    refs = ", ".join(f"{k} {v}" for k, v in ids.items() if v)
    rid = svc.store.new_id("report")
    f = svc.store.folder(rid)
    (f / "report.html").write_text(to_html(title, secs, refs), "utf-8")
    (f / "report.md").write_text(to_markdown(title, secs, refs), "utf-8")
    svc.store.put("report", title, {"sections": [s[0] for s in secs], "ai": bool(analyst), "candidates": list(candidates)}, project, ids, rid=rid)
    return svc.store.get(rid)
