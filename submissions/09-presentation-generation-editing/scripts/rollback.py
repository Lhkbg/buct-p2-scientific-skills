#!/usr/bin/env python3
"""Register a rollback as a new current version and invalidate stale delivery evidence."""
import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
from pathlib import Path


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            digest.update(block)
    return digest.hexdigest()


def dump(path, value):
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def atomic_copy(source, destination):
    temporary = destination.with_name(destination.name + ".tmp")
    shutil.copy2(source, temporary)
    os.replace(temporary, destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", required=True, help="Destination pptx, e.g. /app/output/presentation.pptx")
    args = parser.parse_args()
    manifest_path = Path(args.manifest).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    matches = [version for version in manifest.get("versions", []) if version.get("version") == args.version]
    if not matches:
        raise SystemExit(f"Version not found: {args.version}")
    selected = matches[0]
    source = Path(selected["path"])
    if not source.is_absolute():
        source = manifest_path.parent / source
    source = source.resolve()
    if not source.is_file() or sha256(source) != selected["sha256"]:
        raise SystemExit("Version checksum mismatch; refusing rollback")
    destination = Path(args.output).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    timestamp = dt.datetime.now(dt.timezone.utc)
    backup = None
    if destination.exists():
        suffix = timestamp.strftime("%Y%m%dT%H%M%S%fZ")
        backup = destination.with_name(destination.stem + ".before-rollback-" + suffix + destination.suffix)
        atomic_copy(destination, backup)
    previous = manifest.get("current")
    used = {version.get("version") for version in manifest.get("versions", [])}
    index = 1
    while f"v{index:03d}_rollback" in used:
        index += 1
    label = f"v{index:03d}_rollback"
    rollback_version = manifest_path.parent / f"{label}.pptx"
    atomic_copy(source, rollback_version)
    atomic_copy(rollback_version, destination)
    entry = {"version": label, "path": str(rollback_version), "sha256": sha256(rollback_version),
             "created_at": timestamp.isoformat(), "parent": previous,
             "changes": [{"action": "rollback_to", "version": args.version}]}
    manifest["versions"] = manifest.get("versions", []) + [entry]
    manifest["current"] = label
    dump(manifest_path, manifest)
    root = destination.parent
    result_path = root / "result.json"
    if result_path.is_file():
        result = json.loads(result_path.read_text(encoding="utf-8"))
        result["status"] = "partial"
        result["run_state"] = "partial_gates_open"
        result["visual_inspection"] = {"status": "stale_after_rollback", "record": None}
        result["uncertainties"] = list(result.get("uncertainties", [])) + [
            f"Rollback {label} requires fresh rendering, scientific review and visual confirmation."]
        if isinstance(result.get("delivery_summary"), dict):
            result["delivery_summary"]["status"] = "partial"
            result["delivery_summary"]["unresolved"] = list(result["uncertainties"])
        dump(result_path, result)
    validation_path = root / "evidence/validation.json"
    if validation_path.is_file():
        validation = json.loads(validation_path.read_text(encoding="utf-8"))
        validation["technical_completion_ready"] = False
        validation["visual_confirmation"] = "stale_after_rollback"
        dump(validation_path, validation)
    render_path = root / "evidence/render_report.json"
    if render_path.is_file():
        render = json.loads(render_path.read_text(encoding="utf-8"))
        render["status"] = "stale_after_rollback"
        render["stale_reason"] = "Preview files belong to the pre-rollback deck; render this exact PPTX again."
        render["pptx_sha256"] = sha256(destination)
        render["pdf"] = None
        render["pngs"] = []
        dump(render_path, render)
    record = {"rolled_back_to": args.version, "new_version": label, "parent": previous,
              "source": str(source), "destination": str(destination), "backup": str(backup) if backup else None,
              "sha256": sha256(destination), "rolled_back_at": timestamp.isoformat(),
              "history_preserved": True, "visual_confirmation": "invalidated"}
    dump(root / "evidence/rollback_record.json", record)
    print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    main()
