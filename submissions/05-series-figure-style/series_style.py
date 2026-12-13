#!/usr/bin/env python3
"""Initialize, technically audit, and finalize G01 series-figure deliveries.

This program deliberately does not generate scientific artwork. Official cases must
use the image tools discovered in environment/resources.yaml as directed by SKILL.md.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


def load_json(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def dump_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def case_id(case: dict[str, Any]) -> Any:
    for key in ("case_id", "id", "caseId"):
        if key in case:
            return case[key]
    raise ValueError("case JSON has no case_id, id, or caseId")


def command_init(args: argparse.Namespace) -> int:
    case = load_json(args.case)
    work = Path(args.work)
    work.mkdir(parents=True, exist_ok=True)
    figures = case.get("figures", case.get("figure_inputs", []))
    if isinstance(figures, dict):
        figures = [{"figure_id": key, "input": value} for key, value in figures.items()]
    manifest = {
        "schema_version": "1.0",
        "case_id": case_id(case),
        "scientific_inventory_completed": False,
        "figures": [],
    }
    for index, item in enumerate(figures if isinstance(figures, list) else []):
        if not isinstance(item, dict):
            item = {"input": item}
        manifest["figures"].append({
            "figure_id": str(item.get("figure_id", item.get("id", f"figure_{index + 1:02d}"))),
            "input": item.get("path", item.get("input", item.get("file"))),
            "operation": item.get("operation", "unify"),
            "orientation": None,
            "objects": [],
            "nodes": [],
            "edges": [],
            "preserved_text": [],
            "generation": {"status": "not_run", "tool": None, "raw_output": None, "prompt_path": None},
            "svg": None,
            "png": None,
            "visual_scientific_check": {"status": "not_run", "notes": ""},
        })
    mapping = {
        "schema_version": "1.0", "case_id": case_id(case), "version": "unconfirmed",
        "source": "case-derived; no inferred scientific identities", "assets": [],
    }
    style = {
        "schema_version": "1.0", "case_id": case_id(case), "version": "unconfirmed",
        "source": "copy case rules; replace nulls before generation",
        "palette": {}, "typography": {"font_family": None, "sizes_pt": {}, "weights": {}},
        "strokes": {}, "nodes": {}, "arrows": {}, "icons": {},
        "background": None, "spacing": {}, "effects": {},
    }
    supplied_mapping = case.get("asset_mapping")
    supplied_style = case.get("style_config", case.get("style"))
    if isinstance(supplied_mapping, dict):
        mapping = copy.deepcopy(supplied_mapping)
    if isinstance(supplied_style, dict):
        style = copy.deepcopy(supplied_style)
    for name, value in (("figure_manifest.json", manifest), ("asset_mapping.json", mapping), ("style_config.json", style)):
        path = work / name
        if path.exists():
            raise FileExistsError(f"refusing to overwrite existing working file: {path}")
        dump_json(path, value)
    (work / "generation").mkdir(exist_ok=True)
    print(f"Initialized templates in {work}; fill all scientific fields from the case before generation.")
    return 0


def png_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as handle:
        header = handle.read(24)
    if len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        raise ValueError("not a PNG with a valid signature/IHDR")
    return struct.unpack(">II", header[16:24])


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def svg_inventory(path: Path) -> dict[str, Any]:
    root = ET.parse(path).getroot()
    if local_name(root.tag) != "svg":
        raise ValueError("root element is not svg")
    counts: dict[str, int] = {}
    texts: list[str] = []
    for element in root.iter():
        name = local_name(element.tag)
        counts[name] = counts.get(name, 0) + 1
        if name == "text":
            texts.append("".join(element.itertext()))
    vector_count = sum(counts.get(name, 0) for name in
                       ("path", "rect", "circle", "ellipse", "polygon", "polyline", "line", "text"))
    return {
        "width": root.get("width"), "height": root.get("height"), "viewBox": root.get("viewBox"),
        "element_counts": counts, "editable_vector_elements": vector_count,
        "text": texts, "embedded_images": counts.get("image", 0),
    }


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def resolve_file(base: Path, output_dir: Path, value: Any) -> Path | None:
    if not value or not isinstance(value, str):
        return None
    candidate = Path(value)
    if candidate.is_absolute():
        return candidate
    in_output = output_dir / candidate
    if in_output.exists():
        return in_output
    return base / candidate


def command_audit(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest).resolve()
    manifest = load_json(manifest_path)
    output_dir = Path(args.output_dir).resolve()
    checks: list[dict[str, Any]] = []

    def add(name: str, passed: bool, detail: Any) -> None:
        checks.append({"check": name, "pass": bool(passed), "detail": detail})

    figures = manifest.get("figures")
    add("manifest.figures", isinstance(figures, list) and bool(figures), "nonempty figure list required")
    add("scientific_inventory_completed", manifest.get("scientific_inventory_completed") is True,
        "must be true only after the source scientific inventory is complete")
    for index, figure in enumerate(figures if isinstance(figures, list) else []):
        fid = str(figure.get("figure_id", index))
        generation = figure.get("generation", {})
        generation_ok = generation.get("status") == "succeeded" and bool(generation.get("tool"))
        if not args.allow_programmatic_test:
            generation_ok = generation_ok and generation.get("mode") == "image_tool"
        add(f"{fid}.real_generation", generation_ok, generation)
        raw = resolve_file(manifest_path.parent, output_dir, generation.get("raw_output"))
        add(f"{fid}.generation_evidence", raw is not None and raw.is_file(), str(raw) if raw else None)
        visual = figure.get("visual_scientific_check", {})
        add(f"{fid}.visual_scientific_check", visual.get("status") == "passed", visual)
        inventories: dict[str, Any] = {}
        for kind in ("svg", "png"):
            path = resolve_file(manifest_path.parent, output_dir, figure.get(kind))
            ok = path is not None and path.is_file() and path.stat().st_size > 0
            add(f"{fid}.{kind}.exists", ok, str(path) if path else None)
            if not ok:
                continue
            try:
                if kind == "svg":
                    inventory = svg_inventory(path)
                    inventories[kind] = inventory
                    add(f"{fid}.svg.editable", inventory["editable_vector_elements"] > 0 and not (
                        inventory["embedded_images"] == 1 and inventory["editable_vector_elements"] == 0), inventory)
                else:
                    width, height = png_size(path)
                    inventories[kind] = {"width": width, "height": height}
                    add(f"{fid}.png.decodable_header", width > 0 and height > 0, inventories[kind])
                    try:
                        from PIL import Image
                        with Image.open(path) as image:
                            image.load()
                        add(f"{fid}.png.full_decode", True, "Pillow decoded all pixels")
                    except ImportError:
                        add(f"{fid}.png.full_decode", True, "Pillow unavailable; valid PNG signature/IHDR only")
            except Exception as exc:
                add(f"{fid}.{kind}.parse", False, f"{type(exc).__name__}: {exc}")
        svg_text = " ".join(normalize_text(text) for text in inventories.get("svg", {}).get("text", []))
        for text_index, required in enumerate(figure.get("preserved_text", [])):
            add(f"{fid}.text[{text_index}]", normalize_text(str(required)) in svg_text, required)
        for object_index, obj in enumerate(figure.get("objects", [])):
            expected = obj.get("expected_count")
            observed = obj.get("observed_count")
            add(f"{fid}.object[{object_index}].count", expected is not None and expected == observed,
                {"object_id": obj.get("object_id"), "asset_id": obj.get("asset_id"), "expected": expected, "observed": observed})
        add(f"{fid}.nodes_recorded", isinstance(figure.get("nodes"), list), "nodes must be inventoried; empty means genuinely none")
        add(f"{fid}.edges_recorded", isinstance(figure.get("edges"), list), "edges/directions must be inventoried; empty means genuinely none")
    report = {
        "all_pass": all(item["pass"] for item in checks), "checks": checks,
        "scope": "technical checks plus explicitly declared visual observations; not autonomous topology/OCR verification",
        "programmatic_test_mode": args.allow_programmatic_test,
    }
    dump_json(Path(args.report), report)
    print(json.dumps({"all_pass": report["all_pass"], "checks": len(checks), "report": args.report}, ensure_ascii=False))
    return 0 if report["all_pass"] else 1


def set_dotted(target: dict[str, Any], dotted: str, value: Any) -> None:
    parts = dotted.split(".")
    if not all(parts):
        raise ValueError(f"invalid field path: {dotted}")
    cursor = target
    for part in parts[:-1]:
        existing = cursor.setdefault(part, {})
        if existing is None:
            existing = {}
            cursor[part] = existing
        if not isinstance(existing, dict):
            raise ValueError(f"field path collides with scalar: {dotted}")
        cursor = existing
    cursor[parts[-1]] = value


def get_dotted(value: Any, dotted: str) -> Any:
    cursor = value
    for part in dotted.split("."):
        if not isinstance(cursor, dict) or part not in cursor:
            raise KeyError(dotted)
        cursor = cursor[part]
    return cursor


def contract_required(contract: Any, prefix: str = "") -> list[str]:
    """Return required dotted paths for common JSON-schema and compact contracts."""
    if contract is None:
        return []
    if isinstance(contract, list):
        paths = []
        for item in contract:
            if isinstance(item, str):
                paths.append(prefix + item)
            elif isinstance(item, dict) and (item.get("name") or item.get("field")):
                paths.append(prefix + str(item.get("name", item.get("field"))))
        return paths
    if not isinstance(contract, dict):
        return []
    if "properties" in contract or "required" in contract:
        required = contract.get("required", [])
        properties = contract.get("properties", {})
        paths: list[str] = []
        for name in required:
            path = f"{prefix}{name}"
            paths.append(path)
            sub = properties.get(name, {}) if isinstance(properties, dict) else {}
            if isinstance(sub, dict) and sub.get("type") == "object":
                paths.extend(contract_required(sub, path + "."))
        return paths
    fields = contract.get("fields")
    if fields is not None:
        return contract_required(fields, prefix)
    # Compact mapping: every declared field is mandatory unless marked optional.
    paths = []
    for name, spec in contract.items():
        if name in {"description", "$schema", "title", "additionalProperties"}:
            continue
        if isinstance(spec, dict) and spec.get("required") is False:
            continue
        path = f"{prefix}{name}"
        paths.append(path)
        if isinstance(spec, dict) and spec.get("type") == "object":
            paths.extend(contract_required(spec, path + "."))
    return paths


def command_result(args: argparse.Namespace) -> int:
    case = load_json(args.case)
    output_dir = Path(args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest = load_json(args.manifest)
    result: dict[str, Any] = {
        "case_id": case_id(case), "status": args.status,
        "figures": [figure.get("svg") for figure in manifest.get("figures", [])],
        "asset_mapping": "asset_mapping.json", "style_config": "style_config.json",
    }
    for assignment in args.field:
        key, separator, raw = assignment.partition("=")
        if not separator:
            raise ValueError(f"--field requires key=JSON-value: {assignment}")
        set_dotted(result, key, json.loads(raw))
    for assignment in args.field_string:
        key, separator, value = assignment.partition("=")
        if not separator:
            raise ValueError(f"--field-string requires key=value: {assignment}")
        set_dotted(result, key, value)
    missing: list[str] = []
    contract = case.get("output_contract", case.get("outputContract"))
    required = contract_required(contract)
    for path in required:
        try:
            value = get_dotted(result, path)
            if value is None:
                missing.append(path)
        except KeyError:
            missing.append(path)
    if args.status == "completed":
        for relative in ("asset_mapping.json", "style_config.json"):
            if not (output_dir / relative).is_file():
                missing.append("file:" + relative)
        audit_candidates = [Path(args.manifest).resolve().parent / "technical_audit.json", output_dir / "technical_audit.json"]
        audit_path = next((path for path in audit_candidates if path.is_file()), audit_candidates[0])
        try:
            audit = load_json(audit_path)
            if audit.get("all_pass") is not True or (audit.get("programmatic_test_mode") is True and not args.allow_programmatic_test):
                missing.append("verification:technical_audit.all_pass")
        except Exception:
            missing.append("verification:technical_audit.all_pass")
        if missing:
            raise ValueError("missing output_contract fields/files or completed verification: " + ", ".join(sorted(set(missing))))
    else:
        # Partial/failed deliveries still contain every declared field; nulls are explicit and explained.
        for path in sorted(set(missing), key=lambda item: item.count("."), reverse=True):
            if not path.startswith("file:"):
                set_dotted(result, path, None)
        result["unfilled_contract_fields"] = sorted(set(missing))
        result["limitations"] = list(result.get("limitations", [])) + [
            "Incomplete delivery: listed fields/files or verification requirements remain unresolved."]
    dump_json(output_dir / "result.json", result)
    print(f"Wrote {output_dir / 'result.json'} with {len(required)} contract-required paths checked.")
    return 0


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description=__doc__)
    sub = root.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("--case", required=True)
    init.add_argument("--work", required=True)
    init.set_defaults(func=command_init)
    audit = sub.add_parser("audit")
    audit.add_argument("--manifest", required=True)
    audit.add_argument("--output-dir", required=True)
    audit.add_argument("--report", required=True)
    audit.add_argument("--allow-programmatic-test", action="store_true", help="Only for synthetic self-tests, never official delivery")
    audit.set_defaults(func=command_audit)
    result = sub.add_parser("result")
    result.add_argument("--case", required=True)
    result.add_argument("--output-dir", required=True)
    result.add_argument("--manifest", required=True)
    result.add_argument("--status", choices=("completed", "partial", "failed"), required=True)
    result.add_argument("--field", action="append", default=[])
    result.add_argument("--field-string", action="append", default=[])
    result.add_argument("--allow-programmatic-test", action="store_true", help="Only for synthetic self-tests, never official delivery")
    result.set_defaults(func=command_result)
    return root


def main() -> int:
    args = parser().parse_args()
    try:
        return args.func(args)
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
