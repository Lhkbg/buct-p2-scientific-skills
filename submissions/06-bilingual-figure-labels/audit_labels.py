#!/usr/bin/env python3
"""Audit exact labels, geometry, protected regions, versions, evidence and pixels for G04.

Raster text is verified against the sha-bound reference that render_labels.py produced
by independently re-rendering the given target; the reference hash and bbox⊆container
are checked so a swapped reference or shrunk bbox cannot hollow out the proof. A human
visual review and case-target binding are required separately before `completed`.
"""
from __future__ import annotations

import argparse
import hashlib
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


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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


def contains(outer: list[float], inner: list[float]) -> bool:
    ox, oy, ow, oh = outer
    ix, iy, iw, ih = inner
    return ix >= ox and iy >= oy and ix + iw <= ox + ow + 0.5 and iy + ih <= oy + oh + 0.5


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


def protected_pixel_check(source: Path, output: Path, editable: list[list[float]],
                          protected: list[list[float]], tolerance: int, padding: int) -> dict[str, Any]:
    try:
        from PIL import Image, ImageChops, ImageDraw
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
            difference = ImageChops.difference(source_image.convert("RGB"), output_image.convert("RGB"))
            if tolerance:
                difference = difference.point(lambda value: 255 if value > tolerance else 0)
            allowed = Image.new("L", size, 0)
            draw = ImageDraw.Draw(allowed)
            for x, y, width, height in editable:
                draw.rectangle((max(0, int(x) - padding), max(0, int(y) - padding),
                                min(size[0] - 1, int(x + width) - 1 + padding),
                                min(size[1] - 1, int(y + height) - 1 + padding)), fill=255)
            for x, y, width, height in protected:
                draw.rectangle((max(0, int(x)), max(0, int(y)),
                                min(size[0] - 1, int(x + width) - 1),
                                min(size[1] - 1, int(y + height) - 1)), fill=0)
            outside = ImageChops.invert(allowed)
            changed_outside = ImageChops.composite(difference, Image.new("RGB", size), outside)
            changed = any(high != 0 for _, high in changed_outside.getextrema())
            return {"pass": not changed, "status": "checked",
                    "method": "RGB pixel difference outside declared edit rectangles and inside protected regions",
                    "tolerance_per_channel": tolerance, "padding_px": padding,
                    "changed_outside": changed, "dimensions": size}
    except Exception as exc:
        return {"pass": False, "status": "failed", "reason": f"{type(exc).__name__}: {exc}"}


