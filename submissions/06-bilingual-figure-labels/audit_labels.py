#!/usr/bin/env python3
"""Audit exact labels, geometry, editable evidence, and protected pixels for G04."""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def load(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def dump(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def resolve(value: Any, work: Path, output: Path) -> Path | None:
    if not isinstance(value, str) or not value:
        return None
    path = Path(value)
    if path.is_absolute():
        return path
    for base in (output, work):
        candidate = base / path
        if candidate.exists():
            return candidate
    return output / path


def bbox(value: Any) -> list[float]:
    if isinstance(value, dict):
        value = value.get("bbox", value)
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise ValueError(f"bbox must be [x,y,width,height], got {value!r}")
    x, y, width, height = [float(item) for item in value]
    if width <= 0 or height <= 0 or min(x, y) < 0:
        raise ValueError(f"invalid bbox {value!r}")
    return [x, y, width, height]


def intersection_area(a: list[float], b: list[float]) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return max(0.0, min(ax + aw, bx + bw) - max(ax, bx)) * max(0.0, min(ay + ah, by + bh) - max(ay, by))


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def svg_labels(path: Path) -> dict[str, str]:
    root = ET.parse(path).getroot()
    found: dict[str, str] = {}
    for group in root.iter():
        label_id = group.attrib.get("data-label-id")
        if not label_id:
            continue
        text_elements = [element for element in group.iter() if local(element.tag) == "text"]
        visible = []
        for text in text_elements:
            lines = ["".join(line.itertext()) for line in list(text) if local(line.tag) == "tspan"]
            visible.append("\n".join(lines) if lines else "".join(text.itertext()))
        found[label_id] = "\n".join(visible)
    return found


def protected_pixel_check(source: Path, output: Path, editable: list[list[float]], tolerance: int, padding: int) -> dict[str, Any]:
    try:
        from PIL import Image, ImageChops
    except ImportError:
        return {"pass": None, "status": "not_run", "reason": "Pillow unavailable"}
    try:
        with Image.open(source) as source_image, Image.open(output) as output_image:
            source_image.load()
            output_image.load()
            if source_image.size != output_image.size:
                return {"pass": False, "status": "checked", "reason": "image dimensions changed",
                        "source_size": source_image.size, "output_size": output_image.size}
            size = source_image.size
            first = source_image.convert("RGB")
            second = output_image.convert("RGB")
            difference = ImageChops.difference(first, second)
            if tolerance:
                difference = difference.point(lambda value: 255 if value > tolerance else 0)
            allowed = Image.new("L", size, 0)
            from PIL import ImageDraw
            draw = ImageDraw.Draw(allowed)
            for x, y, width, height in editable:
                draw.rectangle((max(0, int(x) - padding), max(0, int(y) - padding),
                                min(size[0] - 1, int(x + width) + padding),
                                min(size[1] - 1, int(y + height) + padding)), fill=255)
            outside = ImageChops.invert(allowed)
            changed_outside = ImageChops.composite(difference, Image.new("RGB", size), outside)
            extrema = changed_outside.getextrema()
            changed = any(low != high for low, high in extrema)
            return {"pass": not changed, "status": "checked", "method": "RGB pixel difference outside declared edit rectangles",
                    "tolerance_per_channel": tolerance, "padding_px": padding,
                    "changed_outside": changed, "dimensions": size}
    except Exception as exc:
        return {"pass": False, "status": "failed", "reason": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--pixel-tolerance", type=int, default=0)
    parser.add_argument("--edit-padding", type=int, default=2)
    parser.add_argument("--allow-programmatic-test", action="store_true", help="Synthetic self-tests only")
    args = parser.parse_args()
    ledger_path = Path(args.ledger).resolve()
    ledger = load(ledger_path)
    work = ledger_path.parent
    output = Path(args.output_dir).resolve()
    checks: list[dict[str, Any]] = []

    def add(name: str, passed: bool | None, measured: Any) -> None:
        checks.append({"check": name, "pass": passed, "measured": measured})

    labels = ledger.get("labels", [])
    add("labels.nonempty", isinstance(labels, list) and bool(labels), len(labels) if isinstance(labels, list) else None)
    outputs = ledger.get("outputs", [])
    add("outputs.nonempty", isinstance(outputs, list) and bool(outputs), len(outputs) if isinstance(outputs, list) else None)
    required_languages = ledger.get("required_output_languages")
    if required_languages is not None:
        actual_languages = [item.get("language_version") for item in outputs]
        add("language_versions.exact", sorted(actual_languages) == sorted(required_languages) and
            len(actual_languages) == len(set(actual_languages)), {"required": required_languages, "actual": actual_languages})
    official_ok = ledger.get("official_model_called") is True
    add("official_model_called", official_ok or args.allow_programmatic_test,
        {"official_model_called": official_ok, "programmatic_test_mode": args.allow_programmatic_test})

    current_boxes: dict[str, list[float]] = {}
    for index, label in enumerate(labels if isinstance(labels, list) else []):
        lid = str(label.get("id", index))
        target = label.get("target")
        actual = label.get("actual")
        add(f"{lid}.exact_declared_text", isinstance(target, str) and actual == target,
            {"target": target, "actual": actual, "note": "declaration is not OCR"})
        add(f"{lid}.visual_check", label.get("visual_check", {}).get("status") == "passed", label.get("visual_check"))
        evidence = label.get("edit_evidence", {})
        evidence_ok = bool(evidence) and (args.allow_programmatic_test or evidence.get("mode") == "image_tool")
        add(f"{lid}.edit_evidence", evidence_ok, evidence)
        try:
            current = bbox(label.get("bbox"))
            current_boxes[lid] = current
            add(f"{lid}.bbox.valid", True, current)
            for protected_index, region in enumerate(ledger.get("protected_regions", [])):
                area = intersection_area(current, bbox(region))
                add(f"{lid}.protected[{protected_index}]", area == 0, {"overlap_area_px2": area})
        except Exception as exc:
            add(f"{lid}.bbox.valid", False, str(exc))
    ids = list(current_boxes)
    for left_index, left in enumerate(ids):
        for right in ids[left_index + 1:]:
            area = intersection_area(current_boxes[left], current_boxes[right])
            add(f"overlap.{left}.{right}", area == 0, {"overlap_area_px2": area})

    source_value = ledger.get("source_image")
    source = resolve(source_value, work, output)
    editable = []
    for region in ledger.get("allowed_edit_regions", []):
        try:
            editable.append(bbox(region))
        except ValueError as exc:
            add("allowed_edit_regions.valid", False, str(exc))
    for label in labels:
        for key in ("bbox_before", "bbox"):
            if label.get(key) is not None:
                try:
                    editable.append(bbox(label[key]))
                except ValueError:
                    pass
    for output_index, item in enumerate(outputs if isinstance(outputs, list) else []):
        value = item.get("path") if isinstance(item, dict) else item
        path = resolve(value, work, output)
        exists = path is not None and path.is_file() and path.stat().st_size > 0
        add(f"output[{output_index}].exists", exists, str(path) if path else None)
        if not exists:
            continue
        extracted: dict[str, str] = {}
        if path.suffix.lower() == ".svg":
            try:
                extracted = svg_labels(path)
                for label in labels:
                    lid = str(label.get("id"))
                    add(f"output[{output_index}].{lid}.visible_svg_text", extracted.get(lid) == label.get("target"),
                        {"extracted": extracted.get(lid), "target": label.get("target"), "method": "XML visible text/tspan extraction"})
            except Exception as exc:
                add(f"output[{output_index}].svg_parse", False, f"{type(exc).__name__}: {exc}")
        else:
            try:
                from PIL import Image
                with Image.open(path) as image:
                    image.load()
                    dimensions = image.size
                add(f"output[{output_index}].decode", True, {"dimensions": dimensions})
                for lid, current in current_boxes.items():
                    x, y, width, height = current
                    inside = x + width <= dimensions[0] and y + height <= dimensions[1]
                    add(f"output[{output_index}].{lid}.inside_canvas", inside, current)
            except ImportError:
                add(f"output[{output_index}].decode", None, "Pillow unavailable; image content not decoded")
            except Exception as exc:
                add(f"output[{output_index}].decode", False, f"{type(exc).__name__}: {exc}")
        if source is not None and source.exists() and path.suffix.lower() != ".svg" and source.suffix.lower() != ".svg":
            measured = protected_pixel_check(source, path, editable, args.pixel_tolerance, args.edit_padding)
            add(f"output[{output_index}].non_target_pixels", measured.get("pass"), measured)
        else:
            add(f"output[{output_index}].non_target_pixels", None,
                {"status": "not_run", "reason": "source/output not both raster images"})

    ocr = ledger.get("ocr", {"status": "not_run"})
    add("ocr.status_truthful", ocr.get("status") in {"not_run", "failed", "passed", "completed"}, ocr)
    failed = [check for check in checks if check["pass"] is False]
    unrun = [check for check in checks if check["pass"] is None]
    report = {"all_pass": not failed and not unrun, "checks": checks,
              "summary": {"passed": sum(check["pass"] is True for check in checks),
                          "failed": len(failed), "not_run": len(unrun)},
              "scope": "Declared raster text is not OCR. Geometry and protected pixels do not prove all scientific relations unchanged.",
              "programmatic_test_mode": args.allow_programmatic_test}
    dump(Path(args.report), report)
    print(json.dumps(report["summary"] | {"all_pass": report["all_pass"], "report": args.report}, ensure_ascii=False))
    return 0 if report["all_pass"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
