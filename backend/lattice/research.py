"""Services that connect physics, learned models, measurements and people. Mixed into `services.Services`.

A proposal and the decision about it are separate records. Neither is changed after it is written, so it stays visible what was
proposed, who accepted what, and what was made from it.
"""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

from . import SOLVER_VERSION, ml, planner, registry
from . import data as D
from .core.coupons import LatticeBeam, SolidBar, specimen
from .core.geometry import GeometryError, PanelGeometry
from .core.materials import Material
from .core.panel import LoadCase, analyze
from .graph import strength_prior

RULES = {"positive": "Every output is positive",
         "energy": "Work of the load is below pressure x area x largest deflection",
         "depth": "A deeper panel deflects less, stores less energy, vibrates faster and weighs more",
         "strut_width": "Wider struts make the panel stiffer and heavier",
         "mirror": "Exchanging length and width changes nothing except the buckling direction"}
UP = {"depth": {"mass": 1, "deflection": -1, "compliance": -1, "strength_index": -1, "frequency": 1, "buckling_load": 1},
      "strut_width": {"mass": 1, "deflection": -1, "compliance": -1, "buckling_load": 1}}


class Research:
    # ------------------------------------------------------------ model cards and states
    def cards(self, dataset_id):
        """One card for the newest version of every model trained on this dataset."""
        rec = self.store.get(dataset_id, "dataset")
        every = [r for r in self.store.list("model", limit=10**6) if r["refs"].get("dataset") == dataset_id]
        newest = self.models_for(dataset_id)
        plate = next((r["summary"]["targets"] for r in newest if r["summary"]["model"] == "plate"), None)
        return {"cards": [registry.card(r, rec, every, plate) for r in newest], "states": registry.STATES, "declared": registry.DECLARED,
                "contracts": {m: registry.contract(m) for m in ml.available_models()}}

    def credibility(self):
        """What stands behind each physical model, computed from the stored comparisons. Newest comparison per tested series."""
        seen, rows, panels = set(), {}, False
        for r in self.store.list("validation", limit=10**6):
            b = self.store.get(r["id"], body=True)["body"]
            key = (r["refs"].get("experiment"), b["series"]["name"])
            if key in seen:
                continue
            seen.add(key)
            panels |= "nx" in (b.get("model") or {}).get("geometry", {})
            if b["calibration"].get("n") and b["prediction"]:
                used = rows.setdefault(("modulus", "Young's modulus of the tested material"), [])
                entry = {"series": "bars: " + ", ".join(b["calibration"]["groups"]), "specimens": b["calibration"]["n"], "error": None, "resolved": None, "role": "calibration"}
                if not any(entry.items() <= u.items() for u in used):
                    used.append({"record": r["id"], **entry})
            for m in b["models"]:
                big = bool(abs(m["error"]) > 1.645 * b["errors"]["validation_uncertainty"])
                rows.setdefault((m["id"], m["name"]), []).append({"record": r["id"], "series": b["series"]["name"], "specimens": b["measured_summary"]["n"],
                                                                 "error": m["error"], "resolved": big, "role": "unresolved" if big else "compared"})
        out = [{"id": k, "name": n, "evidence": "EXPERIMENTAL", "state": registry.state("EXPERIMENTAL", len(v), [q["role"] for q in v]), "comparisons": v} for (k, n), v in rows.items()]
        nets, sets = self.store.list("pinn"), self.store.list("model", limit=10**6)
        out += [{"id": "pinn", "name": "Physics-informed network", "evidence": "ANALYTICAL", "state": registry.state("ANALYTICAL", len(nets)), "comparisons": []}] if nets else []
        out += [{"id": "surrogates", "name": "Models trained on panels", "evidence": "NUMERICAL", "state": registry.state("NUMERICAL", len(sets)), "comparisons": []}] if sets else []
        return {"models": out, "states": registry.STATES, "declared": registry.DECLARED,
                "panels_tested": panels}

    # ------------------------------------------------------------ physics and learned models side by side
    def _fitted(self, dataset_id):
        """Newest version of each model whose fitted form is stored on this computer."""
        return [r for r in self.models_for(dataset_id) if (self.store.folder(r["id"]) / "model.pkl").exists()]

    def compare(self, dataset_id, design):
        """One panel: frame, plate theory and every trained model, with their distance from each other."""
        _, df, dc = self.dataset(dataset_id)
        row = {k: (int(design[k]) if k in D.INTEGER else float(design[k])) for k in D.VARIABLES}
        g, m = PanelGeometry(dc["topology"], **row), Material.from_dict(dc["material"])
        t = time.perf_counter()
        r = analyze(g, m, LoadCase(dc["pressure"]))
        frame_ms = 1e3 * (time.perf_counter() - t)
        plate = {k[6:]: v for k, v in D.plate_prior(g, m, dc["pressure"]).items() if k.startswith("prior_")}
        plate["strength_index"] = strength_prior(g, m, dc["pressure"])
        status, dist, why = ml.Domain(df[df.split == "train"], dc["bounds"]).assess(pd.DataFrame([row]))
        sel, rows = self.selection(dataset_id), []
        for rec in self._fitted(dataset_id):
            t = time.perf_counter()
            models = self._load_models(rec["id"])
            x = self._features(dc, [row], {rec["refs"]["pinn"]} if rec["refs"].get("pinn") else set())
            out = {}
            for k, om in models.items():
                p, lo, hi = (float(v[0]) for v in om.interval(x, 0.9))
                out[k] = {"value": p, "lo": lo, "hi": hi, "against_frame": p / r["outputs"][k] - 1, "holds": bool(lo <= r["outputs"][k] <= hi)}
            rows.append({"record": rec["id"], "model": rec["summary"]["model"], "name": rec["name"], "family": rec["summary"]["family"], "outputs": out,
                         "chosen": [k for k in out if sel.get(k, {}).get("record") == rec["id"]], "broken_rules": broken(out, dc["pressure"] * g.length * g.width),
                         "ms": 1e3 * (time.perf_counter() - t)})
        where = str(status[0])
        advice = {"inside": "The learned models have designs like this one behind them. Solve the final design with the frame model all the same.",
                  "sparse": "Few training designs lie nearby. Use the frame result, or let the experiment planner propose simulations.",
                  "outside": "No learned model may be used here. Use the frame result."}[where]
        return {"design": row, "topology": dc["topology"], "material": dc["material"]["name"], "pressure": dc["pressure"], "frame": r["outputs"], "frame_ms": frame_ms,
                "plate": {k: {"value": v, "against_frame": v / r["outputs"][k] - 1} for k, v in plate.items() if k in r["outputs"]}, "models": rows,
                "domain": {"status": where, "distance": float(dist[0]), "reason": why[0]}, "advice": advice, "warnings": r["warnings"],
                "measured": "No panel of this kind has been tested. Frame and learned results are calculated, and their agreement is not evidence about a real panel."}

    def consistency(self, dataset_id, samples=120, seed=3, progress=lambda *a: None, cancelled=lambda: False):
        """How often each trained model breaks a rule that physics imposes, on designs inside the training range."""
        _, _, dc = self.dataset(dataset_id)
        cfg = D.DatasetConfig(**{**dc, "samples": samples, "ood_samples": 0, "seed": seed})
        rows = D.sample_designs(cfg).query("status == 'pending'")[D.VARIABLES].to_dict("records")
        report, recs = [], self._fitted(dataset_id)
        for i, rec in enumerate(recs):
            if cancelled():
                raise D.Cancelled
            progress(i, len(recs), rec["name"])
            pins = {rec["refs"]["pinn"]} if rec["refs"].get("pinn") else set()
            report.append({"record": rec["id"], "model": rec["summary"]["model"], "name": rec["name"],
                           "rules": rules(self._load_models(rec["id"]), lambda q: self._features(dc, q, pins), rows, dc)})
        progress(len(recs), len(recs))
        return {"models": report, "designs": len(rows), "rules": RULES}

    # ------------------------------------------------------------ what to solve next
    def plan_simulations(self, dataset_id, count=10, strategy="information", outputs=("deflection", "strength_index"), min_strut=None, project=None,
                         progress=lambda *a: None, cancelled=lambda: False):
        """Propose panels to solve. Panels with cell counts from the validation, calibration or test part are never proposed, because
        solving them for training would let the test designs leak into it."""
        rec, df, dc = self.dataset(dataset_id)
        ok = df[df.status == "ok"]
        train, held = ok[ok.split == "train"], set(ok[ok.split.isin(["val", "calib", "test"])].group)
        if not 1 <= count <= 100 or not outputs or set(outputs) - set(D.TARGETS):
            raise ValueError("choose 1 to 100 designs and at least one output")
        models = []
        for i, t in enumerate(outputs):
            if cancelled():
                raise D.Cancelled
            progress(i, len(outputs) + 1, f"Gaussian process for {t.replace('_', ' ')}")
            models.append(ml.OutputModel("plate_gp" if t in ml.PRIOR_TARGETS else "gp", t).fit(train))
        progress(len(outputs), len(outputs) + 1, "ranking")
        pool = planner.candidate_pool(dc, 400, seed=int(rec["summary"]["version"][:6], 16) % 10**6)
        group = pool.nx.astype(int).astype(str) + "x" + pool.ny.astype(int).astype(str)
        open_ = ~group.isin(held)
        thin = pool.strut_width < (min_strut or 0)
        picks = planner.rank_designs(models, train, pool, count, strategy, feasible=(open_ & ~thin).to_numpy())
        if not picks:
            raise ValueError("no buildable design is left after these limits")
        names = [m.target for m in models]
        items = [{"id": f"S{i + 1:02d}", "design": {k: pool.iloc[p["row"]][k].item() for k in D.VARIABLES}, "gain": p["gain"], "distance": p["distance"],
                  "expected_error": dict(zip(names, p["sd"])),
                  "why": f"Removes {100 * p['gain']:.1f}% of the variance that is left over the whole range. Its own result is uncertain by "
                         + ", ".join(f"{100 * s:.2g}% ({n.replace('_', ' ')})" for n, s in zip(names, p["sd"])) + "."} for i, p in enumerate(picks)]
        body = {"type": "simulation", "strategy": strategy, "strategies": planner.STRATEGIES, "outputs": list(outputs), "items": items, "variance_left": picks[-1]["left"],
                "benefits": sorted({m.spec.name for m in models}), "excluded": {"held_out_cell_counts": int((~open_).sum()), "too_thin": int((open_ & thin).sum()), "pool": len(pool)},
                "assumptions": ["The Gaussian process describes how smooth the outputs are. Its variance depends on where designs lie, not on their results.",
                                "Every simulation costs the same.", "Panels with cell counts of the test, calibration and validation parts are left out."],
                "statement": "A proposal. Nothing is solved until it is approved."}
        return {"id": self.store.put("plan", f"{len(items)} simulations proposed", {"type": "simulation", "items": len(items), "strategy": strategy, "variance_left": body["variance_left"]},
                                     project, {"dataset": dataset_id, "dataset_version": rec["summary"]["version"]}, body)}

    def extend_dataset(self, plan_id, accepted, project=None, progress=lambda *a: None, cancelled=lambda: False):
        """Solve approved panels and store them with the old ones as a new dataset. Test designs stay the same, so errors can be compared."""
        plan = self.store.get(plan_id, "plan", body=True)
        parent, df, dc = self.dataset(plan["refs"]["dataset"])
        new, t0 = [], time.perf_counter()
        for i, it in enumerate(q for q in plan["body"]["items"] if q["id"] in accepted):
            if cancelled():
                raise D.Cancelled
            new.append({**it["design"], "design_id": f"{plan_id[-6:]}-{it['id']}", "region": "domain", "group": f"{it['design']['nx']}x{it['design']['ny']}",
                        **D.run_one((dc["topology"], dc["material"], dc["pressure"], it["design"]))})
            progress(i + 1, len(accepted), it["id"])
        add = pd.DataFrame(new)
        add["split"] = np.where(add.status == "ok", "train", "unused")
        full = pd.concat([df, add], ignore_index=True)
        cfg, dt = D.DatasetConfig(**dc), time.perf_counter() - t0
        old = parent["body"]["manifest"]
        man = {**old, "counts": {k: int(v) for k, v in full.status.value_counts().items()}, "splits": {k: int(v) for k, v in full.split.value_counts().items()},
               "version": D.fingerprint(full, cfg), "duration_s": dt, "workers": 1, "designs_per_second": len(new) / dt, "solver_version": SOLVER_VERSION,
               "parent": {"dataset": parent["id"], "version": parent["summary"]["version"], "plan": plan_id, "added": len(new)}}
        rid = self.store.new_id("dataset")
        f = self.store.folder(rid)
        full.to_csv(f / "data.csv", index=False)
        full.to_parquet(f / "data.parquet", index=False)
        (f / "manifest.json").write_text(json.dumps({"id": rid, **man}, indent=2, default=str), "utf-8")
        base = parent["name"].split(" + ")[0]
        self.store.put("dataset", f"{base} + {len(full) - len(df) + sum(parent['summary'].get('added', [0]))}"[:120], {
            k: man[k] for k in ("counts", "splits", "version", "duration_s", "designs_per_second", "workers", "config", "ood_bounds")}
            | {"evidence": parent["summary"].get("evidence", "SYNTHETIC_DEMO"), "added": [*parent["summary"].get("added", []), len(new)]},
            project, {"parent": parent["id"], "plan": plan_id}, {"manifest": man, "inspection": D.inspect(full, cfg.bounds)}, rid)
        return {"id": rid}

    # ------------------------------------------------------------ what to test next
    def observations(self, experiment_id):
        """Results of printed lattices that were already compared: newest comparison per series."""
        out, seen, cal = [], set(), None
        for r in self.store.list("validation", limit=10**6):
            if r["refs"].get("experiment") != experiment_id:
                continue
            b = self.store.get(r["id"], body=True)["body"]
            name = b["series"]["name"]
            if name in seen or not b["prediction"] or "pitch" not in b["model"]["geometry"]:
                continue
            seen.add(name)
            ms = b["measured_summary"]
            cal = cal or (b["calibration"] if b["calibration"].get("n") else None)
            out.append({"record": r["id"], "series": name, "kind": "lattice_beam", "geometry": b["model"]["geometry"], "measured": ms["mean"], "predicted": b["prediction"]["stiffness"],
                        "replicates": ms["n"], "scatter": ms["sd"] / ms["mean"] if ms["sd"] else None})
        return out, cal

    def plan_tests(self, experiment_id, goal="joint_stiffness", count=3, beliefs=None, limits=None, costs=None, replicates=5, nu=0.35, project=None,
                   progress=lambda *a: None, cancelled=lambda: False):
        rec = self.store.get(experiment_id, "experiment", body=True)
        shapes = [specimen(s["model"], s["description"]["geometry"]) for s in rec["body"]["series"] if s.get("model") in ("solid_bar", "lattice_beam")]
        beams, bars = [m for m in shapes if isinstance(m, LatticeBeam)], [m for m in shapes if isinstance(m, SolidBar)]
        if not beams or not bars:
            raise ValueError("planning needs a data set with a solid bar and a lattice beam of the same material")
        if not 1 <= count <= 10 or not 2 <= replicates <= 30 or not 0 < nu < 0.5:
            raise ValueError("choose 1 to 10 tests, 2 to 30 specimens each and a Poisson's ratio below 0.5")
        obs, cal = self.observations(experiment_id)
        given = {}
        if cal:  # more specimens do not remove a difference between printing directions, and lattice struts run in several
            between = float(np.std(list(cal["groups"].values()), ddof=1)) if len(cal["groups"]) > 1 else 0.0
            given["modulus"] = max(between, float(cal["sd"] / np.sqrt(cal["n"]))) / cal["modulus"]
        spread = [o["scatter"] for o in obs if o["scatter"]]
        given |= {"scatter": float(np.sqrt(np.mean(np.square(spread))))} if spread else {}
        b = planner.Beliefs(**{**given, **(beliefs or {})})
        family, dropped = planner.beam_family(beams[0], limits)
        cands = planner.standard_candidates(bars[0], family, replicates)
        if costs:  # one cost for the bar, one for measuring struts, one for every lattice beam
            if set(costs) != {"bar", "gauge", "beam"}:
                raise ValueError("give a cost for all three kinds of test, or for none")
            costs = {c["id"]: costs["beam" if c["id"].startswith("beam") else c["id"]] for c in cands}
        body = planner.plan_tests(cands, b, goal, count, obs, costs, nu, progress, cancelled)
        body |= {"type": "test", "dropped": dropped, "used": obs, "beliefs": vars(b), "from_measurements": sorted(set(given) - set(beliefs or {})), "nu": nu, "replicates": replicates,
                 "items": body["sequence"], "source": rec["name"]}
        return {"id": self.store.put("plan", f"{len(body['items'])} tests proposed: {planner.UNKNOWNS.get(goal, 'all unknowns').lower()}",
                                     {"type": "test", "items": len(body["items"]), "goal": goal, "first": body["items"][0]["name"]}, project,
                                     {"experiment": experiment_id, "experiment_version": rec["summary"]["version"], "validations": [o["record"] for o in obs]}, body)}

    # ------------------------------------------------------------ decisions of a person
    def decisions(self, subject):
        return [r for r in self.store.list("decision", limit=10**6) if r["refs"].get("subject") == subject]

    def decide(self, subject, verdict, accepted=(), note="", project=None):
        """Store what a person decided about a proposal or an optimization candidate. One decision per proposal."""
        rec = self.store.get(subject, body=True)
        if rec["kind"] not in ("plan", "optimization") or verdict not in ("approved", "rejected"):
            raise ValueError("only a proposal or a design candidate can be approved or rejected")
        ids = {q["id"]: q for q in rec["body"]["items" if rec["kind"] == "plan" else "candidates"]}
        accepted = list(dict.fromkeys(accepted))
        if set(accepted) - set(ids):
            raise ValueError("the decision names something that was not proposed")
        if verdict == "approved" and not accepted:
            raise ValueError("choose what is approved")
        if rec["kind"] == "plan" and self.decisions(subject):
            raise ValueError("this proposal has already been decided. Make a new one.")
        if rec["kind"] == "optimization" and verdict == "approved" and any(not ids[i]["feasible"] for i in accepted):
            raise ValueError("a design that breaks a constraint in the frame model cannot be approved")
        rid = self.store.put("decision", f"{verdict.capitalize()}: {', '.join(ids[i].get('name') or i for i in accepted) or rec['name']}"[:120], {
            "verdict": verdict, "accepted": accepted, "rejected": [i for i in ids if i not in accepted] if rec["kind"] == "plan" else [], "note": note[:2000], "subject": rec["name"],
            "meaning": "A person's decision to go on. It is not a certification."}, project, {"subject": subject})
        return self.store.get(rid)

    def test_sheet(self, plan_id):
        """Approved tests as a table for the workshop, with empty columns for what must be measured."""
        plan = self.store.get(plan_id, "plan", body=True)
        if plan["body"]["type"] != "test":
            raise ValueError("only proposed tests have a specimen sheet")
        done = self.decisions(plan_id)
        if not done or done[0]["summary"]["verdict"] != "approved":
            raise ValueError("approve the tests first")
        rows, rank = [], {r["id"]: r for r in plan["body"]["ranking"]}
        for i in done[0]["summary"]["accepted"]:
            r = rank[i]
            g = r["geometry"] or {}
            size = {f"{k}_mm": round(v * 1e3, 4) for k, v in g.items() if isinstance(v, float)} | {k: v for k, v in g.items() if not isinstance(v, float)}
            for n in range(1, (r["replicates"] if r["geometry"] else 1) + 1):
                rows.append({"plan": plan_id, "test": i, "description": r["name"], "specimen": f"{i}-{n}", **size, "print_settings": "", "measured_strut_width_mm": "",
                             "measured_strut_height_mm": "", "measured_mass_g": "", "displacement_method": "", "file_with_force_and_displacement": "", "remarks": ""})
        return pd.DataFrame(rows).to_csv(index=False)


