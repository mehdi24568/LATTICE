"""Rebuild examples/experiments/talca-pla-beams from the published workbooks.

    python -I scripts/extract_talca.py <folder with the unpacked dataset 10.17632/dbzdkz95f8.1>

The published workbooks are about 20 MB because they contain charts. This script copies two measured channels
(displacement in mm, force in N) of every specimen, all samples, without filtering, smoothing or resampling. Numbers are
written with nine significant digits. The SHA-256 of each source workbook is stored next to its extract.
"""
import csv
import hashlib
import json
import sys
from pathlib import Path

from python_calamine import CalamineWorkbook

OUT = Path(__file__).resolve().parents[1] / "examples" / "experiments" / "talca-pla-beams"
BARS = "Material Characterization/PLA/Bending PLA +45 {}.xlsx"
BEAMS = "Bending/PLA/EF {} PLA.xlsx"
CAD = {"pitch": 0.0083, "strut": 0.0012, "skin": 0.0012, "cells_length": 12, "cells_width": 2, "cells_depth": 2, "span": 0.064}
COLUMNS = {"displacement": {"index": 1, "unit": "mm"}, "force": {"index": 2, "unit": "N"}}


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def main(root: Path):
    folder = next(p for p in (root, root / "original") if (p / "Bending").exists())
    OUT.mkdir(parents=True, exist_ok=True)
    series = []

    def write(source, out, heads, results):
        path = folder / source
        wb = CalamineWorkbook.from_path(str(path))
        res = {r[0]: r for r in wb.get_sheet_by_name(results).to_python(skip_empty_area=False)[2:] if r and str(r[0]).strip()}
        ids = [n for n in wb.sheet_names if n in res and n not in (results,)]
        n = 0
        with open(OUT / out, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["specimen", "displacement_mm", "force_N"])
            for s in ids:
                rows = wb.get_sheet_by_name(s).to_python(skip_empty_area=False)
                head = list(zip(rows[1], rows[2]))
                iu, iF = (head.index(h) for h in heads)
                for r in rows[3:]:
                    u, F = (r[k] if k < len(r) else "" for k in (iu, iF))
                    if is_num(u) or is_num(F):
                        w.writerow([s, *(f"{v:.9g}" if is_num(v) else v for v in (u, F))])
                        n += 1
        digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
        print(f"{out}: {len(ids)} specimens, {n} samples")
        return res, ids, {"file": out, "filename": out, "sha256": digest(OUT / out), "columns": COLUMNS, "specimen_column": 0,
                          "derived_from": {"file": source, "sha256": digest(path)}}

    for o in "XYZ":
        res, ids, s = write(BARS.format(o), f"solid-bars-{o}.csv", (("Deformación", "mm"), ("Fuerza estándar", "N")), "Resultados")
        series.append({**s, "name": f"Solid PLA bars, direction {o}", "model": "solid_bar",
                       "geometry": {"span": 0.064, "width": round(res[ids[0]][11] / 1e3, 6), "depth": round(res[ids[0]][10] / 1e3, 6)},
                       "per_specimen": {i: {"width": round(res[i][11] / 1e3, 6), "depth": round(res[i][10] / 1e3, 6)} for i in ids},
                       "material": "PLA", "manufacturing": "Fused filament printing, +45 raster. Nozzle, layer height and temperature are not stated in the files",
                       "orientation": o, "loading": "Three-point bending. The files do not state the span; 64.0 mm follows from the machine's own stress/force and strain/deflection ratios on every specimen",
                       "notes": "Measured width and depth of each bar are taken from the results sheet"})
    for t, topo in (("Cubic", "cubic"), ("BCC", "bcc")):
        _, _, s = write(BEAMS.format(t), f"beams-{topo}.csv", (("Deformation", "mm"), ("Standard force", "N")), "Results")
        series.append({**s, "name": f"PLA {'cubic' if topo == 'cubic' else 'BCC'} lattice beams", "model": "lattice_beam",
                       "geometry": {"topology": topo, **CAD}, "material": "PLA",
                       "manufacturing": "Fused filament printing. Print direction and settings are not stated in the files", "orientation": None,
                       "loading": "Three-point bending; the export names ASTM C393/C393M. Results sheet: span 64 mm. Statistics sheet of the same file: 100.79 mm, "
                                  "which is the specimen length. The authors' own summary uses 64 mm, and so does LATTICE",
                       "notes": "Geometry read from the published STL: 1.2 mm square struts, 8.3 mm pitch, 1.2 mm skins. Measured outer sizes agree within 0.03 mm. Strut widths of the printed parts were not reported"})
    _, _, s = write(BEAMS.format("ARA"), "beams-auxetic.csv", (("Deformation", "mm"), ("Standard force", "N")), "Results")
    series.append({**s, "name": "PLA auxetic re-entrant beams", "model": None, "geometry": None, "material": "PLA",
                   "manufacturing": "Fused filament printing. Print direction and settings are not stated in the files", "orientation": None,
                   "loading": "Three-point bending, span 64 mm", "no_model_reason": "LATTICE has no model of a re-entrant core"})
    doc = {
        "format": "lattice-experiment-1", "evidence": "PUBLIC_EXPERIMENTAL",
        "metadata": {
            "title": "Printed PLA lattice beams in three-point bending (Universidad de Talca)",
            "source_url": "https://doi.org/10.17632/dbzdkz95f8.1", "authors": "Marcelo Tapia",
            "institution": "Universidad de Talca, Chile", "publication_date": "2026-07-03", "version": "1",
            "licence": "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)", "download_date": "2026-12-28",
            "measurement_method": "Universal testing machine export. Displacement is called \"deformation\"; whether it is crosshead travel or a separate sensor is not stated",
            "description": "Excerpt of \"Experimental and numerical data for FDM-printed PLA and TPU cellular structures under compression and bending\", Mendeley Data, version 1.",
            "changes": "Displacement and force columns copied to CSV by scripts/extract_talca.py. All samples kept; nothing filtered, smoothed or resampled.",
            "known_issues": [
                "The span is given as 64 mm in one sheet and 100.79 mm in another. With 100 mm the predicted stiffness would be less than half.",
                "Curves start with a soft section: stiffness rises until roughly 15% of the peak load, so readings need toe compensation.",
                "The modulus printed by the testing machine comes from that soft section and is about 27% lower than the slope of the later straight part.",
                "Print direction of the lattice beams, print settings, conditioning, test speed and sensor uncertainty are not stated.",
                "The associated article was submitted, not published, when the dataset was released."]},
        "series": series}
    (OUT / "experiment.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", "utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
