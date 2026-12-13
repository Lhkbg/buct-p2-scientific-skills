#!/usr/bin/env python3
"""Synthetic S06 contract/status test; no visual confirmation is simulated."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="synthetic_s06_result_") as tmp:
    root = Path(tmp)
    case = root / "case.json"
    case.write_text(json.dumps({"case_id": "synthetic-s06-contract", "output_contract": {
        "type": "object", "required": ["artwork", "preflight", "unavailable_note"],
        "properties": {"artwork": {"type": "string"}, "preflight": {"type": "string"},
                       "unavailable_note": {"type": ["string", "null"]}}}}), encoding="utf-8")
    preflight = root / "preflight.json"
    preflight.write_text(json.dumps({"all_pass": True, "visual_inspection": {"status": "not_run"}}), encoding="utf-8")
    command = [sys.executable, str(ROOT / "make_result.py"), "--case", str(case), "--output-dir", str(root),
               "--field-string", "artwork=synthetic.tiff", "--field-string", "preflight=preflight.json"]
    rejected = subprocess.run(command + ["--status", "completed"], capture_output=True, text=True)
    assert rejected.returncode != 0, "completed must require visual confirmation and all fields"
    partial = subprocess.run(command + ["--status", "partial"], capture_output=True, text=True)
    assert partial.returncode == 0, partial.stderr
    result = json.loads((root / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "partial" and result["unavailable_note"] is None
    assert result["visual_inspection"]["status"] == "not_confirmed"
print("PASS synthetic S06 result contract and visual-review guard")
