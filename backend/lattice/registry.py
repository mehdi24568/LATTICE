"""What every model declares about itself, and the credibility state that the stored records support.

A state is computed from records, never typed in. No state means "validated": that is a judgement a person makes, with the
evidence in view. Records of trained models are never changed, so training again adds a version.
"""
from __future__ import annotations

from . import ml
from .data import TARGETS, VARIABLES
from .graph import GRAPH_TARGETS

STATES = {
    "Experimental development": "No stored result on data that the model had not seen",
    "Numerically evaluated": "Tested on designs it had not seen, all calculated by a LATTICE solver. No measurement is involved.",
    "Calibration only": "Measurements were used to set the model, and none to test it",
    "Experimentally compared": "Compared with measurements that did not set the model, but that people had already inspected",
    "Cross-validated": "Measurements took turns in fitting and testing, with whole designs left out",
    "Independently evaluated": "Compared with measurements declared, before the comparison, as not seen by anyone who built the model",
    "External validation": "Independently evaluated by another group, on its own specimens",
    "Out of domain": "The question lies outside the range of the data behind the model",
    "Unresolved": "Compared with measurements, and the disagreement has no established cause",
}
# States that LATTICE cannot reach on its own: they need a declaration about people, not about numbers.
DECLARED = ("Independently evaluated", "External validation")

EVIDENCE = {"SYNTHETIC_DEMO": "NUMERICAL", "PUBLIC_EXPERIMENTAL": "EXPERIMENTAL", "USER_EXPERIMENTAL": "EXPERIMENTAL"}

LIMITS = {
    "linear": ["Follows smooth trends only", "Extrapolates without warning"],
    "trees": ["Predicts a constant beyond the outermost training design", "Steps instead of slopes, so it is unsuited to gradients"],
    "kernel": ["Falls back to the training mean far from data"],
    "neural": ["Changes with the random start", "Extrapolates without warning"],
    "physics": ["Assumes many cells and slender struts", "Knows nothing of the edge frame", "No strength"],
    "hybrid": ["Inherits the assumptions of the physical model far from data", "Learns the difference to the frame model, not to reality"],
    "graph": ["Trained on panels up to the sizes in its data", "Learns the frame model, not reality", "Changes with the random start"],
}
SPREAD = {"gp": "variance of the process", "plate_gp": "variance of the process", "pinn_gp": "variance of the process",
          "random_forest": "spread between trees", "extra_trees": "spread between trees", "mlp_ensemble": "spread between networks",
          "graph": "spread between networks"}


def contract(model_id) -> dict:
    """What a kind of model takes, gives and cannot do, the same fields for every kind."""
    if model_id == "graph":
        return {"id": "graph", "name": "Graph network", "family": "graph", "inputs": ["joints and struts of the panel", "section", "material", "missing struts"],
                "outputs": list(GRAPH_TARGETS), "physics": "Plate theory of the intact panel, as a factor and as an input at every joint and strut",
                "learned": True, "uncertainty": SPREAD["graph"], "limits": LIMITS["graph"],
                "constraints": ["Positive outputs, because logarithms are predicted", "Unchanged when the panel is moved, turned, mirrored or renumbered", "Deflection proportional to pressure, compliance to its square"]}
    s = ml.SPECS[model_id]
    physics = {None: "None", "plate": "Plate theory", "pinn": "Physics-informed network trained on the plate equation"}[s.prior]
    if s.prior and s.learned:
        physics += ", multiplied by the learned factor"
    return {"id": s.id, "name": s.name, "family": s.family, "description": s.description, "inputs": list(VARIABLES), "outputs": ml.supported_targets(model_id),
            "physics": physics, "learned": s.learned, "uncertainty": SPREAD.get(model_id, "same relative width everywhere"), "limits": LIMITS[s.family],
            "constraints": ["Positive outputs, because logarithms are predicted"]}


def state(evidence: str, tested: int = 0, roles=()) -> str:
    """The credibility state that records support. `roles`: how measurements were used, any of calibration, compared,
    cross-validated, unresolved."""
    kind = EVIDENCE.get(evidence, evidence)
    if kind not in ("NUMERICAL", "ANALYTICAL", "SYNTHETIC", "EXPERIMENTAL"):
        raise ValueError(f"unknown evidence {evidence!r}")
    if kind != "EXPERIMENTAL":
        return "Numerically evaluated" if tested else "Experimental development"
    for role, name in (("unresolved", "Unresolved"), ("compared", "Experimentally compared"), ("cross-validated", "Cross-validated"),
                       ("calibration", "Calibration only")):
        if role in roles:
            return name
    return "Experimental development"


def baseline(targets: dict, plate: dict | None) -> dict:
    """Error of a model against plate theory on the same unseen designs, output by output."""
    out = {}
    for t, v in targets.items():
        p = (plate or {}).get(t)
        if t != "mass" and p and "test" in v:
            out[t] = {"error": v["test"]["mape"], "plate": p["test"]["mape"], "better": bool(v["test"]["mape"] < p["test"]["mape"])}
    return out


def card(record, dataset, siblings=(), plate=None) -> dict:
    """Everything needed to judge one trained model. `siblings`: records of the same kind on the same data, newest first."""
    s = record["summary"]
    kind = s["model"]
    same = [r["id"] for r in sorted((r for r in siblings if r["summary"]["model"] == kind), key=lambda r: r["created"])]
    cfg = dataset["summary"]["config"]
    n, source = s.get("sizes", {}), dataset["summary"].get("evidence", "SYNTHETIC_DEMO")  # LATTICE solved every dataset; early versions did not say so
    return {"record": record["id"], "version": same.index(record["id"]) + 1 if record["id"] in same else 1, "versions": max(len(same), 1), "created": record["created"],
            "contract": contract(kind), "state": state(source, n.get("test", 0)),
            "data": {"dataset": dataset["id"], "name": dataset["name"], "fingerprint": record["refs"].get("dataset_version") or dataset["summary"].get("version"),
                     "current": record["refs"].get("dataset_version") in (None, dataset["summary"].get("version")),
                     "class": EVIDENCE[source], "sizes": n, "lattice": cfg["topology"], "material": cfg["material"]["name"], "pressure": cfg["pressure"], "bounds": cfg["bounds"]},
            "seed": s.get("seed"), "evaluation": s["targets"], "against_plate_theory": baseline(s["targets"], plate),
            "cost": {"fit_seconds": s.get("fit_seconds"), "latency_ms": s.get("latency_ms"), "size_bytes": s.get("size_bytes")}}


def missing_outputs(model_id):
    return [t for t in TARGETS if t not in contract(model_id)["outputs"]]
