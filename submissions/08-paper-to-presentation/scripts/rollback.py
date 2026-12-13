#!/usr/bin/env python3
"""Restore an immutable version without deleting the version history."""
import argparse
import datetime as dt
import hashlib
import json
import shutil
from pathlib import Path


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            h.update(block)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", required=True, help="Destination pptx, e.g. /app/output/presentation.pptx")
    args = parser.parse_args()
    manifest_path = Path(args.manifest).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    matches = [v for v in manifest.get("versions", []) if v.get("version") == args.version]
    if not matches:
        raise SystemExit(f"Version not found: {args.version}")
    source = Path(matches[0]["path"]).resolve()
    if sha256(source) != matches[0]["sha256"]:
        raise SystemExit("Version checksum mismatch; refusing rollback")
    destination = Path(args.output).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        backup = destination.with_name(destination.stem + ".before-rollback" + destination.suffix)
        shutil.copy2(destination, backup)
    shutil.copy2(source, destination)
    record = {"rolled_back_to": args.version, "source": str(source), "destination": str(destination),
              "sha256": sha256(destination), "rolled_back_at": dt.datetime.now(dt.timezone.utc).isoformat(),
              "history_preserved": True}
    (destination.parent / "evidence").mkdir(parents=True, exist_ok=True)
    (destination.parent / "evidence/rollback_record.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    main()