def case_targets(case: Any) -> dict[str, str]:
    targets: dict[str, str] = {}
    if not isinstance(case, dict):
        return targets
    for key in ("labels", "targets", "label_corrections", "bilingual_table"):
        value = case.get(key)
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict) and item.get("id") is not None and item.get("target") is not None:
                    targets[str(item["id"])] = str(item["target"])
        elif isinstance(value, dict):
            for lid, target in value.items():
                if isinstance(target, str):
                    targets[str(lid)] = target
    return targets


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--case", help="optional case.json to bind targets and required languages")
    parser.add_argument("--pixel-tolerance", type=int, default=0)
    parser.add_argument("--edit-padding", type=int, default=0)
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
    actual_languages = [item.get("language_version") for item in outputs if isinstance(item, dict)]
    add("language_versions.exact", isinstance(required_languages, list) and bool(required_languages) and
        sorted(actual_languages) == sorted(required_languages) and len(actual_languages) == len(set(actual_languages)),
        {"required": required_languages, "actual": actual_languages})
    official_ok = ledger.get("official_model_called") is True
    add("official_model_called", official_ok or args.allow_programmatic_test,
        {"official_model_called": official_ok, "programmatic_test_mode": args.allow_programmatic_test})
    human_review = ledger.get("human_visual_review") is True
    add("human_visual_review", human_review or args.allow_programmatic_test, {"human_visual_review": human_review})

    case = load(args.case) if args.case else None
    targets = case_targets(case) if case else {}
    if case is not None:
        case_languages = case.get("required_output_languages") or case.get("language_version")
        if isinstance(case_languages, str):
            case_languages = [case_languages]
        if case_languages:
            add("language_versions.match_case", sorted(actual_languages) == sorted(case_languages),
                {"case": case_languages, "actual": actual_languages})
        else:
            add("language_versions.match_case", None, {"status": "not_run", "reason": "case has no language requirement"})

    protected = [bbox(region) for region in ledger.get("protected_regions", [])]
    current_boxes: dict[str, list[float]] = {}
    containers: dict[str, list[float]] = {}
    for index, label in enumerate(labels if isinstance(labels, list) else []):
        lid = str(label.get("id", index))
        target = label.get("target")
        add(f"{lid}.exact_declared_text", isinstance(target, str) and label.get("actual") == target,
            {"target": target, "actual": label.get("actual"), "note": "declaration is not OCR"})
        if case is not None:
            if targets:
                add(f"{lid}.target_matches_case", lid in targets and targets[lid] == target,
                    {"case_target": targets.get(lid), "ledger_target": target})
            else:
                add(f"{lid}.target_matches_case", None,
                    {"status": "not_run", "reason": "case target table not parseable; binding required for completed"})
        visual = label.get("visual_check", {})
        visual_ok = (visual.get("status") == "passed" and human_review) or (
            args.allow_programmatic_test and str(visual.get("method", "")).startswith("deterministic"))
        add(f"{lid}.visual_check", visual_ok, visual)
        evidence = label.get("edit_evidence", {})
        accepted_modes = {"image_tool", "text_layer_composite", "image_tool+text_layer"}
        if args.allow_programmatic_test:
            evidence_ok = bool(evidence)
        else:
            evidence_path = resolve(evidence.get("model_evidence"), work, output)
            evidence_ok = (official_ok and evidence.get("mode") in accepted_modes and
                           evidence.get("background") == "model_inpainted" and
                           evidence_path is not None and evidence_path.is_file())
        add(f"{lid}.edit_evidence", evidence_ok, evidence)
        try:
            container = bbox(label.get("container"))
            containers[lid] = container
            add(f"{lid}.container.valid", True, container)
            for pindex, region in enumerate(protected):
                add(f"{lid}.container_protected[{pindex}]", intersection_area(container, region) == 0,
                    {"overlap_area_px2": intersection_area(container, region)})
            current = bbox(label.get("bbox"))
            current_boxes[lid] = current
            add(f"{lid}.bbox.valid", True, current)
            add(f"{lid}.bbox_within_container", contains(container, current), {"container": container, "bbox": current})
            for pindex, region in enumerate(protected):
                add(f"{lid}.protected[{pindex}]", intersection_area(current, region) == 0,
                    {"overlap_area_px2": intersection_area(current, region)})
        except Exception as exc:
            add(f"{lid}.bbox.valid", False, str(exc))
    ids = list(current_boxes)
    for left_index, left in enumerate(ids):
        for right in ids[left_index + 1:]:
            add(f"overlap.{left}.{right}", intersection_area(current_boxes[left], current_boxes[right]) == 0,
                {"overlap_area_px2": intersection_area(current_boxes[left], current_boxes[right])})

    source = resolve(ledger.get("source_image"), work, output)
    editable = []
    for region in ledger.get("allowed_edit_regions", []):
        try:
            editable.append(bbox(region))
        except ValueError as exc:
            add("allowed_edit_regions.valid", False, str(exc))
    for region in editable:
        for pindex, protected_region in enumerate(protected):
            add(f"allowed_edit[{pindex}].protected", intersection_area(region, protected_region) == 0,
                {"overlap_area_px2": intersection_area(region, protected_region)})
    for output_index, item in enumerate(outputs if isinstance(outputs, list) else []):
        value = item.get("path") if isinstance(item, dict) else item
        path = resolve(value, work, output)
        exists = path is not None and path.is_file() and path.stat().st_size > 0
        add(f"output[{output_index}].exists", exists, str(path) if path else None)
        if not exists:
            continue
        if path.suffix.lower() == ".svg":
            try:
                extracted = svg_labels(path)
                for label in labels:
                    lid = str(label.get("id"))
                    add(f"output[{output_index}].{lid}.visible_svg_text", extracted.get(lid) == label.get("target"),
                        {"extracted": extracted.get(lid), "target": label.get("target")})
            except Exception as exc:
                add(f"output[{output_index}].svg_parse", False, f"{type(exc).__name__}: {exc}")
        else:
            try:
                from PIL import Image
                with Image.open(path) as image:
                    image.load()
                    dimensions = image.size
                add(f"output[{output_index}].decode", True, {"dimensions": dimensions})
                label_by_id = {str(item.get("id")): item for item in labels if isinstance(item, dict)}
                for lid, current in current_boxes.items():
                    x, y, width, height = current
                    add(f"output[{output_index}].{lid}.inside_canvas",
                        x + width <= dimensions[0] and y + height <= dimensions[1], current)
                    reference = resolve(label_by_id.get(lid, {}).get("text_layer_reference"), work, output)
                    expected_sha = label_by_id.get(lid, {}).get("text_layer_reference_sha256")
                    container = containers.get(lid)
                    if reference is None or not reference.is_file() or not expected_sha or container is None:
                        add(f"output[{output_index}].{lid}.raster_text_pixel_exact", False,
                            {"reason": "missing sha-bound reference or container; binding is mandatory"})
                        continue
                    if sha256(reference) != expected_sha:
                        add(f"output[{output_index}].{lid}.raster_text_pixel_exact", False,
                            {"reason": "reference sha256 does not match ledger binding"})
                        continue
                    try:
                        x, y, width, height = [int(round(v)) for v in container]
                        box = (max(0, x), max(0, y), min(dimensions[0], x + width), min(dimensions[1], y + height))
                        with Image.open(path) as delivered_handle, Image.open(reference) as reference_handle:
                            delivered_crop = delivered_handle.convert("RGB").crop(box)
                            reference_crop = reference_handle.convert("RGB").crop(box)
                            same = (delivered_crop.size == reference_crop.size and
                                    delivered_crop.tobytes() == reference_crop.tobytes())
                        add(f"output[{output_index}].{lid}.raster_text_pixel_exact", same,
                            {"method": "delivered full container vs sha-bound re-rendered target", "container": container})
                    except Exception as exc:
                        add(f"output[{output_index}].{lid}.raster_text_pixel_exact", False, f"{type(exc).__name__}: {exc}")
            except ImportError:
                add(f"output[{output_index}].decode", None, "Pillow unavailable")
            except Exception as exc:
                add(f"output[{output_index}].decode", False, f"{type(exc).__name__}: {exc}")
        if source is not None and source.exists() and path.suffix.lower() != ".svg" and source.suffix.lower() != ".svg":
            measured = protected_pixel_check(source, path, editable, protected, args.pixel_tolerance, args.edit_padding)
            add(f"output[{output_index}].non_target_pixels", measured.get("pass"), measured)
        else:
            add(f"output[{output_index}].non_target_pixels", None,
                {"status": "not_run", "reason": "source/output not both raster images"})

    verification = ledger.get("verification", {})
    if "non_target_identical" in verification:
        add("verification.non_target_identical", verification["non_target_identical"] is True, verification)
    ocr = ledger.get("ocr", {"status": "not_run"})
    add("ocr.status_truthful", ocr.get("status") in {"not_run", "failed", "passed", "completed"}, ocr)
    output_hashes: dict[str, str] = {}
    for item in outputs if isinstance(outputs, list) else []:
        value = item.get("path") if isinstance(item, dict) else item
        path = resolve(value, work, output)
        if path is not None and path.is_file():
            output_hashes[str(value)] = sha256(path)
    reference_hashes: dict[str, str] = {}
    for label in labels if isinstance(labels, list) else []:
        reference = resolve(label.get("text_layer_reference"), work, output)
        if reference is not None and reference.is_file():
            reference_hashes[str(label.get("id"))] = sha256(reference)
    failed = [check for check in checks if check["pass"] is False]
    unrun = [check for check in checks if check["pass"] is None]
    report = {"case_id": ledger.get("case_id"), "ledger_sha256": sha256(ledger_path),
              "output_sha256": output_hashes, "reference_sha256": reference_hashes,
              "all_pass": not failed and not unrun, "checks": checks,
              "summary": {"passed": sum(check["pass"] is True for check in checks),
                          "failed": len(failed), "not_run": len(unrun)},
              "scope": "Pixel and geometry checks do not prove all scientific relations; human visual review and case-target binding are separate gates.",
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
