#!/usr/bin/env python3
"""Write result.json only when all case output_contract required paths exist."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any


def load(path: str | Path) -> Any:
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


RESERVED_KEYS = {"status", "case_id"}


def set_path(result: dict[str, Any], path: str, value: Any) -> None:
    parts = path.split(".")
    if not all(parts):
        raise ValueError(path)
    if parts[0] in RESERVED_KEYS:
        raise ValueError(f"reserved gate key cannot be overridden via --field: {parts[0]}")
    cursor = result
    for part in parts[:-1]:
        existing = cursor.setdefault(part, {})
        if existing is None:
            existing = {}
            cursor[part] = existing
        if not isinstance(existing, dict):
            raise ValueError(f"scalar/object field collision: {path}")
        cursor = existing
    cursor[parts[-1]] = value


def get_path(result: dict[str, Any], path: str) -> Any:
    cursor: Any = result
    for part in path.split("."):
        if not isinstance(cursor, dict) or part not in cursor:
            raise KeyError(path)
        cursor = cursor[part]
    return cursor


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
    if "properties" in contract or "required" in contract:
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--status", choices=("completed", "partial", "failed"), required=True)
    parser.add_argument("--field", action="append", default=[], help="dotted.path=JSON value")
    parser.add_argument("--field-string", action="append", default=[], help="dotted.path=plain string")
    args = parser.parse_args()
    case = load(args.case)
    identifier = next((case[key] for key in ("case_id", "id", "caseId") if key in case), None)
    if identifier is None:
        raise ValueError("case has no case_id/id/caseId")
    result: dict[str, Any] = {"case_id": identifier, "status": args.status}
    for assignment in args.field:
        key, separator, raw = assignment.partition("=")
        if not separator:
            raise ValueError(f"expected path=JSON: {assignment}")
        set_path(result, key, json.loads(raw))
    for assignment in args.field_string:
        key, separator, value = assignment.partition("=")
        if not separator:
            raise ValueError(f"expected path=value: {assignment}")
        set_path(result, key, value)
    required = required_paths(case.get("output_contract", case.get("outputContract")))
    output = Path(args.output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    missing = []
    for path in required:
        try:
            if get_path(result, path) is None:
                missing.append(path)
        except KeyError:
            missing.append(path)
    if args.status == "completed":
        audit_path = output / "label_audit.json"
        ledger_path = output / "label_ledger.json"
        try:
            audit = load(audit_path)
            if audit.get("all_pass") is not True or audit.get("programmatic_test_mode") is True:
                missing.append("verification:label_audit.all_pass")
            if audit.get("case_id") != identifier:
                missing.append("verification:label_audit.case_id")
            if ledger_path.is_file():
                ledger_sha = hashlib.sha256(ledger_path.read_bytes()).hexdigest()
                if audit.get("ledger_sha256") != ledger_sha:
                    missing.append("verification:label_audit.freshness")
            else:
                missing.append("verification:label_ledger.exists")
            checks = {item.get("check"): item.get("pass") for item in audit.get("checks", [])}
            if checks.get("human_visual_review") is not True:
                missing.append("verification:human_visual_review")
            if checks.get("official_model_called") is not True:
                missing.append("verification:official_model_called")
            binding = [value for key, value in checks.items() if key.endswith(".target_matches_case")]
            if not binding or not all(value is True for value in binding):
                missing.append("verification:target_matches_case")
            for key, value in checks.items():
                if key == "language_versions.match_case" and value is not True:
                    missing.append("verification:language_versions.match_case")
        except Exception:
            missing.append("verification:label_audit.all_pass")
        images = result.get("images")
        if not isinstance(images, list) or not images or not all(isinstance(item, str) for item in images):
            missing.append("verification:images.nonempty_list")
        else:
            try:
                audit = load(audit_path)
            except Exception:
                audit = {}
            recorded = audit.get("output_sha256", {})
            for image in images:
                candidate = Path(image) if Path(image).is_absolute() else output / image
                if not candidate.is_file():
                    missing.append(f"verification:image_exists:{image}")
                    continue
                current = hashlib.sha256(candidate.read_bytes()).hexdigest()
                if recorded.get(image) != current:
                    missing.append(f"verification:image_freshness:{image}")
            try:
                ledger = load(ledger_path)
                audited = {item.get("path") for item in ledger.get("outputs", []) if isinstance(item, dict)}
                if audited != set(images):
                    missing.append("verification:images.match_audited_outputs")
                recorded_refs = audit.get("reference_sha256", {})
                for label in ledger.get("labels", []):
                    lid = str(label.get("id"))
                    ref = label.get("text_layer_reference")
                    if not ref:
                        continue
                    ref_path = Path(ref) if Path(ref).is_absolute() else output / ref
                    if not ref_path.is_file() or recorded_refs.get(lid) != hashlib.sha256(ref_path.read_bytes()).hexdigest():
                        missing.append(f"verification:reference_freshness:{lid}")
            except Exception:
                missing.append("verification:images.match_audited_outputs")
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