# ---------------------------------------------------------------- physical rules

def broken(out, area_load) -> list:
    """Rules that one set of predictions breaks. A prediction that breaks a rule must not be used."""
    v = lambda k: out[k]["value"] if k in out else None
    bad = ["positive"] if any(not (np.isfinite(q["value"]) and q["value"] > 0) for q in out.values()) else []
    if v("compliance") is not None and v("deflection") is not None and v("compliance") >= area_load * v("deflection"):
        bad.append("energy")
    return bad


def rules(models, features, rows, dc, step=0.02, tol=1e-3) -> dict:
    """{rule: {output: share of designs that break it}} for direction rules, and the relative change for the mirror rule."""
    base, out = features(rows), {}
    pred = {t: m.predict(base) for t, m in models.items()}
    out["positive"] = {t: float(np.mean(~(np.isfinite(p) & (p > 0)))) for t, p in pred.items()}
    if {"deflection", "compliance"} <= set(pred):
        area = np.array([r["length"] * r["width"] for r in rows])
        out["energy"] = {"compliance": float(np.mean(pred["compliance"] >= dc["pressure"] * area * pred["deflection"]))}
    for var, signs in UP.items():
        moved, keep = [], []
        for i, r in enumerate(rows):
            q = {**r, var: r[var] * (1 + step)}
            if q[var] <= dc["bounds"][var][1]:
                moved.append(q)
                keep.append(i)
        after = features(moved)
        out[var] = {t: float(np.mean(s * np.log(models[t].predict(after) / pred[t][keep]) <= 0)) for t, s in signs.items() if t in models}
    turn, keep = [], []
    for i, r in enumerate(rows):
        q = {**r, "length": r["width"], "width": r["length"], "nx": r["ny"], "ny": r["nx"]}
        if all(lo <= q[k] <= hi for k, (lo, hi) in dc["bounds"].items()):
            try:
                PanelGeometry(dc["topology"], **q)
            except GeometryError:
                continue
            turn.append(q)
            keep.append(i)
    if len(turn) >= 5:
        after = features(turn)
        out["mirror"] = {t: float(np.median(np.abs(m.predict(after) / pred[t][keep] - 1))) for t, m in models.items() if t != "buckling_load"}
    return out
