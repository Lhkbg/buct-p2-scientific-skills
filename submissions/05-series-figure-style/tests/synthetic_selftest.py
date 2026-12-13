#!/usr/bin/env python3
"""Reproducible G01 technical fixture; never valid as official image-tool evidence."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
BASE = Path("/tmp/g01-series-style-selftest")
WORK = BASE / "work"
OUT = BASE / "output"


def dump(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def svg(title: str, reverse: bool) -> str:
    if reverse:
        edge = '<line id="edge-output-input" x1="418" y1="155" x2="252" y2="155" stroke="#2166ac" stroke-width="3"/><polygon id="arrow-output-input" points="240,155 252,149 252,161" fill="#2166ac"/>'
    else:
        edge = '<line id="edge-input-output" x1="222" y1="155" x2="390" y2="155" stroke="#2166ac" stroke-width="3"/><polygon id="arrow-input-output" points="400,155 388,149 388,161" fill="#2166ac"/>'
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="640" height="300" viewBox="0 0 640 300">
<rect id="background" width="640" height="300" fill="#ffffff"/>
<text id="title" x="320" y="42" text-anchor="middle" font-family="Lato" font-size="24" fill="#222222">{title}</text>
<g id="node-input" data-object-id="input"><circle cx="170" cy="155" r="52" fill="#dceaf3" stroke="#2166ac" stroke-width="3"/><text x="170" y="163" text-anchor="middle" font-family="Lato" font-size="22" fill="#222222">Input</text></g>
{edge}
<g id="node-output" data-object-id="output"><circle cx="470" cy="155" r="52" fill="#f7e1df" stroke="#b2182b" stroke-width="3"/><text x="470" y="163" text-anchor="middle" font-family="Lato" font-size="22" fill="#222222">Output</text></g>
</svg>\n'''


def main() -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    case = {"case_id": "synthetic-g01", "figures": [{"id": "reaction"}, {"id": "transport"}],
            "output_contract": {"type": "object", "required": ["figures", "asset_mapping", "style_config", "audit"],
                                "properties": {"figures": {"type": "array"}, "asset_mapping": {"type": "string"},
                                               "style_config": {"type": "string"}, "audit": {"type": "string"}}}}
    dump(BASE / "case.json", case)
    style = {"schema_version": "1.0", "case_id": "synthetic-g01", "version": "style-v1",
             "palette": {"input": "#dceaf3", "output": "#f7e1df", "primary": "#2166ac", "accent": "#b2182b"},
             "typography": {"font_family": "Lato", "title_pt": 24, "label_pt": 22},
             "nodes": {"shape": "circle", "radius": 52}, "background": "#ffffff"}
    mapping = {"schema_version": "1.0", "case_id": "synthetic-g01", "version": "map-v1",
               "assets": [{"asset_id": "input-node-v1", "object_role": "input", "stages": ["reaction", "transport"]},
                          {"asset_id": "output-node-v1", "object_role": "output", "stages": ["reaction", "transport"]}]}
    dump(OUT / "style_config.json", style)
    dump(OUT / "asset_mapping.json", mapping)
    figures = []
    for index, (fid, title, reverse) in enumerate((("reaction", "Reaction stage", False),
                                                   ("transport", "Transport stage", True)), 1):
        name = f"figure{index:02d}"
        svg_path = OUT / f"{name}.svg"
        svg_path.write_text(svg(title, reverse), encoding="utf-8")
        with pymupdf.open(svg_path) as document:
            document[0].get_pixmap(alpha=False).save(OUT / f"{name}.png")
        figures.append({"figure_id": fid, "input": "synthetic", "operation": "add", "orientation": "landscape",
                        "objects": [{"object_id": "input", "asset_id": "input-node-v1", "expected_count": 1, "observed_count": 1},
                                    {"object_id": "output", "asset_id": "output-node-v1", "expected_count": 1, "observed_count": 1}],
                        "nodes": [{"id": "input"}, {"id": "output"}],
                        "edges": [{"source": "output" if reverse else "input", "target": "input" if reverse else "output"}],
                        "preserved_text": [title, "Input", "Output"],
                        "generation": {"status": "succeeded", "mode": "programmatic_test", "tool": "static SVG fixture + PyMuPDF",
                                       "raw_output": str(svg_path), "prompt_path": None},
                        "svg": f"{name}.svg", "png": f"{name}.png",
                        "visual_scientific_check": {"status": "passed", "notes": "Known fixture; not official or autonomous visual verification"}})
    manifest = {"schema_version": "1.0", "case_id": "synthetic-g01", "scientific_inventory_completed": True, "figures": figures}
    dump(WORK / "figure_manifest.json", manifest)
    audit = ["python", str(ROOT / "series_style.py"), "audit", "--manifest", str(WORK / "figure_manifest.json"),
             "--output-dir", str(OUT), "--report", str(OUT / "technical_audit.json")]
    guard = subprocess.run(audit, check=False)
    if guard.returncode == 0:
        raise RuntimeError("official-evidence guard accepted programmatic test")
    subprocess.run(audit + ["--allow-programmatic-test"], check=True)
    subprocess.run(["python", str(ROOT / "series_style.py"), "result", "--case", str(BASE / "case.json"),
                    "--output-dir", str(OUT), "--manifest", str(WORK / "figure_manifest.json"), "--status", "completed",
                    "--field", 'figures=["figure01.svg","figure02.svg"]', "--field-string", "asset_mapping=asset_mapping.json",
                    "--field-string", "style_config=style_config.json", "--field-string", "audit=technical_audit.json", "--allow-programmatic-test"], check=True)
    partial_case = BASE / "partial_case.json"
    dump(partial_case, {"case_id": "synthetic-g01-partial", "output_contract": ["case_id", "status", "unavailable_field"]})
    subprocess.run(["python", str(ROOT / "series_style.py"), "result", "--case", str(partial_case),
                    "--output-dir", str(OUT), "--manifest", str(WORK / "figure_manifest.json"), "--status", "partial"], check=True)
    partial = json.loads((OUT / "result.json").read_text(encoding="utf-8"))
    assert partial["status"] == "partial" and "unavailable_field" in partial and partial["unavailable_field"] is None
    print(f"Synthetic-only outputs: {OUT}")


if __name__ == "__main__":
    main()
