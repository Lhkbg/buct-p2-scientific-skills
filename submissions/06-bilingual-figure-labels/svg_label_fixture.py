#!/usr/bin/env python3
"""Generate a programmatic SVG/PNG label fixture for G04 rule tests only.

The fixture never translates text. It is not an official-case image-editing path.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import sys
from pathlib import Path
from typing import Any


def load(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def dump(path: Path, value: Any) -> None:
    with path.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def shape_svg(shape: dict[str, Any]) -> str:
    kind = shape.get("type", "rect")
    attrs = []
    for key, value in shape.items():
        if key in {"type", "id"}:
            continue
        attrs.append(f'{html.escape(key, quote=True)}="{html.escape(str(value), quote=True)}"')
    identifier = html.escape(str(shape.get("id", "protected")), quote=True)
    return f'<{html.escape(kind, quote=True)} id="{identifier}" ' + " ".join(attrs) + "/>"


def label_svg(label: dict[str, Any], version: str) -> str:
    text = str(label["before"] if version == "source" else label["target"])
    lines = text.split("\n")
    x, y, width, height = [float(v) for v in label["bbox"]]
    size = float(label.get("font_size", 24))
    line_height = float(label.get("line_height", size * 1.25))
    family = html.escape(str(label.get("font_family", "sans-serif")), quote=True)
    language = html.escape(str(label.get("language", "und")), quote=True)
    lid = html.escape(str(label["id"]), quote=True)
    target = html.escape(str(label["target"]), quote=True)
    tspans = []
    for index, line in enumerate(lines):
        baseline = y + size + index * line_height
        tspans.append(f'<tspan x="{x:g}" y="{baseline:g}">{html.escape(line)}</tspan>')
    return (f'<g id="label-{lid}" data-label-id="{lid}" data-language="{language}" '
            f'data-target="{target}" data-bbox="{x:g},{y:g},{width:g},{height:g}">'
            f'<text x="{x:g}" y="{y + size:g}" font-family="{family}" font-size="{size:g}" '
            f'fill="{html.escape(str(label.get("fill", "#111111")), quote=True)}">' + "".join(tspans) + "</text></g>")


def make_svg(spec: dict[str, Any], version: str) -> str:
    width, height = spec.get("width", 800), spec.get("height", 500)
    shapes = "\n".join(shape_svg(shape) for shape in spec.get("shapes", []))
    labels = "\n".join(label_svg(label, version) for label in spec.get("labels", []))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}">\n'
            f'<rect id="background" x="0" y="0" width="{width}" height="{height}" '
            f'fill="{html.escape(str(spec.get("background", "#ffffff")), quote=True)}"/>\n'
            f'<g id="protected-artwork">\n{shapes}\n</g>\n<g id="labels">\n{labels}\n</g>\n</svg>\n')


def render(svg_path: Path, png_path: Path) -> dict[str, Any]:
    try:
        import pymupdf
        with pymupdf.open(svg_path) as document:
            if len(document) != 1:
                raise ValueError("SVG renderer did not produce exactly one page")
            pixmap = document[0].get_pixmap(alpha=False)
            pixmap.save(png_path)
        with png_path.open("rb") as handle:
            if handle.read(8) != b"\x89PNG\r\n\x1a\n":
                raise ValueError("renderer output lacks PNG signature")
        return {"status": "rendered", "renderer": "PyMuPDF", "path": png_path.name}
    except Exception as exc:
        return {"status": "failed", "renderer": "PyMuPDF", "error": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spec", help="JSON with labels: id,before,target,bbox,language")
    parser.add_argument("output_dir")
    args = parser.parse_args()
    spec = load(args.spec)
    if not spec.get("labels"):
        parser.error("spec.labels must be a nonempty list")
    out = Path(args.output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    render_records = {}
    for version in ("source", "corrected"):
        svg = out / f"{version}.svg"
        svg.write_text(make_svg(spec, version), encoding="utf-8")
        render_records[version] = render(svg, out / f"{version}.png")
    labels = []
    for label in spec["labels"]:
        item = dict(label)
        item.update({"actual": label["target"], "visual_check": {"status": "passed", "method": "programmatic SVG text extraction only"},
                     "edit_evidence": {"mode": "programmatic_test", "tool": "svg_label_fixture.py"}})
        labels.append(item)
    ledger = {
        "schema_version": "1.0", "case_id": "synthetic-programmatic-test",
        "language_version": spec.get("language_version", "test"),
        "source_image": "source.png" if render_records["source"]["status"] == "rendered" else "source.svg",
        "outputs": [{"path": "corrected.png" if render_records["corrected"]["status"] == "rendered" else "corrected.svg",
                     "language_version": spec.get("language_version", "test")}],
        "labels": labels, "protected_regions": spec.get("protected_regions", []),
        "allowed_edit_regions": [label["bbox"] for label in spec["labels"]],
        "ocr": {"status": "not_run", "reason": "programmatic SVG text extraction is not OCR"},
        "rendering": render_records, "official_model_called": False,
    }
    dump(out / "label_ledger.json", ledger)
    manifest = {"test_only": True, "official_model_called": False, "rendering": render_records,
                "source_sha256": digest(out / "source.svg"), "corrected_sha256": digest(out / "corrected.svg")}
    dump(out / "fixture_status.json", manifest)
    print(json.dumps(manifest, ensure_ascii=False))
    return 0 if all(record["status"] == "rendered" for record in render_records.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
