"""Local analyst: rule-based findings always; optional wording by an Ollama model, checked for grounding.

The model receives a flat table of facts and must cite fact keys. A claim is dropped when it cites
an unknown key, quotes no value, or contains a number that is not in the facts it cites. This checks
numbers, not reasoning: the interface shows the cited values beside each claim for the reader to judge.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request

from .core.panel import OUTPUTS
from .report import collect, fmt, pct

DEFAULT_URL = "http://localhost:11434"
SCHEMA = {"type": "object", "required": ["findings"], "properties": {
    "findings": {"type": "array", "maxItems": 6, "items": {
        "type": "object", "required": ["claim", "evidence"], "properties": {
            "claim": {"type": "string"}, "evidence": {"type": "array", "items": {"type": "string"}}}}}}}
SYSTEM = ("You explain structural-engineering results to an engineer. Use only the facts given as JSON. Each claim "
          "must cite the exact keys of the facts it uses, quote at least one of their values, and contain no other "
          "numbers. "
          "Do not compute new numbers. Do not certify safety. Write short, plain sentences.")


def _check_url(url):
    u = urllib.parse.urlparse(url)
    if u.scheme != "http" or u.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("the analyst only talks to a model server on this computer (http://localhost)")
    return url.rstrip("/")


def status(url=DEFAULT_URL):
    try:
        with urllib.request.urlopen(_check_url(url) + "/api/tags", timeout=2) as r:
            return {"available": True, "url": url, "models": [m["name"] for m in json.load(r).get("models", [])]}
    except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
        return {"available": False, "url": url, "models": [], "error": str(e)}


def facts(svc, ids):
    """(flat facts, rule-based findings)"""
    rec, F, R = collect(svc, ids), {}, []

    def say(text, *keys):
        R.append({"claim": text, "evidence": list(keys)})

    if "simulation" in rec:
        b = rec["simulation"]["body"]
        for k, v in b["outputs"].items():
            F[f"sim.{k}"] = fmt(k, v)
        F["sim.strength_criterion"] = b["strength_criterion"]
        F["sim.equilibrium_error"] = f"{b['diagnostics']['equilibrium_error']:.1e}"
        s = b["outputs"]["strength_index"]
        F["sim.load_factor_to_strength_limit"] = f"{1/s:.3g}"
        say(f"Strength demand is {fmt('strength_index', s)} of capacity by the {b['strength_criterion']} criterion, a "
            f"load factor of {1/s:.3g}. Joint stress concentrations are not included.",
            "sim.strength_index", "sim.strength_criterion", "sim.load_factor_to_strength_limit")
        if "plate" in b:
            r = b["outputs"]["deflection"] / b["plate"]["deflection"]
            F["sim.deflection_ratio_frame_to_plate"] = f"{r:.3f}"
            say(f"The frame deflects {r:.3f} times the homogenized-plate prediction. The difference comes from finite "
                "cell count, the edge frame and shear.", "sim.deflection_ratio_frame_to_plate")
        for i, w in enumerate(b["warnings"]):
            F[f"sim.warning{i+1}"] = w
            say("Warning: " + w + ".", f"sim.warning{i+1}")
    if "dataset" in rec:
        d, q = rec["dataset"]["summary"], rec["dataset"]["body"]["inspection"]
        F["data.solved"], F["data.failed"], F["data.rejected"] = str(q["ok"]), str(q["failed"]), str(q["rejected"])
        F["data.shared_groups_between_splits"] = str(sum(q["group_leakage"].values()))
        F["data.version"] = d["version"]
        say(f"{q['ok']} designs solved, {q['failed']} failed and {q['rejected']} were rejected as infeasible geometry. "
            f"{sum(q['group_leakage'].values())} cell-count groups are shared between splits.",
            "data.solved", "data.failed", "data.rejected", "data.shared_groups_between_splits")
    for r in rec.get("models", []):
        for t, v in r["summary"]["targets"].items():
            if t == "deflection":
                for s in ("test", "ood"):
                    if s in v:
                        F[f"model.{r['summary']['model']}.{t}.{s}_error"] = pct(v[s]["mape"])
    if rec.get("selection"):
        for t, s in rec["selection"].items():
            F[f"selected.{t}"] = s["name"]
            m = next(r for r in rec["models"] if r["id"] == s["record"])["summary"]["targets"][t]
            F[f"selected.{t}.test_error"] = pct(m["test"]["mape"])
            if "ood" in m:
                F[f"selected.{t}.ood_error"] = pct(m["ood"]["mape"])
                F[f"selected.{t}.ood_coverage_of_90pct_interval"] = pct(m["cov90"].get("ood"))
        worst = max((t for t in rec["selection"] if f"selected.{t}.ood_error" in F),
                    key=lambda t: float(F[f"selected.{t}.ood_error"][:-1]), default=None)
        if worst:
            say(f"Extrapolation is least reliable for {OUTPUTS[worst][1].lower()}: error rises from "
                f"{F[f'selected.{worst}.test_error']} on the test set to {F[f'selected.{worst}.ood_error']} outside the "
                "training range.", f"selected.{worst}.test_error", f"selected.{worst}.ood_error")
    if "pinn" in rec:
        a = rec["pinn"]["summary"]["accuracy"]
        F["pinn.median_error_vs_exact"], F["pinn.worst_error_vs_exact"] = pct(a["median_rel_l2"]), pct(a["max_rel_l2"])
        F["pinn.simulation_labels"] = str(rec["pinn"]["summary"]["labels_used"])
        say(f"The PINN solves the plate equations to {pct(a['median_rel_l2'])} median error with "
            f"{F['pinn.simulation_labels']} simulation labels. Against the frame model it inherits the plate "
            "approximation.", "pinn.median_error_vs_exact", "pinn.simulation_labels")
    if "optimization" in rec:
        b = rec["optimization"]["body"]
        pf = [c for c in b["candidates"] if c["pareto"]]
        F["opt.pareto_candidates"], F["opt.rejected_by_frame"] = str(len(pf)), str(b["rejected_by_frame"])
        if pf:
            o1, o2 = b["config"]["objectives"]
            for n, c in (("first", pf[0]), ("last", pf[-1])):
                F[f"opt.{n}_candidate"] = c["id"]
                F[f"opt.{n}_candidate.{o1}"], F[f"opt.{n}_candidate.{o2}"] = fmt(o1, c["outputs"][o1]), fmt(o2, c["outputs"][o2])
            g = lambda n, o: F[f"opt.{n}_candidate.{o}"]
            say(f"The front runs from {o1} {g('first', o1)} with {o2} {g('first', o2)} to {o1} {g('last', o1)} with "
                f"{o2} {g('last', o2)}. These are the best designs found, not proven global optima.",
                *[f"opt.{n}_candidate.{o}" for n in ("first", "last") for o in (o1, o2)])
        say(f"The frame model rejected {b['rejected_by_frame']} candidates that the search considered feasible.",
            "opt.rejected_by_frame")
    if not F:
        raise ValueError("choose at least one record for the analyst to explain")
    return F, R


_NUM = re.compile(r"(?<![A-Za-z_])\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?")


def _numbers(text):
    return {float(n.replace(",", ".")) for n in _NUM.findall(text)}


def grounded(claim, evidence, F):
    """None if the claim is supported by the facts it cites, else the reason it is not."""
    if not evidence:
        return "no evidence cited"
    unknown = [k for k in evidence if k not in F]
    if unknown:
        return f"cites unknown facts: {', '.join(unknown[:3])}"
    allowed = set().union(*(_numbers(f"{k.replace('.', ' ')} {F[k]}") for k in evidence))
    if not _numbers(claim):
        return "quotes no value, so it cannot be checked"
    bad = [n for n in _numbers(claim) if not any(abs(n - a) <= 0.0051 * max(abs(a), 1e-12) for a in allowed)]
    return f"numbers not in cited facts: {', '.join(f'{b:g}' for b in bad)}" if bad else None


def explain(svc, ids, question="", model=None, url=DEFAULT_URL, timeout=240):
    F, rules = facts(svc, ids)
    base = {"source": "LATTICE rules (no language model)", "summary": "Findings derived directly from stored results.",
            "findings": rules, "rejected": [], "facts": F}
    if not model:
        return base
    prompt = json.dumps({"facts": F, "question": question[:1000] or "Explain what matters in these results."})
    body = json.dumps({"model": model, "stream": False, "think": False, "format": SCHEMA, "options": {
        "temperature": 0, "seed": 0, "num_ctx": 8192, "num_predict": 700},
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request(_check_url(url) + "/api/chat", body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = json.loads(json.load(r)["message"]["content"])
        key = lambda k: k if k in F else str(k).split(":")[0].strip()  # tolerate "key: value"
        items = [(str(f["claim"]), [key(k) for k in f["evidence"]]) for f in raw["findings"]]
    except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as e:
        return {**base, "error": f"The local model did not return a usable answer ({type(e).__name__}: {e})."}
    good, bad = [], []
    for claim, ev in items:
        why = grounded(claim, ev, F)
        (bad if why else good).append({"claim": claim, "evidence": ev, **({"reason": why} if why else {})})
    note = (f"{len(good)} claims passed the number check and {len(bad)} were withheld. The check covers cited "
            "values, not the reasoning around them.")
    return {"source": f"{model} (local)", "summary": note, "findings": good, "rejected": bad, "facts": F,
            "rules": rules}
