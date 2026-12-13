#!/usr/bin/env python3
"""Create S06 result.json with explicit values for every output_contract path."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def load(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def required_paths(contract: Any, prefix: str = "") -> list[str]:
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
    if "required" in contract or "properties" in contract:
        properties = contract.get("properties", {})
        paths = []
        for name in contract.get("required", []):
            path = prefix + str(name)
            paths.append(path)
            spec = properties.get(name, {}) if isinstance(properties, dict) else {}
            if isinstance(spec, dict) and spec.get("type") == "object":
                paths.extend(required_paths(spec, path + "."))
        return paths
    if "fields" in contract:
        return required_paths(contract["fields"], prefix)
    paths = []
    for name, spec in contract.items():
        if name in {"description", "title", "$schema", "additionalProperties"}:
            continue
        if isinstance(spec, dict) and spec.get("required") is False:
            continue
        path = prefix + str(name)
        paths.append(path)
        if isinstance(spec, dict) and spec.get("type") == "object":
            paths.extend(required_paths(spec, path + "."))
    return paths


def set_path(result: dict[str, Any], path: str, value: Any) -> None:
    parts = path.split(".")
    if not all(parts):
        raise ValueError(path)
    cursor = result
    for part in parts[:-1]:
        existing = cursor.setdefault(part, {})
        if existing is None:
            existing = {}
            cursor[part] = existing
        if not isinstance(existing, dict):
            raise ValueError(f"field collision: {path}")
        cursor = existing
    cursor[parts[-1]] = value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--status", choices=("completed", "partial", "failed"), required=True)
    parser.add_argument("--field", action="append", default=[], help="path=JSON value")
    parser.add_argument("--field-string", action="append", default=[], help="path=plain string")
    parser.add_argument("--visual-reviewed", action="store_true", help="Only after actually viewing the final artwork/rendered preview")
    args = parser.parse_args()
    case = load(args.case)
    identifier = next((case[key] for key in ("case_id", "id", "caseId") if key in case), None)
    if identifier is None:
        raise ValueError("case JSON lacks case_id/id/caseId")
    result: dict[str, Any] = {"case_id": identifier, "status": args.status}
    for item in args.field:
        key, separator, raw = item.partition("=")
        if not separator:
            raise ValueError(f"expected path=JSON: {item}")
        set_path(result, key, json.loads(raw))
    for item in args.field_string:
        key, separator, value = item.partition("=")
        if not separator:
            raise ValueError(f"expected path=value: {item}")
        set_path(result, key, value)
    required = required_paths(case.get("output_contract", case.get("outputContract")))
    output = Path(args.output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    missing = []
    for path in required:
        cursor: Any = result
        try:
            for part in path.split("."):
                cursor = cursor[part]
            if cursor is None:
                missing.append(path)
        except (KeyError, TypeError):
            missing.append(path)
    preflight_path = output / "preflight.json"
    if args.visual_reviewed and preflight_path.is_file():
        preflight = load(preflight_path)
        preflight["visual_inspection"] = {"status": "reviewed_by_agent", "explicit_confirmation": True}
        with preflight_path.open("w", encoding="utf-8") as handle:
            json.dump(preflight, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    result["visual_inspection"] = {"status": "reviewed_by_agent" if args.visual_reviewed else "not_confirmed"}
    if args.status == "completed":
        try:
            if load(preflight_path).get("all_pass") is not True:
                missing.append("verification:preflight.all_pass")
        except Exception:
            missing.append("verification:preflight.all_pass")
        if not args.visual_reviewed:
            missing.append("verification:visual_review")
        if missing:
            raise ValueError("missing output_contract required paths or completed verification: " + ", ".join(missing))
    else:
        for field in sorted(set(missing), key=lambda item: item.count("."), reverse=True):
            if not field.startswith("verification:"):
                set_path(result, field, None)
        result["unfilled_contract_fields"] = sorted(set(missing))
        result["limitations"] = list(result.get("limitations", [])) + ["Incomplete delivery; unresolved fields or verification are explicitly listed."]
    path = output / "result.json"
    with path.open("w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(f"Wrote {path}; checked {len(required)} required paths.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(2)
