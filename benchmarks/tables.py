"""Writes the tables in this folder from the stored composite panel study.

    $env:PYTHONPATH = "backend"; python benchmarks\\tables.py
"""
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent / "examples" / "composite-panel"


def number(v):
    return f"{v:.6g}" if isinstance(v, float) else v


def tables():
    """{file name: rows}, the first row being the header."""
    study = json.loads((STUDY / "study.json").read_text("utf-8"))
    ids, rec = study["ids"], {r["id"]: r for r in study["records"]}
    body = lambda rid: json.loads((STUDY / "records" / f"{rid}.json").read_text("utf-8"))
    out = {"solver_verification.csv": [["group", "case", "computed", "reference", "relative_error", "tolerance", "passed"]] + [
        [c["group"], c["name"], c["value"], c["reference"], c["relative_error"], c["tolerance"], c["passed"]]
        for c in body(ids["verification"])["cases"]]}
    chosen = {}
    for t in ("mass", "deflection", "compliance", "strength_index", "frequency", "buckling_load"):
        fit = [m for m in ids["models"] if t in rec[m]["summary"]["targets"]]
        chosen[t] = min(fit, key=lambda m: rec[m]["summary"]["targets"][t]["val"]["mape"])  # the first one wins a tie, as in the app
    rows = []
    for m in ids["models"]:
        s = rec[m]["summary"]
        for t, r in s["targets"].items():
            rows.append([s["model"], t, r["val"]["mape"], r["test"]["mape"], r["ood"]["mape"], r["cov90"]["test"],
                         r["cov90"]["ood"], chosen[t] == m])
    out["model_comparison.csv"] = [["model", "output", "validation_error", "test_error", "out_of_range_error",
                                    "test_coverage_90", "out_of_range_coverage_90", "chosen_on_validation"]] + sorted(
        rows, key=lambda r: (r[1], r[3]))
    o = body(ids["optimization"])
    var, res = list(o["candidates"][0]["design"]), list(o["candidates"][0]["outputs"])
    out["pareto_candidates.csv"] = [["candidate", "pareto", "feasible", *var, *res]] + [
        [c["id"], c["pareto"], c["feasible"], *(c["design"][k] for k in var), *(c["outputs"][k] for k in res)]
        for c in o["candidates"]]
    return {n: [[number(v) for v in r] for r in t] for n, t in out.items()}


if __name__ == "__main__":
    for name, t in tables().items():
        with open(HERE / name, "w", newline="", encoding="utf-8") as f:
            csv.writer(f, lineterminator="\n").writerows(t)
        print(name, len(t) - 1)
