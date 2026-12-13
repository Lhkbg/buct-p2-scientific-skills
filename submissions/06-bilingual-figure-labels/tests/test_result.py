#!/usr/bin/env python3
"""Synthetic contract/failure-path test; does not create an official figure result."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "make_result.py"
with tempfile.TemporaryDirectory(prefix="synthetic_g04_result_") as tmp:
    root = Path(tmp)
    case = root / "case.json"
    case.write_text(json.dumps({"case_id": "synthetic-g04-contract", "output_contract": [
        {"name": "images"}, {"name": "label_audit"}, "uncertainties"]}), encoding="utf-8")
    command = [sys.executable, str(SCRIPT), "--case", str(case), "--output-dir", str(root)]
    rejected = subprocess.run(command + ["--status", "completed"], capture_output=True, text=True)
    assert rejected.returncode != 0, "completed must not bypass required fields/audit"
    partial = subprocess.run(command + ["--status", "partial"], capture_output=True, text=True)
    assert partial.returncode == 0, partial.stderr
    result = json.loads((root / "result.json").read_text(encoding="utf-8"))
    assert result["status"] == "partial"
    assert all(field in result for field in ("images", "label_audit", "uncertainties"))
    assert result["images"] is None and result["unfilled_contract_fields"]
print("PASS synthetic G04 result contract and honest partial fallback")
