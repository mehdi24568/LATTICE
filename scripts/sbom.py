"""Software bill of materials for one LATTICE installation, with a licence summary and an optional vulnerability check.

    python scripts/sbom.py sbom.json            writes a CycloneDX 1.5 file; nothing leaves this computer
    python scripts/sbom.py sbom.json --check    also sends package names and versions (nothing else) to osv.dev

It lists what is installed: every Python package reachable from requirements*.txt and every Node package in package-lock.json.
Node packages are build and shell dependencies; only React, three.js and Electron reach the running application.
"""
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
norm = lambda n: re.sub(r"[-_.]+", "-", n).lower()


def licence(m):
    if m.get("License-Expression"):
        return m["License-Expression"]
    c = [x.split("::")[-1].strip() for x in m.get_all("Classifier") or [] if x.startswith("License ::")]
    c = [x for x in c if x != "OSI Approved"]
    text = (m.get("License") or "").strip().splitlines()
    return "; ".join(c) or (text[0][:80] if text else "not stated")


def python_packages():
    from packaging.requirements import Requirement
    todo, seen = [], {}
    for f in ("requirements.txt", "requirements-optional.txt"):
        for line in (ROOT / f).read_text("utf-8").splitlines():
            line = line.split("#")[0].strip()
            if line and not line.startswith("-"):
                todo.append(Requirement(line))
    while todo:
        r = todo.pop()
        if norm(r.name) in seen or (r.marker and not r.marker.evaluate({"extra": ""})):
            continue
        try:
            d = distribution(r.name)
        except PackageNotFoundError:
            continue  # an optional package that is not installed here
        seen[norm(r.name)] = {"name": d.metadata["Name"], "version": d.version, "licence": licence(d.metadata), "ecosystem": "PyPI"}
        todo += [Requirement(x) for x in d.requires or []]
    return sorted(seen.values(), key=lambda p: p["name"].lower())


def node_packages():
    lock = json.loads((ROOT / "package-lock.json").read_text("utf-8"))["packages"]
    out = {(k.split("node_modules/")[-1], v["version"]): v.get("license", "not stated") for k, v in lock.items() if k and "version" in v}
    return [{"name": n, "version": v, "licence": x, "ecosystem": "npm"} for (n, v), x in sorted(out.items())]


def vulnerabilities(items):
    q = [{"package": {"name": p["name"], "ecosystem": p["ecosystem"]}, "version": p["version"].split("+")[0]} for p in items]
    r = urllib.request.Request("https://api.osv.dev/v1/querybatch", json.dumps({"queries": q}).encode(), {"Content-Type": "application/json", "User-Agent": "sbom-check"})
    with urllib.request.urlopen(r, timeout=60) as f:
        got = json.load(f)["results"]
    return [(p, [v["id"] for v in g["vulns"]]) for p, g in zip(items, got) if g.get("vulns")]


def main():
    items = python_packages() + node_packages()
    purl = lambda p: f"pkg:{'pypi' if p['ecosystem'] == 'PyPI' else 'npm'}/{p['name'].replace('@', '%40')}@{p['version']}"
    version = re.search(r'__version__ = "(.+?)"', (ROOT / "backend/lattice/__init__.py").read_text("utf-8"))[1]
    doc = {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
           "metadata": {"timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "component": {"type": "application", "name": "LATTICE", "version": version, "licenses": [{"license": {"id": "Apache-2.0"}}]}},
           "components": [{"type": "library", "name": p["name"], "version": p["version"], "purl": purl(p), "bom-ref": purl(p),
                           "licenses": [{"license": {"name": p["licence"]}}]} for p in items]}
    Path(sys.argv[1]).write_text(json.dumps(doc, indent=1), "utf-8")
    count = {}
    for p in items:
        count.setdefault((p["ecosystem"], p["licence"]), []).append(p["name"])
    print(f"{len(items)} components")
    for (e, x), n in sorted(count.items(), key=lambda c: (c[0][0], -len(c[1]))):
        print(f"  {e:<5} {len(n):>3}  {x}: {', '.join(n[:6])}{' ...' if len(n) > 6 else ''}")
    if "--check" in sys.argv:
        bad = vulnerabilities(items)
        print(f"\nKnown vulnerabilities (osv.dev): {len(bad) or 'none'}")
        for p, ids in bad:
            print(f"  {p['ecosystem']} {p['name']} {p['version']}: {', '.join(ids)}")


if __name__ == "__main__":
    main()
